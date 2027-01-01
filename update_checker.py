"""
Check for updates (About tab)

Every release on GitHub has a releases.json file that lists the published versions. The one attached to the
latest release is read, its newest version is compared with this one and, if it is newer, its zip can be
downloaded to the Downloads folder. All network work runs in a background thread; the Tk widgets are only
touched from the main thread, which polls that thread.
"""

import http.client
import json
import logging
import os
import re
import socket
import ssl
import subprocess
import threading
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

import customtkinter as ctk

LOG = logging.getLogger("music_player")

REPOSITORY_URL = "https://github.com/marian-platonov/Sonara"
TIMEOUT = 15                     # seconds without an answer before giving up
CHUNK = 256 * 1024
NO_INTERNET = "No internet connection. Check your network and try again."


class UpdateError(Exception):
    """A problem to show to the user as it is written"""


class DownloadCancelled(Exception):
    pass


def releases_json_url():
    return f"{REPOSITORY_URL}/releases/latest/download/releases.json"


def version_key(text):
    """'v1.10' -> (1, 10), so that 1.10 counts as newer than 1.9. None if it isn't a version number"""
    match = re.fullmatch(r"[vV]?(\d+(?:\.\d+)*)", str(text).strip())
    if not match:
        return None
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:    # 1.1.0 is the same version as 1.1
        parts.pop()
    return tuple(parts)


def open_url(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Sonara", "Cache-Control": "no-cache"})
    return urllib.request.urlopen(request, timeout=TIMEOUT)


def network_message(error):
    """What to tell the user about an exception raised while talking to GitHub"""
    reason = getattr(error, "reason", error)
    if isinstance(reason, socket.gaierror) or getattr(reason, "winerror", None) in (10050, 10051, 10065):
        return NO_INTERNET                      # the name can't be looked up, or there is no route out
    if isinstance(reason, (socket.timeout, TimeoutError)):
        return "GitHub did not answer in time. Check your internet connection and try again."
    if isinstance(reason, ssl.SSLError):
        return "Could not make a secure connection to GitHub. A proxy or antivirus may be blocking it."
    return f"Could not reach GitHub. Check your internet connection. ({reason})"


def fetch_latest_release():
    """The newest release listed in releases.json: version, file_name, download_url and notes_url"""
    try:
        with open_url(releases_json_url()) as response:
            body = response.read(1024 * 1024)
    except urllib.error.HTTPError as e:
        raise UpdateError(f"GitHub has no release information at the moment (HTTP {e.code}).") from e
    except (OSError, http.client.HTTPException) as e:
        raise UpdateError(network_message(e)) from e

    try:
        releases = json.loads(body.decode("utf-8-sig"))["releases"]
        known = [r for r in releases if version_key(r["versionId"]) is not None]
        latest = max(known, key=lambda r: version_key(r["versionId"]))
        version_id = str(latest["versionId"]).strip()
        file_name = re.split(r"[/\\]", str(latest["urlAddress"]))[-1]
    except (ValueError, KeyError, TypeError) as e:
        raise UpdateError("The release information on GitHub could not be read.") from e
    if not re.fullmatch(r"[\w\-. ()]+\.zip", file_name):
        raise UpdateError("The release information on GitHub could not be read.")

    # Only addresses inside the Sonara repository are ever opened or downloaded
    notes_url = str(latest.get("releaseNotesUrl") or "")
    if not notes_url.startswith(f"{REPOSITORY_URL}/"):
        notes_url = f"{REPOSITORY_URL}/releases/tag/{version_id}"
    return {"version": version_id.lstrip("vV"), "file_name": file_name, "notes_url": notes_url,
            "download_url": f"{REPOSITORY_URL}/releases/download/{version_id}/{file_name}"}


def downloads_folder():
    return os.path.join(Path.home(), "Downloads")


def free_path(folder, file_name):
    """A path in `folder` that doesn't exist yet, so an earlier download is never overwritten"""
    stem, extension = os.path.splitext(file_name)
    path, number = os.path.join(folder, file_name), 1
    while os.path.exists(path) or os.path.exists(path + ".part"):
        path = os.path.join(folder, f"{stem} ({number}){extension}")
        number += 1
    return path


def download(release, progress, cancel):
    """Save the release's zip in the Downloads folder and return its path. progress(done, total) in bytes"""
    folder = downloads_folder()
    part = None
    try:
        os.makedirs(folder, exist_ok=True)
        target = free_path(folder, release["file_name"])
        with open_url(release["download_url"]) as response:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            with open(target + ".part", "xb") as file:
                part = target + ".part"
                while True:
                    if cancel.is_set():
                        raise DownloadCancelled()
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    file.write(chunk)
                    done += len(chunk)
                    progress(done, total)
        if total and done != total:
            raise UpdateError("The download stopped before the end. Please try again.")
        os.rename(part, target)         # never replaces a file that appeared in the meantime
        part = None
        return target
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError(f"{release['file_name']} is not on the release page yet. Try again later.") from e
        raise UpdateError(f"The download failed (HTTP {e.code}).") from e
    except (urllib.error.URLError, ConnectionError, socket.timeout, ssl.SSLError, http.client.HTTPException) as e:
        raise UpdateError(network_message(e)) from e
    except OSError as e:
        raise UpdateError(f"The file could not be saved: {e}") from e
    finally:
        if part and os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                LOG.warning(f"Could not remove the unfinished download {part}")


class UpdateRow(ctk.CTkFrame):
    """The line in the About header card that shows the result of a check, with its links and progress bar"""

    GOOD = ("#2e7d32", "#6fcf75")
    BAD = ("#c62828", "#ff7b72")

    def __init__(self, parent, app, button, current_version):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.button = button                # the "Check for updates" button, disabled while busy
        self.current_version = current_version
        self.worker = None
        self.cancel = threading.Event()
        self._outcome = None
        self._progress = (0, 0)

        line = ctk.CTkFrame(self, fg_color="transparent")
        line.pack(fill="x")
        self.message = ctk.CTkLabel(line, text="", font=ctk.CTkFont(size=13), justify="left", anchor="w",
                                    wraplength=560)
        self.message.pack(side="left")
        self.links = ctk.CTkFrame(line, fg_color="transparent")
        self.links.pack(side="left")
        # The two links are made once and reused. Widgets (and their fonts) destroyed and made again could be
        # garbage-collected on a background thread, and Tk must only be called from the main one
        link_font = ctk.CTkFont(size=13, weight="bold", underline=True)
        self._commands = [None, None]
        self._links = []
        for index in range(len(self._commands)):
            link = ctk.CTkLabel(self.links, text="", cursor="hand2", text_color=app.ABOUT_ACCENT, font=link_font)
            link.bind("<Button-1>", lambda event, i=index: self._commands[i]())
            self._links.append(link)
        self.bar = ctk.CTkProgressBar(self, height=8)

    def show(self, text, colour=None, links=()):
        """Write the line: a message and then (text, command) links"""
        self.grid()
        self.message.configure(text=text, text_color=colour or self.app.ABOUT_MUTED)
        for link in self._links:
            link.pack_forget()
        for index, (caption, command) in enumerate(links):
            self._commands[index] = command
            self._links[index].configure(text=caption)
            self._links[index].pack(side="left", padx=(14, 0))
        self.bar.pack_forget()

    def busy(self):
        return self.worker is not None

    def run(self, work, finished, tick=None):
        """Run `work` in a thread; `finished(ok, result)` is then called on the main thread"""
        self._outcome = None

        def target():
            try:
                self._outcome = (True, work())
            except Exception as e:
                if not isinstance(e, (UpdateError, DownloadCancelled)):
                    LOG.error("Update check failed", exc_info=True)
                    e = UpdateError(f"Something went wrong: {e}")
                self._outcome = (False, e)

        def poll():
            if tick:
                tick()
            if self._outcome is None:
                self.after(100, poll)
                return
            self.worker = None
            self.button.configure(state="normal", text="Check for updates")
            finished(*self._outcome)

        self.button.configure(state="disabled")
        self.worker = threading.Thread(target=target, daemon=True)
        self.worker.start()
        self.after(100, poll)

    def check(self, at_startup=False):
        if self.busy():
            return
        LOG.info(f"Checking for updates (current version {self.current_version}, at start-up: {at_startup})")
        self.show("Checking for updates...")
        self.run(fetch_latest_release, lambda ok, result: self.checked(ok, result, at_startup))
        self.button.configure(text="Checking...")

    def checked(self, ok, result, at_startup):
        if not ok:
            LOG.warning(f"Check for updates: {result}")
            self.show(f"✗  {result}", self.BAD)
        elif version_key(result["version"]) > version_key(self.current_version):
            LOG.info(f"Version {result['version']} is available")
            self.offer(result)
            if at_startup:      # the user is probably on another tab
                self.app.show_status(f"Sonara {result['version']} is available - see the About tab", duration=8000)
        else:
            LOG.info(f"No update: newest published version is {result['version']}")
            self.show(f"✓  You have the latest version ({self.current_version}).", self.GOOD)

    def offer(self, release, problem=None):
        text = f"✗  {problem}" if problem else f"⬆  Version {release['version']} is available."
        self.show(text, self.BAD if problem else self.app.ABOUT_ACCENT,
                  (("Download", lambda: self.start_download(release)),
                   ("Release notes", lambda: webbrowser.open(release["notes_url"]))))

    def start_download(self, release):
        if self.busy():
            return
        LOG.info(f"Downloading {release['download_url']}")
        self.cancel.clear()
        self._progress = (0, 0)
        name = release["file_name"]
        self.show(f"Downloading {name}...", links=(("Cancel", self.cancel.set),))
        self.bar.set(0)
        self.bar.pack(fill="x", pady=(6, 0))

        def progress(done, total):
            self._progress = (done, total)

        def tick():
            done, total = self._progress
            if total:
                self.bar.set(done / total)
                self.message.configure(text=f"Downloading {name}...  {done * 100 // total}%  •  "
                                            f"{done / 1048576:.0f} of {total / 1048576:.0f} MB")

        def finished(ok, result):
            if ok:
                self.saved(result)
            elif isinstance(result, DownloadCancelled):
                LOG.info("Download cancelled")
                self.offer(release)
            else:
                LOG.warning(f"Download of the update failed: {result}")
                self.offer(release, result)

        self.run(lambda: download(release, progress, self.cancel), finished, tick)

    def saved(self, path):
        LOG.info(f"Update saved to {path}")
        self.show(f"✓  {os.path.basename(path)} is in your Downloads folder. Unzip it to use the new version.",
                  self.GOOD, (("Open folder", lambda: self.open_folder(path)),))

    def open_folder(self, path):
        try:
            if os.path.exists(path):
                subprocess.Popen(f'explorer /select,"{path}"')     # Explorer, with the file selected
            else:
                os.startfile(os.path.dirname(path))
        except OSError as e:
            LOG.warning(f"Could not open the folder of {path}: {e}")

    def stop(self):
        """The app is closing: end a download so its unfinished file is removed"""
        self.cancel.set()
        if self.worker is not None:
            self.worker.join(timeout=2.0)
