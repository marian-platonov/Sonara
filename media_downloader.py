"""
Media Downloader tool for Sonara.

Saves the video, or just the music, behind web links (YouTube, other video platforms, web pages with a
video in them, direct file links) so it can be watched or listened to without internet.

* Music reuses the Audio Extractor's engine: download the best audio, convert it with PyAV.
* Video is downloaded with yt-dlp. Sites often serve picture and sound as two separate streams, and
  Sonara does not ship ffmpeg.exe, so they are joined here with PyAV. Nothing is re-encoded, so no
  quality is lost.

The engine (DownloadJob, run_video_job) knows nothing about the user interface; MediaDownloaderPanel
is the CustomTkinter view used by the Tools tab.
"""

import os
import re
import heapq
import time
import shutil
import logging
import tempfile
import traceback
from datetime import datetime

import av
import customtkinter as ctk
from tkinter import filedialog

import audio_extractor as ae
from audio_extractor import (FORMATS, QUALITIES, DEFAULT_FORMAT, DEFAULT_QUALITY, LOG, ExtractError, ExtractCancelled,
                             QUEUED, DOWNLOADING, CONVERTING, DONE, WARNING, ERROR, CANCELLED)

# ----------------------------------------------------------------------------------------
# Choices
# ----------------------------------------------------------------------------------------
MODE_VIDEO, MODE_MUSIC = "Video", "Music (audio only)"
MODES = [MODE_VIDEO, MODE_MUSIC]
# label -> largest picture height to download (None = no limit)
VIDEO_QUALITIES = {"Best available": None, "2160p (4K)": 2160, "1440p": 1440, "1080p": 1080, "720p": 720,
                   "480p": 480, "360p": 360}
DEFAULT_VIDEO_QUALITY = "1080p"

# codecs each container can hold without re-encoding
MP4_VIDEO, MP4_AUDIO = {"h264", "hevc", "av1", "vp9", "mpeg4"}, {"aac", "mp3", "opus", "ac3", "eac3"}
WEBM_VIDEO, WEBM_AUDIO = {"vp8", "vp9", "av1"}, {"vorbis", "opus"}


def default_output_dir(app_dir):
    """The tool's own downloads folder, used until the user picks another one"""
    return os.path.join(app_dir, "downloads")


def as_link(text):
    """The line as a web link ('www.…' gets https://), or None if it is not one"""
    text = text.strip()
    if text.lower().startswith("www."):
        text = "https://" + text
    return text if ae.URL_RE.match(text) else None


class DownloadJob(ae.ExtractJob):
    """One row of the table: a link, how far it got, and what happened to it."""

    def __init__(self, source):
        super().__init__(source)
        self.video = True

    def log(self, level, text):
        self.messages.append((datetime.now(), level, text))
        LOG.log({"INFO": logging.INFO, "WARNING": logging.WARNING, "ERROR": logging.ERROR}.get(level, logging.INFO),
                f"Media Downloader [{ae.redact_urls(self.source, self.source)}]: {ae.redact_urls(text, self.source)}")

    @property
    def status_text(self):
        if self.state == CONVERTING and self.video:
            return f"Saving {int(self.progress * 100)}%"
        return super().status_text


# ----------------------------------------------------------------------------------------
# Download (yt-dlp)
# ----------------------------------------------------------------------------------------
def pick_formats(formats):
    """`formats` as yt-dlp orders them, worst to best. Returns what to download: one format that has both
    picture and sound, or a picture-only one plus a sound-only one. [] when there is no picture at all.
    (A codec of 'none' means 'not there'; a missing codec means 'not known', which is taken as there.)"""
    videos = [f for f in formats if f.get("vcodec") != "none"]
    if not videos:
        return []
    best = videos[-1]
    if best.get("acodec") != "none":
        return [best]
    sounds = [f for f in formats if f.get("acodec") != "none" and f.get("vcodec") == "none"]
    return [best] + sounds[-1:]


def download_video(job, url, tmpdir, max_height):
    """Download the video(s) of a link. Returns [(title, [file, ...]), ...]: one entry per video, with the
    picture and sound files to be joined."""
    try:
        import yt_dlp
    except ImportError as e:
        raise ExtractError("Downloading needs the 'yt-dlp' package, which is not installed.\n"
                           "Install it with:  pip install yt-dlp") from e

    videos = {}          # id -> (title, [files]), in the order they arrive
    parts = {}           # id -> [format_id, ...] chosen for it, to work out the overall progress
    seen = {"live": False, "no_video": False}

    def select(ctx):
        chosen = pick_formats(ctx["formats"])
        if not chosen:
            seen["no_video"] = True
        yield from chosen

    def skip_live(info, *, incomplete=False):
        if info.get("is_live"):
            seen["live"] = True
            return "live stream"
        return None

    def hook(d):
        if job.cancel.is_set():
            raise ExtractCancelled()
        info = d.get("info_dict") or {}
        key = info.get("id") or d.get("filename")
        chosen = parts.setdefault(key, [])
        if info.get("format_id") not in chosen:
            chosen.append(info.get("format_id"))
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                fraction = d.get("downloaded_bytes", 0) / total
            elif d.get("fragment_count"):
                fraction = d.get("fragment_index", 0) / d["fragment_count"]
            else:
                return
            # the picture is the big part; the sound, which comes second, is the last tenth
            start, share = (0.0, 0.9) if chosen.index(info.get("format_id")) == 0 else (0.9, 0.1)
            job.progress = max(job.progress, min(0.99, start + share * min(1.0, fraction)))
        elif d.get("status") == "finished":
            name = info.get("title") or ""
            if info.get("extractor") == "html5" and (info.get("playlist_count") or 1) == 1:
                name = re.sub(r" \(1\)$", "", name)   # yt-dlp numbers the only video of a web page
            title, files = videos.setdefault(key, (name, []))
            if d.get("filename") not in files:
                files.append(d.get("filename"))
            if len(videos) == 1 and not job.title:
                job.title = title

    order = ["lang", "res" if max_height is None else f"res:{max_height}", "vcodec:h264", "acodec:aac"]
    base_opts = {
        "outtmpl": os.path.join(tmpdir, "%(id).80s.f%(format_id).40s.%(ext)s"),
        "format": select,
        "format_sort": order,
        "match_filter": skip_live,
        "noplaylist": True,          # a video link inside a playlist means just that video
        "quiet": True,
        "noprogress": True,
        "color": "no_color",
        "logger": ae._YdlLogger(job),
        "progress_hooks": [hook],
        "windowsfilenames": True,
        "socket_timeout": 30,
        "retries": 3,
        "fragment_retries": 3,
        "js_runtimes": ae.js_runtimes(),
    }

    # a site now and then refuses a download with "403 Forbidden" although the same link works a moment later
    attempts = 5
    for attempt in range(1, attempts + 1):
        videos.clear()
        parts.clear()
        job.progress = 0.0
        try:
            with yt_dlp.YoutubeDL(base_opts) as ydl:
                ydl.extract_info(url, download=True)
            break
        except ExtractCancelled:
            raise
        except yt_dlp.utils.DownloadError as e:
            if job.cancel.is_set():
                raise ExtractCancelled() from e
            if seen["no_video"]:
                raise ExtractError("This link has no video, only sound. Choose 'Music (audio only)' to save it.") from e
            msg = ae._clean_ydl_text(str(e))
            transient = "403" in msg or "Forbidden" in msg or "unable to download video data" in msg
            if transient and attempt < attempts:
                job.log("INFO", f"The download was refused ({msg}). Trying again ({attempt + 1}/{attempts})...")
                time.sleep(1.5 * attempt)          # wait a little longer every time
                continue
            if transient:
                msg += "\nThe site refused the download several times in a row. Try again in a minute."
            raise ExtractError(f"Download failed: {msg}") from e

    if job.cancel.is_set():
        raise ExtractCancelled()
    if not videos:
        if seen["live"]:
            raise ExtractError("This is a live stream, which can't be saved while it is on. Try again after it ends.")
        if seen["no_video"]:
            raise ExtractError("This link has no video, only sound. Choose 'Music (audio only)' to save it.")
        raise ExtractError("No video was found at this link.")
    return list(videos.values())


# ----------------------------------------------------------------------------------------
# Joining picture and sound (PyAV, no re-encoding)
# ----------------------------------------------------------------------------------------
def container_for(vcodec, acodec):
    """(FFmpeg muxer, file extension) that can hold these codecs as they are"""
    if vcodec in MP4_VIDEO and (acodec is None or acodec in MP4_AUDIO):
        return "mp4", "mp4"
    if vcodec in WEBM_VIDEO and (acodec is None or acodec in WEBM_AUDIO):
        return "webm", "webm"
    return "matroska", "mkv"


def save_video(job, files, out_dir, stem, title):
    """Write the picture and sound found in `files` into one new file in `out_dir`. Returns its path."""
    inputs, dest, out, ok = [], None, None, False
    try:
        for path in files:
            inputs.append(av.open(path))
        video = next(((c, s) for c in inputs for s in c.streams.video), None)
        sound = next(((c, s) for c in inputs for s in c.streams.audio), None)
        if video is None:
            raise ExtractError("The downloaded file has no picture. Choose 'Music (audio only)' to save its sound.")
        if sound is None:
            job.log("WARNING", "The site offers this video without sound.")

        chosen = [x for x in (video, sound) if x is not None]
        codecs = [s.codec_context.codec.canonical_name for _, s in chosen]
        muxer, ext = container_for(codecs[0], codecs[1] if sound else None)
        dest = ae.unique_path(out_dir, stem, ext)
        if os.path.basename(dest) != f"{stem}.{ext}":
            job.log("WARNING", f"A file named '{stem}.{ext}' already exists, so this one was saved as "
                               f"'{os.path.basename(dest)}'.")
        out = av.open(dest, "w", format=muxer)
        if title:
            out.metadata["title"] = title

        targets = {}                       # container -> {input stream index: output stream}
        for container, stream in chosen:
            targets.setdefault(container, {})[stream.index] = out.add_stream_from_template(stream)

        def packets(container, mapping):
            streams = [container.streams[i] for i in mapping]
            for packet in container.demux(streams):
                if packet.dts is not None:          # the empty packets at the end carry nothing
                    yield float(packet.dts * packet.time_base), packet, mapping[packet.stream.index]

        total = max((c.duration or 0) for c in inputs) / av.time_base
        # picture and sound must be written interleaved, in time order
        for at, packet, target in heapq.merge(*(packets(c, m) for c, m in targets.items()), key=lambda x: x[0]):
            if job.cancel.is_set():
                raise ExtractCancelled()
            packet.stream = target
            out.mux(packet)
            if total:
                job.progress = max(0.0, min(0.99, at / total))
        out.close()
        out = None
        ok = True
        return dest
    except av.error.FFmpegError as e:
        raise ExtractError(f"Could not save the video: {e}") from e
    finally:
        if out is not None:
            try:
                out.close()
            except Exception:
                pass
        for container in inputs:
            container.close()
        if not ok and dest and os.path.exists(dest):
            try:
                os.remove(dest)
            except OSError:
                pass


def run_video_job(job, quality_label, out_dir):
    """Download one link as video. Never raises: the outcome is stored on the job."""
    job.format_label = "Video"
    job.quality = quality_label
    job.started = datetime.now()
    job.progress = 0.0
    tmp = None
    try:
        os.makedirs(out_dir, exist_ok=True)
        if not os.access(out_dir, os.W_OK):
            raise ExtractError(f"The output folder is not writable: {out_dir}")
        job.state = DOWNLOADING
        job.log("INFO", f"Downloading the video ({quality_label})...")
        tmp = tempfile.mkdtemp(prefix="sonara_dl_")
        videos = download_video(job, job.source, tmp, VIDEO_QUALITIES.get(quality_label))
        if len(videos) > 1:
            job.log("WARNING", f"The link contained {len(videos)} videos; all of them were saved.")
        job.state = CONVERTING
        for title, files in videos:
            job.progress = 0.0
            stem = ae.clean_filename(title or os.path.splitext(os.path.basename(files[0]))[0], fallback="video")
            dest = save_video(job, files, out_dir, stem, title)
            job.outputs.append(dest)
            job.log("INFO", f"Saved {dest} ({os.path.getsize(dest) / 1024 / 1024:.2f} MB)")
        job.state = WARNING if job.has_warnings else DONE
    except ExtractCancelled:
        job.state = CANCELLED
        job.log("WARNING", "Cancelled by the user.")
    except ExtractError as e:
        job.state = ERROR
        job.log("ERROR", str(e))
    except Exception as e:   # anything unexpected: keep the full traceback for the details window
        job.state = ERROR
        job.log("ERROR", f"Unexpected error: {type(e).__name__}: {e}")
        job.traceback_text = traceback.format_exc()
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        job.progress = 1.0 if job.state in (DONE, WARNING) else job.progress
        job.finished = datetime.now()


# ----------------------------------------------------------------------------------------
# User interface
# ----------------------------------------------------------------------------------------
class MediaDownloaderPanel(ae.AudioExtractorPanel):
    """The Media Downloader tool: paste links, pick video or music and a folder."""

    COLUMNS = (("num", "#", 40, "center"), ("source", "Link", 270, "w"), ("status", "Status", 135, "w"),
               ("output", "Saved to", 270, "w"), ("details", "Details", 85, "center"))
    START_ICON = "download"
    START_TEXT, START_TIP = " Download", "Download every waiting link in the list"
    STOP_TIP = "Stop the download that is running"
    OPEN_TIP = "Open the folder where the downloads are saved"
    BUSY_TEXT = "A download is already running; new links are picked up automatically"
    EMPTY_TEXT = "Paste a link first"
    FINISHED = "Download finished"

    def __init__(self, master, app):
        # the variables the layout methods need, before the parent builds the layout
        mode = getattr(app, "downloader_mode", MODE_VIDEO)
        height = getattr(app, "downloader_video_quality", DEFAULT_VIDEO_QUALITY)
        self.mode_var = ctk.StringVar(value=mode if mode in MODES else MODE_VIDEO)
        self.height_var = ctk.StringVar(value=height if height in VIDEO_QUALITIES else DEFAULT_VIDEO_QUALITY)
        self._run_mode, self._run_height = self.mode_var.get(), self.height_var.get()
        super().__init__(master, app)
        fmt = getattr(app, "downloader_audio_format", DEFAULT_FORMAT)
        quality = getattr(app, "downloader_audio_quality", DEFAULT_QUALITY)
        self.format_var.set(fmt if fmt in self.formats else self.formats[0])
        self.quality_var.set(quality if quality in QUALITIES else DEFAULT_QUALITY)
        self._on_format_change()
        self.refresh_output_label()

    # ---------------------------------------------------------------- layout
    def _build_input(self):
        box = ctk.CTkFrame(self)
        box.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(box, text="Web links to videos or music (one per line):",
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=10, pady=(8, 2))
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(0, 8))
        self.input_box = ctk.CTkTextbox(row, height=62, wrap="none")
        self.input_box.pack(side="left", fill="x", expand=True)
        self.input_box.bind("<Control-Return>", lambda e: (self.add_from_box(), "break")[1])
        self._button(row, " Add to list", "add", "Add the links typed on the left to the list (Ctrl+Enter)",
                     width=140, command=self.add_from_box).pack(side="left", padx=(8, 0))

    def _build_options(self):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(row, text="Save as:").pack(side="left", padx=(2, 4))
        ctk.CTkSegmentedButton(row, values=MODES, variable=self.mode_var,
                               command=lambda _: self._on_mode_change()).pack(side="left")

        self.video_options = ctk.CTkFrame(row, fg_color="transparent")
        ctk.CTkLabel(self.video_options, text="Video quality (up to):").pack(side="left", padx=(14, 4))
        ctk.CTkOptionMenu(self.video_options, values=list(VIDEO_QUALITIES), variable=self.height_var, width=140,
                          command=lambda _: self._save_choice()).pack(side="left")

        self.audio_options = ctk.CTkFrame(row, fg_color="transparent")
        ctk.CTkLabel(self.audio_options, text="Format:").pack(side="left", padx=(14, 4))
        ctk.CTkOptionMenu(self.audio_options, values=self.formats, variable=self.format_var, width=130,
                          command=lambda _: self._on_format_change(save=True)).pack(side="left")
        self.quality_label = ctk.CTkLabel(self.audio_options, text="Quality:")
        self.quality_label.pack(side="left", padx=(14, 4))
        self.quality_menu = ctk.CTkOptionMenu(self.audio_options, values=QUALITIES, variable=self.quality_var,
                                              width=110, command=lambda _: self._save_choice())
        self.quality_menu.pack(side="left")
        self._on_mode_change(save=False)

        row2 = ctk.CTkFrame(self, fg_color="transparent")
        row2.pack(fill="x", pady=(0, 8))
        self._button(row2, " Open folder", "open_folder", self.OPEN_TIP, width=110,
                     command=self.open_output_folder).pack(side="right")
        self._button(row2, " Change folder...", "browse", "Choose the folder where the downloads are saved",
                     width=140, command=self.choose_output_folder).pack(side="right", padx=8)
        self.output_label = ctk.CTkLabel(row2, text="", anchor="w", font=ctk.CTkFont(size=11))
        self.output_label.pack(side="left", fill="x", expand=True, padx=2)

    # ---------------------------------------------------------------- options
    def _on_mode_change(self, save=True):
        video = self.mode_var.get() == MODE_VIDEO
        shown, hidden = (self.video_options, self.audio_options) if video else (self.audio_options, self.video_options)
        hidden.pack_forget()
        shown.pack(side="left")
        if save:
            self._save_choice()

    def _save_choice(self):
        a = self.app
        a.downloader_mode = self.mode_var.get()
        a.downloader_video_quality = self.height_var.get()
        a.downloader_audio_format = self.format_var.get()
        a.downloader_audio_quality = self.quality_var.get()
        try:
            a.save_settings()
        except Exception:
            pass

    def output_dir(self):
        d = getattr(self.app, "downloader_output_dir", "") or default_output_dir(self.app.app_dir)
        return os.path.normpath(d)

    def refresh_output_label(self):
        d = self.output_dir()
        if len(d) > 70:
            d = d[:20] + " ... " + d[-44:]
        self.output_label.configure(text=f"Save to: {d}")

    def choose_output_folder(self):
        d = self.output_dir()
        folder = filedialog.askdirectory(title="Folder for the downloads",
                                         initialdir=d if os.path.isdir(d) else self.app.app_dir)
        if not folder:
            return
        folder = os.path.normpath(folder)
        self.app.downloader_output_dir = "" if folder == os.path.normpath(default_output_dir(self.app.app_dir)) else folder
        self.refresh_output_label()
        self._save_choice()
        self.notify(f"Downloads will be saved in {folder}")

    # ---------------------------------------------------------------- adding
    def add_from_box(self):
        lines = ae.parse_sources(self.input_box.get("1.0", "end"))
        if not lines:
            self.notify("Type or paste a link first", level="warning")
            return
        links = [as_link(x) for x in lines if as_link(x)]
        others = [x for x in lines if not as_link(x)]
        if links:
            self.add_sources(links)
        # what is not a link stays in the box, so it can be corrected
        self.input_box.delete("1.0", "end")
        if others:
            self.input_box.insert("1.0", "\n".join(others))
            self.notify(f"Not a web link (it should start with http:// or https://): {others[0]}", level="warning")

    def add_sources(self, items):
        existing = {j.source for j in self.jobs}
        added = dup = 0
        for src in items:
            if src in existing:
                dup += 1
                continue
            existing.add(src)
            job = DownloadJob(src)
            self.jobs.append(job)
            self._insert_row(job)
            added += 1
        msg = f"Added {added} link(s) to the list"
        if dup:
            msg += f" ({dup} already in the list)"
        self.notify(msg, level="warning" if not added and dup else "info")
        self._update_summary()
        return added

    # ---------------------------------------------------------------- running
    def start(self):
        if not self.running:
            if self.input_box.get("1.0", "end").strip():
                self.add_from_box()          # a pasted link needs only one click on Download
            self._run_mode, self._run_height = self.mode_var.get(), self.height_var.get()
        super().start()

    def run_one(self, job, fmt, quality, out_dir):
        job.video = self._run_mode == MODE_VIDEO
        if job.video:
            run_video_job(job, self._run_height, out_dir)
        else:
            ae.run_job(job, fmt, quality, out_dir)
