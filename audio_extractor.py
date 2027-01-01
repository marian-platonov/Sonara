"""
Audio Extractor tool for Sonara.

Pulls the audio out of video (or audio) files and web links (e.g. YouTube) and saves it in
the chosen format. The engine (ExtractJob, run_job) knows nothing about the user interface,
so it can be tested on its own; AudioExtractorPanel is the CustomTkinter view used by the
Tools tab.

* Local files are decoded and re-encoded with PyAV (bundled FFmpeg libraries).
* Links are downloaded with yt-dlp (best audio stream) into a temporary folder and then
  converted the same way. yt-dlp is imported only when a link is processed.
"""

import os
import re
import base64
import sys
import time
import queue
import shutil
import logging
import tempfile
import threading
import traceback
import urllib.parse
import subprocess
from datetime import datetime

import av
import customtkinter as ctk
from PIL import Image, ImageTk
import tkinter as tk
from tkinter import ttk, filedialog

LOG = logging.getLogger("music_player")

# ----------------------------------------------------------------------------------------
# Formats
# ----------------------------------------------------------------------------------------
# label -> how to write it. "container" is the FFmpeg muxer, "codec" the encoder.
FORMATS = {
    "MP3":          {"ext": "mp3",  "container": "mp3",   "codec": "libmp3lame", "lossy": True},
    "M4A (AAC)":    {"ext": "m4a",  "container": "ipod",  "codec": "aac",        "lossy": True},
    "OGG (Vorbis)": {"ext": "ogg",  "container": "ogg",   "codec": "vorbis",     "lossy": True},
    "OPUS":         {"ext": "opus", "container": "ogg",   "codec": "libopus",    "lossy": True},
    "FLAC":         {"ext": "flac", "container": "flac",  "codec": "flac",       "lossy": False},
    "WAV":          {"ext": "wav",  "container": "wav",   "codec": "pcm_s16le",  "lossy": False},
}
DEFAULT_FORMAT = "MP3"
QUALITIES = ["96 kbps", "128 kbps", "192 kbps", "256 kbps", "320 kbps"]
DEFAULT_QUALITY = "192 kbps"

# Job states
QUEUED, DOWNLOADING, CONVERTING = "Queued", "Downloading", "Converting"
DONE, WARNING, ERROR, CANCELLED = "Done", "Warning", "Error", "Cancelled"
SKIPPED = "Skipped"     # (Audio File Converter) nothing to do, e.g. the file already is in the target format
FINAL_STATES = (DONE, WARNING, ERROR, CANCELLED, SKIPPED)

URL_SCHEMES = ("https", "http", "ftp")          # the links the tool accepts (the log redactor covers every scheme)
URL_RE = re.compile(r"^(" + "|".join(URL_SCHEMES) + r")://", re.IGNORECASE)


def default_output_dir(app_dir):
    """The tool's own downloads folder, used until the user picks another one in Settings"""
    return os.path.join(app_dir, "downloads")


def supported_format_names():
    return list(FORMATS)


def check_encoders():
    """Names of the formats this PyAV build can really write (an encoder may be missing)"""
    ok = []
    for label, spec in FORMATS.items():
        try:
            av.codec.Codec(spec["codec"], "w")
            ok.append(label)
        except Exception:
            LOG.warning(f"Audio Extractor: encoder {spec['codec']} for {label} is not available")
    return ok


class ExtractError(Exception):
    """A problem with a clear, user-facing message (no traceback needed)"""


class ExtractCancelled(Exception):
    pass


# ----------------------------------------------------------------------------------------
# Job
# ----------------------------------------------------------------------------------------
_URL_IN_TEXT = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)   # any scheme, up to the next space


_REQUEST_QUERY = re.compile(r"(/[^\s?]*)\?\S+")


def redact_url(url):
    """One whole link cut down to scheme://host/path: user name, password, query string (tokens, signatures)
    and fragment are dropped"""
    try:
        parts = urllib.parse.urlsplit(url.strip())
        host = parts.hostname or ""
        if parts.port:
            host += f":{parts.port}"
        return f"{parts.scheme}://{host}{parts.path}" + ("?..." if parts.query else "")
    except ValueError:
        return "<link>"


def redact_urls(text, source=None):
    """Text for the log file with its links redacted. The job's own source is replaced as a whole first (it is
    known exactly), then every other scheme://... in the text. The window keeps the full text."""
    text = str(text)
    if source and URL_RE.match(source):
        text = text.replace(source, redact_url(source))
        # the secret parts of the source can come back on their own in error text (a request line, a header ...)
        try:
            parts = urllib.parse.urlsplit(source.strip())
            raw = [parts.query, parts.fragment, parts.password or "", parts.username or ""]
            for pair in parts.query.replace(";", "&").split("&"):         # every value, as written
                raw += pair.split("=", 1)[1:]
            secrets = []
            for item in raw:                                               # ... and in decoded form
                secrets += [item, urllib.parse.unquote(item), urllib.parse.unquote_plus(item)]
            if parts.username:                                             # the Basic-auth header form
                login = f"{urllib.parse.unquote(parts.username)}:{urllib.parse.unquote(parts.password or '')}"
                secrets.append(base64.b64encode(login.encode("utf-8", "replace")).decode("ascii"))
        except ValueError:
            secrets = []
        for secret in sorted({x for x in secrets if len(x) >= 4}, key=len, reverse=True):
            text = text.replace(secret, "...")
    text = _URL_IN_TEXT.sub(lambda m: redact_url(m.group(0)), text)
    return _REQUEST_QUERY.sub(r"\1?...", text)      # '/path?query' without a scheme, e.g. 'GET /videoplayback?sig=...'


def find_executable(name):
    """shutil.which(), but only from absolute PATH folders: never from the current folder, where a planted
    node.exe could otherwise be picked up (Windows searches the current folder first)."""
    folders = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p and os.path.isabs(p)
               and os.path.normcase(os.path.abspath(p)) != os.path.normcase(os.getcwd())]
    exe = shutil.which(name, path=os.pathsep.join(folders))
    if exe and os.path.isabs(exe) and os.path.normcase(os.path.dirname(exe)) != os.path.normcase(os.getcwd()):
        return exe
    return None


def js_runtimes():
    """yt-dlp's 'js_runtimes' option. YouTube needs a JavaScript runtime to unlock all formats; yt-dlp only
    looks for deno by default, so say explicitly which one to use, by absolute path: yt-dlp never searches
    for a bare name itself (an empty dict means no runtime)."""
    for name in ("deno", "node", "bun"):
        exe = find_executable(name)
        if exe:
            return {name: {"path": exe}}
    return {}


class ExtractJob:
    """One row of the table: a file or link, how far it got, and what happened to it."""
    _next_id = 1

    def __init__(self, source):
        self.id = ExtractJob._next_id
        ExtractJob._next_id += 1
        self.source = source.strip()
        self.kind = "URL" if URL_RE.match(self.source) else "File"
        self.title = ""
        self.state = QUEUED
        self.progress = 0.0          # 0..1 of the current stage
        self.outputs = []            # saved files
        self.messages = []           # (time, level, text), level: INFO / WARNING / ERROR
        self.traceback_text = ""
        self.format_label = ""
        self.quality = ""
        self.started = None
        self.finished = None
        self.cancel = threading.Event()

    # -- logging
    def log(self, level, text):
        self.messages.append((datetime.now(), level, text))
        # the log file keeps no credentials or tokens: links are cut down to scheme, host and path
        LOG.log({"INFO": logging.INFO, "WARNING": logging.WARNING, "ERROR": logging.ERROR}.get(level, logging.INFO),
                f"Audio Extractor [{redact_urls(self.source, self.source)}]: {redact_urls(text, self.source)}")

    @property
    def has_warnings(self):
        return any(level == "WARNING" for _, level, _ in self.messages)

    @property
    def is_final(self):
        return self.state in FINAL_STATES

    def reset(self):
        """Put a finished job back in the queue (retry)"""
        self.state = QUEUED
        self.progress = 0.0
        self.outputs = []
        self.messages = []
        self.traceback_text = ""
        self.started = self.finished = None
        self.cancel = threading.Event()

    @property
    def status_text(self):
        if self.state in (DOWNLOADING, CONVERTING):
            return f"{self.state} {int(self.progress * 100)}%"
        if self.state == DONE:
            return "Done"
        if self.state == WARNING:
            return "Done with warnings"
        return self.state

    def details_text(self):
        """Everything known about the job, as plain text for the details window"""
        lines = [
            f"Source:    {self.source}",
            f"Type:      {'Web link' if self.kind == 'URL' else 'Local file'}",
        ]
        if self.title:
            lines.append(f"Title:     {self.title}")
        lines.append(f"Status:    {self.status_text}")
        if self.format_label:
            q = f" {self.quality}" if self.quality else ""
            lines.append(f"Format:    {self.format_label}{q}")
        if self.outputs:
            lines.append(f"Saved to:  {self.outputs[0]}")
            lines.extend(f"           {p}" for p in self.outputs[1:])
        else:
            lines.append("Saved to:  -")
        if self.started:
            lines.append(f"Started:   {self.started:%Y-%m-%d %H:%M:%S}")
        if self.finished:
            took = (self.finished - self.started).total_seconds() if self.started else 0
            lines.append(f"Finished:  {self.finished:%Y-%m-%d %H:%M:%S}  (took {took:.1f} s)")
        lines.append("")
        lines.append("Messages:")
        if self.messages:
            for ts, level, text in self.messages:
                lines.append(f"  [{ts:%H:%M:%S}] {level:<7} {text}")
        else:
            lines.append("  (none yet)")
        if self.traceback_text:
            lines.append("")
            lines.append("Technical details:")
            lines.append(self.traceback_text.rstrip())
        return "\n".join(lines)


# ----------------------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------------------
def clean_filename(name, fallback="audio"):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "").strip(" .")
    name = re.sub(r"\s+", " ", name)
    return (name[:150].rstrip(" .") or fallback)


def unique_path(folder, stem, ext):
    """folder/stem.ext, or 'stem (2).ext' ... if that already exists"""
    path = os.path.join(folder, f"{stem}.{ext}")
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{stem} ({n}).{ext}")
        n += 1
    return path


def parse_sources(text):
    """Turn pasted text (one path or link per line) into a clean list. Surrounding quotes -
    like the ones Explorer's 'Copy as path' adds - are removed."""
    items = []
    for line in text.replace("\r", "\n").split("\n"):
        line = line.strip().strip('"').strip("'").strip()
        if line:
            items.append(line)
    return items


# ----------------------------------------------------------------------------------------
# Conversion (PyAV)
# ----------------------------------------------------------------------------------------
def convert_audio(job, src, dest, spec, kbps, title_tag=None):
    """Decode the first audio stream of `src` and write it to `dest` in the chosen format.
    Progress goes to job.progress; raises ExtractError / ExtractCancelled."""
    try:
        inp = av.open(src)
    except Exception as e:
        raise ExtractError(f"Could not open the file: {e}") from e
    out = None
    ok = False
    try:
        streams = inp.streams.audio
        if not streams:
            raise ExtractError("The file has no audio stream, so there is nothing to extract or convert.")
        ast = streams[0]
        if len(streams) > 1:
            job.log("WARNING", f"The file has {len(streams)} audio streams; only the first one was extracted.")
        src_rate = ast.codec_context.sample_rate or 44100
        src_channels = ast.codec_context.channels if hasattr(ast.codec_context, "channels") else len(ast.layout.channels)
        layout = "mono" if src_channels == 1 else "stereo"
        if spec["codec"] == "vorbis" and layout == "mono":
            layout = "stereo"            # the built-in Vorbis encoder only does stereo
            job.log("INFO", "Mono source written as two identical channels (the Vorbis encoder needs stereo).")
        if src_channels > 2:
            job.log("WARNING", f"The source has {src_channels} channels; they were mixed down to stereo.")

        codec = av.codec.Codec(spec["codec"], "w")
        rates = [int(r) for r in (codec.audio_rates or [])]
        rate = src_rate
        if rates and src_rate not in rates:
            rate = 48000 if 48000 in rates else (44100 if 44100 in rates else rates[0])
            if spec["codec"] == "libopus" and src_rate not in rates:
                rate = 48000
            job.log("INFO", f"Sample rate changed from {src_rate} Hz to {rate} Hz (required by {spec['codec']}).")

        out = av.open(dest, "w", format=spec["container"])
        enc = out.add_stream(spec["codec"], rate=rate)
        enc.cctx.layout = layout
        fmts = [f.name for f in (codec.audio_formats or [])]
        if fmts:
            enc.cctx.format = fmts[0] if "s16" not in fmts and "s16p" not in fmts else ("s16p" if "s16p" in fmts else "s16")
        if spec["lossy"]:
            enc.cctx.bit_rate = kbps * 1000
        if spec["codec"] == "vorbis":
            enc.cctx.options = {"strict": "-2"}   # the built-in Vorbis encoder is flagged experimental

        # Keep the tags (title, artist, ...) the source had
        try:
            for k, v in inp.metadata.items():
                out.metadata[k] = v
        except Exception:
            pass
        if title_tag and not out.metadata.get("title"):
            out.metadata["title"] = title_tag

        total = None
        if ast.duration and ast.time_base:
            total = float(ast.duration * ast.time_base)
        elif inp.duration:
            total = inp.duration / av.time_base
        if not total:
            job.log("INFO", "The length of the source is unknown, so progress is only approximate.")

        resampler = av.AudioResampler(format=enc.cctx.format.name, layout=layout, rate=rate,
                                      frame_size=enc.cctx.frame_size or None)
        skipped = 0

        def write(frames):
            for fr in frames:
                for pkt in enc.encode(fr):
                    out.mux(pkt)

        for packet in inp.demux(ast):
            if job.cancel.is_set():
                raise ExtractCancelled()
            try:
                frames = packet.decode()
            except av.error.InvalidDataError:
                skipped += 1
                continue
            for frame in frames:
                frame.pts = None   # let the resampler lay the samples out contiguously
                write(resampler.resample(frame))
                if total and frame.time is not None:
                    job.progress = max(0.0, min(0.99, frame.time / total))
        write(resampler.resample(None))
        write([None])
        if skipped:
            job.log("WARNING", f"{skipped} damaged packet(s) in the source could not be decoded and were skipped; "
                               f"the result may have short gaps.")
        ok = True
    except (ExtractError, ExtractCancelled):
        raise
    except av.error.FFmpegError as e:
        raise ExtractError(f"Conversion failed: {e}") from e
    finally:
        try:
            if out is not None:
                out.close()
        except Exception:
            pass
        inp.close()
        if not ok and os.path.exists(dest):
            try:
                os.remove(dest)
            except OSError:
                pass
    job.progress = 1.0


# ----------------------------------------------------------------------------------------
# Download (yt-dlp)
# ----------------------------------------------------------------------------------------
def _clean_ydl_text(text):
    """yt-dlp text without colour codes and without its 'ERROR:' / 'WARNING:' prefix"""
    text = re.sub(r"\x1b\[[0-9;]*m|\[[0-9;]*m", "", str(text))
    return re.sub(r"^(ERROR|WARNING):\s*", "", text.strip())


class _YdlLogger:
    """Passes yt-dlp's warnings and errors on to the job's message list"""

    def __init__(self, job):
        self.job = job

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        text = _clean_ydl_text(msg)
        if "writing DASH" in text or "Install ffmpeg" in text:
            return        # about yt-dlp's own post-processing; the extractor converts the audio itself
        if "Falling back on generic information extractor" in text:
            return        # normal for an ordinary web page with a video in it, not a problem
        if "JavaScript runtime" in text:
            # The audio still downloads without one; keep the note but don't flag the job as having warnings
            self.job.log("INFO", "No JavaScript runtime (Node.js or Deno) was found for YouTube, so some formats "
                                 "may be unavailable. Installing Node.js removes this note.")
            return
        self.job.log("WARNING", text)

    def error(self, msg):
        pass          # the same text arrives as the DownloadError that download_audio turns into the job's error


def download_audio(job, url, tmpdir):
    """Download the best audio stream(s) of a link. Returns [(file path, title), ...]"""
    try:
        import yt_dlp
    except ImportError as e:
        raise ExtractError("Links need the 'yt-dlp' package, which is not installed.\n"
                           "Install it with:  pip install yt-dlp") from e

    got = []

    def hook(d):
        if job.cancel.is_set():
            raise ExtractCancelled()
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                job.progress = max(0.0, min(0.99, d.get("downloaded_bytes", 0) / total))
        elif d.get("status") == "finished":
            info = d.get("info_dict") or {}
            got.append((d.get("filename"), info.get("title") or ""))
            job.progress = 1.0

    base_opts = {
        "outtmpl": os.path.join(tmpdir, "%(id)s.%(ext)s"),
        "noplaylist": True,          # a video link inside a playlist means just that video
        "quiet": True,
        "noprogress": True,
        "color": "no_color",
        "logger": _YdlLogger(job),
        "progress_hooks": [hook],
        "windowsfilenames": True,
        "socket_timeout": 30,
        "retries": 3,
    }
    base_opts["js_runtimes"] = js_runtimes()

    # YouTube now and then answers a download with "403 Forbidden" even though the same link works a
    # moment later (or in another format), so a few tries are made, alternating the preferred format.
    formats = ["bestaudio/best", "bestaudio[ext=m4a]/bestaudio/best"] * 2 + ["bestaudio/best"]
    info = None
    for attempt, fmt in enumerate(formats, 1):
        got.clear()
        job.progress = 0.0
        try:
            with yt_dlp.YoutubeDL({**base_opts, "format": fmt}) as ydl:
                info = ydl.extract_info(url, download=True)
            break
        except ExtractCancelled:
            raise
        except yt_dlp.utils.DownloadError as e:
            if job.cancel.is_set():
                raise ExtractCancelled() from e
            msg = _clean_ydl_text(str(e))
            transient = "403" in msg or "Forbidden" in msg or "unable to download video data" in msg
            if transient and attempt < len(formats):
                job.log("INFO", f"The download was refused ({msg}). Trying again ({attempt + 1}/{len(formats)})...")
                time.sleep(1.5 * attempt)          # wait a little longer every time
                continue
            if transient:
                msg += ("\nYouTube refused the download several times in a row. This is usually temporary: "
                        "try again in a minute.")
            raise ExtractError(f"Download failed: {msg}") from e
    if info and info.get("title") and not job.title:
        job.title = info["title"]
    if not got:
        raise ExtractError("yt-dlp finished but did not download anything.")
    return [(p, t) for p, t in got if p and os.path.exists(p)] or got


# ----------------------------------------------------------------------------------------
# Running a job
# ----------------------------------------------------------------------------------------
def run_job(job, fmt_label, quality, out_dir):
    """Process one job completely. Never raises: the outcome is stored on the job."""
    spec = FORMATS[fmt_label]
    kbps = int(re.sub(r"\D", "", quality) or 192)
    job.format_label = fmt_label
    job.quality = quality if spec["lossy"] else ""
    job.started = datetime.now()
    job.progress = 0.0
    tmp = None
    try:
        os.makedirs(out_dir, exist_ok=True)
        if not os.access(out_dir, os.W_OK):
            raise ExtractError(f"The output folder is not writable: {out_dir}")

        if job.kind == "URL":
            job.state = DOWNLOADING
            job.log("INFO", "Downloading the audio...")
            tmp = tempfile.mkdtemp(prefix="sonara_dl_")
            files = download_audio(job, job.source, tmp)
            if len(files) > 1:
                job.log("WARNING", f"The link contained {len(files)} items; all of them were extracted.")
        else:
            path = job.source
            if os.path.isdir(path):
                raise ExtractError("This is a folder. Add the files inside it, not the folder itself.")
            if not os.path.isfile(path):
                raise ExtractError("The file was not found. Check the path.")
            files = [(path, os.path.splitext(os.path.basename(path))[0])]
            job.title = files[0][1]

        job.state = CONVERTING
        for i, (src, title) in enumerate(files):
            stem = clean_filename(title or os.path.splitext(os.path.basename(src))[0])
            dest = unique_path(out_dir, stem, spec["ext"])
            if os.path.basename(dest) != f"{stem}.{spec['ext']}":
                job.log("WARNING", f"A file named '{stem}.{spec['ext']}' already exists, so this one was saved as "
                                   f"'{os.path.basename(dest)}'.")
            job.progress = 0.0
            job.log("INFO", f"Converting to {fmt_label}" + (f" at {kbps} kbps" if spec["lossy"] else "") + "...")
            convert_audio(job, src, dest, spec, kbps, title_tag=title if job.kind == "URL" else None)
            job.outputs.append(dest)
            size = os.path.getsize(dest)
            job.log("INFO", f"Saved {dest} ({size / 1024 / 1024:.2f} MB)")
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
STATE_COLORS = {   # (light mode, dark mode)
    DONE: ("#628F41", "#628F41"),
    WARNING: ("#a56a00", "#f2b84b"),
    ERROR: ("#c0281c", "#ff7b72"),
    CANCELLED: ("#6e6e6e", "#9a9a9a"),
    SKIPPED: ("#6e6e6e", "#9a9a9a"),
    DOWNLOADING: ("#1f6aa5", "#5aa9e6"),
    CONVERTING: ("#1f6aa5", "#5aa9e6"),
    QUEUED: ("#444444", "#cfcfcf"),
}


_ICON_CACHE = {}


def load_icon(images_dir, name, size=18):
    """CTkImage from images/extractor/<name>.png, or None if it can't be loaded"""
    key = (images_dir, name, size)
    if key not in _ICON_CACHE:
        try:
            img = Image.open(os.path.join(images_dir, "extractor", f"{name}.png"))
            _ICON_CACHE[key] = ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))
        except Exception as e:
            LOG.warning(f"Audio Extractor: icon {name} not loaded: {e}")
            _ICON_CACHE[key] = None
    return _ICON_CACHE[key]


_MENU_ICONS = {}


def menu_icon(images_dir, name, color=None):
    """16x16 icon for a menu entry (Tk image), from images/extractor/<name>.png, or from images/<name>.png when
    `name` starts with "../". The extractor icons are white, so `color` recolours one (its shape is kept)
    to stay visible on a light menu. Kept in a cache: Tk drops an image nobody refers to."""
    key = (images_dir, name, color)
    if key not in _MENU_ICONS:
        try:
            path = os.path.join(images_dir, name[3:] + ".png") if name.startswith("../") else \
                os.path.join(images_dir, "extractor", name + ".png")
            img = Image.open(path).convert("RGBA")
            if color:
                solid = Image.new("RGBA", img.size, color)
                solid.putalpha(img.split()[3])
                img = solid
            _MENU_ICONS[key] = ImageTk.PhotoImage(img.resize((16, 16), Image.LANCZOS))
        except Exception as e:
            LOG.warning(f"Audio Extractor: menu icon {name} not loaded: {e}")
            _MENU_ICONS[key] = None
    return _MENU_ICONS[key]


STATE_ICONS = {DONE: "status_done", WARNING: "status_warning", ERROR: "status_error", CANCELLED: "status_cancelled",
               SKIPPED: "status_cancelled",
               DOWNLOADING: "status_running", CONVERTING: "status_running", QUEUED: "status_queued"}


def open_in_explorer(path, select=False):
    """Show a file (selected) or a folder in the system file manager"""
    try:
        if sys.platform.startswith("win"):
            if select and os.path.exists(path):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                os.startfile(path if os.path.isdir(path) else os.path.dirname(path))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path] if select else ["open", path])
        else:
            subprocess.Popen(["xdg-open", path if os.path.isdir(path) else os.path.dirname(path)])
    except Exception as e:
        LOG.warning(f"Could not open {path}: {e}")


class JobDetailsWindow(ctk.CTkToplevel):
    """Shows everything about one table row; refreshes itself while the job is running."""

    def __init__(self, master, job, images_dir=None, icon_path=None):
        super().__init__(master)
        self.job = job
        self.images_dir = images_dir
        self.title(f"Details - {os.path.basename(job.source) or job.source}")
        # CTkToplevel puts its own icon on the window shortly after creating it; set the app's icon after that
        if icon_path and os.path.exists(icon_path):
            self.after(250, lambda: self._set_icon(icon_path))
        self.geometry("760x520")
        self.minsize(520, 320)
        self.transient(master.winfo_toplevel())

        self.header = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=16, weight="bold"), anchor="w",
                                   compound="left")
        self.header.pack(fill="x", padx=16, pady=(14, 6))

        self.text = ctk.CTkTextbox(self, wrap="word", font=ctk.CTkFont(family="Consolas", size=12))
        self.text.pack(fill="both", expand=True, padx=16, pady=6)

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=(6, 14))
        self._imgs = [load_icon(images_dir, "copy"), load_icon(images_dir, "open_folder"), load_icon(images_dir, "close")]
        ctk.CTkButton(bar, text=" Copy", image=self._imgs[0], compound="left", width=100,
                      command=self.copy).pack(side="left")
        self.open_btn = ctk.CTkButton(bar, text=" Show in folder", image=self._imgs[1], compound="left", width=140,
                                      command=self.show_in_folder)
        self.open_btn.pack(side="left", padx=8)
        ctk.CTkButton(bar, text=" Close", image=self._imgs[2], compound="left", width=100,
                      command=self.destroy).pack(side="right")

        self._last = None
        self.refresh()
        self.after(200, self._focus)

    def _set_icon(self, path):
        try:
            if self.winfo_exists():
                self.iconbitmap(path)
        except tk.TclError:
            pass

    def _focus(self):
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass

    def refresh(self):
        if not self.winfo_exists():
            return
        job = self.job
        text = job.details_text()
        if text != self._last:
            self._last = text
            self.header.configure(text=f"  {job.status_text}", text_color=STATE_COLORS.get(job.state, ("#000", "#fff")),
                                  image=load_icon(self.images_dir, STATE_ICONS.get(job.state, "status_queued"), 26))
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("1.0", text)
            self.text.configure(state="disabled")
            self.open_btn.configure(state="normal" if job.outputs else "disabled")
        if not job.is_final:
            self.after(500, self.refresh)

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.job.details_text())

    def show_in_folder(self):
        if self.job.outputs:
            open_in_explorer(self.job.outputs[0], select=True)


class AudioExtractorPanel(ctk.CTkFrame):
    """The Audio Extractor tool: input box, format options, queue table and its controls."""

    COLUMNS = (("num", "#", 40, "center"), ("source", "File or link", 270, "w"), ("status", "Status", 135, "w"),
               ("output", "Saved to", 270, "w"), ("details", "Details", 85, "center"))
    # Wording that the Audio File Converter (a subclass) changes
    START_ICON = "extract"
    START_TEXT, START_TIP = " Extract audio", "Extract the audio of every waiting item in the list"
    STOP_TIP = "Stop the extraction that is running"
    OPEN_TIP = "Open the folder where the extracted audio is saved"
    BUSY_TEXT = "Extraction is already running; new items are picked up automatically"
    EMPTY_TEXT = "Add files or links to the list first"
    FINISHED = "Audio extraction finished"

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.jobs = []
        self.rows = {}                # job id -> tree item id
        self.worker = None
        self.running = False
        self.formats = check_encoders() or list(FORMATS)
        self.events = queue.Queue()
        self.windows = []

        saved_fmt = getattr(app, "extractor_format", DEFAULT_FORMAT)
        saved_q = getattr(app, "extractor_quality", DEFAULT_QUALITY)
        self._icons = []              # keeps the button images alive
        self.format_var = ctk.StringVar(value=saved_fmt if saved_fmt in self.formats else self.formats[0])
        self.quality_var = ctk.StringVar(value=saved_q if saved_q in QUALITIES else DEFAULT_QUALITY)

        self._build_input()
        self._build_options()
        self._build_buttons()      # packed at the bottom first so the table can't squeeze it out
        self._build_table()
        self.apply_theme()
        self._on_format_change()
        self.refresh_output_label()
        self.after(250, self._tick)

    # ---------------------------------------------------------------- layout
    def _icon(self, name, size=18):
        """White button icon from images/extractor/<name>.png (None if the file is missing)"""
        return load_icon(self.app.images_dir, name, size)

    def _button(self, parent, text, icon, tip, **kw):
        """A button with an icon on the left and a hover tooltip"""
        self._icons.append(self._icon(icon))
        btn = ctk.CTkButton(parent, text=text, image=self._icons[-1], compound="left", **kw)
        tooltip = getattr(sys.modules.get(type(self.app).__module__), "CreateToolTip", None)
        if tooltip:
            tooltip(btn, tip, delay=700)
        return btn

    def _build_input(self):
        box = ctk.CTkFrame(self)
        box.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(box, text="Video or audio file paths / web links (one per line):",
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=10, pady=(8, 2))
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(0, 8))
        self.input_box = ctk.CTkTextbox(row, height=62, wrap="none")
        self.input_box.pack(side="left", fill="x", expand=True)
        self.input_box.bind("<Control-Return>", lambda e: (self.add_from_box(), "break")[1])
        btns = ctk.CTkFrame(row, fg_color="transparent")
        btns.pack(side="left", padx=(8, 0))
        self._button(btns, " Add to list", "add", "Add the paths or links typed on the left to the list (Ctrl+Enter)",
                     width=140, command=self.add_from_box).pack(pady=(0, 4))
        self._button(btns, " Browse files...", "browse", "Pick video or audio files from your computer",
                     width=140, command=self.browse_files).pack()

    def _build_options(self):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(row, text="Format:").pack(side="left", padx=(2, 4))
        ctk.CTkOptionMenu(row, values=self.formats, variable=self.format_var, width=130,
                          command=lambda _: self._on_format_change(save=True)).pack(side="left")
        self.quality_label = ctk.CTkLabel(row, text="Quality:")
        self.quality_label.pack(side="left", padx=(14, 4))
        self.quality_menu = ctk.CTkOptionMenu(row, values=QUALITIES, variable=self.quality_var, width=110,
                                              command=lambda _: self._save_choice())
        self.quality_menu.pack(side="left")
        self._button(row, " Open folder", "open_folder", self.OPEN_TIP,
                     width=110, command=self.open_output_folder).pack(side="right")
        self.output_label = ctk.CTkLabel(row, text="", anchor="e", font=ctk.CTkFont(size=11))
        self.output_label.pack(side="right", padx=8, fill="x", expand=True)

    def _build_table(self):
        frame = ctk.CTkFrame(self)
        frame.pack(fill="both", expand=True)
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_columnconfigure(0, weight=1)

        self.style = ttk.Style(self)
        self.style.theme_use("clam")      # the only built-in theme that lets us colour the rows
        self.tree = ttk.Treeview(frame, columns=[c[0] for c in self.COLUMNS], show="headings",
                                 selectmode="extended", style="Extractor.Treeview",
                                 takefocus=False)
        for key, title, width, anchor in self.COLUMNS:
            self.tree.heading(key, text=title, anchor="center" if anchor == "center" else "w")
            self.tree.column(key, width=width, minwidth=40, anchor=anchor,
                             stretch=key in ("source", "output"))
        vsb = ctk.CTkScrollbar(frame, orientation="vertical", command=self.tree.yview)
        hsb = ctk.CTkScrollbar(frame, orientation="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(4, 0), pady=(4, 0))
        vsb.grid(row=0, column=1, sticky="ns", pady=(4, 0))
        hsb.grid(row=1, column=0, sticky="ew", padx=(4, 0))

        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Return>", lambda e: self.show_details())
        self.tree.bind("<Delete>", lambda e: self.remove_selected())
        self.tree.bind("<Escape>", lambda e: self.tree.selection_set(()))
        self.tree.bind("<Motion>", self._on_motion)
        self.tree.bind("<Button-3>", self._on_right_click)
        self.tree.bind("<Control-a>", lambda e: (self.tree.selection_set(self.tree.get_children()), "break")[1])

        # right-click menu: each entry has its own colour icon (like the Player's playlist menu)
        self.menu = tk.Menu(self, tearoff=0, bd=0, relief="flat", activeborderwidth=0, font=("Segoe UI", 10))
        images_dir = self.app.images_dir
        for label, icon, color, command in (
                ("Details", "../track_info", None, self.show_details),
                ("Show in folder", "open_folder", "#f0b429", self.show_selected_in_folder),
                ("Copy source", "copy", "#4a90d9", self.copy_source),
                ("Retry", "retry", "#2fa84f", self.retry_selected),
                (None, None, None, None),
                ("Remove from list", "remove", "#e5384a", self.remove_selected)):
            if label is None:
                self.menu.add_separator()
                continue
            img = menu_icon(images_dir, icon, color)
            self.menu.add_command(label="  " + label, image=img, compound="left" if img else "none", command=command)

    def _build_buttons(self):
        self.message_label = ctk.CTkLabel(self, text="", anchor="w", height=22, font=ctk.CTkFont(size=12, weight="bold"))
        self.message_label.pack(side="bottom", fill="x", padx=6, pady=(6, 0))
        self._message_timer = None
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(side="bottom", fill="x", pady=(8, 0))
        self.start_btn = self._button(row, self.START_TEXT, self.START_ICON, self.START_TIP,
                                      width=150, command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = self._button(row, " Stop", "stop", self.STOP_TIP,
                                     width=90, fg_color="#a33", hover_color="#c44", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        self._button(row, " Retry failed", "retry", "Run again the items that failed or were cancelled",
                     width=115, command=self.retry_failed).pack(side="left", padx=(0, 6))
        self._button(row, " Remove selected", "remove", "Remove the selected rows from the list",
                     width=140, command=self.remove_selected).pack(side="left")
        self._button(row, " Clear finished", "clear_finished", "Remove the rows that are done, failed or cancelled",
                     width=125, command=self.clear_finished).pack(side="left", padx=6)
        self._button(row, " Clear all", "clear_all", "Empty the whole list",
                     width=100, command=self.clear_all).pack(side="left")
        self.summary = ctk.CTkLabel(row, text="", font=ctk.CTkFont(size=11), anchor="e")
        self.summary.pack(side="right", padx=4)

    # ---------------------------------------------------------------- theme
    def notify(self, text, level="info", duration=6000):
        """Tell the user something right here in the tool (and in the status bar). level: info / warning / error"""
        colors = {"info": ("#628F41", "#628F41"), "warning": ("#b35900", "#ffa733"), "error": ("#cc0000", "#ff7b72")}
        icon = {"info": "✓ ", "warning": "⚠ ", "error": "✗ "}.get(level, "")
        self.message_label.configure(text=icon + text, text_color=colors.get(level, colors["info"]))
        if self._message_timer:
            self.after_cancel(self._message_timer)
        self._message_timer = self.after(duration, lambda: self.message_label.configure(text=""))
        try:
            self.app.show_status(text, duration=duration, status_type=level if level in ("error", "warning") else "info")
        except Exception:
            pass

    def _set_appearance_mode(self, mode_string):
        """Called by CustomTkinter whenever the appearance changes - from the Settings menu or, with
        'System', when Windows itself switches between light and dark - so the table follows too."""
        super()._set_appearance_mode(mode_string)
        if hasattr(self, "tree"):
            self.apply_theme(mode_string)

    def apply_theme(self, mode=None):
        dark = (mode or ctk.get_appearance_mode()).lower() != "light"
        bg = "#242424" if dark else "#f3f3f3"
        fg = "#e6e6e6" if dark else "#1a1a1a"
        head = "#333333" if dark else "#dcdcdc"
        sel = "#1f538d" if dark else "#9cc3ea"
        self.style.configure("Extractor.Treeview", background=bg, fieldbackground=bg, foreground=fg,
                             rowheight=28, borderwidth=0, font=("Segoe UI", 10))
        self.style.configure("Extractor.Treeview.Heading", background=head, foreground=fg, relief="flat",
                             font=("Segoe UI", 10, "bold"))
        self.style.configure("Extractor.Treeview", bordercolor=bg, lightcolor=bg, darkcolor=bg)
        self.style.map("Extractor.Treeview", background=[("selected", sel)], foreground=[("selected", fg)])
        self.style.map("Extractor.Treeview.Heading", background=[("active", head)])
        idx = 1 if dark else 0
        for state, colors in STATE_COLORS.items():
            self.tree.tag_configure(state, foreground=colors[idx])

    # ---------------------------------------------------------------- options
    def _on_format_change(self, save=False):
        lossy = FORMATS[self.format_var.get()]["lossy"]
        self.quality_menu.configure(state="normal" if lossy else "disabled")
        self.quality_label.configure(text="Quality:" if lossy else "Quality (lossless):")
        if save:
            self._save_choice()

    def _save_choice(self):
        self.app.extractor_format = self.format_var.get()
        self.app.extractor_quality = self.quality_var.get()
        try:
            self.app.save_settings()
        except Exception:
            pass

    def output_dir(self):
        d = getattr(self.app, "extractor_output_dir", "") or default_output_dir(self.app.app_dir)
        return os.path.normpath(d)

    def refresh_output_label(self):
        d = self.output_dir()
        if len(d) > 42:
            d = d[:12] + " ... " + d[-26:]
        self.output_label.configure(text=f"Saved to: {d}  (change in Settings)")

    def open_output_folder(self):
        d = self.output_dir()
        try:
            os.makedirs(d, exist_ok=True)
        except OSError as e:
            self.notify(f"Cannot create {d}: {e}", level="error")
            return
        open_in_explorer(d)

    # ---------------------------------------------------------------- adding
    def add_from_box(self):
        items = parse_sources(self.input_box.get("1.0", "end"))
        if not items:
            self.notify("Type or paste a file path or link first", level="warning")
            return
        added = self.add_sources(items)
        if added:
            self.input_box.delete("1.0", "end")

    def browse_files(self):
        files = filedialog.askopenfilenames(
            title="Select video or audio files",
            filetypes=[("Video and audio", "*.mp4 *.mkv *.avi *.mov *.webm *.flv *.wmv *.m4v *.mpg *.mpeg *.ts "
                                           "*.mp3 *.wav *.flac *.m4a *.aac *.ogg *.opus *.wma"),
                       ("All files", "*.*")])
        if files:
            self.add_sources(list(files))

    def add_sources(self, items):
        existing = {j.source for j in self.jobs}
        added = dup = 0
        for src in items:
            if src in existing:
                dup += 1
                continue
            existing.add(src)
            job = ExtractJob(src)
            self.jobs.append(job)
            self._insert_row(job)
            added += 1
        msg = f"Added {added} item(s) to the list"
        if dup:
            msg += f" ({dup} already in the list)"
        self.notify(msg, level="warning" if not added and dup else "info")
        self._update_summary()
        return added

    # ---------------------------------------------------------------- table
    def _row_values(self, job):
        n = self.jobs.index(job) + 1 if job in self.jobs else 0
        if job.outputs:
            out = job.outputs[0] + (f"  (+{len(job.outputs) - 1} more)" if len(job.outputs) > 1 else "")
        else:
            out = ""
        return (n, job.source, job.status_text, out, "ⓘ Details")

    def _insert_row(self, job):
        self.rows[job.id] = self.tree.insert("", "end", values=self._row_values(job), tags=(job.state,))

    def _refresh_rows(self):
        for n, job in enumerate(self.jobs, 1):
            item = self.rows.get(job.id)
            if item and self.tree.exists(item):
                vals = self._row_values(job)
                if tuple(str(v) for v in vals) != tuple(str(v) for v in self.tree.item(item, "values")):
                    self.tree.item(item, values=vals)
                self.tree.item(item, tags=(job.state,))

    def _job_at(self, event=None, selected=False):
        if selected or event is None:
            sel = self.tree.selection()
            item = sel[0] if sel else None
        else:
            item = self.tree.identify_row(event.y)
        for job in self.jobs:
            if self.rows.get(job.id) == item:
                return job
        return None

    def _selected_jobs(self):
        sel = set(self.tree.selection())
        return [j for j in self.jobs if self.rows.get(j.id) in sel]

    def _on_click(self, event):
        # The "Details" column acts like a link on each row
        if self.tree.identify_region(event.x, event.y) == "cell" and self.tree.identify_column(event.x) == f"#{len(self.COLUMNS)}":
            job = self._job_at(event)
            if job:
                self.tree.selection_set(self.rows[job.id])
                self.open_details(job)
                return "break"
        # Ways to un-select: click the empty space under the rows, or click the only selected row again
        # (Ctrl+click on any row already toggles it, and Escape clears everything)
        region = self.tree.identify_region(event.x, event.y)
        if region in ("nothing", "tree"):
            self.tree.selection_set(())
            return "break"
        if region == "cell" and not (event.state & 0x5):          # no Shift / Ctrl held
            item = self.tree.identify_row(event.y)
            if self.tree.selection() == (item,):
                self.tree.selection_set(())
                return "break"

    def _on_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell":
            job = self._job_at(event)
            if job:
                self.open_details(job)

    def _on_motion(self, event):
        over = (self.tree.identify_region(event.x, event.y) == "cell"
                and self.tree.identify_column(event.x) == f"#{len(self.COLUMNS)}")
        self.tree.configure(cursor="hand2" if over else "")

    def _on_right_click(self, event):
        item = self.tree.identify_row(event.y)
        if item:
            if item not in self.tree.selection():
                self.tree.selection_set(item)
            job = self._job_at(event)
            self.menu.entryconfigure("  Show in folder", state="normal" if job and job.outputs else "disabled")
            self.menu.entryconfigure("  Retry", state="normal" if job and job.is_final and job.state != DONE else "disabled")
            light = ctk.get_appearance_mode() == "Light"
            colors = (("#f4f4f4", "#1a1a1a", "#3a7ebf", "#9a9a9a") if light else ("#2b2b2b", "#e6e6e6", "#1f6aa5", "#7a7a7a"))
            self.menu.configure(bg=colors[0], fg=colors[1], activebackground=colors[2], activeforeground="#ffffff",
                                disabledforeground=colors[3])
            try:
                self.menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.menu.grab_release()

    def show_details(self):
        job = self._job_at(selected=True)
        if job:
            self.open_details(job)

    def open_details(self, job):
        self.windows = [w for w in self.windows if w.winfo_exists()]
        for w in self.windows:
            if w.job is job:
                w.lift()
                w.focus_force()
                return
        self.windows.append(JobDetailsWindow(self, job, self.app.images_dir,
                                             os.path.join(self.app.images_dir, "wave.ico")))

    def show_selected_in_folder(self):
        job = self._job_at(selected=True)
        if job and job.outputs:
            open_in_explorer(job.outputs[0], select=True)

    def copy_source(self):
        job = self._job_at(selected=True)
        if job:
            self.clipboard_clear()
            self.clipboard_append(job.source)

    # ---------------------------------------------------------------- list actions
    def _remove_jobs(self, jobs):
        for job in jobs:
            if job.state in (DOWNLOADING, CONVERTING):
                continue            # running: stop it first
            item = self.rows.pop(job.id, None)
            if item and self.tree.exists(item):
                self.tree.delete(item)
            if job in self.jobs:
                self.jobs.remove(job)
        self._refresh_rows()
        self._update_summary()

    def remove_selected(self):
        self._remove_jobs(self._selected_jobs())

    def clear_finished(self):
        self._remove_jobs([j for j in self.jobs if j.is_final])

    def clear_all(self):
        self._remove_jobs(list(self.jobs))

    def retry_selected(self):
        for job in self._selected_jobs():
            if job.is_final:
                job.reset()
        self._refresh_rows()
        self.start()

    def retry_failed(self):
        n = 0
        for job in self.jobs:
            if job.state in (ERROR, CANCELLED):
                job.reset()
                n += 1
        self._refresh_rows()
        if n:
            self.start()
        else:
            self.notify("There is nothing to retry", level="warning")

    # ---------------------------------------------------------------- running
    def start(self):
        if self.running:
            self.notify(self.BUSY_TEXT, level="info")
            return
        pending = [j for j in self.jobs if j.state == QUEUED]
        if not pending:
            self.notify(self.EMPTY_TEXT, level="warning")
            return
        self.running = True
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        fmt, quality, out_dir = self.format_var.get(), self.quality_var.get(), self.output_dir()
        LOG.info(f"Audio Extractor: starting {len(pending)} job(s) -> {out_dir} as {fmt} {quality}")
        self.worker = threading.Thread(target=self._work, args=(fmt, quality, out_dir), daemon=True)
        self.worker.start()

    def _work(self, fmt, quality, out_dir):
        """Background thread: one job after another (new queued rows are picked up too)"""
        while True:
            job = next((j for j in list(self.jobs) if j.state == QUEUED), None)
            if job is None:
                break
            self.run_one(job, fmt, quality, out_dir)
        self.events.put("finished")

    def run_one(self, job, fmt, quality, out_dir):
        run_job(job, fmt, quality, out_dir)

    def stop(self):
        for job in self.jobs:
            if job.state == QUEUED:
                job.state = CANCELLED
                job.log("WARNING", "Cancelled before it started.")
            elif job.state in (DOWNLOADING, CONVERTING):
                job.cancel.set()
        self.notify("Stopping...", level="warning")
        self._refresh_rows()

    def _tick(self):
        if not self.winfo_exists():
            return
        try:
            while True:
                if self.events.get_nowait() == "finished":
                    self.running = False
                    self.start_btn.configure(state="normal")
                    self.stop_btn.configure(state="disabled")
                    self._announce_result()
        except queue.Empty:
            pass
        self._refresh_rows()
        self._update_summary()
        self.after(250, self._tick)

    def _announce_result(self):
        done = sum(1 for j in self.jobs if j.state in (DONE, WARNING))
        bad = sum(1 for j in self.jobs if j.state == ERROR)
        if bad:
            self.notify(f"{self.FINISHED}: {done} done, {bad} failed - open Details for the reason",
                                 duration=6000, level="warning")
        else:
            self.notify(f"{self.FINISHED}: {done} file(s) saved", duration=5000)

    def _update_summary(self):
        counts = {}
        for j in self.jobs:
            counts[j.state] = counts.get(j.state, 0) + 1
        if not self.jobs:
            text = "The list is empty"
        else:
            parts = [f"{len(self.jobs)} item(s)"]
            for state in (QUEUED, DOWNLOADING, CONVERTING, DONE, WARNING, ERROR, CANCELLED, SKIPPED):
                if counts.get(state):
                    parts.append(f"{counts[state]} {state.lower()}")
            text = "  ·  ".join(parts)
        if self.summary.cget("text") != text:
            self.summary.configure(text=text)
