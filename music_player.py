"""
Sonara - a music player with dynamic visualizations
Built with CustomTkinter
"""

# Disable pygame welcome message
import os
os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = "1"

import customtkinter as ctk
# pip install pygame-ce
import pygame
import time
import numpy as np
from pathlib import Path
from tkinter import filedialog, messagebox
import sys
import json
import shutil
from mutagen.mp3 import MP3
from mutagen.wave import WAVE
from mutagen.oggvorbis import OggVorbis
from mutagen.flac import FLAC
from mutagen.aiff import AIFF
from mutagen.mp4 import MP4
from mutagen.aac import AAC
from mutagen import File as MutagenFile
import wave
import struct
import tkinter as tk
from PIL import Image, ImageTk, ImageDraw, ImageFilter, ImageChops
import urllib.request
import urllib.parse
import re
import random
import colorsys
import hashlib
import tempfile
import logging
import logging.handlers
import platform
import threading
import traceback
import audio_extractor
import audio_converter
import media_downloader
import update_checker
import license_agreement
import playback_speed
import webbrowser
import subprocess
import socket
import queue
import hmac
import secrets
import ctypes
from datetime import datetime

# PyAV (FFmpeg) decodes the formats pygame's mixer can't play (M4A / AAC)
try:
    import av
    AV_AVAILABLE = True
except ImportError:
    AV_AVAILABLE = False

# Try to import scipy for better waveform processing
try:
    from scipy import signal
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False

# Shown on the About tab and compared with the published releases (Check for updates)
APP_VERSION = "1.1"

# Audio files the player accepts (used by Add Files, Add Folder and drag-and-drop)
AUDIO_EXTENSIONS = ('.mp3', '.wav', '.ogg', '.flac', '.aiff', '.aif', '.m4a', '.aac')
# Video files: the picture is decoded by PyAV and drawn in the visualization area, the sound is decoded to a WAV
VIDEO_EXTENSIONS = ('.mp4', '.m4v', '.mkv', '.avi', '.mov', '.webm', '.wmv', '.flv', '.mpg', '.mpeg', '.3gp')
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS + VIDEO_EXTENSIONS
# These can't be played by pygame directly: they are decoded to a temporary WAV first
DECODED_EXTENSIONS = ('.m4a', '.aac') + VIDEO_EXTENSIONS
INVALID_FILENAME_CHARS = '<>:"/\\|?*'
RESERVED_FILENAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
DECODED_CACHE_DIRECTORY = os.path.join(tempfile.gettempdir(), "Sonara_decoded")
# Copies of a track's sound at another playback speed
SPEED_CACHE_DIRECTORY = os.path.join(tempfile.gettempdir(), "Sonara_speed")
AUDIO_FILETYPES_PATTERN = " ".join(f"*{ext}" for ext in AUDIO_EXTENSIONS)
VIDEO_FILETYPES_PATTERN = " ".join(f"*{ext}" for ext in VIDEO_EXTENSIONS)
MEDIA_FILETYPES_PATTERN = AUDIO_FILETYPES_PATTERN + " " + VIDEO_FILETYPES_PATTERN

# ---- Logging ----
# A debug trace is written to the "logs" folder next to this script, one file per month
# (e.g. logs/2026-12_music_player.log, rolled over at 25 MB), and echoed to the console
# when there is one. Look there first when something goes wrong.
def normalize_drive_letter(path):
    """Uppercase a Windows path's drive letter.

    The same folder can be reported as "c:\\..." or "C:\\..." depending on how the program was
    started (this module's __file__ keeps whatever casing the launcher used), so every
    path we display or log goes through here to look the same."""
    drive, tail = os.path.splitdrive(path)
    return drive.upper() + tail if drive else path


CURRENT_SCRIPT_NAME = os.path.splitext(os.path.basename(__file__))[0]
APP_DIRECTORY = normalize_drive_letter(os.path.dirname(os.path.abspath(__file__)))
LOGS_DIRECTORY = os.path.join(APP_DIRECTORY, "logs")
LOG = logging.getLogger(CURRENT_SCRIPT_NAME)
LOG_MAX_BYTES = 25 * 1024 * 1024  # a log file is rolled over when it reaches this size
LOG_FILE = ""


def setup_logging():
    """Create the log file and handlers (once) and make uncaught errors land in the log"""
    global LOG_FILE
    if LOG.handlers:
        return LOG_FILE
    LOG.setLevel(logging.DEBUG)
    LOG.propagate = False
    formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(funcName)s %(lineno)d : %(message)s',
                                  datefmt="%Y-%m-%d %I:%M:%S %p %z")

    try:
        os.makedirs(LOGS_DIRECTORY, exist_ok=True)
        LOG_FILE = os.path.join(LOGS_DIRECTORY, f"{datetime.now().strftime('%Y-%m')}_{CURRENT_SCRIPT_NAME}.log")
        file_handler = logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=LOG_MAX_BYTES, backupCount=3, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        LOG.addHandler(file_handler)
    except OSError as e:  # e.g. a read-only install folder: keep running, just without a file
        LOG_FILE = ""
        print(f"Could not create the log file in {LOGS_DIRECTORY}: {e}", file=sys.stderr)

    # Console output is only available when running with a console (not windowed/frozen)
    if sys.stderr is not None:
        stream_handler = logging.StreamHandler()
        stream_handler.setLevel(logging.DEBUG)
        stream_handler.setFormatter(formatter)
        LOG.addHandler(stream_handler)
    if not LOG.handlers:
        LOG.addHandler(logging.NullHandler())

    def log_uncaught(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        LOG.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_tb))

    def log_uncaught_thread(args):
        LOG.critical(f"Uncaught exception in thread {args.thread.name if args.thread else '?'}",
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = log_uncaught
    threading.excepthook = log_uncaught_thread

    LOG.info("=" * 80)
    LOG.info(f"{CURRENT_SCRIPT_NAME} starting - log file: {LOG_FILE or '(none)'}")
    LOG.info(f"Python {platform.python_version()} on {platform.platform()}")
    LOG.info(f"customtkinter {ctk.__version__}, pygame {pygame.version.ver}, numpy {np.__version__}, "
             f"Pillow {Image.__version__}, scipy {'yes' if SCIPY_AVAILABLE else 'no'}, "
             f"PyAV (M4A/AAC) {av.__version__ if AV_AVAILABLE else 'not installed'}")
    LOG.info(f"Application folder: {APP_DIRECTORY}")
    return LOG_FILE


setup_logging()


# ---- Loading a track without freezing the window ----
class LoadCancelled(BaseException):
    """A background track load that is no longer wanted. (A BaseException, so that the "something went wrong
    with this file" handlers on the way don't swallow it.)"""


class TrackLoad:
    """The slow part of loading one track, done on a background thread: decoding it (M4A / AAC / video sound)
    and analysing it for the visualizations. A large file takes many seconds, and the window has to stay usable.

    The thread only fills in this object; the window reads it from its own thread (Tk allows no other)."""

    def __init__(self, track, play_path=None):
        self.track = track
        self.play_path = play_path             # the file to play; None until a track that needs decoding is decoded
        self.starting = play_path is None      # True while the sound is still waiting for the decoding
        self.automatic = False                 # started because the previous track ended
        self.speed = 1.0                       # the playback speed to prepare the sound for
        self.progress = 0.0                    # how much is decoded, 0..1
        self.waveform = None                   # results of the analysis
        self.waveform_rate = 44100
        self.analysis = {}
        self.error = None
        self.thread = None
        self._cancelled = threading.Event()

    def cancel(self):
        self._cancelled.set()

    def check(self):
        """Called by the background thread between steps: stop here if the track is not wanted any more"""
        if self._cancelled.is_set():
            raise LoadCancelled()


# ---- Opening songs from Windows ("Open with Sonara.exe", double-click, command line) ----
class VideoPlayer:
    """Decodes the pictures of a video file on a background thread, ready to be drawn by the window.

    The window gives it the size to fit (`target`) and a position to start from; it hands the pictures back,
    scaled and in colour, in `frames` together with the time each one is due (in seconds). The sound is played
    separately by the mixer, and the window shows each picture when the sound has reached its time.
    """

    def __init__(self, path):
        self.path = path
        self.frames = queue.Queue(maxsize=6)
        self.held = None                  # a picture taken from the queue that is not due yet
        self.target = (960, 280)          # the size the picture has to fit in (width, height)
        self.width = self.height = 0      # size of the video itself
        self.fps = 0.0
        self.codec = ""
        self.duration = 0.0
        self.ended = False
        self.error = None
        self.speed = 1.0                  # playback speed
        self._seek = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="SonaraVideo", daemon=True)

    def start(self, position=0.0):
        self._seek = float(position)
        self._thread.start()

    def seek(self, position):
        with self._lock:
            self._seek = float(position)

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=2.0)

    def _take_seek(self):
        with self._lock:
            position, self._seek = self._seek, None
        return position

    def _fit(self):
        """Size of the picture: as large as fits in `target`, keeping the video's shape (even numbers)"""
        tw, th = self.target
        scale = min(tw / self.width, th / self.height)
        return max(2, int(self.width * scale) // 2 * 2), max(2, int(self.height * scale) // 2 * 2)

    def _run(self):
        try:
            with av.open(self.path) as container:
                stream = container.streams.video[0]
                stream.thread_type = "AUTO"
                cctx = stream.codec_context
                self.width, self.height = cctx.width, cctx.height
                self.codec = cctx.name
                rate = stream.average_rate or stream.guessed_rate
                self.fps = float(rate) if rate else 0.0
                self.duration = float(container.duration) / 1e6 if container.duration else 0.0
                time_base = float(stream.time_base)
                frame_step = 1.0 / (self.fps or 30.0)
                while not self._stop.is_set():
                    position = self._take_seek()
                    skip_until = 0.0
                    if position is not None:
                        while True:                      # drop pictures of the old position
                            try:
                                self.frames.get_nowait()
                            except queue.Empty:
                                break
                        self.held = None
                        self.ended = False
                        if position > 0.5:
                            container.seek(int(position / time_base), stream=stream, backward=True)
                            skip_until = position - frame_step
                        else:
                            container.seek(0, stream=stream)
                    elif self.ended:
                        self._stop.wait(0.05)            # at the end: wait for a seek or for stop
                        continue
                    last_time = skip_until
                    interrupted = False
                    shown = -1e9
                    for frame in container.decode(stream):
                        if self._stop.is_set() or self._seek is not None:
                            interrupted = True
                            break
                        t = frame.pts * time_base if frame.pts is not None else last_time + frame_step
                        last_time = t
                        if t < skip_until:
                            continue
                        if self.speed > 1.0 and t - shown < self.speed / 40:
                            continue                # faster playback: about 40 pictures a second are enough
                        shown = t
                        width, height = self._fit()
                        picture = Image.fromarray(frame.reformat(width=width, height=height, format="rgb24").to_ndarray())
                        while not self._stop.is_set() and self._seek is None:
                            try:
                                self.frames.put((t, picture), timeout=0.1)
                                break
                            except queue.Full:
                                pass
                    if not interrupted:
                        self.ended = True
        except Exception as e:
            self.error = str(e)
            LOG.error(f"Video decoding failed for {self.path}", exc_info=True)


def command_line_paths(arguments):
    """The files / folders named on the command line (options that start with '-' are ignored)"""
    return [a for a in arguments if a and not a.startswith("-")]


class SingleInstance:
    """Keeps to one Sonara window per install folder, like a normal media player.

    The first Sonara to start owns a named Windows mutex and listens on a local (127.0.0.1) port. Its port and a
    secret token are written to a small file in the user's profile. A Sonara started later (for example by
    "Open with Sonara.exe" on another song) hands the song(s) over to the first one, which plays them, and quits.
    Several songs opened at once start several Sonaras at once: the later ones wait for the first to be ready.
    """

    WAIT_SECONDS = 15   # how long a later Sonara waits for the first one to answer

    def __init__(self, app_directory):
        key = hashlib.sha1(os.path.normcase(app_directory).encode("utf-8", "replace")).hexdigest()[:12]
        self.mutex_name = f"Local\\Sonara_{key}"
        folder = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "Sonara")
        self.info_file = os.path.join(folder, f"instance_{key}.json")
        self.requests = queue.Queue()    # lists of paths handed over, for the main window to pick up
        self.token = secrets.token_hex(16)
        self.mutex = None
        self.server = None

    def acquire(self):
        """True when no other Sonara of this folder is running (this one is the first)"""
        if sys.platform != "win32":
            return True
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
            self.mutex = kernel32.CreateMutexW(None, False, self.mutex_name)    # kept open until the process ends
            return ctypes.get_last_error() != 183                               # 183 = ERROR_ALREADY_EXISTS
        except Exception:
            LOG.warning("Single-instance check failed", exc_info=True)
            return True

    def start_server(self):
        """Listen for songs handed over by later Sonaras"""
        try:
            self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server.bind(("127.0.0.1", 0))
            self.server.listen(8)
            os.makedirs(os.path.dirname(self.info_file), exist_ok=True)
            temp = self.info_file + ".tmp"
            with open(temp, "w", encoding="utf-8") as f:
                json.dump({"port": self.server.getsockname()[1], "token": self.token, "pid": os.getpid()}, f)
            os.replace(temp, self.info_file)
            threading.Thread(target=self._serve, name="SonaraOpenRequests", daemon=True).start()
            LOG.info(f"Listening for songs opened from Windows on 127.0.0.1:{self.server.getsockname()[1]}")
        except Exception:
            LOG.warning("Could not start the open-with listener", exc_info=True)
            self.server = None

    def _serve(self):
        server = self.server
        while server:
            try:
                connection, _ = server.accept()
            except OSError:
                return      # closed
            try:
                with connection:
                    connection.settimeout(3)
                    data = b""
                    while len(data) < 262144 and not data.endswith(b"\n"):
                        chunk = connection.recv(8192)
                        if not chunk:
                            break
                        data += chunk
                    message = json.loads(data.decode("utf-8"))
                    if hmac.compare_digest(str(message.get("token", "")), self.token) and isinstance(message.get("paths"), list):
                        self.requests.put([str(p) for p in message["paths"]][:1000])
                        connection.sendall(b"ok\n")
            except Exception:
                LOG.debug("Ignored a bad open request", exc_info=True)

    def send(self, paths):
        """Hand `paths` to the first Sonara; True once it has accepted them"""
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.AllowSetForegroundWindow(-1)   # let it come to the front
            except Exception:
                pass
        deadline = time.time() + self.WAIT_SECONDS
        while time.time() < deadline:
            try:
                with open(self.info_file, "r", encoding="utf-8") as f:
                    info = json.load(f)
                with socket.create_connection(("127.0.0.1", int(info["port"])), timeout=3) as connection:
                    connection.sendall((json.dumps({"token": info["token"], "paths": paths}) + "\n").encode("utf-8"))
                    connection.settimeout(3)
                    if connection.recv(16).startswith(b"ok"):
                        return True
            except (OSError, ValueError, KeyError):
                pass        # the first Sonara isn't listening yet (or the file is from an old run)
            time.sleep(0.25)
        return False

    def stop(self):
        """Closing: stop listening and remove the file (only if it is ours)"""
        try:
            if self.server:
                self.server.close()
                self.server = None
            with open(self.info_file, "r", encoding="utf-8") as f:
                if json.load(f).get("token") == self.token:
                    os.remove(self.info_file)
        except Exception:
            pass


LAUNCH_PATHS = []        # songs named on the command line (set below when this file is run as the program)
SINGLE_INSTANCE = None
if __name__ == "__main__":
    LAUNCH_PATHS = command_line_paths(sys.argv[1:])
    SINGLE_INSTANCE = SingleInstance(APP_DIRECTORY)
    if SINGLE_INSTANCE.acquire():
        SINGLE_INSTANCE.start_server()
        if LAUNCH_PATHS:
            SINGLE_INSTANCE.requests.put(list(LAUNCH_PATHS))
    elif SINGLE_INSTANCE.send(LAUNCH_PATHS):
        LOG.info(f"Sonara is already running: handed over {len(LAUNCH_PATHS)} path(s) and quit")
        sys.exit(0)
    else:
        LOG.warning("Another Sonara holds this folder but did not answer: starting a separate window")
        SINGLE_INSTANCE = None

# Initialize pygame mixer
pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
LOG.info(f"Audio mixer initialised: {pygame.mixer.get_init()}")

# ---- Matrix rain visualization settings ----
MATRIX_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789:.=*+-<>¦|"
MATRIX_FONT_SIZE = 16
MATRIX_TRAIL_LENGTH = 22
MATRIX_HEAD_COLOR = "#d8ffe0"

# ---- Bubbles visualization settings ----
BUBBLE_COUNT = 36
BUBBLE_SPRITE_SIZE = 320   # resolution of the pre-rendered bubble image
BUBBLE_HUE_BUCKETS = 24    # tint variants of the bubble image (cached lazily)
BUBBLE_POP_RATE = 0.8      # on average, this many bubbles pop per second
BUBBLE_POP_LIFE = 0.5      # seconds a pop (burst ring + droplets) takes to fade


def _hsv_to_rgb_array(h, s, v):
    """Vectorized HSV -> RGB for numpy arrays (all values 0..1)."""
    i = np.floor(h * 6.0).astype(int)
    f = h * 6.0 - i
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    i = i % 6
    r = np.choose(i, [v, q, p, p, t, v])
    g = np.choose(i, [t, v, v, q, p, p])
    b = np.choose(i, [p, p, t, v, v, q])
    return np.stack([r, g, b], axis=-1)


def _over(top_rgb, top_a, bottom_rgb, bottom_a):
    """Porter-Duff 'over' for straight (non-premultiplied) RGB + alpha layers."""
    out_a = top_a + bottom_a * (1.0 - top_a)
    safe = np.maximum(out_a, 1e-6)[..., None]
    out_rgb = (top_rgb * top_a[..., None] + bottom_rgb * (bottom_a * (1.0 - top_a))[..., None]) / safe
    return out_rgb, out_a


def make_bubble_sprite(hue, size=BUBBLE_SPRITE_SIZE):
    """Render a realistic transparent water/soap bubble as an RGBA image.

    Mostly clear in the middle, with a Fresnel rim that gets stronger toward the
    edge, thin-film rainbow iridescence tinted toward `hue` (degrees), a window
    reflection up-left, a weaker one down-right and a faint caustic glow inside.
    """
    ax = np.linspace(-1.0, 1.0, size)
    x, y = np.meshgrid(ax, ax)  # y grows downward
    d = np.sqrt(x * x + y * y)
    ang = np.arctan2(y, x)
    inside = np.clip((1.0 - d) * size / 2.0, 0.0, 1.0)  # ~1px anti-aliased edge

    # Thin-film iridescence: colour sweeps with angle and distance from centre
    film_hue = (hue / 360.0 + 0.30 * np.sin(ang * 2.0 + d * 3.0) + 0.45 * d) % 1.0
    film_rgb = _hsv_to_rgb_array(film_hue, np.full_like(d, 0.6), np.ones_like(d))

    # Light comes from the upper-left, so the rim glows there and opposite it
    light = np.abs(np.cos(ang + 3.0 * np.pi / 4.0))
    fresnel = np.clip(d, 0.0, 1.0) ** 5
    rim_a = np.clip(fresnel * (0.25 + 0.75 * light) * 0.9, 0.0, 1.0)
    edge_a = np.exp(-(((1.0 - d) / 0.02) ** 2)) * (0.25 + 0.45 * light)  # crisp outline
    body_a = np.full_like(d, 0.035)  # barely-there tint of the water inside
    base_a = np.clip(body_a + rim_a + edge_a, 0.0, 1.0)

    rgb, alpha = film_rgb, base_a

    # Faint caustic: light focused through the bubble, bottom-right inside
    glow_a = np.exp(-(((x - 0.28) ** 2 + (y - 0.34) ** 2) / 0.10)) * 0.16
    glow_rgb = _hsv_to_rgb_array(np.full_like(d, hue / 360.0), np.full_like(d, 0.25), np.ones_like(d))
    rgb, alpha = _over(glow_rgb, glow_a, rgb, alpha)

    # Weaker secondary reflection, opposite the main one
    dx, dy = x - 0.46, y - 0.46
    u, v = (dx - dy) * 0.7071, (dx + dy) * 0.7071
    sec_a = np.exp(-((u / 0.22) ** 2 + (v / 0.06) ** 2)) * 0.55
    rgb, alpha = _over(np.ones_like(film_rgb), sec_a, rgb, alpha)

    # Main window reflection: a soft elongated highlight following the rim
    dx, dy = x + 0.44, y + 0.46
    u, v = (dx - dy) * 0.7071, (dx + dy) * 0.7071
    main_a = np.exp(-((u / 0.30) ** 2 + (v / 0.085) ** 2)) * 0.95
    rgb, alpha = _over(np.ones_like(film_rgb), main_a, rgb, alpha)

    # Tiny sharp glint inside the main reflection
    dx, dy = x + 0.55, y + 0.57
    glint_a = np.exp(-((dx * dx + dy * dy) / 0.0035))
    rgb, alpha = _over(np.ones_like(film_rgb), glint_a, rgb, alpha)

    alpha = alpha * inside
    out = np.dstack([np.clip(rgb, 0, 1) * 255.0, alpha * 255.0]).astype(np.uint8)
    return Image.fromarray(out)


def make_water_background(width, height):
    """Dark underwater gradient: slightly lit near the surface, deep at the bottom."""
    t = np.linspace(0.0, 1.0, height)[:, None]
    top = np.array([6, 38, 58], dtype=np.float32)
    bottom = np.array([2, 8, 16], dtype=np.float32)
    col = top * (1.0 - t) + bottom * t  # (height, 3)
    arr = np.broadcast_to(col[:, None, :], (height, width, 3)).astype(np.uint8)
    return Image.fromarray(np.ascontiguousarray(arr))


# ---- Lyrics panel layout ----
STARTUP_WINDOW_STATES = ("Normal", "Maximized", "Minimized")  # how the app opens
LYRICS_SASH_WIDTH = 8      # the draggable divider between the player and the lyrics
LYRICS_MIN_WIDTH = 220     # the lyrics panel can't be dragged narrower than this...
PLAYER_MIN_WIDTH = 320     # ...or leave the player narrower than this

# ---- Rain on a window ----
RAIN_SPRITE_SIZE = 96
RAIN_REFRACTION = 2.3     # a drop shows a scene area this many times its own size, flipped
RAIN_GROW_TIME = 0.6      # seconds for a new bead of water to form
RAIN_TRAIL_LIFE = 5.0     # seconds a wet trail takes to dry
RAIN_WINDOW_COLORS = ((255, 214, 130), (255, 232, 170), (255, 190, 100), (190, 215, 255), (255, 245, 220))
RAIN_LIGHT_COLORS = ((255, 200, 110), (255, 255, 235), (255, 90, 70), (80, 200, 230),
                     (255, 120, 200), (140, 255, 170), (255, 170, 60))


def rain_scale(height):
    """Size factor for drops and scenery on a canvas of this height (1.0 at 280 px).

    It grows more slowly than the canvas does: a full screen window is a bigger piece
    of glass with more drops on it, not the same few drops blown up.
    """
    return max(0.5, height / 280.0) ** 0.6


def make_rain_scene(width, height):
    """The night-time city seen through a rainy window, as (sharp, blurred) images.

    The glass itself is out of focus (`blurred`: soft glowing bokeh), while each water
    drop acts as a lens that shows a small, sharp, upside-down picture of the scene
    (`sharp`: crisp lights and lit windows), exactly as in a photo of a rainy window.
    """
    rng = random.Random(11)
    s = rain_scale(height)

    t = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    col = np.array((8, 12, 28), dtype=np.float32) * (1 - t) + np.array((34, 28, 48), dtype=np.float32) * t
    noise = np.random.default_rng(3).normal(0.0, 1.2, (height, width, 1)).astype(np.float32)  # hides gradient banding
    arr = np.clip(col[:, None, :] + noise, 0, 255).astype(np.uint8)
    sharp = Image.fromarray(np.ascontiguousarray(arr))
    d = ImageDraw.Draw(sharp)

    # Buildings with lit windows
    x = -rng.randint(0, max(1, int(30 * s)))
    win, step = max(2, int(5 * s)), max(4, int(11 * s))
    while x < width:
        bw = rng.randint(int(45 * s), int(130 * s))
        bh = rng.randint(int(0.15 * height), int(0.60 * height))
        top = height - bh
        shade = rng.randint(6, 16)
        d.rectangle((x, top, x + bw, height), fill=(shade, shade + 2, shade + 9))
        for wy in range(top + step, height - step, step):
            for wx in range(x + step // 2, x + bw - win, step):
                if rng.random() < 0.32:
                    d.rectangle((wx, wy, wx + win, wy + int(win * 1.3)), fill=rng.choice(RAIN_WINDOW_COLORS))
        x += bw + rng.randint(0, max(1, int(10 * s)))

    # Street lights, signs and headlights
    for _ in range(int(60 * width * height / (906 * 280) / (s * s))):
        lx, ly = rng.uniform(0, width), rng.uniform(0.45 * height, height)
        r = rng.uniform(1.5, 5.0) * s
        d.ellipse((lx - r, ly - r, lx + r, ly + r), fill=rng.choice(RAIN_LIGHT_COLORS))

    # Out-of-focus glass: heavy blur, brightened so the lights glow as soft bokeh
    blurred = sharp.filter(ImageFilter.GaussianBlur(7 * s)).point(lambda v: min(255, int(v * 2.0)))
    # Drops gather light from a wide area, so their picture of the scene is brighter
    sharp = sharp.point(lambda v: min(255, int(v * 1.9)))
    return sharp, blurred


def make_drop_sprite(size=RAIN_SPRITE_SIZE):
    """Shading for a drop of water on glass, as (overlay RGB, overlay alpha, circle mask).

    Light comes from the upper left: a dark edge there, a rim light and a bright caustic
    on the lower right, and a sharp highlight. Laid over the lens view of the scene.
    """
    ax = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    X, Y = np.meshgrid(ax, ax)
    r = np.sqrt(X * X + Y * Y)
    mask = np.clip((1.0 - r) * size / 2.0, 0.0, 1.0)
    side = (X + Y) / np.sqrt(2.0)  # +1 toward the lower right, -1 toward the upper left
    ones = np.ones((size, size), dtype=np.float32)

    def solid(rgb):
        return np.broadcast_to(np.array(rgb, dtype=np.float32) / 255.0, (size, size, 3))

    rgb, alpha = solid((255, 255, 255)), 0.05 * ones                       # drops gather a little light
    dark = _smoothstep(0.60, 1.0, r) * (0.40 + 0.45 * np.clip(0.2 - side, 0.0, 1.0))
    rgb, alpha = _over(solid((4, 6, 12)), dark, rgb, alpha)                # dark refracted edge
    caustic = np.exp(-(((X - 0.30) ** 2 + (Y - 0.38) ** 2) / 0.10)) * 0.38
    rgb, alpha = _over(solid((255, 245, 225)), caustic, rgb, alpha)        # light focused inside
    rim = _smoothstep(0.82, 0.98, r) * np.clip(side, 0.0, 1.0) * 0.55
    rgb, alpha = _over(solid((255, 255, 255)), rim, rgb, alpha)            # bright lower-right rim
    spec = np.exp(-(((X + 0.36) ** 2 + (Y + 0.42) ** 2) / 0.012)) * 0.95 \
        + np.exp(-(((X + 0.30) ** 2 + (Y + 0.36) ** 2) / 0.06)) * 0.22
    rgb, alpha = _over(solid((255, 255, 255)), np.clip(spec, 0, 1), rgb, alpha)  # highlight

    to_img = lambda a: Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    return to_img(rgb), to_img(alpha * mask), to_img(mask)


class RainBead:
    """A small, stationary bead of water on the glass. It forms (grows) over RAIN_GROW_TIME
    seconds, then never changes, so its rendered image is cached in `patch`."""
    __slots__ = ("x", "y", "r", "tall", "age", "patch")

    def __init__(self, x, y, r, age=0.0):
        self.x, self.y, self.r, self.age = x, y, r, age
        self.tall = random.uniform(1.0, 1.12)  # drops are slightly taller than wide
        self.patch = None


class RainSlider:
    """A heavy drop sliding down the glass in fits and starts, absorbing the beads it
    meets, shedding tiny beads behind it and leaving a wet trail."""
    __slots__ = ("x", "y", "r", "age", "wait", "moving", "speed", "dist", "phase")

    def __init__(self, x, y, r):
        self.x, self.y, self.r = x, y, r
        self.age = 0.0
        self.wait = random.uniform(0.3, 1.2)   # stuck in place for this long, then it lets go
        self.moving = 0.0                       # seconds of sliding left
        self.speed = 0.0
        self.dist = 0.0                         # distance slid since the last shed bead
        self.phase = random.uniform(0, 2 * np.pi)


# ---- Glass equalizer ----
EQ_BAR_COUNT = 48
EQ_FLOOR = 0.80          # the glass floor sits at this fraction of the canvas height
EQ_HUE_STEP = 5          # bar colours are cached per 5 degrees of hue


def make_glass_bar_template(width, height, color):
    """Translucent glass bar as (RGB image, alpha image), anchored at its bottom edge.

    Mostly clear, with brighter edges, a denser tint and a glow toward the bottom and
    two vertical reflections. The shading depends on the distance from the bottom, so a
    bar of any shorter height is just the bottom rows of this template.
    """
    ux = np.arange(width, dtype=np.float32)[None, :]
    db = (height - 1 - np.arange(height, dtype=np.float32))[:, None]  # distance above the floor
    u = ux / max(1, width - 1)
    c = np.array(color, dtype=np.float32)
    white = np.ones(3, dtype=np.float32)
    ones = np.ones((height, width), dtype=np.float32)

    # crisp glass edges plus a softer inner edge glow
    edge = np.clip(np.exp(-(ux / 2.0) ** 2) + np.exp(-((width - 1 - ux) / 2.0) ** 2), 0.0, 1.0)
    soft = np.exp(-(ux / (0.14 * width + 1.0)) ** 2) + np.exp(-((width - 1 - ux) / (0.14 * width + 1.0)) ** 2)
    pool = np.exp(-db / (0.30 * height + 8.0))  # the tint gathers toward the bottom

    body_a = 0.24 + 0.30 * pool * ones + 0.16 * soft
    body_rgb = np.broadcast_to(c, (height, width, 3))  # full colour: the glass is tinted, not frosted
    rgb, alpha = body_rgb, body_a

    edge_rgb = np.broadcast_to(c * 0.55 + 0.45, (height, width, 3))
    rgb, alpha = _over(edge_rgb, np.clip(edge * 0.85, 0, 1) * ones, rgb, alpha)

    glow_a = np.exp(-db / (0.06 * height + 6.0)) * 0.50 * ones
    rgb, alpha = _over(np.broadcast_to(c * 0.5 + 0.5, (height, width, 3)), glow_a, rgb, alpha)

    # reflections of a window: one broad strip on the left, one thin one on the right
    spec = (np.exp(-((u - 0.26) / 0.07) ** 2) * 0.50 + np.exp(-((u - 0.80) / 0.025) ** 2) * 0.28)
    spec_a = spec * (1.0 - 0.45 * np.clip(db / height, 0.0, 1.0))
    rgb, alpha = _over(np.broadcast_to(white, (height, width, 3)), np.clip(spec_a, 0, 1), rgb, alpha)

    return (Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8)),
            Image.fromarray((np.clip(alpha, 0, 1) * 255).astype(np.uint8)))


def make_glass_stage_background(width, height):
    """Dark stage with a glossy floor line at EQ_FLOOR, for the glass equalizer."""
    floor = int(height * EQ_FLOOR)
    y = np.arange(height, dtype=np.float32)[:, None]
    t = np.clip(y / max(1, floor), 0.0, 1.0)
    s = np.clip((y - floor) / max(1, height - floor), 0.0, 1.0)
    above = np.array((18, 20, 40), dtype=np.float32) * (1 - t) + np.array((5, 5, 12), dtype=np.float32) * t
    below = np.array((16, 16, 30), dtype=np.float32) * (1 - s) + np.array((3, 3, 7), dtype=np.float32) * s
    col = np.where(y < floor, above, below)
    col[min(height - 1, floor), :] += np.array((70, 80, 120), dtype=np.float32)  # the floor's edge
    arr = np.broadcast_to(np.clip(col, 0, 255)[:, None, :], (height, width, 3)).astype(np.uint8)
    return Image.fromarray(np.ascontiguousarray(arr))


# ---- Space visualization (fly through stars and planets) ----
SPACE_STAR_COUNT = 380
SPACE_PLANET_COUNT = 1
SPACE_GALAXY_COUNT = 2       # spiral galaxies drifting in the far background
SPACE_BLACK_HOLE_COUNT = 1   # black holes that drift by now and then (with a pause between)
BLACK_HOLE_SPRITE_SIZE = 512
BLACK_HOLE_SHADOW = 0.22     # shadow radius as a fraction of half the sprite
BLACK_HOLE_RING = 0.245      # photon ring radius, same units (also the lensing radius)
SPACE_SPEED = 0.007          # depth units travelled per frame at 20 fps
GALAXY_SPRITE_SIZE = 320
GALAXY_ARM_COLORS = ((0.55, 0.70, 1.00), (1.00, 0.55, 0.80), (0.45, 0.95, 0.90), (1.00, 0.78, 0.45))
PLANET_SPRITE_SIZE = 384
PLANET_TEX_W, PLANET_TEX_H = 512, 256
PLANET_KINDS = ("gas_giant", "earth", "desert", "ice", "ringed", "purple_gas", "lava")
PLANET_LIGHT = np.array([-0.72, -0.38, 0.58], dtype=np.float32)
PLANET_LIGHT /= np.linalg.norm(PLANET_LIGHT)
STAR_TINTS = ((255, 255, 255),) * 3 + ((170, 200, 255), (255, 230, 180), (255, 185, 160))


def _smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _palette(t, colors):
    """Map values 0..1 through a list of (r, g, b) colours (0..1) with linear blending."""
    pos = np.linspace(0.0, 1.0, len(colors))
    c = np.array(colors, dtype=np.float32)
    return np.stack([np.interp(t, pos, c[:, i]) for i in range(3)], axis=-1).astype(np.float32)


def _fractal_noise(h, w, rng, octaves=5, persistence=0.55, base=(4, 8)):
    """Smooth fractal value noise, stretched to the full 0..1 range."""
    total = np.zeros((h, w), dtype=np.float32)
    amp, norm = 1.0, 0.0
    for o in range(octaves):
        grid = (rng.random((base[0] * 2 ** o, base[1] * 2 ** o)) * 255).astype(np.uint8)
        layer = np.asarray(Image.fromarray(grid).resize((w, h), Image.BICUBIC), dtype=np.float32) / 255.0
        total += layer * amp
        norm += amp
        amp *= persistence
    total /= norm
    lo, hi = float(total.min()), float(total.max())
    return (total - lo) / (hi - lo + 1e-6)


def _planet_texture(kind, rng):
    """Surface texture for the visible hemisphere of a planet.

    Returns (albedo (H, W, 3), emissive or None, atmosphere colour, atmosphere strength).
    """
    H, W = PLANET_TEX_H, PLANET_TEX_W
    vv = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]  # 0 = north pole
    uu = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    emissive = None

    if kind in ("gas_giant", "ringed", "purple_gas"):
        palettes = {
            "gas_giant": [(0.93, 0.85, 0.70), (0.78, 0.58, 0.38), (0.55, 0.35, 0.22),
                          (0.88, 0.75, 0.60), (0.70, 0.48, 0.30)],
            "ringed": [(0.95, 0.88, 0.68), (0.86, 0.74, 0.52), (0.76, 0.62, 0.44), (0.93, 0.82, 0.62)],
            "purple_gas": [(0.40, 0.18, 0.58), (0.82, 0.42, 0.72), (0.22, 0.34, 0.62),
                           (0.92, 0.72, 0.90), (0.30, 0.15, 0.45)],
        }
        turb = _fractal_noise(H, W, rng, 5, base=(10, 3))
        fine = _fractal_noise(H, W, rng, 3, base=(24, 4))
        freq = 5 if kind == "ringed" else 7
        warp = {"ringed": 0.9, "gas_giant": 1.0, "purple_gas": 1.8}[kind]
        t = 0.5 + 0.5 * np.sin(vv * 2 * np.pi * freq + (turb - 0.5) * warp * 2 * np.pi)
        t = np.clip(t * 0.85 + (fine - 0.5) * 0.3 + 0.075, 0.0, 1.0)
        tex = _palette(t, palettes[kind])
        if kind == "gas_giant":  # a Great-Red-Spot style storm
            spot = np.exp(-(((uu - 0.58) / 0.10) ** 2 + ((vv - 0.64) / 0.055) ** 2))[..., None]
            tex = tex * (1.0 - spot) + np.array((0.78, 0.30, 0.20), dtype=np.float32) * spot
        atmo, atmo_k = {"gas_giant": ((1.0, 0.85, 0.6), 0.25),
                        "ringed": ((1.0, 0.9, 0.65), 0.2),
                        "purple_gas": ((0.9, 0.55, 1.0), 0.45)}[kind]

    elif kind == "earth":
        h = _fractal_noise(H, W, rng, 6, base=(4, 8))
        sea = 0.55
        ocean = _palette(np.clip(h / sea, 0, 1), [(0.01, 0.05, 0.22), (0.04, 0.20, 0.50), (0.12, 0.42, 0.68)])
        land = _palette(np.clip((h - sea) / (1 - sea), 0, 1),
                        [(0.12, 0.38, 0.10), (0.30, 0.46, 0.16), (0.50, 0.40, 0.22), (0.85, 0.83, 0.80)])
        mask = _smoothstep(sea - 0.01, sea + 0.01, h)[..., None]
        tex = ocean * (1.0 - mask) + land * mask
        wobble = _fractal_noise(H, W, rng, 4, base=(4, 8))
        pole = _smoothstep(0.80, 0.93, np.abs(vv * 2 - 1) + 0.2 * (wobble - 0.5))[..., None]
        tex = tex * (1.0 - pole) + np.array((0.92, 0.95, 1.0), dtype=np.float32) * pole
        clouds = _smoothstep(0.60, 0.82, _fractal_noise(H, W, rng, 5, base=(5, 10)))[..., None] * 0.8
        tex = tex * (1.0 - clouds) + clouds
        atmo, atmo_k = (0.35, 0.6, 1.0), 0.9

    elif kind == "desert":
        n = _fractal_noise(H, W, rng, 6, base=(4, 8))
        tex = _palette(n, [(0.35, 0.15, 0.08), (0.70, 0.35, 0.18), (0.85, 0.55, 0.30)])
        dark = _smoothstep(0.38, 0.28, _fractal_noise(H, W, rng, 5, base=(3, 6)))[..., None]
        tex = tex * (1.0 - 0.6 * dark)
        atmo, atmo_k = (0.95, 0.55, 0.35), 0.3

    elif kind == "ice":
        n = _fractal_noise(H, W, rng, 6, base=(4, 8))
        tex = _palette(n, [(0.60, 0.75, 0.90), (0.85, 0.93, 1.00), (0.97, 0.99, 1.00)])
        ridge = 1.0 - np.abs(2.0 * _fractal_noise(H, W, rng, 5, base=(4, 8)) - 1.0)
        crack = _smoothstep(0.93, 0.985, ridge)[..., None]
        tex = tex * (1.0 - 0.45 * crack) + np.array((0.35, 0.5, 0.7), dtype=np.float32) * 0.45 * crack
        atmo, atmo_k = (0.6, 0.8, 1.0), 0.6

    else:  # lava
        n = _fractal_noise(H, W, rng, 6, base=(4, 8))
        tex = _palette(n, [(0.07, 0.03, 0.03), (0.20, 0.09, 0.06), (0.30, 0.15, 0.10)])
        ridge = 1.0 - np.abs(2.0 * _fractal_noise(H, W, rng, 6, base=(4, 8)) - 1.0)
        glow = _smoothstep(0.90, 0.985, ridge)[..., None]
        tex = tex * (1.0 - glow)
        emissive = glow * np.array((1.0, 0.42, 0.08), dtype=np.float32)
        atmo, atmo_k = (1.0, 0.4, 0.15), 0.5

    return tex, emissive, atmo, atmo_k


def make_planet_sprite(kind, seed=None, size=PLANET_SPRITE_SIZE):
    """Render a lit planet as (RGBA image, planet_fraction).

    Light comes from the upper-left, leaving a dark side as in the films. `planet_fraction`
    is the planet's radius relative to half the image (< 1 when rings take up space).
    """
    rng = np.random.default_rng(seed)
    tex, emissive, atmo, atmo_k = _planet_texture(kind, rng)
    ringed = kind == "ringed"
    frac = 0.56 if ringed else 0.96

    ax = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    X, Y = np.meshgrid(ax, ax)
    px, py = X / frac, Y / frac
    r2 = px * px + py * py
    body = np.clip((1.0 - np.sqrt(r2)) * size * frac / 2.0, 0.0, 1.0)  # anti-aliased disc
    pz = np.sqrt(np.clip(1.0 - r2, 0.0, 1.0))

    # Look the surface colour up from the visible hemisphere's texture
    lon = np.arctan2(px, pz)
    lat = np.arcsin(np.clip(py, -1.0, 1.0))
    ui = np.clip(((lon / np.pi + 0.5) * (PLANET_TEX_W - 1)).astype(int), 0, PLANET_TEX_W - 1)
    vi = np.clip(((lat / np.pi + 0.5) * (PLANET_TEX_H - 1)).astype(int), 0, PLANET_TEX_H - 1)
    albedo = tex[vi, ui]

    ndl = px * PLANET_LIGHT[0] + py * PLANET_LIGHT[1] + pz * PLANET_LIGHT[2]
    lit = np.clip((ndl + 0.08) / 1.08, 0.0, 1.0) ** 0.9
    color = albedo * (0.025 + 0.975 * lit)[..., None]

    # Atmosphere: a glowing rim, strongest on the lit side
    rim = (1.0 - pz) ** 2.5
    color = color + np.array(atmo, dtype=np.float32) * (rim * atmo_k * (0.15 + 0.85 * np.clip(ndl + 0.3, 0, 1)))[..., None]
    if emissive is not None:
        color = color + emissive[vi, ui]
    rgb, alpha = np.clip(color, 0.0, 1.0), body

    if ringed:
        theta = -0.30
        ct, st = np.cos(theta), np.sin(theta)
        xr, yr = X * ct + Y * st, -X * st + Y * ct
        rho = np.sqrt(xr ** 2 + (yr / 0.30) ** 2) / 0.97
        edge = _smoothstep(0.76, 0.79, rho) * (1.0 - _smoothstep(0.985, 1.0, rho))
        bands = np.clip(0.55 + 0.25 * np.sin(rho * 90.0) + 0.2 * np.sin(rho * 37.0 + 1.3), 0.15, 1.0)
        gap = 1.0 - 0.85 * np.exp(-(((rho - 0.87) / 0.012) ** 2))  # Cassini-style division
        ring_a = edge * bands * gap * 0.92
        ring_rgb = np.broadcast_to(np.array((0.85, 0.74, 0.55), dtype=np.float32) * 0.9, (size, size, 3))
        back_rgb, back_a = ring_rgb, ring_a * (yr < 0)
        # back of the ring, then the planet over it, then the near half of the ring on top
        rgb, alpha = _over(rgb, alpha, back_rgb, back_a)
        rgb, alpha = _over(ring_rgb, ring_a * (yr >= 0), rgb, alpha)

    out = np.dstack([np.clip(rgb, 0, 1) * 255.0, np.clip(alpha, 0, 1) * 255.0]).astype(np.uint8)
    return Image.fromarray(out), frac


def make_galaxy_sprite(variant, size=GALAXY_SPRITE_SIZE):
    """Render a spiral galaxy as an RGBA image: a warm glowing core, logarithmic spiral
    arms tinted by `variant`, cloudy texture and a sprinkling of bright star clusters.
    Each variant has its own tilt, rotation and number of arms."""
    rng = np.random.default_rng(100 + variant)
    arm_color = np.array(GALAXY_ARM_COLORS[variant % len(GALAXY_ARM_COLORS)], dtype=np.float32)

    ax = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    X, Y = np.meshgrid(ax, ax)
    incl = rng.uniform(0.35, 0.9)  # 1 = seen face-on, small = seen edge-on
    rot = rng.uniform(0.0, np.pi)
    xr = X * np.cos(rot) + Y * np.sin(rot)
    yr = (-X * np.sin(rot) + Y * np.cos(rot)) / incl
    r = np.sqrt(xr * xr + yr * yr)
    theta = np.arctan2(yr, xr)

    arms = int(rng.choice([2, 2, 3, 4]))
    pitch = rng.uniform(2.2, 4.0)
    arm = (0.5 + 0.5 * np.cos(arms * (theta - pitch * np.log(r + 0.03)))) ** 2.5
    cloud = _fractal_noise(size, size, rng, 5, base=(4, 4))
    disk = (np.exp(-r / 0.38) * (0.2 + 0.8 * arm * _smoothstep(0.05, 0.22, r))
            * (0.55 + 0.9 * cloud) * (1.0 - _smoothstep(0.7, 1.0, r)))
    bulge = np.exp(-((r / 0.10) ** 2)) * 1.1 + np.exp(-r / 0.2) * 0.30
    clusters = (rng.random((size, size)) > 0.996).astype(np.float32) * arm * disk * 6.0

    total = disk * 1.3 + bulge + clusters
    core = np.array((1.0, 0.88, 0.65), dtype=np.float32)
    rgb = ((disk + clusters)[..., None] * 1.3 * arm_color + bulge[..., None] * core) / np.maximum(total, 1e-4)[..., None]
    whiten = np.clip(bulge * 1.3, 0.0, 1.0)[..., None] * 0.6  # the core glows nearly white
    rgb = rgb * (1.0 - whiten) + whiten

    alpha = np.clip(total, 0.0, 1.0) * (1.0 - _smoothstep(0.85, 1.0, np.sqrt(X * X + Y * Y)))
    out = np.dstack([np.clip(rgb, 0, 1) * 255.0, alpha * 255.0]).astype(np.uint8)
    return Image.fromarray(out)


def make_black_hole_sprite(size=BLACK_HOLE_SPRITE_SIZE):
    """Render a black hole in the style of the films, as an RGBA image.

    A black shadow, a thin bright photon ring, a flat accretion disk seen nearly edge-on
    (hot white-yellow inside, red outside, brighter on the side moving toward us), and the
    far side of the disk bent by gravity into a halo over the top and bottom of the hole.
    """
    rng = np.random.default_rng(42)
    ax = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    X, Y = np.meshgrid(ax, ax)
    rr = np.sqrt(X * X + Y * Y)
    tilt = -0.12
    xr = X * np.cos(tilt) + Y * np.sin(tilt)
    yr = -X * np.sin(tilt) + Y * np.cos(tilt)

    disk_colors = [(1.0, 0.97, 0.85), (1.0, 0.75, 0.35), (0.85, 0.38, 0.12), (0.35, 0.10, 0.05)]
    # Turbulent streaks: noise indexed by (radius, angle), so it stretches along the orbit
    streaks = _fractal_noise(64, 512, rng, 4, base=(4, 16))

    def disk_texture(radial, phi):
        ri = np.clip((radial * 63).astype(int), 0, 63)
        ai = ((phi / (2 * np.pi)) % 1.0 * 511).astype(int)
        return 0.55 + 0.9 * streaks[ri, ai]

    def doppler(x):  # the side turning toward us (left) is brighter
        return np.clip(0.8 - 0.6 * x, 0.25, 1.4)

    # The flat disk, squashed by the viewing angle
    q, inner, outer = 0.16, 0.30, 0.97
    rho = np.sqrt(xr ** 2 + (yr / q) ** 2)
    edge = _smoothstep(inner, inner + 0.02, rho) * (1.0 - _smoothstep(outer - 0.15, outer, rho))
    t = np.clip((rho - inner) / (outer - inner), 0.0, 1.0) ** 0.55
    flat_i = (inner / np.maximum(rho, inner)) ** 1.6 * disk_texture(t, np.arctan2(yr / q, xr)) * doppler(xr)
    flat_a = np.clip(flat_i * 1.5, 0.0, 1.0) * edge
    flat_rgb = _palette(t, disk_colors)

    # The far side of the disk, bent over and under the hole
    halo_in, halo_out = 0.235, 0.60
    ang = np.arctan2(Y, X)
    ht = np.clip((rr - halo_in) / (halo_out - halo_in), 0.0, 1.0) ** 0.5
    halo_edge = _smoothstep(halo_in, halo_in + 0.015, rr) * (1.0 - _smoothstep(halo_out - 0.2, halo_out, rr))
    vertical = 0.15 + 0.85 * np.abs(np.sin(ang)) ** 1.2  # strongest straight above and below
    halo_a = np.clip((halo_in / np.maximum(rr, halo_in)) ** 2.2 * halo_edge * vertical
                     * disk_texture(ht, ang) * doppler(X) * 1.4, 0.0, 1.0)
    halo_rgb = _palette(ht, disk_colors)

    ring_a = np.clip(np.exp(-(((rr - BLACK_HOLE_RING) / 0.0065) ** 2))
                     + 0.35 * np.exp(-(((rr - BLACK_HOLE_RING) / 0.03) ** 2)), 0.0, 1.0)
    ring_rgb = np.broadcast_to(np.array((1.0, 0.88, 0.65), dtype=np.float32), (size, size, 3))
    shadow_a = np.clip((BLACK_HOLE_SHADOW - rr) * size * 0.5, 0.0, 1.0)
    black = np.zeros((size, size, 3), dtype=np.float32)

    # back to front: halo, far half of the disk, the shadow, near half of the disk, photon ring
    rgb, alpha = halo_rgb, halo_a
    rgb, alpha = _over(flat_rgb, flat_a * (yr < 0), rgb, alpha)
    rgb, alpha = _over(black, shadow_a, rgb, alpha)
    rgb, alpha = _over(flat_rgb, flat_a * (yr >= 0), rgb, alpha)
    rgb, alpha = _over(ring_rgb, ring_a, rgb, alpha)

    alpha = alpha * (1.0 - _smoothstep(0.9, 1.0, rr))
    out = np.dstack([np.clip(rgb, 0, 1) * 255.0, alpha * 255.0]).astype(np.uint8)
    return Image.fromarray(out)


def apply_gravitational_lens(frame, cx, cy, theta_e, strength=1.0, max_pixels=160000):
    """Bend whatever is already drawn around (cx, cy), like light passing a black hole.

    Point-lens mapping: a pixel at distance t from the centre shows what lies at
    t - theta_e^2 / t. Pixels just outside theta_e therefore show the (hidden) centre, and
    stars get stretched into arcs around the ring. The effect is tapered to nothing at
    2.6 * theta_e so it blends into the untouched image, and only that square is processed.
    A big black hole would make that square huge, so beyond `max_pixels` it is processed
    at reduced resolution and scaled back up (softening only the bent area).
    """
    width, height = frame.size
    reach = 2.6 * theta_e
    x0, y0 = max(0, int(cx - reach)), max(0, int(cy - reach))
    x1, y1 = min(width, int(cx + reach) + 1), min(height, int(cy + reach) + 1)
    w, h = x1 - x0, y1 - y0
    if w < 2 or h < 2:
        return
    work = frame.crop((x0, y0, x1, y1))
    shrink = max(1.0, np.sqrt(w * h / max_pixels))
    if shrink > 1.0:
        work = work.resize((max(2, int(w / shrink)), max(2, int(h / shrink))), Image.BOX)
    sw, sh = work.size
    scale = (sw / w + sh / h) / 2.0  # working pixels per canvas pixel
    lcx, lcy, lte = (cx - x0) * scale, (cy - y0) * scale, theta_e * scale

    region = np.asarray(work)
    dx = np.arange(sw, dtype=np.float32)[None, :] - lcx
    dy = np.arange(sh, dtype=np.float32)[:, None] - lcy
    t = np.sqrt(dx * dx + dy * dy) + 1e-3
    taper = 1.0 - _smoothstep(1.1 * lte, 2.6 * lte, t)
    k = (t - strength * taper * lte ** 2 / t) / t
    sx = np.clip((lcx + dx * k).astype(np.int32), 0, sw - 1)
    sy = np.clip((lcy + dy * k).astype(np.int32), 0, sh - 1)
    bent = Image.fromarray(region[sy, sx])
    if shrink > 1.0:
        bent = bent.resize((w, h), Image.BILINEAR)
    frame.paste(bent, (x0, y0))


def make_space_background(width, height):
    """Near-black sky with faint purple/blue nebula clouds."""
    rng = np.random.default_rng(7)
    h4, w4 = max(8, height // 4), max(8, width // 4)
    n1 = _fractal_noise(h4, w4, rng, 5, base=(3, 5))
    n2 = _fractal_noise(h4, w4, rng, 5, base=(3, 5))
    neb1 = (np.clip((n1 - 0.45) * 2.2, 0, 1) ** 1.6)[..., None]
    neb2 = (np.clip((n2 - 0.50) * 2.2, 0, 1) ** 1.8)[..., None]
    img = (np.array((2, 3, 8), dtype=np.float32)
           + neb1 * np.array((40, 12, 70), dtype=np.float32)
           + neb2 * np.array((8, 30, 60), dtype=np.float32))
    small = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    return small.resize((width, height), Image.BICUBIC)


def matrix_trail_color(index):
    """Fade from bright green (near the head) to dark (the tail end)."""
    fade = max(0.0, 1.0 - index / MATRIX_TRAIL_LENGTH)
    green = int(40 + 215 * fade ** 1.4)
    red = int(30 * fade ** 3)
    return f"#{red:02x}{green:02x}{int(red * 0.8):02x}"


class MatrixColumn:
    """A single falling column of characters for the Matrix rain visualization."""

    def __init__(self, rows):
        self.rows = rows
        self.reset(initial=True)

    def reset(self, initial=False):
        self.y = random.randint(-self.rows, 0) if initial else random.randint(-15, -1)
        self.speed = random.choice((1, 1, 2, 2, 3))
        self.tick = 0
        self.glyphs = {}  # row -> character

    def step(self):
        self.tick += 1
        if self.tick % (4 - self.speed) != 0 and self.speed < 3:
            return
        self.y += 1
        if 0 <= self.y < self.rows:
            self.glyphs[self.y] = random.choice(MATRIX_CHARS)
        # Occasionally mutate a glyph inside the trail
        if self.glyphs and random.random() < 0.3:
            row = random.choice(list(self.glyphs))
            self.glyphs[row] = random.choice(MATRIX_CHARS)
        if self.y - MATRIX_TRAIL_LENGTH > self.rows:
            self.reset()


class Bubble:
    """State for one floating bubble in the Bubbles visualization.

    Position is stored normalized (0..1 of the canvas) and the radius relative to
    the canvas height, so bubbles survive canvas resizes and full-screen mode.
    `z` is the depth: 0 = far (small, faint, slow), 1 = near (big, clear, fast).
    """

    def __init__(self, initial=False):
        self.respawn(initial)

    def respawn(self, initial=False):
        self.z = random.random() ** 1.5  # skewed: many small bubbles, a few big ones
        self.base_x = random.random()
        self.x = self.base_x
        self.y = random.uniform(-0.1, 1.1) if initial else random.uniform(1.1, 1.4)
        self.hue = random.uniform(0, 360)
        self.hue_drift = random.uniform(-0.4, 0.4)  # colors slowly shift as they float
        self.radius = 0.035 + 0.12 * self.z  # fraction of canvas height
        self.speed = 0.0015 + 0.0035 * self.z
        self.phase = random.uniform(0, 2 * np.pi)
        self.sway = random.uniform(0.01, 0.04)

    def step(self, energy):
        self.y -= self.speed * (1.0 + energy * 1.5)
        self.phase += 0.03
        self.x = self.base_x + np.sin(self.phase) * self.sway
        self.hue = (self.hue + self.hue_drift) % 360
        if self.y < -0.25:
            self.respawn()


class SpaceStar:
    """A star in the space fly-through. (x, y) is its offset from the flight path
    (unit disc) and z its distance ahead: 1 = far away, 0 = passing the camera."""

    def __init__(self, initial=False):
        self.respawn(initial)

    def respawn(self, initial=False):
        angle = random.uniform(0, 2 * np.pi)
        radius = np.sqrt(random.random()) * 1.05
        self.x = np.cos(angle) * radius
        self.y = np.sin(angle) * radius
        self.z = random.uniform(0.05, 1.0) if initial else random.uniform(0.85, 1.0)
        self.tint = random.choice(STAR_TINTS)


class SpacePlanet:
    """A planet drifting past the camera; same coordinates as SpaceStar, plus a
    body radius `size` (fraction of half the canvas height at z = 1)."""

    def __init__(self, initial=False):
        self.respawn(initial)

    def respawn(self, initial=False):
        self.kind = random.choice(PLANET_KINDS)
        self.variant = random.randint(0, 1)  # two differently-generated looks per kind
        self.x = random.choice((-1, 1)) * random.uniform(0.22, 0.75)
        self.y = random.uniform(-0.5, 0.5)
        self.z = random.uniform(0.4, 0.95) if initial else random.uniform(0.8, 0.95)
        self.size = random.uniform(0.10, 0.22)


class SpaceGalaxy:
    """A spiral galaxy far in the background: huge, faint, and approaching very slowly.
    Same coordinates as SpaceStar; `size` is its on-screen radius as a fraction of half
    the canvas height at z = 1."""

    def __init__(self, initial=False):
        self.respawn(initial)

    def respawn(self, initial=False):
        self.variant = random.randrange(len(GALAXY_ARM_COLORS))
        self.x = random.choice((-1, 1)) * random.uniform(0.05, 0.8)
        self.y = random.uniform(-0.6, 0.6)
        self.z = random.uniform(0.5, 0.95) if initial else random.uniform(0.9, 1.0)
        self.size = random.uniform(0.35, 0.7)


class SpaceBlackHole:
    """A black hole that drifts past slowly, then goes quiet for a while before the next.
    Same coordinates as SpaceStar; `size` is the radius of its black shadow as a fraction
    of half the canvas height at z = 1. `delay` is the time left (seconds) before it appears."""

    def __init__(self, initial=False):
        self.respawn(initial)

    def respawn(self, initial=False):
        self.x = random.choice((-1, 1)) * random.uniform(0.15, 0.5)
        self.y = random.uniform(-0.25, 0.25)
        self.z = 0.95
        self.size = random.uniform(0.13, 0.18)
        self.delay = random.uniform(1.0, 3.0) if initial else random.uniform(8.0, 16.0)


class MarqueeLabel(ctk.CTkLabel):
    """A CTkLabel that scrolls its text (a news-ticker style marquee) when the text is wider than the label.

    Text that fits is shown as it is. Longer text waits a moment, then moves one character at a time and
    loops, with a small separator between the end of the text and its next start. The label has to be
    given the full width it may use (pack fill="x" / grid sticky="ew"): it only ever shows what fits.
    """
    GAP = "     \u2022     "       # shown between the end of the text and its start
    PAUSE_MS = 1800                 # wait at the start of every pass so the beginning can be read
    STEP_MS = 120                   # time per character

    def __init__(self, master, text="", **kwargs):
        self._full_text = text
        self._marquee_job = None
        self._marquee_offset = 0
        self._marquee_width = 0
        super().__init__(master, text=text, **kwargs)
        # on the frame itself: CTkLabel.bind would watch the inner label, whose size changes with the shown text
        tk.Frame.bind(self, "<Configure>", self._on_marquee_configure, add="+")
        self.after(50, self._marquee_restart)

    def configure(self, require_redraw=False, **kwargs):
        if "text" in kwargs:
            self._full_text = kwargs.pop("text")
            self._marquee_offset = 0
            self._marquee_restart()
            if not kwargs:
                return
        super().configure(require_redraw=require_redraw, **kwargs)

    def cget(self, attribute_name):
        if attribute_name == "text":
            return self._full_text
        return super().cget(attribute_name)

    def _measure(self, text):
        try:
            return int(self._label.tk.call("font", "measure", self._label.cget("font"), text))
        except Exception:
            return len(text) * 8

    def _available_width(self):
        """Pixels the text may use, or 0 while the label isn't laid out yet"""
        width = self.winfo_width()
        if width < 40:
            return 0
        try:
            inner = int(self._label.cget("padx"))
        except Exception:
            inner = 0
        return width - 2 * inner - 6

    def _set_shown(self, text):
        super().configure(text=text)

    def _fit(self, text, avail):
        """The longest start of text that fits in avail pixels (always at least one character)"""
        lo, hi = 1, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self._measure(text[:mid]) <= avail:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo]

    def needs_scroll(self):
        avail = self._available_width()
        return bool(avail) and self._measure(self._full_text) > avail

    def scroll_duration_ms(self):
        """How long one full pass takes (0 if the text fits)"""
        if not self.needs_scroll():
            return 0
        return self.PAUSE_MS + (len(self._full_text) + len(self.GAP)) * self.STEP_MS

    def _on_marquee_configure(self, event=None):
        width = self.winfo_width()
        if width != self._marquee_width:
            self._marquee_width = width
            self._marquee_restart()

    def _marquee_restart(self):
        if self._marquee_job:
            self.after_cancel(self._marquee_job)
            self._marquee_job = None
        try:
            avail = self._available_width()
            if not avail or self._measure(self._full_text) <= avail:
                self._set_shown(self._full_text)
                return
            self._marquee_offset = 0
            self._marquee_tick()
        except Exception:
            pass   # the widget is being destroyed

    def _marquee_tick(self):
        self._marquee_job = None
        try:
            avail = self._available_width()
            if not avail or self._measure(self._full_text) <= avail:
                self._set_shown(self._full_text)
                return
            if not self.winfo_viewable():       # on a tab that isn't showing: keep the place, check again later
                self._marquee_job = self.after(500, self._marquee_tick)
                return
            loop = self._full_text + self.GAP
            offset = self._marquee_offset % len(loop)
            self._set_shown(self._fit((loop * 3)[offset:], avail))
            self._marquee_offset = offset + 1
            self._marquee_job = self.after(self.PAUSE_MS if offset == 0 else self.STEP_MS, self._marquee_tick)
        except Exception:
            pass   # the widget is being destroyed


class WrapFrame(ctk.CTkFrame):
    """A row of widgets that wraps onto extra lines when there isn't enough width.

    Create the widgets with `wrap.inner` as their parent (it is centred inside this
    frame), then register each one with `wrap.add(widget, padx, pady)` instead of
    packing it. Pack the WrapFrame itself with fill="x" so it learns how much room there is.
    Widgets of different heights are centred vertically on their line.
    `on_change` is called whenever the number of lines changes (the frame's height changes).
    """

    def __init__(self, master, on_change=None, **kwargs):
        kwargs.setdefault("fg_color", "transparent")
        super().__init__(master, **kwargs)
        self.inner = ctk.CTkFrame(self, fg_color="transparent")
        self.inner.pack()
        self._items = []
        self._layout = None
        self._pending = None
        self._on_change = on_change
        self.bind("<Configure>", lambda e: self._schedule())
        self.inner.bind("<Configure>", lambda e: self._schedule())

    def add(self, widget, padx=5, pady=0):
        self._items.append((widget, padx, pady))
        self._layout = None
        self._schedule()

    def _schedule(self):
        if self._pending is None:
            self._pending = self.after_idle(self._relayout)

    @staticmethod
    def _pads(pad):
        """(left, right) padding from either a single number or a (left, right) pair"""
        return tuple(pad) if isinstance(pad, (tuple, list)) else (pad, pad)

    def _relayout(self):
        self._pending = None
        available = self.winfo_width()
        if available <= 1:  # not shown yet; the <Configure> that follows will lay it out
            return

        # Sizes are in screen pixels; CustomTkinter's place()/configure()/padding take
        # unscaled values, so convert with the widget scaling factor.
        scale = ctk.ScalingTracker.get_widget_scaling(self.inner)

        def pads(pad):
            left, right = tuple(pad) if isinstance(pad, (tuple, list)) else (pad, pad)
            return round(left * scale), round(right * scale)

        # Fill each line with as many widgets as fit, then start the next line
        sizes = []
        for widget, padx, pady in self._items:
            left, right = pads(padx)
            top, bottom = pads(pady)
            sizes.append((left + widget.winfo_reqwidth() + right, top + widget.winfo_reqheight() + bottom))
        rows, used = [[]], 0
        for index, (w, _) in enumerate(sizes):
            if rows[-1] and used + w > available:
                rows.append([])
                used = 0
            rows[-1].append(index)
            used += w

        layout = (tuple(tuple(row) for row in rows), tuple(sizes), available)
        if layout == self._layout:
            return
        first = self._layout is None
        self._layout = layout

        # Place the widgets by coordinates: a grid would make widgets in the same column of
        # different lines share one width, so a line that fits could still come out too wide.
        row_widths = [sum(sizes[i][0] for i in row) for row in rows]
        row_heights = [max(sizes[i][1] for i in row) for row in rows]
        block_w, block_h = max(row_widths), sum(row_heights)
        self.inner.configure(width=block_w / scale, height=block_h / scale)
        y = 0
        for r, row in enumerate(rows):
            x = (block_w - row_widths[r]) // 2
            for i in row:
                widget, padx, pady = self._items[i]
                left, _ = pads(padx)
                top, _ = pads(pady)
                lift = (row_heights[r] - sizes[i][1]) // 2    # centred on the line, e.g. small buttons beside a big one
                widget.place(x=(x + left) / scale, y=(y + lift + top) / scale)
                x += sizes[i][0]
            y += row_heights[r]
        if self._on_change and not first:
            self._on_change()


class CreateToolTip:
    """Hover tooltip for a widget, shown after a short delay (styled like the
    info tooltips in file_lock_checker_application.py)"""

    def __init__(self, widget, text, delay=2000, wraplength=250):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.wraplength = wraplength
        self.tip_window = None
        self.schedule_id = None
        widget.bind("<Enter>", self.schedule)
        widget.bind("<Leave>", self.unschedule)
        widget.bind("<ButtonPress>", self.unschedule)

    def schedule(self, event=None):
        self.unschedule()
        self.schedule_id = self.widget.after(self.delay, self.show)

    def unschedule(self, event=None):
        schedule_id = self.schedule_id
        self.schedule_id = None
        if schedule_id:
            self.widget.after_cancel(schedule_id)
        self.hide()

    def show(self):
        if self.tip_window or not self.widget.winfo_viewable():
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5

        self.tip_window = tk.Toplevel(self.widget)
        self.tip_window.wm_overrideredirect(True)
        self.tip_window.wm_geometry(f"+{x}+{y}")

        label = tk.Label(
            self.tip_window,
            text=self.text,
            justify="left",
            background="#ffffff",
            foreground="#000000",
            relief="solid",
            borderwidth=1,
            wraplength=self.wraplength
        )
        label.pack(ipadx=4, ipady=2)

    def hide(self):
        tip_window = self.tip_window
        self.tip_window = None
        if tip_window:
            tip_window.destroy()


# Visualization modes: (internal key stored in the settings file, name shown in the menus)
VIZ_MODES = (("waveform", "Waveform"), ("amplitude", "Amplitude"), ("spectrum", "Spectrum"),
             ("bars", "Bars"), ("earth", "Solar system"), ("equalizer", "Equalizer"),
             ("matrix", "Matrix"), ("bubbles", "Bubbles"), ("space", "Space"), ("rain", "Rain"))
VIZ_LABELS = [label for _, label in VIZ_MODES]


def viz_label(key):
    """Menu name for a visualization key (unknown keys are shown as they are)."""
    return dict(VIZ_MODES).get(key, key)


def viz_key(label):
    """Visualization key for a menu name."""
    return {lbl: k for k, lbl in VIZ_MODES}.get(label, label)


class MusicPlayer(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Configure window
        self.title("Sonara")
        self.geometry("1000x900")

        # Set minimum window size to prevent invisible app
        self.minsize(800, 600)

        # Set theme
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # Load images with fallback
        self.app_dir = APP_DIRECTORY
        self.images_dir = os.path.join(self.app_dir, "images")
        self.load_images()

        # Set window icon
        self.set_window_icon()

        # Player state
        self.playlist = []
        self.filtered_playlist = []  # For search functionality
        self.search_active = False
        self.current_track_index = -1
        self.is_playing = False
        self.is_paused = False
        self.volume = 0.7
        self.current_position = 0
        self.track_length = 0
        self.track_start_time = 0
        self.visualization_mode = "waveform"
        self.auto_advance = True
        self.auto_load_playlist = True
        self.seeking = False
        self.selected_track_index = -1  # the track the arrows / Enter work from (last one clicked)
        self.selected_tracks = set()    # every selected track (indices into the full playlist)
        self.selection_anchor = -1      # where a Shift+click range starts
        self.appearance_mode_setting = "Dark"
        self.shuffle_enabled = False
        self.repeat_enabled = False

        # Lyrics state
        self.lyrics_visible = False
        self.current_lyrics = []  # List of (timestamp, text) tuples
        self.lyrics_folder = os.path.join(self.app_dir, "lyrics")
        os.makedirs(self.lyrics_folder, exist_ok=True)

        # File paths for persistence - default to application directory
        self.config_dir = self.app_dir
        self.playlist_file = os.path.join(self.config_dir, "playlist.json")
        self.settings_file = os.path.join(self.config_dir, "settings.json")

        # Load settings first to get custom paths if they exist
        self.load_settings()
        LOG.info(f"Settings loaded from {self.settings_file}: viz={self.visualization_mode}, "
                 f"auto_advance={self.auto_advance}, autoload_playlist={self.auto_load_playlist}, "
                 f"volume={self.volume}, appearance={self.appearance_mode_setting}, "
                 f"shuffle={self.shuffle_enabled}, repeat={self.repeat_enabled}, "
                 f"open_as={self.startup_window_state}")

        # Create config directory if it doesn't exist
        os.makedirs(self.config_dir, exist_ok=True)

        # Visualization data - initialize with proper size
        self.viz_data = np.zeros(200)
        self.viz_running = False
        self.video_player = None        # VideoPlayer while a video file is the current track
        self._video_tick_job = None
        self._video_sized = False
        self.play_offset = 0.0          # where in the track the mixer's clock starts (after a seek)
        # Playback speed: what was chosen (kept from song to song, Normal when Sonara starts) and what the
        # sound in the mixer has now; they differ while the sound for the chosen speed is being prepared
        self.wanted_speed = 1.0
        self.play_speed = 1.0
        self._speed_job = None
        self.speed_panel = None
        self.viz_expanded = False       # the visualization / video area is enlarged inside the window
        self.fs_controls = None         # the control bar of the full-screen window (None when not full screen)

        # Multi-colored 3D bubbles drawn underneath the visualization
        self.bubbles = [Bubble(initial=True) for _ in range(BUBBLE_COUNT)]

        # Stars and planets for the space fly-through
        self.space_stars = [SpaceStar(initial=True) for _ in range(SPACE_STAR_COUNT)]
        self.space_planets = [SpacePlanet(initial=True) for _ in range(SPACE_PLANET_COUNT)]
        self.space_galaxies = [SpaceGalaxy(initial=True) for _ in range(SPACE_GALAXY_COUNT)]
        self.space_black_holes = [SpaceBlackHole(initial=True) for _ in range(SPACE_BLACK_HOLE_COUNT)]
        self.space_time = 0.0
        self.space_last_frame = None

        # Rain on a window (built by draw_rain once the canvas size is known)
        self.rain_beads = []
        self.rain_sliders = []
        self.rain_trails = []   # wet-trail segments: (x0, y0, x1, y1, width, time made)
        self.rain_time = 0.0
        self.rain_last_frame = None

        # Cache for track durations to improve performance
        self.track_durations = {}

        # Waveform data for amplitude visualization
        self.current_waveform_data = None
        self.waveform_sample_rate = 44100

        # Per-track spectrogram (frames x EARTH_BANDS, 0..1) and loudness for the Earth visualization
        self.viz_spec = None
        self.viz_vol = None
        self.viz_spec_fps = 25.0
        self.viz_audio = None        # mono audio of the playing track at ~11 kHz, for the Waveform view
        self.viz_audio_rate = 11025.0
        self.viz_audio_peak = 1.0

        # Background loading of a track (see TrackLoad)
        self._load = None                    # the load in progress, if any
        self._load_threads = []              # every loading thread that may still have a file open
        self._load_lock = threading.Lock()   # one heavy decode / analysis at a time
        self._analysis_key = None            # which file the data above belongs to
        self._auto_advancing = False
        self.current_play_path = None        # the file the mixer has loaded (a decoded WAV for M4A / AAC / video)

        # Setup UI
        self.setup_ui()

        # Initialize button colors based on loaded settings
        if self.shuffle_enabled:
            self.set_toggle_button(self.shuffle_button, True)
        if self.repeat_enabled:
            self.set_toggle_button(self.repeat_button, True)

        # Load saved playlist if enabled
        if self.auto_load_playlist:
            self.load_playlist_from_file()

        # Start visualization update loop
        self.update_visualization()
        self.update_progress()

        pygame.mixer.music.set_volume(self.volume)

        # Set end event
        pygame.mixer.music.set_endevent(pygame.USEREVENT)

        # Bind keyboard shortcuts
        self.bind("<Delete>", self.on_delete_key)
        self.bind("<space>", self.on_space_key)
        self.bind("<Up>", self.on_up_key)
        self.bind("<Down>", self.on_down_key)
        self.bind("<Return>", self.on_enter_key)
        # Alt+I or Alt+i opens the documentation (plain I is left alone, so it never clashes with typing or the browser)
        self.bind_all("<Alt-i>", self.on_help_shortcut)
        self.bind_all("<Alt-I>", self.on_help_shortcut)
        self.bind_all("<Button-1>", self.close_speed_panel_on_click, add="+")

        # Trace window lifecycle: closing, and minimize / maximize / restore
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self._last_window_state = None
        self.bind("<Configure>", self.log_window_state_change, add="+")
        LOG.info("Main window ready")
        # Songs opened from Windows ("Open with Sonara.exe") arrive here, from the command line or from a later Sonara
        self._last_open_time = 0.0
        self.after(300, self.poll_open_requests)
        if self.check_updates_on_startup:       # off unless switched on in Settings
            self.after(1500, lambda: self.update_row.check(at_startup=True))

        # Open maximized / minimized if chosen in Settings
        if self.startup_window_state == "Maximized":
            # CustomTkinter hides and re-shows the window when the main loop starts (to colour
            # the title bar) and restores the state it remembers then - so tell it "zoomed"
            self._state_before_windows_set_titlebar_color = "zoomed"
            self.state("zoomed")
            self.after(50, self.ensure_startup_window_state)
        elif self.startup_window_state == "Minimized":
            self.after(400, self.iconify)

    def log_window_state_change(self, event):
        """Log when the window is minimized, maximized or restored"""
        if event.widget is not self:
            return
        state = self.state()
        if state != self._last_window_state:
            LOG.info(f"Window state: {self._last_window_state} -> {state} ({self.winfo_width()}x{self.winfo_height()})")
            self._last_window_state = state

    def on_closing(self):
        """The window's close button: note it in the log, then close"""
        LOG.info(f"Closing the application (playing={self.is_playing}, paused={self.is_paused}, "
                 f"playlist={len(self.playlist)} tracks)")
        LOG.info("=" * 80)
        try:
            self.update_row.stop()
            self.cancel_track_load()
            self.cancel_speed_job()
            self.wait_for_track_loads(timeout=5.0)  # a decode in progress is writing into the cache
            self.stop_video()
            pygame.mixer.music.stop()
            pygame.mixer.music.unload()  # release the decoded WAV so it can be deleted
            shutil.rmtree(DECODED_CACHE_DIRECTORY, ignore_errors=True)
            shutil.rmtree(SPEED_CACHE_DIRECTORY, ignore_errors=True)
        except Exception:
            LOG.debug("Could not clean the decoded-audio cache", exc_info=True)
        if SINGLE_INSTANCE:
            SINGLE_INSTANCE.stop()
        self.destroy()

    def report_callback_exception(self, exc_type, exc_value, exc_tb):
        """Errors inside Tk callbacks (button clicks, timers...) go to the log, not just the console"""
        LOG.error("Unhandled error in a Tk callback", exc_info=(exc_type, exc_value, exc_tb))

    def ensure_startup_window_state(self):
        """Safety net: if the window still isn't maximized after start-up, maximize it now"""
        if self.startup_window_state == "Maximized" and self.state() != "zoomed":
            self.state("zoomed")

    def load_images(self):
        """Load images from images folder with fallback"""
        # Initialize all image variables
        self.play_image = None
        self.pause_image = None
        self.stop_image = None
        self.volume_image = None
        self.playlist_image = None
        self.fast_forward_image = None
        self.fast_backward_image = None
        self.shuffle_image = None
        self.repeat_image = None
        self.music_playlist_image = None
        self.settings_image = None
        self.information_image = None
        self.about_image = None
        self.help_image = None
        self.help_round_image = None
        self.help_round_image_big = None
        self.tools_image = None
        self.add_file_image = None
        self.add_folder_image = None
        self.minus_image = None
        self.clear_image = None
        self.clear_text_image = None
        self.sheet_of_paper_image = None

        # Load play image
        try:
            play_path = os.path.join(self.images_dir, "play.png")
            if os.path.exists(play_path):
                play_img = Image.open(play_path)
                self.play_image = ctk.CTkImage(light_image=play_img, dark_image=play_img, size=(30, 30))
        except Exception as e:
            LOG.warning(f"Error loading play image: {e}")

        # Load pause image
        try:
            pause_path = os.path.join(self.images_dir, "pause.png")
            if os.path.exists(pause_path):
                pause_img = Image.open(pause_path)
                self.pause_image = ctk.CTkImage(light_image=pause_img, dark_image=pause_img, size=(30, 30))
        except Exception as e:
            LOG.warning(f"Error loading pause image: {e}")

        # Load stop image
        try:
            stop_path = os.path.join(self.images_dir, "stop.png")
            if os.path.exists(stop_path):
                stop_img = Image.open(stop_path)
                self.stop_image = ctk.CTkImage(light_image=stop_img, dark_image=stop_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading stop image: {e}")

        # Load volume image
        try:
            volume_path = os.path.join(self.images_dir, "volume.png")
            if os.path.exists(volume_path):
                volume_img = Image.open(volume_path)
                self.volume_image = ctk.CTkImage(light_image=volume_img, dark_image=volume_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading volume image: {e}")

        # Load playlist image
        try:
            playlist_path = os.path.join(self.images_dir, "playlist.png")
            if os.path.exists(playlist_path):
                playlist_img = Image.open(playlist_path)
                self.playlist_image = ctk.CTkImage(light_image=playlist_img, dark_image=playlist_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading playlist image: {e}")

        # Load fast forward image
        try:
            ff_path = os.path.join(self.images_dir, "fast_forward.png")
            if os.path.exists(ff_path):
                ff_img = Image.open(ff_path)
                self.fast_forward_image = ctk.CTkImage(light_image=ff_img, dark_image=ff_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading fast forward image: {e}")

        # Load fast backward image
        try:
            fb_path = os.path.join(self.images_dir, "fast_backward.png")
            if os.path.exists(fb_path):
                fb_img = Image.open(fb_path)
                self.fast_backward_image = ctk.CTkImage(light_image=fb_img, dark_image=fb_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading fast backward image: {e}")

        # Load shuffle image
        try:
            shuffle_path = os.path.join(self.images_dir, "shuffle.png")
            if os.path.exists(shuffle_path):
                shuffle_img = Image.open(shuffle_path)
                self.shuffle_image = ctk.CTkImage(light_image=shuffle_img, dark_image=shuffle_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading shuffle image: {e}")

        # Load repeat image
        try:
            repeat_path = os.path.join(self.images_dir, "repeat.png")
            if os.path.exists(repeat_path):
                repeat_img = Image.open(repeat_path)
                self.repeat_image = ctk.CTkImage(light_image=repeat_img, dark_image=repeat_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading repeat image: {e}")

        # Load music playlist image
        try:
            mp_path = os.path.join(self.images_dir, "music_playlist.png")
            if os.path.exists(mp_path):
                mp_img = Image.open(mp_path)
                self.music_playlist_image = ctk.CTkImage(light_image=mp_img, dark_image=mp_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading music playlist image: {e}")

        # Load settings image
        try:
            settings_path = os.path.join(self.images_dir, "settings.png")
            if os.path.exists(settings_path):
                settings_img = Image.open(settings_path)
                self.settings_image = ctk.CTkImage(light_image=settings_img, dark_image=settings_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading settings image: {e}")

        # Load information image
        try:
            info_path = os.path.join(self.images_dir, "track_info.png")
            if os.path.exists(info_path):
                info_img = Image.open(info_path)
                self.information_image = ctk.CTkImage(light_image=info_img, dark_image=info_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading information image: {e}")

        # Load tools image
        try:
            tools_path = os.path.join(self.images_dir, "tools.png")
            if os.path.exists(tools_path):
                tools_img = Image.open(tools_path)
                self.tools_image = ctk.CTkImage(light_image=tools_img, dark_image=tools_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading tools image: {e}")

        # Load about image
        try:
            about_path = os.path.join(self.images_dir, "about.png")
            if os.path.exists(about_path):
                about_img = Image.open(about_path)
                self.about_image = ctk.CTkImage(light_image=about_img, dark_image=about_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading about image: {e}")

        # Load help image
        try:
            help_path = os.path.join(self.images_dir, "help.png")
            if os.path.exists(help_path):
                help_img = Image.open(help_path)
                self.help_image = ctk.CTkImage(light_image=help_img, dark_image=help_img, size=(18, 18))
        except Exception as e:
            LOG.warning(f"Error loading help image: {e}")

        # Load the round 3D help icon
        try:
            help3d_path = os.path.join(self.images_dir, "help_3d.png")
            if os.path.exists(help3d_path):
                help3d_img = Image.open(help3d_path)
                self.help_round_image = ctk.CTkImage(light_image=help3d_img, dark_image=help3d_img, size=(32, 32))
                self.help_round_image_big = ctk.CTkImage(light_image=help3d_img, dark_image=help3d_img, size=(33, 33))
        except Exception as e:
            LOG.warning(f"Error loading round help image: {e}")

        # Load add file image
        try:
            add_file_path = os.path.join(self.images_dir, "add_file.png")
            if os.path.exists(add_file_path):
                add_file_img = Image.open(add_file_path)
                self.add_file_image = ctk.CTkImage(light_image=add_file_img, dark_image=add_file_img, size=(16, 16))
        except Exception as e:
            LOG.warning(f"Error loading add file image: {e}")

        # Load add folder image
        try:
            add_folder_path = os.path.join(self.images_dir, "add_folder.png")
            if os.path.exists(add_folder_path):
                add_folder_img = Image.open(add_folder_path)
                self.add_folder_image = ctk.CTkImage(light_image=add_folder_img, dark_image=add_folder_img, size=(16, 16))
        except Exception as e:
            LOG.warning(f"Error loading add folder image: {e}")

        # Load minus image
        try:
            minus_path = os.path.join(self.images_dir, "minus.png")
            if os.path.exists(minus_path):
                minus_img = Image.open(minus_path)
                self.minus_image = ctk.CTkImage(light_image=minus_img, dark_image=minus_img, size=(16, 16))
        except Exception as e:
            LOG.warning(f"Error loading minus image: {e}")

        # Load clear image
        try:
            clear_path = os.path.join(self.images_dir, "clear.png")
            if os.path.exists(clear_path):
                clear_img = Image.open(clear_path)
                self.clear_image = ctk.CTkImage(light_image=clear_img, dark_image=clear_img, size=(16, 16))
        except Exception as e:
            LOG.warning(f"Error loading clear image: {e}")

        # Load clear_text image (for search clear button)
        try:
            clear_text_path = os.path.join(self.images_dir, "clear_text.png")
            if os.path.exists(clear_text_path):
                clear_text_img = Image.open(clear_text_path)
                self.clear_text_image = ctk.CTkImage(light_image=clear_text_img, dark_image=clear_text_img, size=(16, 16))
        except Exception as e:
            LOG.warning(f"Error loading clear_text image: {e}")

        # Load sheet_of_paper image (for lyrics button)
        try:
            sheet_path = os.path.join(self.images_dir, "sheet_of_paper.png")
            if os.path.exists(sheet_path):
                sheet_img = Image.open(sheet_path)
                self.sheet_of_paper_image = ctk.CTkImage(light_image=sheet_img, dark_image=sheet_img, size=(20, 20))
        except Exception as e:
            LOG.warning(f"Error loading sheet_of_paper image: {e}")

    def set_window_icon(self):
        """Set the window icon with fallback"""
        try:
            # Use ICO file for better compatibility with Windows
            icon_path = os.path.join(self.images_dir, "wave.ico")
            if os.path.exists(icon_path):
                # Delay the iconbitmap call to ensure window is fully initialized
                self.after(201, lambda: self.iconbitmap(icon_path))
            else:
                # Fallback to PNG if ICO not available
                png_icon_path = os.path.join(self.images_dir, "wave.png")
                if os.path.exists(png_icon_path):
                    img = Image.open(png_icon_path)
                    photo = ImageTk.PhotoImage(img)
                    self.iconphoto(True, photo)
                    self._icon_photo = photo
        except Exception as e:
            LOG.warning(f"Error setting window icon: {e}")
            # Fallback: no icon, use default

    def setup_ui(self):
        # Configure grid
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Tabbed interface: a flat segmented control centred above the page. The tabs share
        # the bar's colour until hovered; the open tab is filled with the app's blue.
        # Colours are (light, dark) pairs, so they follow the appearance mode.
        tab_button_kwargs = dict(
            segmented_button_fg_color=("#c4ccd4", "#1b1e1f"),
            segmented_button_selected_color=("#8ec3ec", "#1F6AA5"),
            segmented_button_selected_hover_color=("#7db8e6", "#2A7AB9"),
            segmented_button_unselected_color=("#c4ccd4", "#1b1e1f"),
            segmented_button_unselected_hover_color=("#b3bdc7", "#33383a"),
            text_color=("#1a1a1a", "#f2f2f2"),
            anchor="n",
            corner_radius=12,
        )

        # (light, dark) - kept around so change_appearance() can re-apply it to the
        # tab frames below (CTkTabview bakes their fg_color into a single resolved
        # string instead of tracking a tuple). Also passed explicitly to any frame
        # rooted directly in a tab that would otherwise use fg_color="transparent" -
        # such a frame inherits its background from that same baked, frozen string
        # and would never pick up an appearance mode change either.
        self.tabview_fg_color = ("#dbdbdb", "#2a2d2e")

        self.main_tabview = ctk.CTkTabview(
            self,
            fg_color=self.tabview_fg_color,
            command=self.on_tab_changed,
            **tab_button_kwargs
        )
        self.main_tabview.grid(row=0, column=0, padx=10, pady=(10, 0), sticky="nsew")
        # Roomier, bolder tab buttons
        self.main_tabview._segmented_button.configure(height=38, corner_radius=10,
                                                      font=ctk.CTkFont(size=14, weight="bold"))

        def add_tab_with_icon(tabview, name, image):
            """CTkTabview has no built-in tab-icon option (its segmented button only
            takes text), but each tab is backed by a real CTkButton, so the icon can
            be set directly on that button after the tab is created."""
            tabview.add(name)
            if image:
                tabview._segmented_button._buttons_dict[name].configure(image=image, compound="left")

        add_tab_with_icon(self.main_tabview, "Player", self.music_playlist_image)
        add_tab_with_icon(self.main_tabview, "Settings", self.settings_image)
        add_tab_with_icon(self.main_tabview, "Track information", self.information_image)
        add_tab_with_icon(self.main_tabview, "Tools", self.tools_image)
        add_tab_with_icon(self.main_tabview, "About", self.about_image)

        # Tab content frames - each backed by the CTkTabview itself
        self.tab_player = self.main_tabview.tab("Player")
        self.tab_settings = self.main_tabview.tab("Settings")
        self.tab_info = self.main_tabview.tab("Track information")
        self.tab_tools = self.main_tabview.tab("Tools")
        self.tab_about = self.main_tabview.tab("About")

        # Setup each tab content
        self.setup_player_tab()
        self.setup_settings_tab()
        self.setup_info_tab()
        self.setup_tools_tab()
        self.setup_about_tab()

        self.main_tabview.set("Player")

        # Round 3D "?" Help button at the top right, just under the tab bar (all of it on the tab body, so the
        # icon's transparent corners take the body colour): opens the local documentation page for the current tab.
        # A label rather than a CTkButton: a CTkButton with an image and no text is twice as wide as asked.
        self.help_button = ctk.CTkLabel(
            self.main_tabview, text="" if self.help_round_image else "?", image=self.help_round_image,
            width=28, height=38, cursor="hand2", font=ctk.CTkFont(size=22, weight="bold")
        )
        self.help_button.place(relx=1.0, x=-14, y=24, anchor="ne")
        self.help_button.bind("<Button-1>", lambda e: self.open_help())
        if self.help_round_image:   # a touch bigger under the mouse
            self.help_button.bind("<Enter>", lambda e: self.help_button.configure(image=self.help_round_image_big))
            self.help_button.bind("<Leave>", lambda e: self.help_button.configure(image=self.help_round_image))
        CreateToolTip(self.help_button, "Help (Alt+I or Alt+i) - open the documentation for this page in your web browser")

        # Status bar at bottom
        self.status_bar = MarqueeLabel(
            self,
            text="Ready",
            height=30,
            fg_color=("#dbdbdb", "#1a1a1a"),  # (light, dark) - auto-switches with appearance mode
            anchor="w",
            padx=10,
            text_color=("#628F41", "#628F41")  # green for Ready status
        )
        self.status_bar.grid(row=1, column=0, sticky="ew", padx=0, pady=0)

    DOC_TOOL_PAGES = {
        "Audio File Converter": "audio_converter.html",
        "Audio Extractor": "audio_extractor.html",
        "Media Downloader": "media_downloader.html",
    }

    def help_page_for_tab(self):
        """The documentation page (with an optional #anchor) that describes what's on screen"""
        tab = self.main_tabview.get()
        if tab == "Player":
            return "player.html"
        if tab == "Settings":
            return "settings.html"
        if tab == "Track information":
            return "player.html#track_information"
        if tab == "Tools":
            return self.DOC_TOOL_PAGES.get(getattr(self, "selected_tool", None), "home.html#tools")
        return "home.html"

    @staticmethod
    def open_url_with_anchor(url):
        """Open a page in the default web browser keeping its #anchor.

        webbrowser.open() hands a file:// link to Windows' ShellExecute, which turns it into a plain file path
        and drops the #anchor, so the page opened at the top. Here the default browser's own command (from the
        registry) is run with the full link instead. Returns False when that isn't possible.
        """
        if sys.platform != "win32":
            return False
        try:
            import winreg
            import ctypes
            from ctypes import wintypes
            prog_id = None
            for scheme in ("https", "http"):
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                        rf"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\{scheme}\UserChoice") as key:
                        prog_id = winreg.QueryValueEx(key, "ProgId")[0]
                        break
                except OSError:
                    continue
            if not prog_id:
                return False
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{prog_id}\shell\open\command") as key:
                command = winreg.QueryValueEx(key, "")[0]
            if "%1" not in command:
                return False
            # Split the command line the way Windows does, then put the link where %1 is
            argc = ctypes.c_int()
            split = ctypes.windll.shell32.CommandLineToArgvW
            split.restype = ctypes.POINTER(wintypes.LPWSTR)
            split.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
            argv = split(command, ctypes.byref(argc))
            args = [argv[i] for i in range(argc.value)]
            ctypes.windll.kernel32.LocalFree(argv)
            args = [a.replace("%1", url) for a in args if a != "%*"]
            if not args or not os.path.isfile(args[0]):
                return False
            LOG.info(f"Opening the browser directly to keep the anchor: {args[0]}")
            subprocess.Popen(args, close_fds=True)
            return True
        except Exception as e:
            LOG.warning(f"Could not start the default browser directly ({e}), using webbrowser instead")
            return False

    def open_help(self, page=None):
        """Open the local documentation (the 'documentation' folder next to the app) in the default web browser"""
        page = page or self.help_page_for_tab()
        name, _, anchor = page.partition("#")
        doc_file = Path(self.app_dir) / "documentation" / name
        LOG.info(f"Help requested: {page}")
        if not doc_file.is_file():
            LOG.error(f"Documentation file not found: {doc_file}")
            self.show_status(f"Documentation not found: {doc_file}", 6000, "error")
            return
        url = doc_file.resolve().as_uri() + (f"#{anchor}" if anchor else "")
        LOG.info(f"Opening the documentation: {url}")
        try:
            if not (anchor and self.open_url_with_anchor(url)) and not webbrowser.open(url):
                raise RuntimeError("no web browser accepted the page")
            self.show_status("Documentation opened in your web browser", 3000, "info")
        except Exception as e:
            LOG.error(f"Could not open the documentation: {e}")
            self.show_status(f"Could not open the documentation: {e}", 6000, "error")

    def poll_open_requests(self):
        """Pick up the songs handed over from Windows (command line or a later Sonara) and open them"""
        try:
            if SINGLE_INSTANCE:
                while True:
                    try:
                        paths = SINGLE_INSTANCE.requests.get_nowait()
                    except queue.Empty:
                        break
                    self.open_paths_in_player(paths)
        except Exception:
            LOG.error("Could not open the songs handed over from Windows", exc_info=True)
        self.after(200, self.poll_open_requests)

    def bring_window_to_front(self):
        try:
            if self.state() == "iconic":
                self.state("normal")
            self.lift()
            self.attributes("-topmost", True)
            self.after(200, lambda: self.attributes("-topmost", False))
            self.focus_force()
        except tk.TclError:
            pass

    def open_paths_in_player(self, paths):
        """Open songs (or folders) given by Windows: add them to the playlist and play the first one right away,
        like a normal media player. Songs that arrive within a moment of each other (several files opened at once)
        are queued behind the first instead of interrupting it."""
        LOG.info(f"Open from Windows: {paths}")
        self.bring_window_to_front()
        found, unsupported, missing = [], [], []
        for raw in paths:
            path = raw.strip().strip('"')
            if not path:
                continue
            if os.path.isdir(path):
                for root, _dirs, files in os.walk(path):
                    found += [os.path.normpath(os.path.join(root, f)) for f in sorted(files)
                              if f.lower().endswith(MEDIA_EXTENSIONS)]
            elif os.path.isfile(path):
                (found if path.lower().endswith(MEDIA_EXTENSIONS) else unsupported).append(os.path.normpath(path))
            else:
                missing.append(path)
        if not paths:
            return      # a second Sonara was started with nothing to open: just show this window
        if not found:
            problems = ([f"Not an audio or video file Sonara can play ({', '.join(e.lstrip('.') for e in MEDIA_EXTENSIONS)}):\n"
                         + "\n".join(unsupported)] if unsupported else []) + (
                       ["The file or folder could not be found:\n" + "\n".join(missing)] if missing else [])
            self.show_status("⚠ Nothing to play in what was opened", 6000, "warning")
            messagebox.showwarning("Open with Sonara", "Sonara could not open this:\n\n" + "\n\n".join(problems),
                                   parent=self)
            return

        existing = {self._normalize_path(p): i for i, p in enumerate(self.playlist)}
        first_index = None
        added = 0
        for path in found:
            key = self._normalize_path(path)
            if key not in existing:
                self.playlist.append(path)
                existing[key] = len(self.playlist) - 1
                added += 1
            if first_index is None:
                first_index = existing[key]

        # Songs opened together arrive within a moment of each other: only the first one starts playing
        now = time.time()
        play_now = now - self._last_open_time > 2.0
        self._last_open_time = now
        if self.search_active:
            self.on_search_change(None)
        if play_now:
            self.current_track_index = first_index
            self.select_tracks({first_index}, primary=first_index, anchor=first_index)
            self.scroll_to_selected()
            self.main_tabview.set("Player")
            self.load_and_play()
        else:
            self.update_playlist_display()
            self.show_status(f"✓ Added to the playlist: {os.path.basename(found[0])}"
                             + (f" and {len(found) - 1} more" if len(found) > 1 else ""))
        if self.auto_load_playlist and added:
            self.save_playlist_to_file()
        problems = []
        if unsupported:
            problems.append("These files are not audio or video files Sonara can play, so they were skipped:\n" + "\n".join(unsupported))
        if missing:
            problems.append("These could not be found:\n" + "\n".join(missing))
        if problems:
            messagebox.showwarning("Open with Sonara", "\n\n".join(problems), parent=self)

    def media_position(self):
        """Where playback is in the current track, in seconds (the mixer's clock; it stands still while paused)"""
        ms = pygame.mixer.music.get_pos()
        return self.play_offset + (ms / 1000.0 if ms >= 0 else 0.0) * self.play_speed

    def main_viz_canvas(self):
        """The visualization canvas in the player window (not the full-screen one)"""
        return self.viz_canvas_normal if getattr(self, "viz_fullscreen_window", None) else self.viz_canvas

    def start_video(self, path, position=0.0):
        """Show the picture of `path` in the visualization area, from `position`"""
        self.stop_video()
        if not path.lower().endswith(VIDEO_EXTENSIONS):
            return
        player = VideoPlayer(path)
        player.speed = self.play_speed
        canvas = self.viz_canvas
        player.target = (max(canvas.winfo_width(), 2), max(canvas.winfo_height(), 2))
        player.start(position)
        self.video_player = player
        self._video_sized = False
        self._video_item = None
        self._video_tick_job = self.after(10, self.video_tick)
        LOG.info(f"Video started: {os.path.basename(path)} from {position:.1f} s")

    def stop_video(self):
        """Stop drawing a video and give the visualization area back to the visualizations"""
        player, self.video_player = self.video_player, None
        if self._video_tick_job:
            self.after_cancel(self._video_tick_job)
            self._video_tick_job = None
        if player is None:
            return
        player.stop()
        self._video_item = None
        try:
            self.viz_canvas.delete("all")
            main = self.main_viz_canvas()
            base = self.viz_height_limits()[0]
            if main.winfo_exists() and int(main.cget("height")) != base:
                main.configure(height=base)
                self.schedule_playlist_fit()
        except tk.TclError:
            pass

    def seek_video(self, position):
        if self.video_player is not None:
            self.video_player.seek(position)

    def video_tick(self):
        """Draw the video picture that is due now (about 100 times a second it checks what the sound has reached)"""
        self._video_tick_job = None
        player = self.video_player
        if player is None:
            return
        try:
            canvas = self.viz_canvas
            width, height = canvas.winfo_width(), canvas.winfo_height()
            if width > 2 and height > 2 and player.target != (width, height):
                player.target = (width, height)
                if self.is_paused and player.width:
                    player.seek(self.media_position())   # paused: no new pictures flow, so make the current one again at the new size
            # Give the player area the video's shape (the full-screen window already has its own size)
            if not self._video_sized and player.width and canvas is self.main_viz_canvas():
                self._video_sized = True
                low, high = self.viz_height_limits()
                wanted = int(min(max(canvas.winfo_width() * player.height / player.width, low), high))
                if wanted != int(canvas.cget("height")):
                    canvas.configure(height=wanted)
                    self.schedule_playlist_fit()
            position = self.media_position()
            due = None
            while True:                                  # the latest picture that is due; older ones are skipped
                if player.held is None:
                    try:
                        player.held = player.frames.get_nowait()
                    except queue.Empty:
                        break
                if player.held[0] <= position + 0.005:
                    due, player.held = player.held, None
                else:
                    break
            if due is not None:
                picture = due[1]
                self._video_last_picture = picture                   # kept for Copy image / Save Image As
                self._video_photo = ImageTk.PhotoImage(picture)       # keep a reference, or Tk drops it
                if getattr(self, "_video_item", None) is None or getattr(self, "_video_on", None) is not canvas:
                    canvas.delete("all")
                    self._video_on = canvas
                    self._video_item = canvas.create_image(width // 2, height // 2, image=self._video_photo)
                else:
                    canvas.itemconfigure(self._video_item, image=self._video_photo)
                    canvas.coords(self._video_item, width // 2, height // 2)
            elif getattr(self, "_video_item", None) is not None and getattr(self, "_video_on", None) is canvas:
                canvas.coords(self._video_item, width // 2, height // 2)     # keep the picture centred while the area is resized
            if player.error:
                LOG.error(f"Video error: {player.error}")
                self.show_status(f"✗ Could not show the video: {player.error}", 6000, "error")
                player.error = None
        except tk.TclError:
            pass
        except Exception:
            LOG.error("Video drawing failed", exc_info=True)
        if self.video_player is player:
            self._video_tick_job = self.after(10, self.video_tick)

    def on_help_shortcut(self, event=None):
        """Alt+I or Alt+i: open the documentation page for the current tab, from any tab or widget"""
        LOG.info("Alt+I or Alt+i pressed")
        self.open_help()
        return "break"

    def on_tab_changed(self):
        """Handle CTkTabview tab switches"""
        LOG.debug(f"Tab changed to {self.main_tabview.get()}")
        # Auto-refresh information tab when switched to
        if self.main_tabview.get() == "Track information":
            self.update_info_display()

    def setup_player_tab(self):
        """Setup main player tab"""
        # Configure grid - support split view
        # Three columns: the player (stretches), a draggable divider and the lyrics panel.
        # The divider and lyrics columns only take space while the lyrics are shown.
        self.tab_player.grid_columnconfigure(0, weight=1)
        self.tab_player.grid_columnconfigure(1, weight=0)
        self.tab_player.grid_columnconfigure(2, weight=0)
        self.tab_player.grid_rowconfigure(2, weight=1)

        # Main player content frame (left side or full width)
        # fg_color="transparent" here would bake in a single frozen color instead of
        # tracking the (light, dark) tuple - see the note on self.tabview_fg_color
        # Scrollable so every control stays reachable when the window is made small
        self.player_content_frame = ctk.CTkScrollableFrame(self.tab_player, fg_color=self.tabview_fg_color)
        # Spans both columns (full width) while the lyrics panel is hidden;
        # toggle_lyrics() narrows it to column 0 when the panel is shown
        self.player_content_frame.grid(row=0, column=0, columnspan=3, rowspan=3, sticky="nsew")
        self.player_content_frame.grid_columnconfigure(0, weight=1)

        # A scrollable frame doesn't stretch its children vertically, so the playlist
        # is resized by hand to fill any spare room (see fit_playlist_height)
        self._playlist_fit_pending = False
        self.player_content_frame._parent_canvas.bind(
            "<Configure>", lambda e: self.schedule_playlist_fit(), add="+"
        )

        # Visualization section
        self.viz_frame = ctk.CTkFrame(self.player_content_frame, height=300, fg_color="#1a1a1a")
        self.viz_frame.grid(row=0, column=0, padx=10, pady=10, sticky="ew")
        self.viz_frame.grid_propagate(False)

        # Canvas for visualization
        self.viz_canvas = ctk.CTkCanvas(
            self.viz_frame,
            bg="#0a0a0a",
            highlightthickness=0,
            height=280
        )
        self.viz_canvas.pack(fill="both", expand=True, padx=10, pady=10)
        # Right-click: Full Screen / Enlarge / Restore; double-click: Full Screen
        self.viz_canvas.bind("<Button-3>", self.show_viz_menu)
        self.viz_canvas.bind("<Double-Button-1>", lambda e: self.enter_viz_fullscreen())

        # Track info and controls
        self.controls_frame = ctk.CTkFrame(self.player_content_frame, fg_color=self.tabview_fg_color)
        self.controls_frame.grid(row=1, column=0, padx=10, pady=5, sticky="ew")

        # Track info
        # Scrolls by itself when the song name is wider than the player
        self.track_label = MarqueeLabel(
            self.controls_frame,
            text="No track loaded",
            font=ctk.CTkFont(size=16, weight="bold")
        )
        self.track_label.pack(fill="x", padx=20, pady=(10, 5))

        # Progress bar
        self.progress_frame = ctk.CTkFrame(self.controls_frame, fg_color="transparent")
        self.progress_frame.pack(fill="x", padx=20, pady=5)

        self.time_label_start = ctk.CTkLabel(self.progress_frame, text="0:00", width=50)
        self.time_label_start.pack(side="left", padx=5)

        self.progress_slider = ctk.CTkSlider(
            self.progress_frame,
            from_=0,
            to=100,
            command=self.on_slider_move
        )
        self.progress_slider.pack(side="left", fill="x", expand=True, padx=5)
        self.progress_slider.set(0)

        # Bind mouse events for seeking
        self.progress_slider.bind("<ButtonPress-1>", self.on_slider_press)
        self.progress_slider.bind("<ButtonRelease-1>", self.on_slider_release)

        self.time_label_end = ctk.CTkLabel(self.progress_frame, text="0:00", width=50)
        self.time_label_end.pack(side="right", padx=5)

        # Control buttons
        # Rows of controls wrap onto extra lines when the player is too narrow for them
        # (window made smaller, or the lyrics panel widened)
        self.buttons_wrap = WrapFrame(self.controls_frame, on_change=lambda: self.schedule_playlist_fit())
        self.buttons_wrap.pack(fill="x", pady=15)
        self.buttons_frame = self.buttons_wrap.inner

        # Shuffle button with image
        if self.shuffle_image:
            self.shuffle_button = ctk.CTkButton(
                self.buttons_frame,
                text="",
                image=self.shuffle_image,
                width=60,
                command=self.toggle_shuffle
            )
        else:
            self.shuffle_button = ctk.CTkButton(
                self.buttons_frame,
                text="🔀",
                width=60,
                font=ctk.CTkFont(size=20),
                command=self.toggle_shuffle
            )
        self.buttons_wrap.add(self.shuffle_button, padx=5)
        CreateToolTip(self.shuffle_button, "Shuffle: play tracks in random order")

        # Previous button with image
        if self.fast_backward_image:
            self.prev_button = ctk.CTkButton(
                self.buttons_frame,
                text="",
                image=self.fast_backward_image,
                width=60,
                command=self.previous_track
            )
        else:
            self.prev_button = ctk.CTkButton(
                self.buttons_frame,
                text="⏮",
                width=60,
                font=ctk.CTkFont(size=20),
                command=self.previous_track
            )
        self.buttons_wrap.add(self.prev_button, padx=5)
        CreateToolTip(self.prev_button, "Previous: go back to the previous track")

        # Use image if available, otherwise use text
        if self.play_image:
            self.play_button = ctk.CTkButton(
                self.buttons_frame,
                text="",
                image=self.play_image,
                width=80,
                height=50,
                command=self.toggle_play
            )
        else:
            self.play_button = ctk.CTkButton(
                self.buttons_frame,
                text="▶",
                width=80,
                height=50,
                font=ctk.CTkFont(size=24),
                command=self.toggle_play
            )
        self.buttons_wrap.add(self.play_button, padx=5)
        CreateToolTip(self.play_button, "Play/Pause: start or pause the current track")

        # Use image if available, otherwise use text
        if self.stop_image:
            self.stop_button = ctk.CTkButton(
                self.buttons_frame,
                text="",
                image=self.stop_image,
                width=60,
                font=ctk.CTkFont(size=20),
                command=self.stop
            )
        else:
            self.stop_button = ctk.CTkButton(
                self.buttons_frame,
                text="⏹",
                width=60,
                font=ctk.CTkFont(size=20),
                command=self.stop
            )
        self.buttons_wrap.add(self.stop_button, padx=5)
        CreateToolTip(self.stop_button, "Stop: stop playback and reset to the start of the track")

        # Next button with image
        if self.fast_forward_image:
            self.next_button = ctk.CTkButton(
                self.buttons_frame,
                text="",
                image=self.fast_forward_image,
                width=60,
                command=self.next_track
            )
        else:
            self.next_button = ctk.CTkButton(
                self.buttons_frame,
                text="⏭",
                width=60,
                font=ctk.CTkFont(size=20),
                command=self.next_track
            )
        self.buttons_wrap.add(self.next_button, padx=5)
        CreateToolTip(self.next_button, "Next: skip to the next track")

        # Repeat button with image
        if self.repeat_image:
            self.repeat_button = ctk.CTkButton(
                self.buttons_frame,
                text="",
                image=self.repeat_image,
                width=60,
                command=self.toggle_repeat
            )
        else:
            self.repeat_button = ctk.CTkButton(
                self.buttons_frame,
                text="🔁",
                width=60,
                font=ctk.CTkFont(size=20),
                command=self.toggle_repeat
            )
        self.buttons_wrap.add(self.repeat_button, padx=5)
        CreateToolTip(self.repeat_button, "Repeat: replay the current track when it ends")

        # Volume control with better visibility
        self.volume_wrap = WrapFrame(self.controls_frame, on_change=lambda: self.schedule_playlist_fit())
        self.volume_wrap.pack(fill="x", pady=10)
        self.volume_frame = self.volume_wrap.inner

        # Use image if available, otherwise use text
        if self.volume_image:
            self.volume_label = ctk.CTkLabel(
                self.volume_frame,
                text=" Volume",
                image=self.volume_image,
                compound="left",
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#1f6aa5"
            )
        else:
            self.volume_label = ctk.CTkLabel(
                self.volume_frame,
                text="🔊 Volume",
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#1f6aa5"
            )
        self.volume_wrap.add(self.volume_label, padx=5)

        self.volume_slider = ctk.CTkSlider(
            self.volume_frame,
            from_=0,
            to=1,
            width=200,
            command=self.change_volume
        )
        self.volume_wrap.add(self.volume_slider, padx=5)
        self.volume_slider.set(self.volume)

        self.volume_value_label = ctk.CTkLabel(
            self.volume_frame,
            text=f"{int(self.volume * 100)}%",
            width=40,
            font=ctk.CTkFont(size=12, weight="bold")
        )
        self.volume_wrap.add(self.volume_value_label, padx=5)

        self.speed_button = ctk.CTkButton(
            self.volume_frame, text="Playback speed: Normal", width=190, height=28,
            command=lambda: self.toggle_speed_panel(self, self.speed_button))
        self.volume_wrap.add(self.speed_button, padx=15)
        CreateToolTip(self.speed_button, "Playback speed: play slower or faster, without changing the pitch")

        # Visualization mode selector
        self.viz_mode_wrap = WrapFrame(self.controls_frame, on_change=lambda: self.schedule_playlist_fit())
        self.viz_mode_wrap.pack(fill="x", pady=5)
        self.viz_mode_frame = self.viz_mode_wrap.inner

        self.viz_mode_wrap.add(ctk.CTkLabel(
            self.viz_mode_frame,
            text="Visualization:",
            font=ctk.CTkFont(size=12)
        ), padx=5, pady=2)

        self.viz_mode_var = ctk.StringVar(value=viz_label(self.visualization_mode))
        self.viz_mode_menu = ctk.CTkOptionMenu(
            self.viz_mode_frame,
            values=VIZ_LABELS,
            variable=self.viz_mode_var,
            command=lambda label: self.change_viz_mode(viz_key(label))
        )
        self.viz_mode_wrap.add(self.viz_mode_menu, padx=5, pady=2)

        # Show/Hide Lyrics button with image
        if self.sheet_of_paper_image:
            self.lyrics_toggle_button = ctk.CTkButton(
                self.viz_mode_frame,
                text=" Show Lyrics",
                image=self.sheet_of_paper_image,
                compound="left",
                command=self.toggle_lyrics,
                width=140
            )
        else:
            self.lyrics_toggle_button = ctk.CTkButton(
                self.viz_mode_frame,
                text="📜 Show Lyrics",
                command=self.toggle_lyrics,
                width=120
            )
        self.viz_mode_wrap.add(self.lyrics_toggle_button, padx=10, pady=2)
        CreateToolTip(self.lyrics_toggle_button, "Show or hide the lyrics panel for the current track")

        # Full-screen visualization button
        self.viz_fullscreen_button = ctk.CTkButton(
            self.viz_mode_frame,
            text="⛶ Full Screen",
            command=self.enter_viz_fullscreen,
            width=120
        )
        self.viz_mode_wrap.add(self.viz_fullscreen_button, padx=(0, 10), pady=2)
        CreateToolTip(self.viz_fullscreen_button, "Expand the visualization to the whole screen (Esc to exit)")

        # Enlarge / restore the visualization (or video) inside the window
        expand_icon = self.ctk_icon("expand")
        self.viz_expand_button = ctk.CTkButton(
            self.viz_mode_frame,
            text=" Enlarge" if expand_icon else "Enlarge",
            image=expand_icon,
            compound="left",
            command=self.toggle_viz_expanded,
            width=110
        )
        self.viz_mode_wrap.add(self.viz_expand_button, padx=(0, 10), pady=2)
        CreateToolTip(self.viz_expand_button, "Make the visualization / video area taller; click again to restore the original size")

        # Playlist section
        self.playlist_frame = ctk.CTkFrame(self.player_content_frame, fg_color=self.tabview_fg_color)
        self.playlist_frame.grid(row=2, column=0, padx=10, pady=(5, 10), sticky="nsew")

        # Playlist header with icon and search
        self.playlist_header_wrap = WrapFrame(self.playlist_frame, on_change=lambda: self.schedule_playlist_fit())
        self.playlist_header_wrap.pack(fill="x", padx=5, pady=(5, 0))
        self.playlist_header = self.playlist_header_wrap.inner

        # Add playlist icon/label on the left
        if self.playlist_image:
            self.playlist_icon_label = ctk.CTkLabel(
                self.playlist_header,
                text=" Playlist",
                image=self.playlist_image,
                compound="left",
                font=ctk.CTkFont(size=14, weight="bold")
            )
        else:
            self.playlist_icon_label = ctk.CTkLabel(
                self.playlist_header,
                text="📋 Playlist",
                font=ctk.CTkFont(size=14, weight="bold")
            )
        self.playlist_header_wrap.add(self.playlist_icon_label, padx=10, pady=2)

        # Search section on the right
        self.search_frame = ctk.CTkFrame(self.playlist_header, fg_color="transparent")
        self.playlist_header_wrap.add(self.search_frame, padx=5, pady=2)

        self.search_entry = ctk.CTkEntry(
            self.search_frame,
            placeholder_text="Search songs...",
            width=160
        )
        self.search_entry.pack(side="left", padx=5)
        self.search_entry.bind("<KeyRelease>", self.on_search_change)

        # Clear button with image
        if self.clear_text_image:
            self.search_clear_button = ctk.CTkButton(
                self.search_frame,
                text=" Clear",
                image=self.clear_text_image,
                compound="left",
                width=80,
                command=self.clear_search
            )
        else:
            self.search_clear_button = ctk.CTkButton(
                self.search_frame,
                text="Clear",
                width=60,
                command=self.clear_search
            )
        self.search_clear_button.pack(side="left", padx=5)
        CreateToolTip(self.search_clear_button, "Clear the search filter and show all songs")

        # Playlist buttons
        self.playlist_buttons_wrap = WrapFrame(self.playlist_frame, on_change=lambda: self.schedule_playlist_fit())
        self.playlist_buttons_wrap.pack(fill="x", padx=5, pady=5)
        self.playlist_buttons = self.playlist_buttons_wrap.inner

        # Add Files button with image
        if self.add_file_image:
            self.add_files_button = ctk.CTkButton(
                self.playlist_buttons,
                text=" Add Files",
                image=self.add_file_image,
                compound="left",
                command=self.add_files
            )
        else:
            self.add_files_button = ctk.CTkButton(
                self.playlist_buttons,
                text="➕ Add Files",
                command=self.add_files
            )
        self.playlist_buttons_wrap.add(self.add_files_button, padx=5, pady=2)
        CreateToolTip(self.add_files_button, "Add one or more music files to the playlist")

        # Add Folder button with image
        if self.add_folder_image:
            self.add_folder_button = ctk.CTkButton(
                self.playlist_buttons,
                text=" Add Folder",
                image=self.add_folder_image,
                compound="left",
                command=self.add_folder
            )
        else:
            self.add_folder_button = ctk.CTkButton(
                self.playlist_buttons,
                text="📁 Add Folder",
                command=self.add_folder
            )
        self.playlist_buttons_wrap.add(self.add_folder_button, padx=5, pady=2)
        CreateToolTip(self.add_folder_button, "Add every music file found in a folder (including subfolders) to the playlist")

        # Remove button with image
        if self.minus_image:
            self.remove_button = ctk.CTkButton(
                self.playlist_buttons,
                text=" Remove Selected",
                image=self.minus_image,
                compound="left",
                command=self.remove_selected_track
            )
        else:
            self.remove_button = ctk.CTkButton(
                self.playlist_buttons,
                text="➖ Remove Selected",
                command=self.remove_selected_track
            )
        self.playlist_buttons_wrap.add(self.remove_button, padx=5, pady=2)
        CreateToolTip(self.remove_button, "Remove the selected track from the playlist")

        # Clear button with image
        if self.clear_image:
            self.clear_button = ctk.CTkButton(
                self.playlist_buttons,
                text=" Clear All",
                image=self.clear_image,
                compound="left",
                command=self.clear_playlist
            )
        else:
            self.clear_button = ctk.CTkButton(
                self.playlist_buttons,
                text="🗑 Clear All",
                command=self.clear_playlist
            )
        self.playlist_buttons_wrap.add(self.clear_button, padx=5, pady=2)
        CreateToolTip(self.clear_button, "Remove every track from the playlist")

        # Help text (will be updated after DnD setup)
        self.help_label = ctk.CTkLabel(
            self.playlist_buttons,
            text="Tip: Up/Down to navigate, Enter to play, Ctrl+click or Ctrl+A to select several, Esc to deselect, Delete to remove",
            font=ctk.CTkFont(size=10),
            text_color="#666666"
        )
        self.playlist_buttons_wrap.add(self.help_label, padx=10, pady=2)

        # Playlist listbox (read-only)
        self.playlist_box = ctk.CTkTextbox(self.playlist_frame, height=150)
        self.playlist_box.pack(fill="both", expand=True, padx=5, pady=5)

        # Scroll the playlist itself with the mouse wheel without also scrolling the
        # whole player page underneath it
        def _playlist_wheel(event):
            self.playlist_box._textbox.yview_scroll(int(-event.delta / 120), "units")
            return "break"
        self.playlist_box._textbox.bind("<MouseWheel>", _playlist_wheel)

        self.playlist_box.bind("<Button-1>", self.playlist_single_click)  # Ctrl+click / Shift+click too
        self.playlist_box.bind("<Double-Button-1>", self.playlist_double_click)
        self.playlist_box.bind("<Button-3>", self.show_playlist_menu)      # right-click menu
        self.playlist_box.bind("<Alt-r>", self.show_playlist_menu)         # (and the keyboard way: Alt+R / Alt+r,
        self.playlist_box.bind("<Alt-R>", self.show_playlist_menu)         #  Shift+F10 clashes with Windows)
        self.playlist_box.bind("<App>", self.show_playlist_menu)

        # Bind navigation keys directly to playlist box
        self.playlist_box.bind("<Up>", self.on_up_key)
        self.playlist_box.bind("<Down>", self.on_down_key)
        self.playlist_box.bind("<Return>", self.on_enter_key)
        self.playlist_box.bind("<Delete>", self.on_delete_key)
        self.playlist_box.bind("<space>", lambda e: (self.on_space_key(e), "break")[1])   # play / pause, no space typed
        # Ctrl+A selects every song (on the playlist, or anywhere that isn't a text field)
        self.playlist_box.bind("<Control-a>", self.on_select_all_key)
        self.playlist_box.bind("<Control-A>", self.on_select_all_key)
        self.bind("<Control-a>", self.on_select_all_key)
        self.bind("<Control-A>", self.on_select_all_key)
        # Esc deselects the selected songs
        self.playlist_box.bind("<Escape>", self.on_escape_key)
        self.bind("<Escape>", self.on_escape_key)

        # Make read-only but allow navigation keys
        def on_key_press(e):
            if e.keysym in ["Up", "Down", "Return", "Delete", "Escape"] or (e.state & 0x4 and e.keysym.lower() == "a"):
                return  # Allow these keys (and Ctrl+A)
            if e.state & 0x20000:
                return  # Alt+key (Windows' Alt bit): let Alt+I / Alt+i reach the application-wide Help shortcut
            return "break"  # Block all other keys

        self.playlist_box.bind("<Key>", on_key_press)

        # Drag-and-drop disabled due to compatibility issues with Python 3.13
        # Use "Add Files" and "Add Folder" buttons instead
        self.dnd_enabled = False

        # Setup lyrics panel (hidden by default)
        self.setup_lyrics_panel()

    def setup_lyrics_panel(self):
        """Setup the lyrics display panel"""
        self.lyrics_panel = ctk.CTkFrame(self.tab_player, fg_color="#1a1a1a")
        # Panel will be shown/hidden via grid

        # Lyrics header with fetch button
        header_frame = ctk.CTkFrame(self.lyrics_panel, fg_color="transparent")
        header_frame.pack(fill="x", pady=(10, 5))

        lyrics_header = ctk.CTkLabel(
            header_frame,
            text="📜 Lyrics",
            font=ctk.CTkFont(size=18, weight="bold")
        )
        lyrics_header.pack(side="left", padx=10)

        # Close button at the far right: grey until hovered, then red. Hides the lyrics panel.
        self.close_lyrics_button = ctk.CTkButton(
            header_frame,
            text="✕",
            width=30,
            height=28,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#3a3a3a",
            hover_color="#d32f2f",
            text_color="#e6e6e6",
            command=self.toggle_lyrics
        )
        self.close_lyrics_button.pack(side="right", padx=(0, 10))
        CreateToolTip(self.close_lyrics_button, "Close the lyrics panel")

        # Fetch lyrics button
        self.fetch_lyrics_button = ctk.CTkButton(
            header_frame,
            text="🌐 Fetch Lyrics",
            width=120,
            command=self.fetch_lyrics_online
        )
        self.fetch_lyrics_button.pack(side="right", padx=(10, 6))
        CreateToolTip(self.fetch_lyrics_button, "Fetch lyrics for the current track from the internet")

        # Scrollable lyrics display with larger base font
        self.lyrics_textbox = ctk.CTkTextbox(
            self.lyrics_panel,
            wrap="word",
            font=ctk.CTkFont(size=15)
        )
        self.lyrics_textbox.pack(fill="both", expand=True, padx=10, pady=10)
        self.lyrics_textbox.configure(state="disabled")

        # A divider between the player and the lyrics that the user can drag to make the
        # lyrics panel wider or narrower (shown only while the lyrics are open)
        self.lyrics_width = None  # chosen by the user; starts as half the tab on first open
        self.lyrics_sash = ctk.CTkFrame(
            self.tab_player, width=LYRICS_SASH_WIDTH, corner_radius=0,
            fg_color=("#b8b8b8", "#3a3a3a")
        )
        self.lyrics_sash._canvas.configure(cursor="sb_h_double_arrow")
        self.lyrics_sash.bind("<B1-Motion>", self.on_lyrics_sash_drag)
        self.lyrics_sash.bind("<Enter>", lambda e: self.lyrics_sash.configure(fg_color="#1f6aa5"))
        self.lyrics_sash.bind("<Leave>", lambda e: self.lyrics_sash.configure(fg_color=("#b8b8b8", "#3a3a3a")))
        # keep the panel within bounds when the window itself is resized
        self.tab_player.bind("<Configure>", lambda e: self.lyrics_visible and self.set_lyrics_width(self.lyrics_width), add="+")

    def on_lyrics_sash_drag(self, event):
        """Resize the lyrics panel while the divider is dragged"""
        divider_x = event.x_root - self.tab_player.winfo_rootx()
        self.set_lyrics_width(self.tab_player.winfo_width() - divider_x - LYRICS_SASH_WIDTH // 2)

    def set_lyrics_width(self, width):
        """Set the lyrics panel's width (including its right margin), within sensible limits"""
        total = self.tab_player.winfo_width()
        if width is None:
            width = total // 2  # first time: split the tab evenly
        if total > 1:
            width = min(width, total - PLAYER_MIN_WIDTH - LYRICS_SASH_WIDTH)
        self.lyrics_width = max(LYRICS_MIN_WIDTH, int(width))
        self.tab_player.grid_columnconfigure(2, minsize=self.lyrics_width)

    def setup_settings_tab(self):
        """Setup settings tab with scrollable frame"""
        # Create scrollable frame for settings
        self.settings_scroll = ctk.CTkScrollableFrame(
            self.tab_settings,
            fg_color=self.tabview_fg_color
        )
        self.settings_scroll.pack(fill="both", expand=True, padx=10, pady=10)

        # Title
        title = ctk.CTkLabel(
            self.settings_scroll,
            text="Settings",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        title.pack(pady=20)

        # Appearance mode
        appearance_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        appearance_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(appearance_frame, text="Appearance Mode:").pack(side="left", padx=10, pady=10)

        self.appearance_var = ctk.StringVar(value=self.appearance_mode_setting)
        appearance_menu = ctk.CTkOptionMenu(
            appearance_frame,
            values=["Dark", "Light", "System"],
            variable=self.appearance_var,
            command=self.change_appearance
        )
        appearance_menu.pack(side="right", padx=10, pady=10)

        # Default visualization
        viz_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        viz_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(viz_frame, text="Default Visualization:").pack(side="left", padx=10, pady=10)

        self.default_viz_var = ctk.StringVar(value=viz_label(self.visualization_mode))
        viz_menu = ctk.CTkOptionMenu(
            viz_frame,
            values=VIZ_LABELS,
            variable=self.default_viz_var
        )
        viz_menu.pack(side="right", padx=10, pady=10)

        # How the app window opens
        startup_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        startup_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(startup_frame, text="Open the app:").pack(side="left", padx=10, pady=10)

        self.startup_window_var = ctk.StringVar(value=self.startup_window_state)
        startup_menu = ctk.CTkOptionMenu(
            startup_frame,
            values=list(STARTUP_WINDOW_STATES),
            variable=self.startup_window_var
        )
        startup_menu.pack(side="right", padx=10, pady=10)

        # Auto-advance
        auto_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        auto_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(auto_frame, text="Auto-advance to next track:").pack(side="left", padx=10, pady=10)

        self.auto_advance_var = ctk.BooleanVar(value=self.auto_advance)
        auto_switch = ctk.CTkSwitch(auto_frame, text="", variable=self.auto_advance_var)
        auto_switch.pack(side="right", padx=10, pady=10)

        # Shuffle mode
        shuffle_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        shuffle_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(shuffle_frame, text="Shuffle mode:").pack(side="left", padx=10, pady=10)

        self.shuffle_var = ctk.BooleanVar(value=self.shuffle_enabled)
        shuffle_switch = ctk.CTkSwitch(
            shuffle_frame,
            text="",
            variable=self.shuffle_var,
            command=self.on_shuffle_switch_toggle
        )
        shuffle_switch.pack(side="right", padx=10, pady=10)

        # Repeat mode
        repeat_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        repeat_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(repeat_frame, text="Repeat current track:").pack(side="left", padx=10, pady=10)

        self.repeat_var = ctk.BooleanVar(value=self.repeat_enabled)
        repeat_switch = ctk.CTkSwitch(
            repeat_frame,
            text="",
            variable=self.repeat_var,
            command=self.on_repeat_switch_toggle
        )
        repeat_switch.pack(side="right", padx=10, pady=10)

        # Auto-load playlist
        autoload_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        autoload_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(autoload_frame, text="Auto-load playlist on startup:").pack(side="left", padx=10, pady=10)

        self.autoload_var = ctk.BooleanVar(value=self.auto_load_playlist)
        autoload_switch = ctk.CTkSwitch(autoload_frame, text="", variable=self.autoload_var)
        autoload_switch.pack(side="right", padx=10, pady=10)

        # Check for updates at start-up (the button on the About tab works either way)
        updates_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        updates_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(updates_frame, text="Check for updates on startup:").pack(side="left", padx=10, pady=10)

        self.check_updates_var = ctk.BooleanVar(value=self.check_updates_on_startup)
        updates_switch = ctk.CTkSwitch(updates_frame, text="", variable=self.check_updates_var)
        updates_switch.pack(side="right", padx=10, pady=10)

        # File Locations Section
        location_section_label = ctk.CTkLabel(
            self.settings_scroll,
            text="File Locations",
            font=ctk.CTkFont(size=16, weight="bold")
        )
        location_section_label.pack(pady=(20, 10))

        # Save directory selection
        dir_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        dir_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(
            dir_frame,
            text="Save directory for settings and playlist:",
            font=ctk.CTkFont(size=11)
        ).pack(anchor="w", padx=10, pady=(10, 5))

        dir_select_frame = ctk.CTkFrame(dir_frame, fg_color="transparent")
        dir_select_frame.pack(fill="x", padx=10, pady=(0, 10))

        self.config_dir_entry = ctk.CTkEntry(
            dir_select_frame,
            placeholder_text="Directory path"
        )
        self.config_dir_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.config_dir_entry.insert(0, self.config_dir)

        browse_btn = ctk.CTkButton(
            dir_select_frame,
            text="📁 Browse",
            width=100,
            command=self.browse_config_dir
        )
        browse_btn.pack(side="left")

        reset_dir_btn = ctk.CTkButton(
            dir_select_frame,
            text="↺ Reset to Default",
            width=120,
            command=self.reset_to_default_dir
        )
        reset_dir_btn.pack(side="left", padx=(5, 0))

        # Audio Extractor output folder
        extract_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        extract_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(
            extract_frame,
            text="Audio Extractor (Tools tab) saves extracted audio in:",
            font=ctk.CTkFont(size=11)
        ).pack(anchor="w", padx=10, pady=(10, 5))

        extract_select_frame = ctk.CTkFrame(extract_frame, fg_color="transparent")
        extract_select_frame.pack(fill="x", padx=10, pady=(0, 10))

        self.extractor_dir_entry = ctk.CTkEntry(extract_select_frame, placeholder_text="Directory path")
        self.extractor_dir_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.extractor_dir_entry.insert(0, self.get_extractor_output_dir())

        ctk.CTkButton(
            extract_select_frame, text="📁 Browse", width=100, command=self.browse_extractor_dir
        ).pack(side="left")
        ctk.CTkButton(
            extract_select_frame, text="↺ Reset to Default", width=120, command=self.reset_extractor_dir
        ).pack(side="left", padx=(5, 0))

        # Show current file locations
        location_info_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        location_info_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(
            location_info_frame,
            text="Current file locations:",
            font=ctk.CTkFont(size=11, weight="bold")
        ).pack(anchor="w", padx=10, pady=(10, 5))

        self.location_display = ctk.CTkTextbox(location_info_frame, height=130)
        self.location_display.pack(fill="x", padx=10, pady=(0, 10))
        self.update_location_display()
        self.location_display.configure(state="disabled")

        # Playlist Management Section
        playlist_label = ctk.CTkLabel(
            self.settings_scroll,
            text="Playlist Management",
            font=ctk.CTkFont(size=16, weight="bold")
        )
        playlist_label.pack(pady=(20, 10))

        # Playlist buttons
        playlist_btn_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        playlist_btn_frame.pack(pady=10)  # not stretched - keeps buttons compact and centered

        save_playlist_btn = ctk.CTkButton(
            playlist_btn_frame,
            text="💾 Save Playlist Now",
            width=180,
            command=self.save_playlist_to_file
        )
        save_playlist_btn.pack(side="left", padx=5)

        load_playlist_btn = ctk.CTkButton(
            playlist_btn_frame,
            text="📂 Reload Playlist",
            width=180,
            command=self.load_playlist_from_file
        )
        load_playlist_btn.pack(side="left", padx=5)

        clear_saved_btn = ctk.CTkButton(
            playlist_btn_frame,
            text="🗑 Clear Saved Playlist",
            width=180,
            command=self.clear_saved_playlist,
            fg_color="#d32f2f",
            hover_color="#b71c1c"
        )
        clear_saved_btn.pack(side="left", padx=5)

        # Keyboard shortcuts: what each one does and where it works
        ctk.CTkLabel(
            self.settings_scroll,
            text="Keyboard Shortcuts",
            font=ctk.CTkFont(size=16, weight="bold")
        ).pack(pady=(20, 10))
        self.build_shortcuts_table(self.settings_scroll)

        # Apply button
        button_frame = ctk.CTkFrame(self.settings_scroll, fg_color=self.tabview_fg_color)
        button_frame.pack(pady=20)

        apply_btn = ctk.CTkButton(
            button_frame,
            text="✅ Apply Settings",
            command=self.apply_settings,
            width=180
        )
        apply_btn.pack(padx=5)

    # (keys, what it does, where it works) - shown in Settings and described in documentation/player.html
    SHORTCUTS = [
        ("Space", "Play / Pause", "Every tab, except while typing in a text box"),
        ("Up / Down", "Move the selection in the playlist", "Player tab (also from the search box)"),
        ("Enter", "Play / Pause the selected song", "Player tab (also from the search box)"),
        ("Double-click", "Play the song", "Playlist"),
        ("Ctrl+Click / Shift+Click", "Add a song to the selection / select a range", "Playlist"),
        ("Ctrl+A", "Select all songs", "Player tab, except in a text box (there it selects the text)"),
        ("Esc", "Deselect the selected songs", "Player tab, except while typing in a text box"),
        ("Delete", "Remove the selected songs from the playlist", "Player tab, except while typing in a text box"),
        ("Alt+R (or Alt+r) / Menu key", "Open the playlist right-click menu", "Playlist"),
        ("Double-click / Right-click", "Open Full Screen / show a menu: Full Screen, Enlarge, Restore original size, "
         "Copy image to clipboard, Save Image As...", "Visualization or video area"),
        ("Esc / Double-click", "Leave Full Screen", "Full Screen visualization or video"),
        ("Space / Left / Right / Up / Down", "Play / Pause, jump back or forward 5 seconds, volume up or down",
         "Full Screen visualization or video"),
        ("Move the mouse", "Show the playback controls again (they hide after 3 seconds without movement)",
         "Full Screen visualization or video"),
        ("Alt+I (or Alt+i)", "Open the documentation page for the tab you are on", "Every tab, from anywhere in the window"),
    ]

    def build_shortcuts_table(self, parent):
        """A card listing SHORTCUTS: the keys, what they do and where they work"""
        card = ctk.CTkFrame(parent, fg_color=self.tabview_fg_color)
        card.pack(fill="x", padx=20, pady=10)
        card.grid_columnconfigure(0, weight=0)
        card.grid_columnconfigure(1, weight=1, uniform="sc")
        card.grid_columnconfigure(2, weight=1, uniform="sc")
        wrapped = []
        head_font = ctk.CTkFont(size=12, weight="bold")
        for col, text in enumerate(("Shortcut", "What it does", "Where it works")):
            ctk.CTkLabel(card, text=text, font=head_font, anchor="w", text_color=("#1f6aa5", "#6fb3e8")).grid(
                row=0, column=col, sticky="w", padx=10, pady=(10, 4))
        for row, (keys, action, where) in enumerate(self.SHORTCUTS, start=1):
            ctk.CTkLabel(card, text=keys, font=head_font, anchor="w", justify="left").grid(
                row=row, column=0, sticky="nw", padx=10, pady=3)
            for col, text in ((1, action), (2, where)):
                label = ctk.CTkLabel(card, text=text, anchor="w", justify="left", font=ctk.CTkFont(size=12))
                label.grid(row=row, column=col, sticky="nw", padx=10, pady=3)
                wrapped.append(label)

        def rewrap(event=None):
            # The two text columns share what the key column leaves, so long text wraps instead of being cut
            keys_width = max((w.winfo_reqwidth() for w in card.grid_slaves(column=0)), default=0)
            width = max(120, (card.winfo_width() - keys_width - 3 * 20) // 2)
            for label in wrapped:
                label.configure(wraplength=width)
        card.bind("<Configure>", rewrap, add="+")

    def setup_info_tab(self):
        """Setup information tab"""
        # Title
        title = ctk.CTkLabel(
            self.tab_info,
            text="Current Track Information",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        title.pack(pady=20)

        # Info display: a card with a small table per topic (rebuilt by update_info_display)
        self.info_container = ctk.CTkScrollableFrame(self.tab_info, fg_color=self.tabview_fg_color)  # not "transparent": see tabview_fg_color
        self.info_container.pack(fill="both", expand=True, padx=20, pady=10)
        self.info_container.grid_columnconfigure(0, weight=1)
        self._info_value_labels = []
        self._info_wrap_width = None
        self.info_container.bind("<Configure>", lambda e: self.update_info_wrap(), add="+")

        # Refresh button
        refresh_btn = ctk.CTkButton(
            self.tab_info,
            text="🔄 Refresh Information",
            command=self.update_info_display
        )
        refresh_btn.pack(pady=10)

        self.update_info_display()

    TOOLS = (  # (name, icon file in the images folder, description)
        ("Audio File Converter", "audio_converter.png", "Convert audio files between formats (MP3, WAV, FLAC, M4A, OGG ...)."),
        ("Audio Extractor", "audio_extractor.png", "Extract the audio track from video files."),
        ("Media Downloader", "media_downloader.png", "Save videos or music from web links to watch without internet."),
    )

    def setup_tools_tab(self):
        """Setup tools tab: a row of selectable tools and a panel for the chosen one"""
        ctk.CTkLabel(
            self.tab_tools,
            text="Select a tool",
            font=ctk.CTkFont(size=20, weight="bold")
        ).pack(pady=(20, 10))

        cards = ctk.CTkFrame(self.tab_tools, fg_color="transparent")
        cards.pack(pady=10)
        self.tool_buttons = {}
        self.tool_icons = {}
        for name, icon_file, _ in self.TOOLS:
            icon_path = os.path.join(self.images_dir, icon_file)
            try:
                img = Image.open(icon_path)
                self.tool_icons[name] = ctk.CTkImage(light_image=img, dark_image=img, size=(48, 48))
            except Exception as e:
                LOG.warning(f"Error loading tool icon {icon_file}: {e}")
            btn = ctk.CTkButton(
                cards,
                text=name,
                image=self.tool_icons.get(name),
                compound="top",
                font=ctk.CTkFont(size=14, weight="bold"),
                width=200,
                height=112,
                corner_radius=10,
                fg_color=("#e0e0e0", "#2b2b2b"),
                hover_color=("#c8d8ea", "#34506d"),
                text_color=("#1a1a1a", "#e6e6e6"),
                border_width=2,
                border_color=("#b0b0b0", "#444444"),
                command=lambda n=name: self.select_tool(n)
            )
            btn.pack(side="left", padx=12)
            self.tool_buttons[name] = btn

        self.tool_panel = ctk.CTkFrame(self.tab_tools, fg_color="transparent")
        self.tool_panel.pack(fill="both", expand=True, padx=20, pady=(10, 14))
        # Shown for tools that aren't built yet (and before any tool is picked)
        self.tool_placeholder = ctk.CTkFrame(self.tool_panel)
        self.tool_placeholder.pack(fill="both", expand=True)
        self.tool_title = ctk.CTkLabel(self.tool_placeholder, text="", font=ctk.CTkFont(size=18, weight="bold"))
        self.tool_title.pack(pady=(30, 8))
        self.tool_desc = ctk.CTkLabel(self.tool_placeholder, text="Pick a tool above.", font=ctk.CTkFont(size=12),
                                      wraplength=600, justify="center")
        self.tool_desc.pack(pady=4)
        self.extractor_panel = None   # built the first time Audio Extractor is picked
        self.converter_panel = None   # built the first time Audio File Converter is picked
        self.downloader_panel = None  # built the first time Media Downloader is picked
        self.selected_tool = None

    def select_tool(self, name):
        """Highlight the chosen tool and show its panel (the tools themselves aren't built yet)"""
        LOG.info(f"Tool selected: {name}")
        self.selected_tool = name
        for n, btn in self.tool_buttons.items():
            if n == name:
                btn.configure(border_color=("#1f6aa5", "#5aa9e6"))
            else:
                btn.configure(border_color=("#b0b0b0", "#444444"))
        if name in ("Audio Extractor", "Audio File Converter", "Media Downloader"):
            self.tool_placeholder.pack_forget()
            if name == "Audio Extractor":
                if self.extractor_panel is None:
                    self.extractor_panel = audio_extractor.AudioExtractorPanel(self.tool_panel, self)
                panel = self.extractor_panel
            elif name == "Audio File Converter":
                if self.converter_panel is None:
                    self.converter_panel = audio_converter.AudioConverterPanel(self.tool_panel, self)
                panel = self.converter_panel
            else:
                if self.downloader_panel is None:
                    self.downloader_panel = media_downloader.MediaDownloaderPanel(self.tool_panel, self)
                panel = self.downloader_panel
            for other in (self.extractor_panel, self.converter_panel, self.downloader_panel):
                if other is not None and other is not panel:
                    other.pack_forget()      # keeps its list and any running job
            panel.refresh_output_label()
            panel.pack(fill="both", expand=True)
        else:
            for panel in (self.extractor_panel, self.converter_panel, self.downloader_panel):
                if panel is not None:
                    panel.pack_forget()
            desc = next(d for n, _, d in self.TOOLS if n == name)
            self.tool_title.configure(text=name)
            self.tool_desc.configure(text=f"{desc}\n\nComing soon.")
            self.tool_placeholder.pack(fill="both", expand=True)

    # ---------------------------------------------------------------- About tab
    # Colours as (light mode, dark mode), so CustomTkinter restyles the page by itself
    ABOUT_CARD = ("#f4f5f7", "#2f3335")
    ABOUT_BORDER = ("#d3d6da", "#43494c")
    ABOUT_CHIP = ("#e2e8ef", "#3b4145")
    ABOUT_MUTED = ("#5c6670", "#9aa7b2")
    ABOUT_ACCENT = ("#1f6aa5", "#5aa9e6")

    ABOUT_CARDS = (  # (icon in the images folder, title, text lines, chips)
        ("play.png", "Playback",
         ("Play, pause, stop, previous, next, shuffle, repeat and volume",
          "Playback speed from 0.25x to 3x, without changing the pitch",
          "Click or drag the progress bar to jump anywhere in a song",
          "Video files play in the player, with Full Screen",
          "Open songs from Windows with Open with Sonara.exe"), ()),
        ("playlist.png", "Playlist",
         ("Add single files or whole folders",
          "Search while you type and select several tracks at once",
          "Rename a song: the file on disk and the playlist entry",
          "Saved and loaded automatically"), ()),
        ("wave.ico", "Visualizations",
         ("Ten live views, shown beside the music or in Full Screen",
          "Copy the picture to the clipboard or save it as an image"), tuple(VIZ_LABELS)),
        ("tools.png", "Tools",
         ("Audio File Converter: convert files or whole folders",
          "Audio Extractor: save the sound of videos and web links",
          "Media Downloader: save videos or music from web links, to play without internet"), ()),
        ("sheet_of_paper.png", "Lyrics",
         ("Shown from an .lrc file in the lyrics folder",
          "Or found online with Fetch Lyrics"), ()),
        ("settings.png", "Make it yours",
         ("Dark, Light or System theme",
          "Auto-advance, shuffle and repeat",
          "Start the window Normal, Maximized or Minimized",
          "Playlist backup and restore"), ()),
        ("help_color.png", "Help and logs",
         ("The ? button or Alt+I opens the page for the tab you are on",
          "A log file per month is written to the logs folder",
          "Reporting a problem? Attach the log file shown in Settings"), ()),
    )
    ABOUT_SHORTCUTS = (("Space", "Play / pause"), ("↑  ↓", "Move in the playlist"), ("Enter", "Play the selected track"),
                       ("Ctrl + A", "Select all tracks"), ("Delete", "Remove the selected tracks"),
                       ("Alt + I", "Open the documentation"))
    ABOUT_FORMATS = ("MP3", "WAV", "OGG", "FLAC", "AIFF", "M4A", "AAC", "MP4", "MKV", "AVI", "MOV", "WEBM")

    def about_icon(self, filename, size):
        """CTkImage of a file in the images folder, or None if it can't be loaded"""
        try:
            img = Image.open(os.path.join(self.images_dir, filename)).convert("RGBA")
            return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))
        except Exception as e:
            LOG.warning(f"About tab icon {filename} not loaded: {e}")
            return None

    def about_card(self, parent, **grid):
        card = ctk.CTkFrame(parent, fg_color=self.ABOUT_CARD, border_color=self.ABOUT_BORDER, border_width=1,
                            corner_radius=14)
        if grid:
            card.grid(padx=7, pady=7, sticky="nsew", **grid)
        return card

    def about_chips(self, parent, names, per_row):
        """Small rounded labels, `per_row` of them on a line"""
        box = ctk.CTkFrame(parent, fg_color="transparent")
        for i, name in enumerate(names):
            ctk.CTkLabel(box, text=name, fg_color=self.ABOUT_CHIP, corner_radius=8, height=24,
                         font=ctk.CTkFont(size=11)).grid(row=i // per_row, column=i % per_row, padx=3, pady=3,
                                                          sticky="ew")
        return box

    def setup_about_tab(self):
        """Setup about tab: a header card, then cards that reflow with the window's width"""
        page = ctk.CTkScrollableFrame(self.tab_about, fg_color=self.tabview_fg_color)
        page.pack(fill="both", expand=True, padx=8, pady=(4, 8))

        # Header: icon, name and version, and the two buttons
        hero = self.about_card(page)
        hero.pack(fill="x", padx=7, pady=(4, 7))
        hero.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(hero, text="", image=self.about_icon("wave.ico", 84)).grid(row=0, column=0, padx=(24, 18), pady=22)

        names = ctk.CTkFrame(hero, fg_color="transparent")
        names.grid(row=0, column=1, sticky="w", pady=18)
        title_row = ctk.CTkFrame(names, fg_color="transparent")
        title_row.pack(anchor="w")
        ctk.CTkLabel(title_row, text="Sonara", font=ctk.CTkFont(size=34, weight="bold"),
                     text_color=self.ABOUT_ACCENT).pack(side="left")
        ctk.CTkLabel(title_row, text=f"Version {APP_VERSION}",fg_color=("#1f6aa5", "#1f6aa5"), text_color="#ffffff",
                     corner_radius=11, height=22, font=ctk.CTkFont(size=11, weight="bold")
                     ).pack(side="left", padx=(12, 0), pady=(8, 0))
        ctk.CTkLabel(names, text="Music and video player with live visualizations",
                     font=ctk.CTkFont(size=14)).pack(anchor="w")
        ctk.CTkLabel(names, text="Built by Marian Platonov with CustomTkinter and Pygame",
                     font=ctk.CTkFont(size=12), text_color=self.ABOUT_MUTED).pack(anchor="w")

        actions = ctk.CTkFrame(hero, fg_color="transparent")
        actions.grid(row=0, column=2, padx=(8, 24))
        ctk.CTkButton(actions, text=" Documentation", image=self.help_image, compound="left", width=170, height=34,
                      corner_radius=10, command=lambda: self.open_help("home.html")).pack(pady=(0, 8))
        ctk.CTkButton(actions, text="What's new", width=170, height=34, corner_radius=10, fg_color="transparent",
                      border_width=1, border_color=self.ABOUT_ACCENT, text_color=self.ABOUT_ACCENT,
                      hover_color=self.ABOUT_CHIP, command=lambda: self.open_help("release_notes.html")).pack()
        check_button = ctk.CTkButton(actions, text="Check for updates", width=170, height=34, corner_radius=10,
                                     fg_color="transparent", border_width=1, border_color=self.ABOUT_ACCENT,
                                     text_color=self.ABOUT_ACCENT, hover_color=self.ABOUT_CHIP)
        check_button.pack(pady=(8, 0))
        # The result of a check is a line across the bottom of the card, hidden until there is one
        self.update_row = update_checker.UpdateRow(hero, self, check_button, APP_VERSION)
        self.update_row.grid(row=1, column=0, columnspan=3, sticky="ew", padx=24, pady=(0, 16))
        self.update_row.grid_remove()
        check_button.configure(command=self.update_row.check)

        # Feature cards
        grid = ctk.CTkFrame(page, fg_color=self.tabview_fg_color)
        grid.pack(fill="x")
        cards, texts = [], []

        def heading(card, icon, title):
            ctk.CTkLabel(card, text=f"  {title}", image=self.about_icon(icon, 28), compound="left",
                         font=ctk.CTkFont(size=16, weight="bold")).pack(anchor="w", padx=16, pady=(14, 8))

        for icon, title, lines, chips in self.ABOUT_CARDS:
            card = self.about_card(grid)
            cards.append(card)
            heading(card, icon, title)
            for line in lines:
                label = ctk.CTkLabel(card, text=line, justify="left", anchor="w", font=ctk.CTkFont(size=12))
                label.pack(anchor="w", fill="x", padx=18, pady=3)
                texts.append(label)
            if chips:
                self.about_chips(card, chips, 5).pack(anchor="w", padx=15, pady=(8, 0))
            ctk.CTkFrame(card, fg_color="transparent", height=10).pack(pady=(0, 3))

        card = self.about_card(grid)
        cards.append(card)
        heading(card, "information.png", "Keyboard shortcuts")
        keys = ctk.CTkFrame(card, fg_color="transparent")
        keys.pack(anchor="w", padx=18, pady=(0, 14))
        for row, (key, what) in enumerate(self.ABOUT_SHORTCUTS):
            ctk.CTkLabel(keys, text=key, width=76, height=24, corner_radius=6, fg_color=self.ABOUT_CHIP,
                         font=ctk.CTkFont(family="Consolas", size=12, weight="bold")).grid(row=row, column=0, pady=2)
            ctk.CTkLabel(keys, text=what, font=ctk.CTkFont(size=12)).grid(row=row, column=1, sticky="w", padx=10)

        formats = self.about_card(page)
        formats.pack(fill="x", padx=7, pady=7)
        ctk.CTkLabel(formats, text="Plays", font=ctk.CTkFont(size=13, weight="bold")).pack(side="left", padx=(18, 12),
                                                                                           pady=12)
        self.about_chips(formats, self.ABOUT_FORMATS, len(self.ABOUT_FORMATS)).pack(side="left", pady=8)
        ctk.CTkLabel(page, text="© 2026 Marian Platonov  ·  MIT License", font=ctk.CTkFont(size=11),
                     text_color=self.ABOUT_MUTED).pack(pady=(6, 8))

        layout = {"columns": 0, "wrap": 0}

        def arrange(event):
            width = page._reverse_widget_scaling(event.width)       # widget sizes below are unscaled
            columns = 3 if width >= 1300 else 2 if width >= 840 else 1
            if columns != layout["columns"]:
                layout["columns"] = columns
                for c in range(3):
                    grid.grid_columnconfigure(c, weight=1 if c < columns else 0,
                                              uniform="about" if c < columns else "")
                for i, card in enumerate(cards):
                    card.grid(row=i // columns, column=i % columns, padx=7, pady=7, sticky="nsew")
            wrap = max(200, int((width - 40) / columns) - 60)
            if abs(wrap - layout["wrap"]) > 8:
                layout["wrap"] = wrap
                for label in texts:
                    label.configure(wraplength=wrap)

        self.tab_about.bind("<Configure>", arrange, add="+")

    def update_info_wrap(self):
        """Wrap long values (like folder paths) to the width the table has"""
        width = max(200, self.info_container.winfo_width() - 260)
        if width != self._info_wrap_width:
            self._info_wrap_width = width
            for label in self._info_value_labels:
                label.configure(wraplength=width)

    def build_info_card(self, row, title, icon, rows):
        """One card: a heading and a two-column table of (name, value[, colour]) rows"""
        # 12 px rounded card. Its heading and its last row sit inside the 1 px border, so their outer corners
        # are 11 px: concentric with the card's (equal radii leave a sliver of card colour at the edge)
        card = ctk.CTkFrame(self.info_container, corner_radius=0, fg_color=("#f2f2f2", "#262626"),
                            border_width=1, border_color=("#d5d5d5", "#3a3a3a"))
        card.grid(row=row, column=0, sticky="ew", padx=4, pady=(0, 14))
        card.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(card, corner_radius=0, fg_color=("#1f6aa5", "#1f6aa5"), height=40)
        header.grid(row=0, column=0, sticky="ew", padx=1, pady=(1, 0))
        # only the top corners are round: a plain strip squares off the bottom ones (made before the label, so behind it)
        ctk.CTkFrame(header, corner_radius=0, fg_color=("#1f6aa5", "#1f6aa5"), height=11, width=10
                     ).place(relx=0, rely=1.0, anchor="sw", relwidth=1.0)
        ctk.CTkLabel(header, text=f"{icon}  {title}", text_color="white",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(side="left", padx=16, pady=8)

        for i, (name, value, color) in enumerate(rows):
            last = i == len(rows) - 1
            tint = ("#e8eef4", "#2d2d2d") if i % 2 == 0 else "transparent"
            # the last row follows the card's rounded bottom corners
            line = ctk.CTkFrame(card, corner_radius=0 if last else 0, fg_color=tint)
            line.grid(row=i + 1, column=0, sticky="ew", padx=1, pady=(0, 1))
            line.grid_columnconfigure(1, weight=1)
            if last and tint != "transparent":
                # a plain strip squares off its top corners (made first, so behind the labels)
                ctk.CTkFrame(line, corner_radius=0, fg_color=tint, height=11, width=10
                             ).place(relx=0, rely=0, anchor="nw", relwidth=1.0)
            ctk.CTkLabel(line, text=name, width=130, anchor="w", text_color=("#5a6570", "#9aa5b1"),
                         font=ctk.CTkFont(size=13)).grid(row=0, column=0, sticky="nw", padx=(16, 8), pady=8)
            value_label = ctk.CTkLabel(line, text=value, anchor="w", justify="left",
                                       wraplength=self._info_wrap_width or 400,
                                       text_color=color or ("#1a1a1a", "#f0f0f0"),
                                       font=ctk.CTkFont(size=13, weight="bold"))
            value_label.grid(row=0, column=1, sticky="ew", padx=(8, 16), pady=8)
            self._info_value_labels.append(value_label)

    def update_info_display(self):
        """Update the information display"""
        for child in self.info_container.winfo_children():
            child.destroy()
        self._info_value_labels = []

        if self.current_track_index >= 0 and self.current_track_index < len(self.playlist):
            track_path = self.playlist[self.current_track_index]
            try:
                file_size = os.path.getsize(track_path) / (1024 * 1024)  # MB
            except OSError:
                file_size = 0

            if self.is_playing and not self.is_paused:
                status, status_color = "▶  Playing", "#2e9e4f"
            elif self.is_paused:
                status, status_color = "⏸  Paused", "#e08a00"
            else:
                status, status_color = "⏹  Stopped", ("#7a7a7a", "#a0a0a0")

            rows = [
                ("File Name", os.path.basename(track_path), None),
                ("Location", os.path.dirname(track_path), None),
                ("File Size", f"{file_size:.2f} MB", None),
                ("Duration", self.format_time(self.track_length), None),
            ]
            if track_path.lower().endswith(VIDEO_EXTENSIONS):
                video_text, audio_text = self.describe_video(track_path)
                rows += [("Video", video_text, None), ("Sound", audio_text, None)]
            else:
                rows.append(("Sample Rate", self.describe_sample_rate(track_path), None))
            rows += [("Format", Path(track_path).suffix.upper().lstrip(".")
                      + (" video" if track_path.lower().endswith(VIDEO_EXTENSIONS) else ""), None),
                     ("Status", status, status_color)]
            self.build_info_card(0, "TRACK INFORMATION", "🎵", rows)
            self.build_info_card(1, "PLAYLIST INFORMATION", "📋", [
                ("Total Tracks", str(len(self.playlist)), None),
                ("Current Track", f"{self.current_track_index + 1} of {len(self.playlist)}", None),
                ("Selected Track", (f"{len(self.selected_tracks)} tracks selected" if len(self.selected_tracks) > 1 else
                                   str(self.selected_track_index + 1)) if self.selected_track_index >= 0 else "None", None),
            ])
        else:
            empty = ctk.CTkFrame(self.info_container, corner_radius=12, fg_color=("#f2f2f2", "#262626"),
                                 border_width=1, border_color=("#d5d5d5", "#3a3a3a"))
            empty.grid(row=0, column=0, sticky="ew", padx=4, pady=(40, 0))
            ctk.CTkLabel(empty, text="🎵", font=ctk.CTkFont(size=40)).pack(pady=(24, 4))
            ctk.CTkLabel(empty, text="No track currently loaded",
                         font=ctk.CTkFont(size=16, weight="bold")).pack()
            ctk.CTkLabel(empty, text="Add music files using the Player tab",
                         text_color=("#5a6570", "#9aa5b1")).pack(pady=(4, 24))

        self.update_info_wrap()

    def show_status(self, message, duration=3000, status_type="info"):
        """Show status message in status bar

        Args:
            message: Status message text
            duration: How long to display in milliseconds
            status_type: Type of status - "info" (green), "error" (red), "warning" (orange)
        """
        # Determine color based on status type - (light mode, dark mode) so the
        # text stays readable against the status bar's light background too
        if status_type == "error":
            color = ("#cc0000", "#ff0000")  # Red
        elif status_type == "warning":
            color = ("#b35900", "#ff8800")  # Orange
        else:  # info or default
            color = ("#628F41", "#628F41")  # Green

        self.status_bar.configure(text=message, text_color=color)
        self.update_idletasks()
        # A message too long for the bar scrolls: keep it up for at least one full pass
        duration = max(duration, self.status_bar.scroll_duration_ms() + 1500)
        # The status bar is the user's view of what happened, so keep it in the trace too
        LOG.log({"error": logging.ERROR, "warning": logging.WARNING}.get(status_type, logging.INFO),
                f"Status: {message}")

        # Reset to default after duration
        def reset_status():
            self.status_bar.configure(text="Ready", text_color=("#628F41", "#628F41"))

        # A newer message cancels the older one's timer, so it isn't wiped early
        timer = getattr(self, "_status_reset_timer", None)
        if timer:
            self.after_cancel(timer)
        self._status_reset_timer = self.after(duration, reset_status)

    def toggle_lyrics(self):
        """Toggle lyrics panel visibility"""
        LOG.info(f"Lyrics panel toggled (was visible={self.lyrics_visible})")
        self.lyrics_visible = not self.lyrics_visible

        if self.lyrics_visible:
            # Show the lyrics beside the player: player | draggable divider | lyrics.
            # The width is whatever the user last dragged it to (half the tab at first).
            self.player_content_frame.grid(row=0, column=0, columnspan=1, rowspan=3, sticky="nsew")
            self.lyrics_sash.grid(row=0, column=1, rowspan=3, sticky="ns", pady=10)
            self.lyrics_panel.grid(row=0, column=2, rowspan=3, padx=(0, 10), pady=10, sticky="nsew")
            self.set_lyrics_width(self.lyrics_width)

            # Update button text
            if self.sheet_of_paper_image:
                self.lyrics_toggle_button.configure(text=" Hide Lyrics")
            else:
                self.lyrics_toggle_button.configure(text="📜 Hide Lyrics")

            # Load lyrics for current track
            self.load_lyrics()
            self.show_status("Lyrics panel opened", status_type="info")
        else:
            # Hide the lyrics panel and its divider - the player takes the full width again
            self.lyrics_panel.grid_forget()
            self.lyrics_sash.grid_forget()
            self.tab_player.grid_columnconfigure(2, minsize=0)
            self.player_content_frame.grid(row=0, column=0, columnspan=3, rowspan=3, sticky="nsew")

            # Update button text
            if self.sheet_of_paper_image:
                self.lyrics_toggle_button.configure(text=" Show Lyrics")
            else:
                self.lyrics_toggle_button.configure(text="📜 Show Lyrics")

            self.show_status("Lyrics panel closed", status_type="info")

    def load_lyrics(self):
        """Load lyrics for the current track"""
        LOG.debug(f"Loading lyrics for track index {self.current_track_index}")
        if self.current_track_index < 0 or self.current_track_index >= len(self.playlist):
            self.display_no_lyrics()
            return

        track_path = self.playlist[self.current_track_index]
        track_name = os.path.splitext(os.path.basename(track_path))[0]

        # Look for .lrc file with same name as the song
        lrc_path = os.path.join(self.lyrics_folder, f"{track_name}.lrc")

        if os.path.exists(lrc_path):
            try:
                self.current_lyrics = self.parse_lrc_file(lrc_path)
                self.display_lyrics()
            except Exception as e:
                LOG.error(f"Error loading lyrics: {e}", exc_info=True)
                self.display_no_lyrics(f"Error loading lyrics: {str(e)}")
        else:
            self.display_no_lyrics(f"No lyrics file found.\n\nPlace a file named:\n{track_name}.lrc\n\nin the lyrics folder:\n{self.lyrics_folder}")

    def parse_lrc_file(self, lrc_path):
        """Parse LRC format lyrics file

        LRC format example:
        [00:12.00]First line of lyrics
        [00:17.20]Second line of lyrics
        """
        lyrics = []
        self.current_lyrics_meta = {}  # [ar:artist], [ti:title] ... tags of this file

        with open(lrc_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue

                # Parse timestamp [mm:ss.xx] or [mm:ss]
                if line.startswith('[') and ']' in line:
                    try:
                        timestamp_str = line[1:line.index(']')]
                        text = line[line.index(']')+1:].strip()

                        # Skip metadata tags (e.g., [ti:title], [ar:artist])
                        if ':' in timestamp_str and not timestamp_str[0].isdigit():
                            key, _, value = timestamp_str.partition(':')
                            self.current_lyrics_meta[key.strip().lower()] = value.strip()
                            continue

                        # Parse time
                        parts = timestamp_str.split(':')
                        if len(parts) == 2:
                            minutes = int(parts[0])
                            seconds = float(parts[1])
                            timestamp = minutes * 60 + seconds
                            lyrics.append((timestamp, text))
                    except (ValueError, IndexError):
                        continue

        # Sort by timestamp
        lyrics.sort(key=lambda x: x[0])
        return lyrics

    def lyrics_heading(self):
        """(title, artist) of the song the lyrics belong to: from the lyrics file's own tags,
        otherwise worked out from the track's file name"""
        meta = getattr(self, "current_lyrics_meta", {})
        title, artist = meta.get("ti", ""), meta.get("ar", "")
        if not title and 0 <= self.current_track_index < len(self.playlist):
            track_name = os.path.splitext(os.path.basename(self.playlist[self.current_track_index]))[0]
            artist_guess, title = self.extract_artist_title(track_name)
            artist = artist or artist_guess
        return title, artist

    def display_lyrics(self):
        """Display loaded lyrics in the textbox"""
        self.lyrics_textbox.configure(state="normal")
        self.lyrics_textbox.delete("1.0", "end")

        if not self.current_lyrics:
            self.lyrics_textbox.insert("1.0", "No lyrics available")
        else:
            # The song's name on top, so it is clear whose lyrics these are
            title, artist = self.lyrics_heading()
            text_widget = self.lyrics_textbox._textbox  # CTkTextbox's tag_config refuses fonts
            text_widget.tag_configure("song_title", font=ctk.CTkFont(size=20, weight="bold"),
                                      justify="center", spacing3=2)
            text_widget.tag_configure("song_artist", font=ctk.CTkFont(size=14), justify="center",
                                      foreground="#8a97a3", spacing3=14)
            if title:
                self.lyrics_textbox.insert("end", f"{title}\n", "song_title")
                if artist:
                    self.lyrics_textbox.insert("end", f"{artist}\n", "song_artist")
                else:
                    self.lyrics_textbox.insert("end", "\n", "song_artist")

            # Plain text only: fetched lyrics rarely line up with the song, so there is
            # no line highlighting and no auto-scrolling; the user scrolls them freely
            for timestamp, text in self.current_lyrics:
                if text:  # Only display non-empty lines
                    self.lyrics_textbox.insert("end", f"{text}\n\n")

        self.lyrics_textbox.configure(state="disabled")

    def display_no_lyrics(self, message="No lyrics available for this track"):
        """Display message when no lyrics are found"""
        self.lyrics_textbox.configure(state="normal")
        self.lyrics_textbox.delete("1.0", "end")
        self.lyrics_textbox.insert("1.0", message)
        self.lyrics_textbox.configure(state="disabled")
        self.current_lyrics = []

    def fetch_lyrics_online(self):
        """Fetch lyrics from online source and save as LRC file"""
        LOG.info(f"Fetch lyrics requested (track index {self.current_track_index})")
        if self.current_track_index < 0 or self.current_track_index >= len(self.playlist):
            self.show_status("⚠ No track loaded", status_type="warning")
            return

        track_path = self.playlist[self.current_track_index]
        filename = os.path.basename(track_path)
        track_name = os.path.splitext(filename)[0]

        # Try to extract artist and title from filename
        artist, title = self.extract_artist_title(track_name)

        # lyrics.ovh needs both (a made-up artist such as "Unknown" gets HTTP 400), so say what is missing
        if not artist or not title:
            self.show_status('⚠ Can\'t fetch lyrics: the file name has no artist. Rename the song to '
                             '"Artist - Title" (right-click > Rename...) and try again', 8000, status_type="warning")
            return

        # Show what we're searching for
        search_query = f"{artist} - {title}"
        LOG.debug(f"Searching for: Artist='{artist}', Title='{title}'")

        self.show_status(f"🌐 Searching: {search_query}...", 600000)  # stays until the result replaces it

        # The request can take 10 s or more, so it runs on a background thread
        self.fetch_lyrics_button.configure(state="disabled", text="⏳ Fetching...")
        result = {}
        thread = threading.Thread(target=self._request_lyrics, args=(artist, title, result),
                                  name="SonaraLyrics", daemon=True)
        thread.start()
        self.after(100, self.poll_lyrics_fetch, thread, result, track_path, artist, title)

    @staticmethod
    def _request_lyrics(artist, title, result):
        """Background thread: ask lyrics.ovh (free, no key required). No Tk calls in here"""
        try:
            url = f"https://api.lyrics.ovh/v1/{urllib.parse.quote(artist)}/{urllib.parse.quote(title)}"
            with urllib.request.urlopen(url, timeout=10) as response:
                result["data"] = json.loads(response.read().decode())
        except urllib.error.HTTPError as e:
            result["error"] = e
            try:
                result["reason"] = json.loads(e.read().decode())["error"]  # the server's own explanation
            except Exception:
                result["reason"] = e.reason
        except Exception as e:
            result["error"] = e  # reported by poll_lyrics_fetch on the main thread

    def poll_lyrics_fetch(self, thread, result, track_path, artist, title):
        """Wait for the lyrics request without blocking the window, then save and show the lyrics"""
        if thread.is_alive():
            self.after(100, self.poll_lyrics_fetch, thread, result, track_path, artist, title)
            return

        self.fetch_lyrics_button.configure(state="normal", text="🌐 Fetch Lyrics")
        try:
            if "error" in result:
                raise result["error"]
            data = result["data"]

            if 'lyrics' in data and data['lyrics']:
                lyrics_text = data['lyrics'].strip()

                # Debug: Print original lyrics
                LOG.debug("=== FETCHED LYRICS ===")
                LOG.debug(f"Source: lyrics.ovh API")
                LOG.debug(f"Artist: {artist or 'Unknown'}")
                LOG.debug(f"Title: {title}")
                LOG.debug(f"Length: {len(lyrics_text)} characters")
                LOG.debug(f"First 300 chars:\n{lyrics_text[:300]}")
                LOG.debug("=" * 50)

                # Ask user to verify before saving
                lines = lyrics_text.split('\n')
                preview = '\n'.join(lines[:5])  # First 5 lines

                LOG.debug("Preview of fetched lyrics:")
                LOG.debug(preview)
                LOG.debug(f"... ({len(lines)} total lines)")

                # Convert plain text to LRC format (estimate timestamps)
                lrc_content = self.convert_text_to_lrc(lyrics_text, title, artist)

                # Save to file, named after the song the search was started for
                track_name = os.path.splitext(os.path.basename(track_path))[0]
                lrc_path = os.path.join(self.lyrics_folder, f"{track_name}.lrc")
                with open(lrc_path, 'w', encoding='utf-8') as f:
                    f.write(lrc_content)

                # Display them, unless another track was chosen meanwhile
                if (0 <= self.current_track_index < len(self.playlist)
                        and self.playlist[self.current_track_index] == track_path):
                    self.load_lyrics()

                # Show success with source info
                self.show_status(f"✓ Lyrics fetched from lyrics.ovh: {artist} - {title}", status_type="info")
            else:
                self.show_status("⚠ No lyrics found in API response", status_type="warning")

        except urllib.error.HTTPError as e:
            if e.code == 404:
                self.show_status("⚠ Lyrics not found online", status_type="warning")
            else:
                self.show_status(f"✗ Error fetching lyrics: HTTP {e.code} from lyrics.ovh "
                                 f"({result.get('reason')})", 8000, status_type="error")
        except urllib.error.URLError:
            self.show_status("✗ No internet connection", status_type="error")
        except Exception as e:
            self.show_status(f"✗ Error: {str(e)}", status_type="error")
            LOG.error(f"Lyrics fetch error: {e}", exc_info=True)

    def convert_text_to_lrc(self, lyrics_text, title, artist):
        """Convert plain text lyrics to LRC format with estimated timestamps"""
        # Clean up the lyrics text
        lyrics_text = self.clean_lyrics_text(lyrics_text)

        lines = lyrics_text.strip().split('\n')

        # Create LRC header
        lrc_lines = []
        if artist:
            lrc_lines.append(f"[ar:{artist}]")
        if title:
            lrc_lines.append(f"[ti:{title}]")
        lrc_lines.append("[by:Auto-fetched]")
        lrc_lines.append("")

        # Estimate timing: assume average line duration of 3-4 seconds
        # and song starts at 0:05
        current_time = 5.0  # Start at 5 seconds
        line_duration = 3.5  # Average seconds per line

        for line in lines:
            line = line.strip()
            if line:  # Skip empty lines
                minutes = int(current_time // 60)
                seconds = current_time % 60
                timestamp = f"[{minutes:02d}:{seconds:05.2f}]"
                lrc_lines.append(f"{timestamp}{line}")
                current_time += line_duration
            else:
                # Empty line - add with timestamp for spacing
                minutes = int(current_time // 60)
                seconds = current_time % 60
                timestamp = f"[{minutes:02d}:{seconds:05.2f}]"
                lrc_lines.append(timestamp)
                current_time += 2.0  # Shorter pause for empty lines

        return '\n'.join(lrc_lines)

    def extract_artist_title(self, track_name):
        """Extract artist and title from filename

        Supports formats:
        - "Artist - Title"
        - "Artist-Title"
        - "01. Artist - Title"
        - "01 - Artist - Title"
        - "Title" (no artist)
        """
        # Remove leading track numbers: "01. " or "01 - "
        track_name = re.sub(r'^\d+[\.\-\s]+', '', track_name).strip()

        artist = ""
        title = track_name

        # Try different separators
        if " - " in track_name:
            parts = track_name.split(" - ", 1)
            artist = parts[0].strip()
            title = parts[1].strip()
        elif " – " in track_name:  # Em dash
            parts = track_name.split(" – ", 1)
            artist = parts[0].strip()
            title = parts[1].strip()
        elif "-" in track_name and " " not in track_name:
            # Handle "Artist-Title" without spaces
            parts = track_name.split("-", 1)
            artist = parts[0].strip()
            title = parts[1].strip()

        return artist, title

    def clean_lyrics_text(self, lyrics_text):
        """Clean up fetched lyrics text to remove annotations and fix formatting"""
        if not lyrics_text:
            return ""

        # Split into lines
        lines = lyrics_text.split('\n')
        cleaned_lines = []

        for line in lines:
            original_line = line
            line = line.strip()

            # Skip empty lines initially
            if not line:
                continue

            # Skip section markers that are on their own line
            line_lower = line.lower()
            if line_lower in ['chorus:', 'verse:', 'refrain:', 'bridge:', 'intro:', 'outro:',
                             'chorus', 'verse', 'refrain', 'bridge', 'intro', 'outro']:
                continue

            # Skip lines that are just [Section Name]
            if re.match(r'^\[.*\]$', line):
                continue

            # Remove inline parenthetical annotations like (spoken:), (x2), etc.
            # But preserve the rest of the line
            line = re.sub(r'\(spoken:?\s*\)', '', line, flags=re.IGNORECASE)
            line = re.sub(r'\(refrain:?\s*\)', '', line, flags=re.IGNORECASE)
            line = re.sub(r'\(x\s*\d+\)', '', line, flags=re.IGNORECASE)
            line = re.sub(r'\(repeat\s*x?\s*\d*\)', '', line, flags=re.IGNORECASE)

            # Clean up extra whitespace
            line = ' '.join(line.split())

            # Keep the line if it has actual content after cleaning
            if line and len(line) > 0:
                cleaned_lines.append(line)
            elif original_line.strip():
                # If we removed everything but original had content, keep original
                cleaned_lines.append(original_line.strip())

        # If we ended up with no lines, return the original text
        if not cleaned_lines:
            LOG.warning("Cleaning removed all lyrics, returning original")
            return lyrics_text

        return '\n'.join(cleaned_lines)

    def typing_in_text_field(self, event):
        """True while the key goes to a text field that can be edited (search box, Audio Extractor links, ...).
        The playlist's own text box is read-only, so it doesn't count."""
        widget = event.widget
        if widget is getattr(getattr(self, "playlist_box", None), "_textbox", None):
            return False
        if isinstance(widget, (tk.Entry, tk.Text)):
            try:
                return str(widget.cget("state")) != "disabled"
            except tk.TclError:
                return True
        return False

    def player_keys_active(self, event, allow_search_box=False):
        """The playlist keys only work on the Player tab, and not while typing in a text field
        (except Up / Down / Enter in the search box, which move through the results)"""
        if self.main_tabview.get() != "Player":
            return False
        if self.typing_in_text_field(event):
            return allow_search_box and event.widget is getattr(self.search_entry, "_entry", None)
        return True

    def on_delete_key(self, event):
        """Handle Delete key press"""
        if not self.player_keys_active(event):  # other tabs, or Delete while editing text
            return
        self.remove_selected_track()

    def select_tracks(self, indices, primary=None, anchor=None):
        """Make `indices` (positions in the full playlist) the selection and refresh the list"""
        self.selected_tracks = {i for i in indices if 0 <= i < len(self.playlist)}
        if primary is None or primary not in self.selected_tracks:
            primary = max(self.selected_tracks) if self.selected_tracks else -1
        self.selected_track_index = primary
        if anchor is not None:
            self.selection_anchor = anchor
        elif primary == -1:
            self.selection_anchor = -1
        self.update_playlist_display()

    def on_escape_key(self, event):
        """Esc: close the speed panel, else deselect the selected songs"""
        if self.speed_panel is not None:
            self.close_speed_panel()
            return "break"
        if not self.player_keys_active(event):  # other tabs, or Esc while typing in a text field
            return
        if self.selected_tracks or self.selected_track_index >= 0:
            LOG.info(f"Esc: deselecting {len(self.selected_tracks)} track(s)")
            self.select_tracks(set())
            self.show_status("Selection cleared")
        return "break"

    def on_select_all_key(self, event):
        """Ctrl+A: select every song shown in the playlist"""
        if not self.player_keys_active(event):
            return  # other tabs, or in a text field where Ctrl+A keeps its normal meaning (select the text)
        if not self.playlist:
            return "break"
        shown = self.filtered_playlist if self.search_active else self.playlist
        indices = {self.playlist.index(path) for path in shown if path in self.playlist}
        last = self.selected_track_index if self.selected_track_index in indices else None
        self.select_tracks(indices, primary=last, anchor=min(indices) if indices else None)
        LOG.info(f"Select all: {len(self.selected_tracks)} tracks selected")
        self.show_status(f"Selected all {len(self.selected_tracks)} tracks")
        return "break"

    def on_space_key(self, event):
        """Handle Space key press"""
        # Any tab, but not while typing (a space in the search box or a link box is just a space)
        if not self.typing_in_text_field(event):
            self.toggle_play()

    def on_up_key(self, event):
        """Handle Up arrow key press"""
        if not self.player_keys_active(event, allow_search_box=True):
            return
        if self.playlist:
            if self.selected_track_index == -1:
                self.selected_track_index = 0
            else:
                self.selected_track_index = max(0, self.selected_track_index - 1)
            self.select_tracks({self.selected_track_index}, anchor=self.selected_track_index)
            self.scroll_to_selected()
        return "break"  # Prevent default behavior

    def on_down_key(self, event):
        """Handle Down arrow key press"""
        if not self.player_keys_active(event, allow_search_box=True):
            return
        if self.playlist:
            if self.selected_track_index == -1:
                self.selected_track_index = 0
            else:
                self.selected_track_index = min(len(self.playlist) - 1, self.selected_track_index + 1)
            self.select_tracks({self.selected_track_index}, anchor=self.selected_track_index)
            self.scroll_to_selected()
        return "break"  # Prevent default behavior

    def on_enter_key(self, event):
        """Handle Enter key press - play or pause selected track"""
        if not self.player_keys_active(event, allow_search_box=True):
            return
        if self.selected_track_index >= 0 and self.selected_track_index < len(self.playlist):
            # If the selected track is already playing, pause/unpause
            if self.current_track_index == self.selected_track_index:
                self.toggle_play()
            else:
                # Play the selected track
                self.current_track_index = self.selected_track_index
                self.load_and_play()
        return "break"  # Prevent default behavior

    def scroll_to_selected(self):
        """Scroll the playlist to show the selected track"""
        if self.selected_track_index >= 0:
            # Calculate the line position (each track is one line)
            line = self.selected_track_index + 1
            self.playlist_box.see(f"{line}.0")

    def on_drop_files(self, files):
        """Handle drag-and-drop of files and folders (windnd format)"""
        LOG.info(f"Files dropped on the window: {len(files)}")
        # files is a tuple of file paths (as bytes), need to decode them
        paths = []
        for file_path in files:
            if isinstance(file_path, bytes):
                # Decode bytes to string
                paths.append(file_path.decode('utf-8', errors='ignore'))
            else:
                paths.append(file_path)

        # Schedule processing in the main thread to avoid GIL issues
        self.after(0, lambda: self._process_dropped_paths(paths))

    def on_drop(self, event):
        """Handle drag-and-drop of files and folders (tkinterdnd2 format)"""
        # Parse the dropped files/folders
        # The data comes as a string with paths separated by spaces
        # Paths with spaces are enclosed in curly braces {}
        dropped_data = event.data

        # Parse the paths (handle both curly braces and regular paths)
        paths = []
        current_path = ""
        in_braces = False

        for char in dropped_data:
            if char == '{':
                in_braces = True
            elif char == '}':
                in_braces = False
                if current_path:
                    paths.append(current_path)
                    current_path = ""
            elif char == ' ' and not in_braces:
                if current_path:
                    paths.append(current_path)
                    current_path = ""
            else:
                current_path += char

        # Add the last path if any
        if current_path:
            paths.append(current_path)

        self._process_dropped_paths(paths)
        return event.action

    def _process_dropped_paths(self, paths):
        """Process dropped file and folder paths"""
        added_count = 0
        audio_extensions = list(MEDIA_EXTENSIONS)
        existing = {self._normalize_path(p) for p in self.playlist}

        for path in paths:
            path = path.strip()
            if not path:
                continue

            # Check if it's a file or directory
            if os.path.isfile(path):
                # It's a file - check if it's an audio file
                if any(path.lower().endswith(ext) for ext in audio_extensions):
                    path = os.path.normpath(path)
                    key = self._normalize_path(path)
                    if key not in existing:
                        self.playlist.append(path)
                        existing.add(key)
                        added_count += 1
            elif os.path.isdir(path):
                # It's a directory - scan for audio files
                for root, dirs, files in os.walk(path):
                    for file in files:
                        if any(file.lower().endswith(ext) for ext in audio_extensions):
                            filepath = os.path.normpath(os.path.join(root, file))
                            key = self._normalize_path(filepath)
                            if key not in existing:
                                self.playlist.append(filepath)
                                existing.add(key)
                                added_count += 1

        # Update the display
        if added_count > 0:
            self.update_playlist_display()

            # Auto-save playlist
            if self.auto_load_playlist:
                self.save_playlist_to_file()

            self.show_status(f"✓ Added {added_count} file(s) via drag-and-drop")
        else:
            self.show_status("⚠ No valid audio or video files found in dropped items", status_type="warning")

    def change_appearance(self, mode):
        LOG.info(f"Appearance mode -> {mode}")
        ctk.set_appearance_mode(mode)
        self.appearance_mode_setting = mode

        # CTkTabview bakes its tab frames' background into a single resolved color
        # at tab-creation time instead of keeping the (light, dark) tuple, so they
        # don't auto-update like normal CTk widgets do - refresh them manually
        if hasattr(self, "main_tabview"):
            mode_index = 0 if ctk.get_appearance_mode() == "Light" else 1
            tab_bg = self.tabview_fg_color[mode_index]
            for tab_name in ("Player", "Settings", "Track information", "Tools", "About"):
                self.main_tabview.tab(tab_name).configure(fg_color=tab_bg, bg_color=tab_bg)

        # Re-apply the playlist's "now playing"/"selected" tag colors for the new mode
        self.update_playlist_display()
        for panel in (getattr(self, "extractor_panel", None), getattr(self, "converter_panel", None)):
            if panel is not None:
                panel.apply_theme()

        self.show_status(f"Appearance changed to {mode}")

    def on_shuffle_switch_toggle(self):
        """Handle shuffle switch toggle in Settings tab"""
        if self.shuffle_var.get():
            # If shuffle is turned on, turn off repeat
            self.repeat_var.set(False)

    def on_repeat_switch_toggle(self):
        """Handle repeat switch toggle in Settings tab"""
        if self.repeat_var.get():
            # If repeat is turned on, turn off shuffle
            self.shuffle_var.set(False)

    def browse_config_dir(self):
        """Browse for config directory"""
        directory = filedialog.askdirectory(
            title="Select directory for settings and playlist files",
            initialdir=self.config_dir
        )
        if directory:
            self.config_dir_entry.delete(0, "end")
            self.config_dir_entry.insert(0, directory)
            self.show_status(f"Directory selected: {directory}")

    def default_extractor_dir(self):
        return audio_extractor.default_output_dir(self.app_dir)

    def get_extractor_output_dir(self):
        """Where the Audio Extractor saves files: the chosen folder, or its own 'downloads' folder"""
        return self.extractor_output_dir or self.default_extractor_dir()

    def browse_extractor_dir(self):
        directory = filedialog.askdirectory(
            title="Select the folder for extracted audio",
            initialdir=self.get_extractor_output_dir() if os.path.isdir(self.get_extractor_output_dir()) else self.app_dir
        )
        if directory:
            self.extractor_dir_entry.delete(0, "end")
            self.extractor_dir_entry.insert(0, os.path.normpath(directory))
            self.show_status(f"Audio Extractor folder selected: {directory} (press Apply Settings to save)")

    def reset_extractor_dir(self):
        self.extractor_dir_entry.delete(0, "end")
        self.extractor_dir_entry.insert(0, self.default_extractor_dir())
        self.show_status("Audio Extractor folder reset to its downloads folder (press Apply Settings to save)")

    def reset_to_default_dir(self):
        """Reset config directory to application directory"""
        self.config_dir_entry.delete(0, "end")
        self.config_dir_entry.insert(0, self.app_dir)
        self.show_status("Reset to application directory")

    def update_location_display(self):
        """Update the location display with current file paths"""
        self.location_display.configure(state="normal")
        self.location_display.delete("1.0", "end")
        location_text = (f"Settings: {self.settings_file}\n\nPlaylist: {self.playlist_file}"
                         f"\n\nLog: {LOG_FILE or 'not available'}")
        self.location_display.insert("1.0", location_text)
        self.location_display.configure(state="disabled")

    def apply_settings(self):
        """Apply and save all settings"""
        LOG.info(f"Applying settings: viz={self.default_viz_var.get()}, auto_advance={self.auto_advance_var.get()}, "
                 f"autoload={self.autoload_var.get()}, appearance={self.appearance_var.get()}, "
                 f"check_updates={self.check_updates_var.get()}, "
                 f"open_as={self.startup_window_var.get()}, shuffle={self.shuffle_var.get()}, repeat={self.repeat_var.get()}")
        # Update settings
        self.visualization_mode = viz_key(self.default_viz_var.get())
        self.viz_mode_var.set(self.default_viz_var.get())
        self.auto_advance = self.auto_advance_var.get()
        self.auto_load_playlist = self.autoload_var.get()
        self.check_updates_on_startup = self.check_updates_var.get()
        self.appearance_mode_setting = self.appearance_var.get()
        self.startup_window_state = self.startup_window_var.get()

        # Apply shuffle and repeat (already mutually exclusive from switches)
        self.shuffle_enabled = self.shuffle_var.get()
        self.repeat_enabled = self.repeat_var.get()

        # Update button colors based on settings
        if self.shuffle_enabled:
            self.set_toggle_button(self.shuffle_button, True)
        else:
            self.set_toggle_button(self.shuffle_button, False)

        if self.repeat_enabled:
            self.set_toggle_button(self.repeat_button, True)
        else:
            self.set_toggle_button(self.repeat_button, False)

        # Check if directory changed
        new_dir = self.config_dir_entry.get().strip()
        if new_dir and new_dir != self.config_dir:
            try:
                # Create new directory if it doesn't exist
                os.makedirs(new_dir, exist_ok=True)

                # Update paths
                old_settings_file = self.settings_file
                old_playlist_file = self.playlist_file

                self.config_dir = new_dir
                self.settings_file = os.path.join(self.config_dir, "settings.json")
                self.playlist_file = os.path.join(self.config_dir, "playlist.json")

                # Copy old files to new location if they exist
                if os.path.exists(old_settings_file):
                    shutil.copy2(old_settings_file, self.settings_file)

                if os.path.exists(old_playlist_file):
                    shutil.copy2(old_playlist_file, self.playlist_file)

                self.update_location_display()
                self.show_status(f"✓ Settings directory changed to: {new_dir}")

            except Exception as e:
                self.show_status(f"✗ Error changing directory: {str(e)}", duration=5000, status_type="error")
                return

        # Audio Extractor output folder ("" means its default downloads folder)
        new_extract_dir = os.path.normpath(self.extractor_dir_entry.get().strip() or self.default_extractor_dir())
        if new_extract_dir != os.path.normpath(self.get_extractor_output_dir()):
            try:
                os.makedirs(new_extract_dir, exist_ok=True)
            except OSError as e:
                self.show_status(f"✗ Cannot use the Audio Extractor folder: {e}", duration=5000, status_type="error")
                return
            self.extractor_output_dir = "" if new_extract_dir == os.path.normpath(self.default_extractor_dir()) else new_extract_dir
            LOG.info(f"Audio Extractor folder -> {self.get_extractor_output_dir()}")
            panel = getattr(self, "extractor_panel", None)
            if panel is not None:
                panel.refresh_output_label()

        # Save settings
        self.save_settings()
        self.show_status("✓ Settings saved successfully")

    def _normalize_path(self, path):
        """Normalize a path for duplicate comparison (case/slash/.. insensitive)"""
        return os.path.normcase(os.path.normpath(path))

    def add_files(self):
        LOG.info("Add files dialog opened")
        files = filedialog.askopenfilenames(
            title="Select music or video files",
            filetypes=[
                ("Audio and video files", MEDIA_FILETYPES_PATTERN),
                ("Audio files", AUDIO_FILETYPES_PATTERN),
                ("Video files", VIDEO_FILETYPES_PATTERN),
                ("All Files", "*.*")
            ]
        )
        existing = {self._normalize_path(p) for p in self.playlist}
        added_count = 0
        for file in files:
            # normpath so paths are stored with consistent separators - tkinter's
            # dialogs return forward slashes, while os.path.join (folder scans)
            # mixes in backslashes, so without this the same file can end up
            # stored two different ways and no longer match on comparison
            file = os.path.normpath(file)
            key = self._normalize_path(file)
            if key not in existing:
                self.playlist.append(file)
                existing.add(key)
                added_count += 1

        self.update_playlist_display()

        # Auto-save playlist
        if self.auto_load_playlist:
            self.save_playlist_to_file()

        LOG.info(f"Add files: {len(files)} selected, {added_count} added, playlist now {len(self.playlist)} tracks")
        if added_count > 0:
            self.show_status(f"✓ Added {added_count} file(s) to playlist")

    def add_folder(self):
        LOG.info("Add folder dialog opened")
        folder = filedialog.askdirectory(title="Select music folder")
        if folder:
            audio_extensions = list(MEDIA_EXTENSIONS)
            existing = {self._normalize_path(p) for p in self.playlist}
            added_count = 0
            for root, dirs, files in os.walk(folder):
                for file in files:
                    if any(file.lower().endswith(ext) for ext in audio_extensions):
                        filepath = os.path.normpath(os.path.join(root, file))
                        key = self._normalize_path(filepath)
                        if key not in existing:
                            self.playlist.append(filepath)
                            existing.add(key)
                            added_count += 1

            self.update_playlist_display()

            # Auto-save playlist
            if self.auto_load_playlist:
                self.save_playlist_to_file()

            LOG.info(f"Add folder {folder}: {added_count} added, playlist now {len(self.playlist)} tracks")
            if added_count > 0:
                self.show_status(f"✓ Added {added_count} file(s) from folder")

    def update_playlist_display(self):
        """Update playlist display with highlighting for current track"""
        # The delete/reinsert below resets the scroll view to the top, which breaks
        # double-click on a track near the end: the single-click half of the
        # double-click redraws the list, snapping the view up before the second
        # click lands - so it ends up clicking whatever track scrolled into that
        # spot instead. Save and restore the scroll position to keep it in place.
        scroll_position = self.playlist_box.yview()[0]

        self.playlist_box.configure(state="normal")
        self.playlist_box.delete("1.0", "end")

        # Use filtered playlist if search is active, otherwise use full playlist
        display_playlist = self.filtered_playlist if self.search_active else self.playlist

        # tag_config takes a single color (not CTk's light/dark tuple), so pick
        # a shade that stays readable against both light and dark backgrounds
        is_light = ctk.get_appearance_mode() == "Light"
        current_color = "#1a8f1a" if is_light else "#25FF0C"
        selected_color = "#b35900" if is_light else "#ff8800"

        for idx, filepath in enumerate(display_playlist):
            filename = os.path.basename(filepath)

            # Get duration for the track (use cache to improve performance)
            if filepath not in self.track_durations:
                try:
                    duration = self.get_track_length(filepath)
                    self.track_durations[filepath] = duration
                except:
                    self.track_durations[filepath] = 0

            duration_str = self.format_time(self.track_durations[filepath])

            # Find the original index in the full playlist
            original_idx = self.playlist.index(filepath) if filepath in self.playlist else -1

            if original_idx == self.current_track_index:
                # Highlight current track with arrow and color
                line = f"▶ {idx + 1}. {filename} [{duration_str}]\n"
                self.playlist_box.insert("end", line, "current")
                self.playlist_box.tag_config("current", foreground=current_color)
            elif original_idx in self.selected_tracks or original_idx == self.selected_track_index:
                # Highlight selected tracks
                line = f"● {idx + 1}. {filename} [{duration_str}]\n"
                self.playlist_box.insert("end", line, "selected")
                self.playlist_box.tag_config("selected", foreground=selected_color)
            else:
                line = f"  {idx + 1}. {filename} [{duration_str}]\n"
                self.playlist_box.insert("end", line)

        self.playlist_box.configure(state="disabled")
        self.playlist_box.yview_moveto(scroll_position)

    def clear_playlist(self):
        LOG.info(f"Clearing the playlist ({len(self.playlist)} tracks)")
        self.playlist.clear()
        self.current_track_index = -1
        self.selected_track_index = -1
        self.selected_tracks = set()
        self.selection_anchor = -1
        self.track_durations.clear()  # Clear duration cache
        self.update_playlist_display()
        self.stop()
        self.show_status("✓ Playlist cleared")

    def on_search_change(self, event):
        """Handle search entry text change"""
        search_term = self.search_entry.get().strip().lower()

        if not search_term:
            # No search term, show all
            self.search_active = False
            self.filtered_playlist = []
        else:
            # Filter playlist by search term
            self.search_active = True
            self.filtered_playlist = [
                filepath for filepath in self.playlist
                if search_term in os.path.basename(filepath).lower()
            ]

        self.update_playlist_display()

    def clear_search(self):
        """Clear the search field and show all songs"""
        self.search_entry.delete(0, "end")
        self.search_active = False
        self.filtered_playlist = []
        self.update_playlist_display()
        self.show_status("Search cleared", status_type="info")

    def playlist_track_at(self, event):
        """The full-playlist index of the track under the mouse, or -1"""
        index = self.playlist_box.index("@%s,%s" % (event.x, event.y))
        line_num = int(float(index)) - 1
        display_playlist = self.filtered_playlist if self.search_active else self.playlist
        if 0 <= line_num < len(display_playlist):
            return self.playlist.index(display_playlist[line_num])
        return -1

    def playlist_single_click(self, event):
        """Click selects a track; Ctrl+click adds / removes one; Shift+click selects a range"""
        # This handler stops Tk's own click handling (which would take the keyboard focus),
        # so take it here: Ctrl+A, Esc, Delete and the arrows must act on the playlist, not
        # on the search box the user may have typed in before
        self.playlist_box._textbox.focus_set()
        try:
            clicked = self.playlist_track_at(event)
            if clicked >= 0:
                ctrl, shift = bool(event.state & 0x4), bool(event.state & 0x1)
                if ctrl:
                    chosen = set(self.selected_tracks)
                    if clicked in chosen:
                        chosen.discard(clicked)
                    else:
                        chosen.add(clicked)
                    self.select_tracks(chosen, primary=clicked if clicked in chosen else None, anchor=clicked)
                elif shift and self.selection_anchor >= 0:
                    # every track shown between the anchor and the click
                    shown = self.filtered_playlist if self.search_active else self.playlist
                    order = [self.playlist.index(p) for p in shown]
                    if self.selection_anchor in order:
                        a, b = order.index(self.selection_anchor), order.index(clicked)
                        self.select_tracks(order[min(a, b):max(a, b) + 1], primary=clicked)
                    else:
                        self.select_tracks({clicked}, primary=clicked, anchor=clicked)
                else:
                    self.select_tracks({clicked}, primary=clicked, anchor=clicked)

                count = len(self.selected_tracks)
                if count > 1:
                    self.show_status(f"{count} tracks selected")
                elif count == 1:
                    self.show_status(f"Selected: {os.path.basename(self.playlist[self.selected_track_index])}")
                LOG.debug(f"Playlist click on track {clicked} (ctrl={ctrl}, shift={shift}) -> "
                          f"selection {sorted(self.selected_tracks)}")
        except Exception:
            LOG.debug("Playlist click ignored", exc_info=True)
        return "break"

    def playlist_double_click(self, event):
        try:
            clicked = self.playlist_track_at(event)
            if clicked >= 0:
                self.current_track_index = clicked
                self.select_tracks({clicked}, primary=clicked, anchor=clicked)
                self.load_and_play()
        except Exception:
            LOG.debug("Playlist double-click ignored", exc_info=True)
        return "break"

    def menu_icon(self, name, color=None):
        """A 16x16 icon for a menu entry, from images/<name>.png (optionally recoloured with `color`,
        keeping its shape). Kept alive in a cache, as Tk would otherwise drop it."""
        cache = self.__dict__.setdefault("_menu_icons", {})
        key = (name, color)
        if key not in cache:
            try:
                im = Image.open(os.path.join(self.images_dir, name + ".png")).convert("RGBA")
                if color:
                    solid = Image.new("RGBA", im.size, color)
                    solid.putalpha(im.split()[3])
                    im = solid
                cache[key] = ImageTk.PhotoImage(im.resize((16, 16), Image.LANCZOS))
            except Exception:
                LOG.debug(f"Menu icon {name} not available", exc_info=True)
                cache[key] = None
        return cache[key]

    def show_playlist_menu(self, event):
        """Right-click menu of the playlist: Remove selected, Rename, Track information, Add Files,
        Add Folder, Clear All. A right-click on a song that isn't selected selects it first."""
        if event.type != tk.EventType.ButtonPress and self.main_tabview.get() != "Player":
            return "break"   # the key was pressed on another tab (the hidden playlist still has the focus)
        self.playlist_box._textbox.focus_set()
        try:
            if event.type == tk.EventType.ButtonPress:
                clicked = self.playlist_track_at(event)
                if clicked >= 0 and clicked not in self.selected_tracks:
                    self.select_tracks({clicked}, primary=clicked, anchor=clicked)
            x, y = event.x_root, event.y_root
            if event.type != tk.EventType.ButtonPress:                    # from the keyboard: at the selected song
                x, y = self.playlist_box.winfo_rootx() + 30, self.playlist_box.winfo_rooty() + 30
        except Exception:
            LOG.debug("Playlist right-click ignored", exc_info=True)
            return "break"

        light = ctk.get_appearance_mode() == "Light"
        bg, fg, active_bg, active_fg, off = (("#f4f4f4", "#1a1a1a", "#3a7ebf", "#ffffff", "#9a9a9a") if light else
                                             ("#2b2b2b", "#e6e6e6", "#1f6aa5", "#ffffff", "#7a7a7a"))
        menu = tk.Menu(self, tearoff=0, bg=bg, fg=fg, activebackground=active_bg, activeforeground=active_fg,
                       disabledforeground=off, bd=0, relief="flat", activeborderwidth=0, font=("Segoe UI", 10))

        chosen = [i for i in (self.selected_tracks or {self.selected_track_index}) if 0 <= i < len(self.playlist)]
        have_current = 0 <= self.current_track_index < len(self.playlist)
        can_info = have_current and (self.is_playing or self.is_paused)   # the playing or the paused track

        def add(label, icon, command, enabled=True, tint=None, accelerator=None):
            img = self.menu_icon(icon, tint)
            menu.add_command(label="  " + label, image=img, compound="left" if img else "none", command=command,
                             state="normal" if enabled else "disabled", accelerator=accelerator)

        add("Remove selected" + (f" ({len(chosen)})" if len(chosen) > 1 else ""), "minus", self.remove_selected_track,
            bool(chosen))
        add("Rename...", "rename", self.rename_selected_song, len(chosen) == 1)   # one song only
        add("Track information", "track_info", self.show_track_information, can_info)
        menu.add_separator()
        add("Add Files", "add_file", self.add_files)
        add("Add Folder", "add_folder", self.add_folder)
        menu.add_separator()
        add("Clear All", "clear", self.clear_playlist, bool(self.playlist))
        self._playlist_menu = menu
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()
        return "break"

    def ask_new_song_name(self, stem, ext):
        """Small dialog asking for the new name of a song (the extension is shown but kept). Returns the text
        typed, or None when cancelled."""
        result = {"value": None}
        win = ctk.CTkToplevel(self)
        win.title("Rename song")
        win.resizable(False, False)
        win.transient(self)
        # The same icon as the player (CTkToplevel sets its own icon about 200 ms after it opens, so set it after that)
        icon_path = os.path.join(self.images_dir, "wave.ico")
        if os.path.exists(icon_path):
            win.after(250, lambda: win.winfo_exists() and win.iconbitmap(icon_path))

        ctk.CTkLabel(win, text="New name for the song:", anchor="w").pack(fill="x", padx=20, pady=(18, 4))
        row = ctk.CTkFrame(win, fg_color="transparent")
        row.pack(fill="x", padx=20)
        var = ctk.StringVar(value=stem)
        entry = ctk.CTkEntry(row, textvariable=var, width=460)
        entry.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(row, text=ext, text_color=("gray35", "gray65")).pack(side="left", padx=(6, 0))
        ctk.CTkLabel(
            win, anchor="w", justify="left", font=ctk.CTkFont(size=11), text_color=("gray35", "gray65"),
            text="The file extension is kept. The file is renamed on disk and in the playlist."
        ).pack(fill="x", padx=20, pady=(6, 0))

        def accept(event=None):
            result["value"] = var.get()
            win.destroy()

        def cancel(event=None):
            win.destroy()

        buttons = ctk.CTkFrame(win, fg_color="transparent")
        buttons.pack(pady=16)
        def button_icon(name):
            try:
                img = Image.open(os.path.join(self.images_dir, name + ".png")).convert("RGBA")
                return ctk.CTkImage(light_image=img, dark_image=img, size=(18, 18))
            except Exception:
                return None
        ctk.CTkButton(buttons, text="Rename", width=120, image=button_icon("rename"), compound="left",
                      command=accept).pack(side="left", padx=6)
        ctk.CTkButton(buttons, text="Cancel", width=120, image=button_icon("clear"), compound="left", command=cancel,
                      fg_color=("gray60", "gray30"), hover_color=("gray50", "gray40")).pack(side="left", padx=6)
        entry.bind("<Return>", accept)
        win.bind("<Escape>", cancel)

        # Centre over the player, then make it modal once it is on screen
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - w) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - h) // 3)
        win.geometry(f"+{x}+{y}")

        def go_modal():
            try:
                win.grab_set()
                win.focus_force()
                entry.focus_set()
                entry.select_range(0, "end")
            except tk.TclError:
                pass
        win.after(150, go_modal)
        self.wait_window(win)
        return result["value"]

    def rename_selected_song(self):
        """Rename the one selected song: the file on disk and its entry in the playlist.

        Problems that stop the rename (file missing, name taken, file in use...) are shown in a message box and
        change nothing. Things that are only worth knowing (characters removed from the name, a lyrics file that
        could not follow, playback that could not be resumed) are shown in a message box after the rename.
        """
        chosen = sorted(i for i in (self.selected_tracks or {self.selected_track_index}) if 0 <= i < len(self.playlist))
        if len(chosen) != 1:
            LOG.info(f"Rename ignored: {len(chosen)} songs selected")
            messagebox.showinfo(
                "Rename song",
                "Select the song you want to rename in the playlist." if not chosen else
                "Only one song can be renamed at a time.\n\nSelect a single song and try again.",
                parent=self)
            return
        index = chosen[0]
        old_path = self.playlist[index]
        folder, old_name = os.path.split(old_path)
        stem, ext = os.path.splitext(old_name)
        LOG.info(f"Rename requested: {old_path}")

        def fail(message):
            LOG.error(f"Rename failed: {message}")
            self.show_status(f"✗ Rename failed: {message.splitlines()[0]}", 6000, "error")
            messagebox.showerror("Rename song - error", message, parent=self)

        if not os.path.isfile(old_path):
            fail(f"The file could not be found, so it cannot be renamed:\n\n{old_path}\n\n"
                 "It may have been moved, renamed or deleted outside Sonara.")
            return

        typed = self.ask_new_song_name(stem, ext)
        if typed is None:
            LOG.info("Rename cancelled")
            return

        # Turn what was typed into a valid file name, remembering what had to change
        warnings = []
        new_stem = typed.strip()
        if ext and new_stem.lower().endswith(ext.lower()):
            new_stem = new_stem[:-len(ext)]               # the extension was typed too: keep just one
        cleaned = "".join(c for c in new_stem if c not in INVALID_FILENAME_CHARS and ord(c) >= 32)
        if cleaned != new_stem:
            warnings.append(f"Characters that Windows does not allow in file names ({' '.join(INVALID_FILENAME_CHARS)}) "
                            "were removed from the name.")
        trimmed = cleaned.strip().rstrip(". ")
        if trimmed != cleaned:
            warnings.append("Spaces and dots at the end of the name were removed.")
        new_stem = trimmed
        if not new_stem:
            fail("The new name is empty (or only had characters that are not allowed in file names).")
            return
        if new_stem.split(".")[0].upper() in RESERVED_FILENAMES:
            fail(f"\"{new_stem}\" is a reserved name in Windows and cannot be used for a file.")
            return
        new_name = new_stem + ext
        new_path = os.path.join(folder, new_name)
        if len(new_path) > 259:
            fail(f"The new path is too long ({len(new_path)} characters, Windows allows 259):\n\n{new_path}")
            return
        if new_name == old_name:
            self.show_status("Name unchanged")
            if warnings:
                messagebox.showwarning("Rename song - warning", "The name is the same after cleaning, so nothing "
                                       "was renamed.\n\n" + "\n".join(warnings), parent=self)
            return
        if os.path.exists(new_path) and not os.path.samefile(old_path, new_path):
            fail(f"A file named \"{new_name}\" already exists in that folder:\n\n{folder}\n\n"
                 "Choose another name.")
            return

        # A song that is loaded in the player is open, and Windows won't rename an open file: let go of it first
        # and carry on from the same place afterwards. (M4A / AAC play from a decoded copy, so they stay free.)
        # (The player keeps the last loaded song open even when it has stopped or finished.)
        # So is one that is still being decoded or analysed in the background: stop that, and redo it afterwards
        load = self._load
        interrupted = load is not None and load.track == old_path
        self.cancel_speed_job()
        was_preparing = interrupted and load.starting
        if interrupted:
            self.cancel_track_load()
        self.wait_for_track_loads()

        def restart_load(path):
            if self.is_playing:
                self.change_speed_of_current()      # if the rename interrupted that
            if was_preparing:
                self.load_and_play()
            elif interrupted and self.is_playing:
                self.start_track_load(path, self.current_play_path)

        video_position = None
        if self.video_player is not None and index == self.current_track_index:
            video_position = self.media_position()      # the video decoder has the file open too
            self.stop_video()
        resume = None
        if index == self.current_track_index and Path(old_path).suffix.lower() not in DECODED_EXTENSIONS:
            if self.is_playing or self.is_paused:
                if self.is_paused and self.track_length > 0:
                    position = float(self.progress_slider.get()) / 100 * self.track_length
                else:
                    position = max(0.0, self.play_position())
                resume = (position, self.is_paused)
            pygame.mixer.music.unload()

        def reload_at(path):
            """Load `path` again at the saved position; returns the error, if any"""
            position = resume[0]
            try:
                self.current_play_path = self.playable_path(path)
                if not os.path.exists(self.speed_file(self.current_play_path)):
                    self.play_speed = 1.0
                self.play_from(position)
                return None
            except Exception as e:
                LOG.error("Could not resume playback after the rename", exc_info=True)
                return e

        try:
            os.rename(old_path, new_path)
        except OSError as e:
            if video_position is not None:
                self.start_video(old_path, video_position)
            if resume and reload_at(old_path):
                self.stop()
            restart_load(old_path)
            fail(f"The file could not be renamed:\n\n{old_path}\n\n{e.strerror or e}"
                 + ("\n\nThe file may be open in another program." if isinstance(e, PermissionError) else ""))
            return
        LOG.info(f"Renamed on disk: {old_path} -> {new_path}")

        # The playlist follows the file
        self.playlist[index] = new_path
        if old_path in self.track_durations:
            self.track_durations[new_path] = self.track_durations.pop(old_path)
        if index == self.current_track_index:
            self.track_label.configure(text=new_name)
            if video_position is not None:
                self.start_video(new_path, video_position)
            if resume:
                error = reload_at(new_path)
                if error:
                    self.stop()
                    warnings.append(f"The song was renamed, but playback could not be resumed ({error}). "
                                    "Press Play to start it again.")
            restart_load(new_path)

        # A lyrics file named after the song follows it too
        old_lrc = os.path.join(self.lyrics_folder, f"{stem}.lrc")
        new_lrc = os.path.join(self.lyrics_folder, f"{new_stem}.lrc")
        if os.path.isfile(old_lrc):
            try:
                if os.path.exists(new_lrc):
                    warnings.append(f"The lyrics file \"{stem}.lrc\" was not renamed because \"{new_stem}.lrc\" "
                                    "already exists in the lyrics folder.")
                else:
                    os.rename(old_lrc, new_lrc)
                    LOG.info(f"Renamed lyrics file: {old_lrc} -> {new_lrc}")
            except OSError as e:
                warnings.append(f"The lyrics file \"{stem}.lrc\" could not be renamed: {e.strerror or e}")

        if self.search_active:
            self.on_search_change(None)
        else:
            self.update_playlist_display()
        if self.auto_load_playlist:
            self.save_playlist_to_file()
        if index == self.current_track_index:
            if self.lyrics_visible:
                self.load_lyrics()
            if self.main_tabview.get() == "Track information":
                self.update_info_display()
        self.show_status(f"✓ Renamed to: {new_name}")

        if warnings:
            LOG.warning("Rename warnings: " + " | ".join(warnings))
            messagebox.showwarning("Rename song - warning",
                                   f"The song was renamed to:\n{new_name}\n\n" + "\n\n".join(warnings), parent=self)

    def show_track_information(self):
        """Open the Track information tab (for the playing or paused track)"""
        LOG.info("Track information opened from the playlist menu")
        self.main_tabview.set("Track information")
        self.on_tab_changed()

    def remove_selected_track(self):
        """Remove the selected track(s) from the playlist"""
        LOG.info(f"Remove selected tracks {sorted(self.selected_tracks)} (primary {self.selected_track_index})")
        chosen = sorted(i for i in (self.selected_tracks or {self.selected_track_index}) if 0 <= i < len(self.playlist))
        if not chosen:
            self.show_status("⚠ No track selected", status_type="warning")
            return

        removed_paths = [self.playlist[i] for i in chosen]
        # If the track that is playing goes, stop playback; otherwise keep following it
        if self.current_track_index in chosen:
            self.stop()
            self.current_track_index = -1
        else:
            self.current_track_index -= sum(1 for i in chosen if i < self.current_track_index)

        for i in reversed(chosen):  # from the end, so earlier indices stay valid
            self.playlist.pop(i)
        for filepath in removed_paths:
            self.track_durations.pop(filepath, None)

        self.selected_track_index = -1
        self.selected_tracks = set()
        self.selection_anchor = -1
        if self.search_active:  # re-filter, the removed tracks must leave the filtered list too
            self.on_search_change(None)
        else:
            self.update_playlist_display()

        # Auto-save playlist
        if self.auto_load_playlist:
            self.save_playlist_to_file()

        if len(removed_paths) == 1:
            self.show_status(f"✓ Removed: {os.path.basename(removed_paths[0])}")
        else:
            self.show_status(f"✓ Removed {len(removed_paths)} tracks")

    def load_and_play(self):
        """Play the current track. Anything slow (decoding, analysis) is done in the background."""
        LOG.info(f"Loading track index {self.current_track_index}: "
                 f"{self.playlist[self.current_track_index] if 0 <= self.current_track_index < len(self.playlist) else None}")
        if not 0 <= self.current_track_index < len(self.playlist):
            return
        track = self.playlist[self.current_track_index]
        if self._load is not None and self._load.starting and self._load.track == track:
            return  # already being prepared (the same song was asked for twice)
        self.cancel_track_load()
        self.cancel_speed_job()
        self.stop_video()
        try:
            play_path = self.ready_path(track)
            if play_path is None or not self.speed_ready(play_path):
                self.prepare_track(track)  # M4A / AAC / video sound: decoded first, then it starts
            else:
                self.start_playback(track, play_path)
                self.start_track_load(track, play_path)
        except Exception as e:
            self.report_load_error(e)

    def report_load_error(self, error):
        error_msg = f"Error loading track: {str(error)}"
        LOG.error(error_msg, exc_info=error)
        self.show_status(f"✗ {error_msg}", duration=5000, status_type="error")

    def start_playback(self, track, play_path):
        """Start the sound (and picture) of `track` from `play_path`, a file pygame can open. Quick for any size."""
        self.play_speed = self.wanted_speed if self.speed_ready(play_path) else 1.0
        pygame.mixer.music.load(self.speed_file(play_path))
        pygame.mixer.music.play()
        self.current_play_path = play_path
        self.play_offset = 0.0
        self.start_video(track, 0.0)           # (does nothing for audio files)
        self.is_playing = True
        self.is_paused = False
        # Update button to show pause
        if self.pause_image:
            self.play_button.configure(image=self.pause_image)
        elif not self.play_image:
            self.play_button.configure(text="⏸")
        self.set_clock(0.0)

        # Update track info
        filename = os.path.basename(track)
        self.track_label.configure(text=filename)

        # Get track length using mutagen
        self.track_length = self.get_track_length(play_path)
        if play_path != track:
            self.track_durations[track] = self.track_length  # exact, from the decoded audio

        self.viz_running = True
        self.update_playlist_display()

        # Load lyrics if lyrics panel is visible
        if self.lyrics_visible:
            self.load_lyrics()

        LOG.info(f"Now playing: {filename} | length {self.format_time(self.track_length)} | "
                 f"{self.describe_sample_rate(track)}")
        self.show_status(f"▶ Now playing: {filename}")
        if self.play_speed != self.wanted_speed:
            self.change_speed_of_current()

    def prepare_track(self, track):
        """Show that `track` is being decoded and start doing it; playback begins when that is done"""
        os.stat(track)  # a missing file is reported right away
        pygame.mixer.music.stop()
        self.is_playing = False
        self.is_paused = False
        self.viz_running = False
        if self.play_image:
            self.play_button.configure(image=self.play_image)
        elif not self.pause_image:
            self.play_button.configure(text="▶")
        self.progress_slider.set(0)
        self.time_label_start.configure(text=self.format_time(0))
        self.time_label_end.configure(text=self.format_time(0))
        self.track_label.configure(text=os.path.basename(track))
        self.update_playlist_display()
        self.show_status(f"⏳ Preparing {os.path.basename(track)}...", 600000)
        self.start_track_load(track, None)

    @staticmethod
    def analysis_key(track):
        stat = os.stat(track)
        return track, stat.st_mtime_ns, stat.st_size

    def start_track_load(self, track, play_path):
        """Decode (if `play_path` is None) and analyse `track` on a background thread"""
        if play_path is not None and self.analysis_key(track) == self._analysis_key:
            return  # the same file again (repeat): its analysis is still here
        # Don't show the previous track's picture for this one while its own is being worked out
        self._analysis_key = None
        self.current_waveform_data = None
        self.viz_spec = self.viz_vol = self.viz_audio = None

        load = TrackLoad(track, play_path)
        load.automatic = self._auto_advancing
        load.speed = self.wanted_speed
        load.thread = threading.Thread(target=self._run_track_load, args=(load,), name="SonaraLoad", daemon=True)
        self._load = load
        self._load_threads = [t for t in self._load_threads if t.is_alive()] + [load.thread]
        load.thread.start()
        self.after(50, self.poll_track_load, load)

    def _run_track_load(self, load):
        """Background thread: no Tk calls in here"""
        try:
            with self._load_lock:
                load.check()
                if load.play_path is None:
                    source = self.playable_path(load.track, load=load)
                    if load.speed != 1.0:
                        try:
                            self.make_speed_file(source, load.speed, load)
                        except Exception:       # it plays at normal speed, and the window tries once more
                            LOG.error(f"Could not prepare {load.speed:g}x for {load.track}", exc_info=True)
                    load.play_path = source     # set last: this tells the window it can start
                load.check()
                started = time.perf_counter()
                load.waveform, load.waveform_rate, load.analysis = self.extract_waveform_data(load.play_path, load)
                load.check()
                LOG.info(f"Analysed {os.path.basename(load.track)} in {time.perf_counter() - started:.2f} s "
                         f"(waveform samples {len(load.waveform)})")
        except LoadCancelled:
            LOG.debug(f"Stopped loading {load.track}")
        except Exception as e:
            load.error = e
            LOG.error(f"Could not load {load.track}", exc_info=True)

    def poll_track_load(self, load):
        """Watch a background load: start the sound once it is decoded, take over the analysis when it is done"""
        if load is not self._load:
            return  # another track was chosen meanwhile
        alive = load.thread.is_alive()
        if load.starting and load.play_path is not None:
            load.starting = False
            try:
                self.start_playback(load.track, load.play_path)
            except Exception as e:
                self.cancel_track_load()
                self.report_load_error(e)
                return
        if alive:
            if load.starting:
                message = f"⏳ Preparing {os.path.basename(load.track)}... {int(load.progress * 100)}%"
                if self.status_bar.cget("text") != message:
                    self.status_bar.configure(text=message)  # not show_status: that would log every percent
            self.after(100, self.poll_track_load, load)
            return

        self._load = None
        if load.starting:  # decoding failed, there is nothing to play
            self.report_load_error(load.error or RuntimeError("The file could not be decoded"))
            if load.automatic and self.auto_advance and not self.repeat_enabled:
                self._auto_advancing = True     # as at the end of a track: skip the one that can't be played
                try:
                    self.next_track()
                finally:
                    self._auto_advancing = False
        elif load.error is None and load.waveform is not None:
            self.current_waveform_data, self.waveform_sample_rate = load.waveform, load.waveform_rate
            for name, value in load.analysis.items():
                setattr(self, name, value)
            try:
                self._analysis_key = self.analysis_key(load.track)
            except OSError:
                pass
            self._paused_viz_size = None  # paused: draw the picture again, now with the data

    def cancel_track_load(self):
        """Forget the load in progress; its thread stops at its next step"""
        load, self._load = self._load, None
        if load is not None:
            load.cancel()

    def wait_for_track_loads(self, timeout=15.0):
        """Wait until no loading thread has a file open any more (cancel first)"""
        deadline = time.time() + timeout
        for thread in self._load_threads:
            thread.join(timeout=max(0.0, deadline - time.time()))
        self._load_threads = [t for t in self._load_threads if t.is_alive()]

    @staticmethod
    def prune_decoded_cache(keep=12):
        """Keep the decoded-WAV cache small: drop old files and all but the newest few"""
        try:
            files = sorted((os.path.join(DECODED_CACHE_DIRECTORY, f) for f in os.listdir(DECODED_CACHE_DIRECTORY)),
                           key=os.path.getmtime, reverse=True)
            for stale in files[keep:]:
                os.remove(stale)
        except OSError:
            pass

    @staticmethod
    def decoded_wav_path(filepath):
        """Where the decoded copy of `filepath` is kept (a changed file gets a new copy)"""
        stat = os.stat(filepath)
        key = hashlib.sha1(f"{os.path.abspath(filepath)}|{stat.st_mtime_ns}|{stat.st_size}".encode()).hexdigest()[:16]
        return os.path.join(DECODED_CACHE_DIRECTORY, f"{key}.wav")

    def ready_path(self, filepath):
        """The file that can be played right now, or None if `filepath` has to be decoded first"""
        if Path(filepath).suffix.lower() not in DECODED_EXTENSIONS:
            return filepath
        wav_path = self.decoded_wav_path(filepath)
        return wav_path if os.path.exists(wav_path) else None

    def playable_path(self, filepath, load=None):
        """The file pygame should load for `filepath`.

        pygame plays most formats itself. M4A and AAC it can't, so those are decoded with
        PyAV into a temporary 16-bit WAV (kept in the temp folder, removed when the app closes)
        and that WAV is played instead - seeking and the waveform then work as for any WAV."""
        if Path(filepath).suffix.lower() not in DECODED_EXTENSIONS:
            return filepath
        if not AV_AVAILABLE:
            raise RuntimeError("Playing M4A/AAC and video files needs the 'av' package - run: pip install av")

        wav_path = self.decoded_wav_path(filepath)
        os.makedirs(DECODED_CACHE_DIRECTORY, exist_ok=True)
        if os.path.exists(wav_path):
            return wav_path

        started = time.perf_counter()
        temp_path = wav_path + ".part"
        try:
            with av.open(filepath) as container:
                if not container.streams.audio:
                    if not (container.streams.video and container.duration):
                        raise RuntimeError("This file has no audio stream")
                    # A video without sound (a screen recording, say): play silence for its length, so the
                    # clock that keeps the picture in step, the progress bar and seeking work as for any file
                    rate = 44100
                    seconds = container.duration / 1e6
                    with wave.open(temp_path, "wb") as silent:
                        silent.setnchannels(2)
                        silent.setsampwidth(2)
                        silent.setframerate(rate)
                        second = b"\x00" * (rate * 4)
                        for _ in range(int(seconds)):
                            if load:
                                load.check()
                            silent.writeframes(second)
                        silent.writeframes(b"\x00" * (int((seconds % 1) * rate) * 4))
                    os.replace(temp_path, wav_path)
                    self.prune_decoded_cache()
                    LOG.info(f"{os.path.basename(filepath)} has no sound: made {seconds:.1f} s of silence")
                    return wav_path
                stream = container.streams.audio[0]
                out = resampler = None
                rate = 0
                skipped = 0

                def frames():
                    """Decoded audio frames. A corrupt packet is skipped (real AAC streams can
                    have the odd bad frame) instead of giving up on the whole file."""
                    nonlocal skipped
                    total = container.duration / 1e6 if container.duration else 0.0
                    for packet in container.demux(stream):
                        if load:
                            load.check()
                            if total and packet.pts is not None:
                                load.progress = min(1.0, max(0.0, float(packet.pts * packet.time_base) / total))
                        try:
                            yield from packet.decode()
                        except av.error.InvalidDataError:
                            skipped += 1

                try:
                    for frame in frames():
                        if out is None:
                            # The stream header doesn't always state the sample rate, but every
                            # decoded frame does - so open the WAV once the first frame is here
                            rate = frame.sample_rate or stream.codec_context.sample_rate
                            if not rate:
                                raise RuntimeError("Could not determine the sample rate of this file")
                            resampler = av.AudioResampler(format="s16", layout="stereo", rate=rate)
                            out = wave.open(temp_path, "wb")
                            out.setnchannels(2)
                            out.setsampwidth(2)
                            out.setframerate(rate)
                        for converted in resampler.resample(frame):
                            out.writeframes(converted.to_ndarray().tobytes())
                    if out is None:
                        raise RuntimeError("No playable audio found in this file - it may be empty or corrupt"
                                           + (f" ({skipped} unreadable audio packets)" if skipped else ""))
                    for converted in resampler.resample(None):  # flush what the resampler still holds
                        out.writeframes(converted.to_ndarray().tobytes())
                    if skipped:
                        LOG.warning(f"{os.path.basename(filepath)}: skipped {skipped} corrupt audio packets while decoding")
                finally:
                    if out is not None:
                        out.close()
        except BaseException:  # including LoadCancelled
            try:
                os.remove(temp_path)  # don't leave a half-written file behind
            except OSError:
                pass
            raise
        os.replace(temp_path, wav_path)
        self.prune_decoded_cache()
        LOG.info(f"Decoded {os.path.basename(filepath)} to WAV in {time.perf_counter() - started:.2f} s "
                 f"({os.path.getsize(wav_path) / 1048576:.1f} MB, {rate} Hz)")
        return wav_path

    @staticmethod
    def describe_video(filepath):
        """(picture, sound) of a video file as text, e.g. ('1920 x 1030, h264, 30 fps', 'aac, 44.1 kHz, 2 channels')"""
        try:
            with av.open(filepath) as container:
                video = container.streams.video[0]
                cctx = video.codec_context
                rate = video.average_rate or video.guessed_rate
                picture = f"{cctx.width} x {cctx.height}, {cctx.name}" + (f", {float(rate):g} fps" if rate else "")
                if container.streams.audio:
                    actx = container.streams.audio[0].codec_context
                    sound = f"{actx.name}, {actx.sample_rate / 1000:g} kHz, {actx.channels} channel(s)"
                else:
                    sound = "None (this video has no sound)"
                return picture, sound
        except Exception:
            return "Unknown", "Unknown"

    @staticmethod
    def describe_sample_rate(filepath):
        """The track's sample rate as text, e.g. '44.1 kHz  (CD quality)'"""
        try:
            hz = int(MutagenFile(filepath).info.sample_rate)
        except Exception:
            return "Unknown"
        khz = f"{hz / 1000:g} kHz"
        if hz == 44100:
            return f"{khz}  (CD quality)"
        if hz > 44100:
            return f"{khz}  (higher than CD quality)"
        return f"{khz}  (below CD quality)"

    def get_track_length(self, filepath, report=True):
        """Get accurate track length using mutagen"""
        try:
            ext = Path(filepath).suffix.lower()

            if ext == '.mp3':
                audio = MP3(filepath)
                return audio.info.length
            elif ext == '.wav':
                audio = WAVE(filepath)
                return audio.info.length
            elif ext == '.ogg':
                audio = OggVorbis(filepath)
                return audio.info.length
            elif ext == '.flac':
                audio = FLAC(filepath)
                return audio.info.length
            elif ext in ('.aiff', '.aif'):
                audio = AIFF(filepath)
                return audio.info.length
            elif ext == '.m4a':
                audio = MP4(filepath)
                return audio.info.length
            elif ext == '.aac':
                audio = AAC(filepath)  # raw AAC has no header with the length: this is an estimate
                return audio.info.length
            else:
                # Fallback to pygame
                try:
                    sound = pygame.mixer.Sound(filepath)
                    return sound.get_length()
                except:
                    return 180  # 3 minutes default
        except Exception as e:
            error_msg = f"Error getting track length: {str(e)}"
            LOG.error(error_msg, exc_info=True)
            if report:
                self.show_status(f"⚠ {error_msg}", duration=3000, status_type="warning")
            return 180  # 3 minutes default

    EARTH_BANDS = 24  # frequency bands shown by the Solar system visualization (mirrored left/right)
    SPEC_BANDS = 64   # bands analysed per track; each visualization takes the resolution it needs from these

    def build_spectrogram(self, audio, rate, load=None):
        """Analyse a whole track once so the visualizations (Solar system, Equalizer) can follow the real music.

        Returns, as attribute names and values for the window to take over, at ~25 frames per second, the energy in SPEC_BANDS log-spaced frequency bands
        (bass .. treble, scaled 0..1 against that band's own range in this track) and the
        overall loudness (0..1). Playback just looks the current frame up.
        """
        result = {}
        try:
            audio = np.asarray(audio, np.float32)
            audio = audio - float(np.mean(audio))
            # A low-rate copy (about 11 kHz) so the Waveform view can draw the real wave at any moment
            step = max(1, int(round(rate / 11025.0)))
            usable = (len(audio) // step) * step
            if usable > 0:
                small = audio[:usable].reshape(-1, step).mean(axis=1).astype(np.float32)
                result["viz_audio"] = small
                result["viz_audio_rate"] = rate / step
                result["viz_audio_peak"] = max(float(np.percentile(np.abs(small), 99.5)), 1e-4)
            win = 2048
            hop = max(1, int(rate / 25))
            n = (len(audio) - win) // hop + 1
            if n < 2:
                return result
            window = np.hanning(win).astype(np.float32)
            freqs = np.fft.rfftfreq(win, 1.0 / rate)
            edges = np.geomspace(40.0, min(14000.0, rate * 0.45), self.SPEC_BANDS + 1)
            slices = []
            for b in range(self.SPEC_BANDS):
                lo = max(1, int(np.searchsorted(freqs, edges[b])))
                hi = max(lo + 1, int(np.searchsorted(freqs, edges[b + 1])))
                slices.append((lo, hi))

            spec = np.empty((n, self.SPEC_BANDS), np.float32)
            rms = np.empty(n, np.float32)
            offsets = np.arange(win)
            for first in range(0, n, 400):
                if load:
                    load.check()
                last = min(n, first + 400)
                starts = np.arange(first, last) * hop
                frames = audio[starts[:, None] + offsets]
                rms[first:last] = np.sqrt(np.mean(frames * frames, axis=1))
                mags = np.abs(np.fft.rfft(frames * window, axis=1))
                for b, (lo, hi) in enumerate(slices):
                    spec[first:last, b] = mags[:, lo:hi].mean(axis=1)

            db = 20.0 * np.log10(spec + 1e-6)
            lo = np.percentile(db, 10, axis=0)
            hi = np.percentile(db, 99, axis=0)
            result["viz_spec"] = np.clip((db - lo) / np.maximum(hi - lo, 6.0), 0.0, 1.0).astype(np.float32)
            vdb = 20.0 * np.log10(rms + 1e-6)
            vlo, vhi = np.percentile(vdb, 5), np.percentile(vdb, 99)
            result["viz_vol"] = np.clip((vdb - vlo) / max(vhi - vlo, 6.0), 0.0, 1.0).astype(np.float32)
            result["viz_spec_fps"] = rate / hop
        except Exception as e:
            LOG.warning(f"Could not analyse the spectrum: {e}")
            result["viz_spec"] = None
        return result

    def viz_levels(self, bands, key, idle=0.06):
        """(levels per band 0..1, loudness 0..1) of the music playing right now, for a visualization
        that wants `bands` bands. `key` names the visualization so each keeps its own smoothing.

        Real analysis of the playing track when available; a gentle idle level when paused or
        stopped; random flicker only if the track couldn't be analysed.
        """
        prev = getattr(self, "_viz_lv", {}).get(key)
        if prev is None or len(prev) != bands:
            prev = np.zeros(bands, np.float32)
            if not hasattr(self, "_viz_lv"):
                self._viz_lv, self._viz_vol = {}, {}
            self._viz_vol[key] = 0.0
        if not self.is_playing or self.is_paused or (self.viz_spec is None and self._load is not None):
            target, vol = np.full(bands, idle, np.float32), 0.0
        elif self.viz_spec is not None and self.track_length > 0:
            pos = self.play_position() * self.viz_spec_fps
            i = int(min(max(pos, 0.0), len(self.viz_spec) - 1))
            row, vol = self.viz_spec[i], float(self.viz_vol[i])
            if bands == len(row):
                target = row
            elif bands < len(row):                              # fewer bands: average the ones that fall together
                edges = np.linspace(0, len(row), bands + 1).astype(int)
                target = np.add.reduceat(row, edges[:-1]) / np.maximum(np.diff(edges), 1)
            else:                                               # more bands: interpolate
                target = np.interp(np.linspace(0, len(row) - 1, bands), np.arange(len(row)), row)
        else:
            target, vol = np.random.random(bands).astype(np.float32) * 0.8, 0.5
        # Quick attack, slower release: bands jump with the beat and fall back smoothly
        lv = np.where(target > prev, prev + (target - prev) * 0.7, prev * 0.82 + target * 0.18)
        pv = self._viz_vol[key]
        self._viz_vol[key] = vol if vol > pv else pv * 0.85 + vol * 0.15
        self._viz_lv[key] = lv.astype(np.float32)
        return self._viz_lv[key], self._viz_vol[key]

    def earth_levels(self):
        """(levels per band 0..1, loudness 0..1) for the Solar system visualization right now"""
        return self.viz_levels(self.EARTH_BANDS, "earth")

    @staticmethod
    def decode_mono(filepath, rate, load=None):
        """All the sound of a file as one channel of float samples at `rate`, for the analysis"""
        with av.open(filepath) as container:
            stream = container.streams.audio[0]
            resampler = av.AudioResampler(format="flt", layout="mono", rate=rate)
            parts = []
            for packet in container.demux(stream):
                if load:
                    load.check()
                try:
                    frames = packet.decode()
                except av.error.InvalidDataError:
                    continue  # the odd corrupt packet: skip it
                for frame in frames:
                    parts.extend(out.to_ndarray()[0] for out in resampler.resample(frame))
            parts.extend(out.to_ndarray()[0] for out in resampler.resample(None))
        return np.concatenate(parts)

    def extract_waveform_data(self, filepath, load=None):
        """Extract waveform amplitude data from audio file with envelope detection.

        Returns (waveform, sample rate, spectrogram data from build_spectrogram). Runs on the loading thread."""
        analysis = {}
        try:
            ext = Path(filepath).suffix.lower()

            # For WAV files, we can directly read the data
            if ext == '.wav':
                with wave.open(filepath, 'rb') as wav_file:
                    # Get audio parameters
                    n_channels = wav_file.getnchannels()
                    sampwidth = wav_file.getsampwidth()
                    framerate = wav_file.getframerate()
                    n_frames = wav_file.getnframes()

                    # Read all frames
                    frames = wav_file.readframes(n_frames)

                    # Convert to numpy array
                    if sampwidth == 1:
                        dtype = np.uint8
                    elif sampwidth == 2:
                        dtype = np.int16
                    else:
                        dtype = np.int32

                    audio_data = np.frombuffer(frames, dtype=dtype)

                    # If stereo, convert to mono by averaging channels
                    if n_channels == 2:
                        audio_data = audio_data.reshape(-1, 2).mean(axis=1, dtype=np.float32)

                    # Normalize to -1 to 1
                    audio_data = audio_data.astype(np.float32)
                    max_val = np.max(np.abs(audio_data))
                    if max_val > 0:
                        audio_data = audio_data / max_val
                    analysis = self.build_spectrogram(audio_data, framerate, load)

                    # Calculate envelope using Hilbert transform for better amplitude representation
                    if SCIPY_AVAILABLE:
                        try:
                            # Downsample first to make Hilbert transform faster
                            downsample_factor = max(1, len(audio_data) // 100000)
                            downsampled = audio_data[::downsample_factor]

                            # Get envelope (amplitude) using Hilbert transform
                            analytic_signal = signal.hilbert(downsampled)
                            amplitude_envelope = np.abs(analytic_signal)

                            # Further downsample for visualization
                            target_samples = 5000  # Target number of samples for smooth visualization
                            if len(amplitude_envelope) > target_samples:
                                # Use decimation for smooth downsampling
                                decimate_factor = len(amplitude_envelope) // target_samples
                                if decimate_factor > 1:
                                    try:
                                        waveform = signal.decimate(amplitude_envelope, decimate_factor, ftype='fir')
                                    except:
                                        waveform = amplitude_envelope[::decimate_factor]
                                else:
                                    waveform = amplitude_envelope
                            else:
                                waveform = amplitude_envelope

                        except Exception as e:
                            LOG.warning(f"Hilbert transform failed, using RMS method: {e}")
                            # Fallback to RMS
                            chunk_size = max(1, len(audio_data) // 5000)
                            waveform = []
                            for i in range(0, len(audio_data), chunk_size):
                                chunk = audio_data[i:i+chunk_size]
                                rms = np.sqrt(np.mean(chunk**2))
                                waveform.append(rms)
                            waveform = np.array(waveform)
                    else:
                        # scipy not available, use RMS method
                        chunk_size = max(1, len(audio_data) // 5000)
                        waveform = []
                        for i in range(0, len(audio_data), chunk_size):
                            chunk = audio_data[i:i+chunk_size]
                            rms = np.sqrt(np.mean(chunk**2))
                            waveform.append(rms)
                        waveform = np.array(waveform)

                    return waveform, framerate, analysis

            else:
                # Other formats (MP3, OGG, FLAC, AIFF) are decoded with PyAV. pygame.mixer.Sound is only the fallback:
                # it keeps the mixer locked while it decodes, so the window waits on its next "is it still playing?"
                audio_data, rate = None, 44100
                if AV_AVAILABLE:
                    try:
                        audio_data = self.decode_mono(filepath, rate, load)
                    except Exception as e:
                        LOG.warning(f"Could not extract audio from {ext} file with PyAV: {e}")
                try:
                    if audio_data is None:
                        audio_array = pygame.sndarray.array(pygame.mixer.Sound(filepath))
                        # Convert to mono if stereo
                        if len(audio_array.shape) > 1:
                            audio_data = audio_array.mean(axis=1, dtype=np.float32)
                        else:
                            audio_data = audio_array.astype(np.float32)
                        mixer_init = pygame.mixer.get_init()
                        rate = mixer_init[0] if mixer_init else 44100

                    # Normalize
                    max_val = np.max(np.abs(audio_data))
                    if max_val > 0:
                        audio_data = audio_data / max_val
                    analysis = self.build_spectrogram(audio_data, rate, load)

                    # Calculate RMS envelope in chunks
                    chunk_size = max(1, len(audio_data) // 5000)
                    waveform = []
                    for i in range(0, len(audio_data), chunk_size):
                        if load:
                            load.check()
                        chunk = audio_data[i:i+chunk_size]
                        rms = np.sqrt(np.mean(chunk**2))
                        waveform.append(rms)
                    waveform = np.array(waveform)

                    return waveform, rate, analysis

                except Exception as e:
                    LOG.warning(f"Could not extract audio from {ext} file: {e}")
                    # Fallback: create estimated waveform based on duration
                    duration = self.get_track_length(filepath, report=False)
                    samples = int(duration * 100)
                    waveform = np.random.random(samples) * 0.3 + 0.2
                    return waveform, 44100, analysis

        except Exception as e:
            error_msg = f"Error extracting waveform: {str(e)}"
            LOG.error(error_msg, exc_info=True)
            # Return empty waveform on error
            return np.zeros(1000), 44100, analysis

    def toggle_play(self):
        LOG.info(f"Play/Pause pressed (playing={self.is_playing}, paused={self.is_paused}, tracks={len(self.playlist)})")
        if not self.playlist:
            self.show_status("⚠ Playlist is empty. Add music files first.", status_type="warning")
            return

        if self._load is not None and self._load.starting:
            self.show_status("⏳ Still preparing this track - it starts by itself (Stop cancels)", 3000)
            return

        if not self.is_playing:
            # Start playing
            if self.current_track_index == -1:
                self.current_track_index = 0
            self.load_and_play()
        elif self.is_paused:
            # Resume
            pygame.mixer.music.unpause()
            self.is_paused = False
            # Update button to show pause
            if self.pause_image:
                self.play_button.configure(image=self.pause_image)
            elif not self.play_image:
                self.play_button.configure(text="⏸")
            self.viz_running = True

            # The time spent paused doesn't count: restart the elapsed-time clock from where the sound stopped
            self.set_clock(self.media_position())

            self.show_status("▶ Resumed", status_type="info")
        else:
            # Pause
            pygame.mixer.music.pause()
            self.is_paused = True
            # Update button to show play
            if self.play_image:
                self.play_button.configure(image=self.play_image)
            elif not self.pause_image:
                self.play_button.configure(text="▶")
            self.viz_running = False
            self._paused_viz_size = (self.viz_canvas.winfo_width(), self.viz_canvas.winfo_height())
            self.show_status("⏸ Paused", status_type="info")

    def stop(self):
        LOG.info("Stop pressed")
        self.cancel_track_load()
        self.cancel_speed_job()
        pygame.mixer.music.stop()
        self.stop_video()
        self.is_playing = False
        self.is_paused = False
        self.viz_running = False
        # Update button to show play
        if self.play_image:
            self.play_button.configure(image=self.play_image)
        else:
            self.play_button.configure(text="▶")
        self.progress_slider.set(0)
        self.update_playlist_display()
        self.show_status("⏹ Stopped", status_type="info")

    def next_track(self):
        LOG.info(f"Next track (shuffle={self.shuffle_enabled}, from index {self.current_track_index})")
        if not self.playlist:
            return

        if self.shuffle_enabled:
            # Random next track
            import random
            if len(self.playlist) > 1:
                # Pick a random track that's not the current one
                available_indices = [i for i in range(len(self.playlist)) if i != self.current_track_index]
                self.current_track_index = random.choice(available_indices)
            else:
                self.current_track_index = 0
        else:
            # Sequential next track
            self.current_track_index = (self.current_track_index + 1) % len(self.playlist)

        self.load_and_play()

    def previous_track(self):
        LOG.info(f"Previous track (shuffle={self.shuffle_enabled}, from index {self.current_track_index})")
        if not self.playlist:
            return

        if self.shuffle_enabled:
            # Random previous track (same as next in shuffle mode)
            import random
            if len(self.playlist) > 1:
                available_indices = [i for i in range(len(self.playlist)) if i != self.current_track_index]
                self.current_track_index = random.choice(available_indices)
            else:
                self.current_track_index = 0
        else:
            # Sequential previous track
            self.current_track_index = (self.current_track_index - 1) % len(self.playlist)

        self.load_and_play()

    def set_toggle_button(self, button, active):
        """Style a toggle button (shuffle / repeat): the normal blue, or - when switched on -
        the same blue with a bright cyan ring, so it stands out without clashing with the theme"""
        if active:
            button.configure(fg_color=("#3B8ED0", "#1F6AA5"), hover_color=("#4A9BDD", "#2A7AB9"),
                             border_width=2, border_color=("#00A5E0", "#5BD1FF"))
        else:
            button.configure(fg_color=("#3B8ED0", "#1F6AA5"), hover_color=("#36719F", "#144870"),
                             border_width=0)

    def toggle_shuffle(self):
        """Toggle shuffle mode"""
        LOG.info(f"Shuffle toggled (was {self.shuffle_enabled})")
        self.shuffle_enabled = not self.shuffle_enabled

        # Update button color and disable repeat if shuffle is enabled
        if self.shuffle_enabled:
            # Disable repeat mode (mutually exclusive)
            if self.repeat_enabled:
                self.repeat_enabled = False
                self.set_toggle_button(self.repeat_button, False)
                self.repeat_var.set(False)

            self.set_toggle_button(self.shuffle_button, True)
            self.show_status("🔀 Shuffle enabled")
        else:
            self.set_toggle_button(self.shuffle_button, False)
            self.show_status("🔀 Shuffle disabled")

        # Update settings tab variable
        self.shuffle_var.set(self.shuffle_enabled)

        # Save settings
        self.save_settings()

    def toggle_repeat(self):
        """Toggle repeat mode"""
        LOG.info(f"Repeat toggled (was {self.repeat_enabled})")
        self.repeat_enabled = not self.repeat_enabled

        # Update button color and disable shuffle if repeat is enabled
        if self.repeat_enabled:
            # Disable shuffle mode (mutually exclusive)
            if self.shuffle_enabled:
                self.shuffle_enabled = False
                self.set_toggle_button(self.shuffle_button, False)
                self.shuffle_var.set(False)

            self.set_toggle_button(self.repeat_button, True)
            self.show_status("🔁 Repeat enabled")
        else:
            self.set_toggle_button(self.repeat_button, False)
            self.show_status("🔁 Repeat disabled")

        # Update settings tab variable
        self.repeat_var.set(self.repeat_enabled)

        # Save settings
        self.save_settings()

    def change_volume(self, value):
        self.volume = float(value)
        pygame.mixer.music.set_volume(self.volume)
        self.volume_value_label.configure(text=f"{int(self.volume * 100)}%")

    def on_slider_press(self, event):
        """Called when user presses mouse on slider"""
        self.seeking = True

    def on_slider_move(self, value):
        """Called when slider is moved"""
        if self.seeking and self.is_playing and self.track_length > 0:
            # Update time label while dragging
            position = (float(value) / 100) * self.track_length
            self.time_label_start.configure(text=self.format_time(position))

    def on_slider_release(self, event):
        """Called when user releases mouse from slider"""
        if self.seeking and self.is_playing and self.track_length > 0:
            value = self.progress_slider.get()
            self.seek_to((float(value) / 100) * self.track_length)
        self.seeking = False

    def seek_to(self, position):
        """Jump to `position` seconds in the track that is playing (or paused); used by the progress slider,
        the full-screen slider and the full-screen arrow keys"""
        if not (self.is_playing and self.track_length > 0 and 0 <= self.current_track_index < len(self.playlist)):
            return
        position = min(max(float(position), 0.0), max(self.track_length - 0.5, 0.0))
        track = self.playlist[self.current_track_index]
        pygame.mixer.music.stop()               # Reload and play from the new position
        try:
            self.current_play_path = self.current_play_path or self.playable_path(track)
            self.play_from(position)
            self.seek_video(position)

            # The progress loop is idle while paused, so show the new position right away
            self.progress_slider.set(position / self.track_length * 100)
            self.time_label_start.configure(text=self.format_time(position))
            self.show_status(f"⏩ Seeked to {self.format_time(position)}")
        except Exception as e:
            error_msg = f"Error seeking: {str(e)}"
            LOG.error(error_msg, exc_info=True)
            self.show_status(f"✗ {error_msg}", duration=5000, status_type="error")

    def seek_relative(self, seconds):
        """Jump forward (positive) or back (negative) from where the sound is now"""
        if self.is_playing and self.track_length > 0:
            self.seek_to(self.media_position() + seconds)

    # ---------------------------------------------------------------- Playback speed
    def play_position(self):
        """Seconds of the track reached by now, going by the clock (see set_clock)"""
        return (time.time() - self.track_start_time) * self.play_speed

    def set_clock(self, position):
        """The track is at `position` seconds now"""
        self.track_start_time = time.time() - position / self.play_speed

    def speed_file(self, source, speed=None):
        """The file the mixer plays for `source` at `speed` (by default the speed in use)"""
        speed = self.play_speed if speed is None else speed
        return source if speed == 1.0 else playback_speed.stretched_path(SPEED_CACHE_DIRECTORY, source, speed)

    def speed_ready(self, source):
        return self.wanted_speed == 1.0 or os.path.exists(self.speed_file(source, self.wanted_speed))

    def make_speed_file(self, source, speed, job):
        """Background thread: write the copy of `source` at `speed`, unless it is there already"""
        target = self.speed_file(source, speed)
        if os.path.exists(target):
            return
        started = time.perf_counter()
        job.progress = 0.0
        playback_speed.stretch(source, target, speed, job.check, lambda done: setattr(job, "progress", done))
        LOG.info(f"Prepared {speed:g}x in {time.perf_counter() - started:.2f} s "
                 f"({os.path.getsize(target) / 1048576:.1f} MB)")
        try:        # keep only the newest few: they are large
            files = sorted((os.path.join(SPEED_CACHE_DIRECTORY, f) for f in os.listdir(SPEED_CACHE_DIRECTORY)
                            if f.endswith(".wav")), key=os.path.getmtime, reverse=True)
            for stale in files[4:]:
                os.remove(stale)
        except OSError:
            pass        # e.g. the one the mixer has open

    def play_from(self, position):
        """Load the current track at the speed in use and play it from `position` seconds (paused stays paused)"""
        pygame.mixer.music.load(self.speed_file(self.current_play_path))
        pygame.mixer.music.play(start=position / self.play_speed)
        self.set_clock(position)
        self.play_offset = position
        if self.is_paused:
            pygame.mixer.music.pause()

    def set_speed(self, speed):
        """Play at `speed` from now on (1.0 is normal)"""
        speed = playback_speed.clamp(speed)
        if speed == self.wanted_speed:
            return
        if not AV_AVAILABLE:
            self.show_status("✗ Playback speed needs the 'av' package - run: pip install av", 5000, "error")
            self.show_speed()
            return
        LOG.info(f"Playback speed -> {speed:g}x")
        self.wanted_speed = speed
        self.show_speed()
        self.cancel_speed_job()
        if self._load is not None and self._load.starting:
            self.cancel_track_load()                # still being prepared: start over for this speed
            self.load_and_play()
        elif self.is_playing:                       # playing or paused
            self.change_speed_of_current()
        else:
            self.show_status(f"✓ Playback speed: {playback_speed.label(speed)}")

    def change_speed_of_current(self):
        """Bring the track in the mixer to the chosen speed; it keeps playing while the sound is being prepared"""
        speed, source = self.wanted_speed, self.current_play_path
        if speed == self.play_speed or not source:
            return
        self.cancel_speed_job()
        if speed == 1.0 or os.path.exists(self.speed_file(source, speed)):
            self.switch_speed(speed)
            return
        job = TrackLoad(source, source)
        job.speed = speed
        job.thread = threading.Thread(target=self._run_speed_job, args=(job,), name="SonaraSpeed", daemon=True)
        self._speed_job = job
        self._load_threads.append(job.thread)       # so a rename or closing waits until the file is let go
        job.thread.start()
        self.poll_speed_job(job)

    def _run_speed_job(self, job):
        """Background thread: no Tk calls in here"""
        try:
            self.make_speed_file(job.play_path, job.speed, job)
        except LoadCancelled:
            LOG.debug(f"Stopped preparing {job.speed:g}x")
        except Exception as e:
            job.error = e
            LOG.error(f"Could not prepare {job.speed:g}x for {job.play_path}", exc_info=True)

    def poll_speed_job(self, job):
        if job is not self._speed_job:
            return
        if job.thread.is_alive():
            message = f"⏳ Preparing {job.speed:g}x... {int(job.progress * 100)}%"
            if self.status_bar.cget("text") != message:
                self.status_bar.configure(text=message)
            self.after(100, self.poll_speed_job, job)
            return
        self._speed_job = None
        if job.error is not None:
            self.wanted_speed = self.play_speed
            self.show_speed()
            self.show_status(f"✗ Could not change the speed: {job.error}", 5000, "error")
        elif self.is_playing and job.play_path == self.current_play_path:
            self.switch_speed(job.speed)

    def switch_speed(self, speed):
        """Go on from the same place with the sound at `speed` (its file exists)"""
        position = min(self.media_position(), max(self.track_length - 0.5, 0.0))   # read before the speed changes
        pygame.mixer.music.stop()
        try:
            self.play_speed = speed
            self.play_from(position)
            self.show_status(f"✓ Playback speed: {playback_speed.label(speed)}")
        except Exception as e:
            LOG.error(f"Could not play at {speed:g}x", exc_info=True)
            self.play_speed = self.wanted_speed = 1.0
            self.show_speed()
            self.play_from(position)
            self.show_status(f"✗ Could not change the speed: {e}", 5000, "error")
        if self.video_player is not None:
            self.video_player.speed = self.play_speed

    def cancel_speed_job(self):
        job, self._speed_job = self._speed_job, None
        if job is not None:
            job.cancel()

    def show_speed(self):
        """Write the chosen speed on the buttons and the panel"""
        self.speed_button.configure(text=f"Playback speed: {playback_speed.label(self.wanted_speed)}")
        fs = getattr(self, "fs_controls", None)
        if fs is not None:
            fs["speed"].configure(text=f"{self.wanted_speed:g}x")
        if self.speed_panel is not None:
            self.speed_panel.set_value(self.wanted_speed)

    def toggle_speed_panel(self, window, button):
        """Open the speed panel above `button` in `window`, or close it"""
        if self.speed_panel is not None:
            opened_by = self.speed_panel.button
            self.close_speed_panel()
            if opened_by is button:
                return
        panel = playback_speed.SpeedPanel(window, self.wanted_speed, self.set_speed, self.close_speed_panel)
        panel.button = button
        window.update_idletasks()
        width, height = panel.winfo_reqwidth(), panel.winfo_reqheight()
        x = button.winfo_rootx() - window.winfo_rootx() + (button.winfo_width() - width) // 2
        x = max(8, min(x, window.winfo_width() - width - 8))
        y = button.winfo_rooty() - window.winfo_rooty() - height - 8
        if y < 8:       # no room above: below the button
            y = button.winfo_rooty() - window.winfo_rooty() + button.winfo_height() + 8
        scale = panel._get_widget_scaling()
        panel.place(x=x / scale, y=y / scale)
        panel.lift()
        self.speed_panel = panel

    def close_speed_panel(self):
        panel, self.speed_panel = self.speed_panel, None
        if panel is not None:
            panel.destroy()

    def close_speed_panel_on_click(self, event):
        """A click anywhere outside the speed panel and its button closes the panel"""
        panel = self.speed_panel
        if panel is None:
            return
        widget = str(event.widget)
        for inside in (panel, panel.button):
            if widget == str(inside) or widget.startswith(f"{inside}."):
                return
        self.close_speed_panel()

    def schedule_playlist_fit(self):
        """Coalesce resize events into a single playlist height adjustment"""
        if not self._playlist_fit_pending:
            self._playlist_fit_pending = True
            self.after(30, self.fit_playlist_height)

    def fit_playlist_height(self):
        """Grow the playlist to fill spare vertical room; below the minimum, the page scrolls"""
        self._playlist_fit_pending = False
        try:
            min_height = 150
            frame = self.player_content_frame
            frame.update_idletasks()  # make sure reqheight reflects the latest layout
            viewport = frame._parent_canvas.winfo_height()
            current = int(self.playlist_box.cget("height"))
            # Everything on the page except the playlist text area itself
            other = frame.winfo_reqheight() - current
            target = max(min_height, viewport - other - 4)
            if abs(target - current) > 2:
                self.playlist_box.configure(height=target)
                # Re-check once the new size has been laid out
                self.schedule_playlist_fit()
        except Exception as e:
            LOG.warning(f"Playlist fit error: {e}", exc_info=True)

    # ---- Visualization / video area: enlarge in the window, full screen, right-click menu ----

    def viz_height_limits(self):
        """(lowest, highest) height of the visualization / video area in the window; a video picks its own height
        between them, a visualization uses the lowest"""
        return (520, 900) if self.viz_expanded else (280, 560)

    def ctk_icon(self, name, size=(18, 18)):
        """A CTkImage made from images/<name>.png (None when the file is missing)"""
        cache = self.__dict__.setdefault("_ctk_icons", {})
        key = (name, size)
        if key not in cache:
            try:
                im = Image.open(os.path.join(self.images_dir, name + ".png")).convert("RGBA")
                cache[key] = ctk.CTkImage(light_image=im, dark_image=im, size=size)
            except Exception:
                LOG.debug(f"Icon {name} not available", exc_info=True)
                cache[key] = None
        return cache[key]

    def toggle_viz_expanded(self):
        self.set_viz_expanded(not self.viz_expanded)

    def set_viz_expanded(self, expanded):
        """Make the visualization / video area taller in the player window, or back to its original size"""
        LOG.info(f"Visualization area {'enlarged' if expanded else 'restored to its original size'}")
        self.viz_expanded = bool(expanded)
        try:
            canvas = self.main_viz_canvas()
            player = self.video_player
            if player is not None and player.width:
                self._video_sized = False        # video_tick gives it the video's shape within the new limits
            else:
                canvas.configure(height=self.viz_height_limits()[0])
            icon = self.ctk_icon("restore" if self.viz_expanded else "expand")
            label = "Restore size" if self.viz_expanded else "Enlarge"
            self.viz_expand_button.configure(text=(" " + label) if icon else label, image=icon)
            self.matrix_size = None              # let the matrix rain rebuild for the new size
            self.schedule_playlist_fit()
        except tk.TclError:
            pass

    def show_viz_menu(self, event):
        """Right-click menu of the visualization / video area"""
        win = getattr(self, "viz_fullscreen_window", None)
        light = ctk.get_appearance_mode() == "Light" and win is None
        bg, fg, active_bg, active_fg = (("#f4f4f4", "#1a1a1a", "#3a7ebf", "#ffffff") if light else
                                        ("#2b2b2b", "#e6e6e6", "#1f6aa5", "#ffffff"))
        menu = tk.Menu(win or self, tearoff=0, bg=bg, fg=fg, activebackground=active_bg, activeforeground=active_fg,
                       bd=0, relief="flat", activeborderwidth=0, font=("Segoe UI", 10))

        def add(label, icon, command, accelerator=None):
            img = self.menu_icon(icon)
            menu.add_command(label="  " + label, image=img, compound="left" if img else "none", command=command,
                             accelerator=accelerator)

        if win is not None:
            add("Exit Full Screen", "restore", self.exit_viz_fullscreen, "Esc")
            menu.add_separator()
            playing = self.is_playing and not self.is_paused
            add("Pause" if playing else "Play", "pause" if playing else "play", self.toggle_play, "Space")
            self.fs_show()
        else:
            add("Full Screen", "fullscreen", self.enter_viz_fullscreen, "Double-click")
            if self.viz_expanded:
                add("Restore original size", "restore", self.toggle_viz_expanded)
            else:
                add("Enlarge", "expand", self.toggle_viz_expanded)
        menu.add_separator()
        add("Copy image to clipboard", "copy_image", lambda: self.viz_image_action("copy"))
        add("Save Image As...", "save_image", lambda: self.viz_image_action("save"))
        self._viz_menu = menu
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    # ---- Copy / save the picture of the visualization or video ----

    @staticmethod
    def video_frame_at(path, position):
        """The video picture that is on screen at `position` seconds, at the video's own size (a PIL image)"""
        with av.open(path) as container:
            stream = container.streams.video[0]
            time_base = float(stream.time_base)
            if position > 0.5:
                container.seek(int(position / time_base), stream=stream, backward=True)
            chosen = None
            for frame in container.decode(stream):
                t = frame.pts * time_base if frame.pts is not None else None
                if chosen is not None and t is not None and t > position + 0.005:
                    break
                chosen = frame
            return chosen.to_image() if chosen is not None else None

    def capture_viz_image(self):
        """(PIL image, suggested file name) for what the visualization area shows now: the exact video picture at
        its full size, or a screen grab of the visualization. (None, '') when it cannot be captured."""
        track = ""
        if 0 <= self.current_track_index < len(self.playlist):
            track = os.path.splitext(os.path.basename(self.playlist[self.current_track_index]))[0]
        track = track or "Sonara"
        player = self.video_player
        if player is not None:
            position = self.media_position()
            image = None
            if AV_AVAILABLE:
                try:
                    image = self.video_frame_at(player.path, position)
                except Exception:
                    LOG.warning("Could not decode the video picture at full size, using the one on screen", exc_info=True)
            if image is None and getattr(self, "_video_last_picture", None) is not None:
                image = self._video_last_picture.copy()
            if image is not None:
                minutes, seconds = divmod(int(position), 60)
                return image, f"{track} - {minutes}m{seconds:02d}s"
        from PIL import ImageGrab
        canvas = self.viz_canvas
        canvas.update()
        x, y = canvas.winfo_rootx(), canvas.winfo_rooty()
        image = ImageGrab.grab(bbox=(x, y, x + canvas.winfo_width(), y + canvas.winfo_height()), all_screens=True)
        return image, f"{track} - {viz_label(self.visualization_mode)}"

    def copy_image_to_clipboard(self, image):
        """Put a PIL image on the Windows clipboard (as a bitmap, plus a PNG for programs that prefer it)"""
        import io
        rgb = image.convert("RGB")
        buffer = io.BytesIO()
        rgb.save(buffer, "BMP")
        dib = buffer.getvalue()[14:]                      # a clipboard bitmap is a BMP file without its 14-byte header
        buffer = io.BytesIO()
        rgb.save(buffer, "PNG")
        png = buffer.getvalue()

        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.RegisterClipboardFormatW.argtypes = [ctypes.c_wchar_p]

        def place(fmt, data):
            handle = kernel32.GlobalAlloc(0x0002, len(data))          # GMEM_MOVEABLE
            if not handle:
                raise MemoryError("Not enough memory for the clipboard")
            pointer = kernel32.GlobalLock(handle)
            ctypes.memmove(pointer, data, len(data))
            kernel32.GlobalUnlock(handle)
            if not user32.SetClipboardData(fmt, handle):
                raise OSError("The clipboard did not accept the image")

        for _ in range(10):                               # another program may hold the clipboard for a moment
            if user32.OpenClipboard(self.winfo_id()):
                break
            time.sleep(0.05)
        else:
            raise OSError("The clipboard is in use by another program")
        try:
            user32.EmptyClipboard()
            place(8, dib)                                 # CF_DIB
            place(user32.RegisterClipboardFormatW("PNG"), png)
        finally:
            user32.CloseClipboard()

    def viz_image_action(self, action):
        """Copy the picture of the visualization / video to the clipboard ('copy') or save it as a file ('save').
        Waits a moment so the right-click menu is gone from the screen first."""
        fs = self.fs_controls
        if fs is not None:
            self.fs_hide()                                 # the control bar must not be in the picture
        else:
            try:
                self.player_content_frame._parent_canvas.yview_moveto(0)   # the visualization is at the top
            except tk.TclError:
                pass
        self._capturing_image = True
        self.update_idletasks()
        self.after(250, lambda: self.finish_viz_image_action(action))

    def finish_viz_image_action(self, action):
        win = getattr(self, "viz_fullscreen_window", None)
        parent = win or self
        try:
            try:
                image, name = self.capture_viz_image()
            finally:
                self._capturing_image = False
                self.fs_show()
            if image is None:
                raise RuntimeError("There is no picture to capture")
            if action == "copy":
                self.copy_image_to_clipboard(image)
                LOG.info(f"Image copied to the clipboard ({image.width}x{image.height})")
                self.viz_notice("✓ Image copied to the clipboard")
            else:
                name = "".join(c for c in name if c not in INVALID_FILENAME_CHARS).strip() or "Sonara image"
                folder = getattr(self, "last_image_folder", None)
                if not folder or not os.path.isdir(folder):
                    folder = os.path.join(os.path.expanduser("~"), "Pictures")
                    if not os.path.isdir(folder):
                        folder = os.path.expanduser("~")
                path = filedialog.asksaveasfilename(
                    parent=parent, title="Save Image As", initialdir=folder, initialfile=name,
                    defaultextension=".png", filetypes=[("PNG image", "*.png"), ("JPEG image", "*.jpg *.jpeg"),
                                                        ("Bitmap image", "*.bmp"), ("All files", "*.*")])
                if not path:
                    return
                self.last_image_folder = os.path.dirname(path)
                if path.lower().endswith((".jpg", ".jpeg")):
                    image.convert("RGB").save(path, quality=95)
                elif path.lower().endswith(".bmp"):
                    image.convert("RGB").save(path)
                else:
                    image.save(path, "PNG")
                LOG.info(f"Image saved: {path} ({image.width}x{image.height})")
                self.viz_notice(f"✓ Image saved: {os.path.basename(path)}")
        except Exception as e:
            LOG.error(f"Image {action} failed: {e}", exc_info=True)
            messagebox.showerror("Sonara", f"The image could not be {'copied' if action == 'copy' else 'saved'}:\n{e}",
                                 parent=parent)

    def viz_notice(self, text):
        """Tell the user what happened: in the status bar, and on the picture too when in Full Screen"""
        self.show_status(text)
        win = getattr(self, "viz_fullscreen_window", None)
        if win is not None and win.winfo_exists():
            label = tk.Label(win, text=text, bg="#0a0a0a", fg="#dddddd", font=("Arial", 14), padx=12, pady=6)
            label.place(relx=0.5, y=15, anchor="n")
            win.after(2500, lambda: label.winfo_exists() and label.destroy())

    def enter_viz_fullscreen(self):
        """Show the visualization (or the video) on a borderless full-screen window, with a control bar that hides
        itself when the mouse stands still (Esc to exit)"""
        LOG.info("Entering full-screen visualization")
        if getattr(self, "viz_fullscreen_window", None) is not None:
            return

        win = tk.Toplevel(self)
        win.configure(bg="#0a0a0a")
        win.attributes("-fullscreen", True)
        win.attributes("-topmost", True)
        win.configure(cursor="arrow")

        canvas = tk.Canvas(win, bg="#0a0a0a", highlightthickness=0)
        canvas.pack(fill="both", expand=True)

        hint = tk.Label(
            win, text="Press Esc (or double-click) to exit full screen  -  right-click for the menu",
            bg="#0a0a0a", fg="#888888", font=("Arial", 12)
        )
        hint.place(relx=0.5, y=15, anchor="n")
        win.after(3000, lambda: hint.winfo_exists() and hint.destroy())

        win.bind("<Escape>", lambda e: self.close_speed_panel() if self.speed_panel else self.exit_viz_fullscreen())
        canvas.bind("<Double-Button-1>", lambda e: self.exit_viz_fullscreen())
        canvas.bind("<Button-3>", self.show_viz_menu)
        win.bind("<space>", lambda e: (self.toggle_play(), self.fs_show(), "break")[2])
        win.bind("<Left>", lambda e: (self.seek_relative(-5), self.fs_show(), "break")[2])
        win.bind("<Right>", lambda e: (self.seek_relative(5), self.fs_show(), "break")[2])
        win.bind("<Up>", lambda e: (self.nudge_volume(0.05), self.fs_show(), "break")[2])
        win.bind("<Down>", lambda e: (self.nudge_volume(-0.05), self.fs_show(), "break")[2])
        win.protocol("WM_DELETE_WINDOW", self.exit_viz_fullscreen)

        # All draw_* methods render to self.viz_canvas, so just point it at the new canvas
        self.viz_canvas_normal = self.viz_canvas
        self.viz_canvas = canvas
        self.viz_fullscreen_window = win
        self.build_fullscreen_controls(win, canvas)
        win.focus_force()

    def exit_viz_fullscreen(self):
        """Close the full-screen visualization and return to the normal player"""
        LOG.info("Leaving full-screen visualization")
        win = getattr(self, "viz_fullscreen_window", None)
        if win is None:
            return
        self.close_speed_panel()
        self.fs_controls = None                  # stops the control bar's timer
        self.seeking = False
        self.viz_canvas = self.viz_canvas_normal
        self.viz_fullscreen_window = None
        win.destroy()
        self.matrix_size = None  # force matrix rain to rebuild for the smaller canvas
        self.focus_force()

    FULLSCREEN_HIDE_AFTER = 3.0   # seconds without mouse movement before the full-screen controls hide

    def build_fullscreen_controls(self, win, canvas):
        """The control bar along the bottom of the full-screen window: time and seek slider, previous / play-pause /
        stop / next, volume and Exit Full Screen. It hides after FULLSCREEN_HIDE_AFTER seconds without mouse movement
        and shows again as soon as the mouse moves."""
        light_text = "#e6e6e6"
        bar = ctk.CTkFrame(win, fg_color="#151515", corner_radius=0)

        top = ctk.CTkFrame(bar, fg_color="transparent")
        top.pack(fill="x", padx=24, pady=(14, 2))
        start = ctk.CTkLabel(top, text=self.time_label_start.cget("text"), width=56, text_color=light_text)
        start.pack(side="left")
        end = ctk.CTkLabel(top, text=self.time_label_end.cget("text"), width=56, text_color=light_text)
        end.pack(side="right")
        slider = ctk.CTkSlider(top, from_=0, to=100, fg_color="#3a3a3a", command=self.fs_slider_moved)
        slider.pack(side="left", fill="x", expand=True, padx=8)
        slider.set(self.progress_slider.get())
        slider.bind("<ButtonPress-1>", self.fs_slider_pressed)
        slider.bind("<ButtonRelease-1>", self.fs_slider_released)

        row = ctk.CTkFrame(bar, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=(4, 14))
        row.grid_columnconfigure(0, weight=1, uniform="fs")
        row.grid_columnconfigure(2, weight=1, uniform="fs")

        def button(parent, image, text, command, width, height=38, size=18):
            return ctk.CTkButton(parent, text="" if image else text, image=image, width=width, height=height,
                                 font=ctk.CTkFont(size=size), command=command)

        # volume (left)
        volume_box = ctk.CTkFrame(row, fg_color="transparent")
        volume_box.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(volume_box, text="" if self.volume_image else "🔊", image=self.volume_image,
                     text_color=light_text).pack(side="left", padx=(0, 6))
        volume = ctk.CTkSlider(volume_box, from_=0, to=1, width=150, fg_color="#3a3a3a", command=self.fs_volume_moved)
        volume.pack(side="left")
        volume.set(self.volume)
        percent = ctk.CTkLabel(volume_box, text=f"{int(self.volume * 100)}%", width=44, text_color=light_text)
        percent.pack(side="left", padx=(6, 0))

        # transport (centre)
        transport = ctk.CTkFrame(row, fg_color="transparent")
        transport.grid(row=0, column=1)
        button(transport, self.fast_backward_image, "⏮", self.previous_track, 60).pack(side="left", padx=5)
        playing = self.is_playing and not self.is_paused
        play = button(transport, self.pause_image if playing else self.play_image, "⏸" if playing else "▶",
                      self.toggle_play, 80, height=46, size=24)
        play.pack(side="left", padx=5)
        button(transport, self.stop_image, "⏹", self.stop, 60).pack(side="left", padx=5)
        button(transport, self.fast_forward_image, "⏭", self.next_track, 60).pack(side="left", padx=5)

        # exit (right)
        restore = self.ctk_icon("restore")
        right = ctk.CTkFrame(row, fg_color="transparent")
        right.grid(row=0, column=2, sticky="e")
        exit_button = ctk.CTkButton(right, text=" Exit Full Screen" if restore else "Exit Full Screen", image=restore,
                                    compound="left", width=150, height=38, command=self.exit_viz_fullscreen)
        exit_button.pack(side="right")
        speed = ctk.CTkButton(right, text=f"{self.wanted_speed:g}x", width=70, height=38,
                              command=lambda: self.toggle_speed_panel(win, speed))
        speed.pack(side="right", padx=(0, 10))

        fs = {"win": win, "canvas": canvas, "bar": bar, "start": start, "end": end, "slider": slider,
              "play": play, "volume": volume, "percent": percent, "dragging": False, "visible": False,
              "last_move": time.monotonic(), "pointer": None, "playing": playing, "speed": speed}
        self.fs_controls = fs
        win.bind("<Motion>", self.fs_on_motion)
        win.bind("<ButtonPress>", lambda e: self.fs_show(), add="+")
        self.fs_show()
        self.fs_tick(fs)

    def fs_show(self):
        """Show the full-screen controls (and the mouse pointer) and restart the 'hide when idle' wait"""
        fs = self.fs_controls
        if fs is None or getattr(self, "_capturing_image", False):
            return
        fs["last_move"] = time.monotonic()
        if not fs["visible"]:
            fs["visible"] = True
            fs["bar"].place(relx=0, rely=1.0, relwidth=1.0, anchor="sw")
            fs["win"].configure(cursor="arrow")
            fs["canvas"].configure(cursor="arrow")
            self.fs_refresh(fs)

    def fs_hide(self):
        """Hide the full-screen controls and the mouse pointer"""
        fs = self.fs_controls
        if fs is None or not fs["visible"]:
            return
        fs["visible"] = False
        fs["bar"].place_forget()
        fs["win"].configure(cursor="none")
        fs["canvas"].configure(cursor="none")

    def fs_on_motion(self, event):
        """Mouse moved in the full-screen window: show the controls (tiny jitters of 1 px are ignored)"""
        fs = self.fs_controls
        if fs is None:
            return
        last = fs["pointer"]
        if last is None or abs(event.x_root - last[0]) >= 2 or abs(event.y_root - last[1]) >= 2:
            fs["pointer"] = (event.x_root, event.y_root)
            self.fs_show()

    def fs_refresh(self, fs):
        """Copy the player's state (position, play/pause, volume) onto the full-screen controls"""
        if not fs["dragging"]:
            value = self.progress_slider.get()
            if abs(fs["slider"].get() - value) > 0.05:
                fs["slider"].set(value)
            for key, source in (("start", self.time_label_start), ("end", self.time_label_end)):
                text = source.cget("text")
                if fs[key].cget("text") != text:
                    fs[key].configure(text=text)
        playing = self.is_playing and not self.is_paused
        if playing != fs["playing"]:
            fs["playing"] = playing
            image = self.pause_image if playing else self.play_image
            if image:
                fs["play"].configure(image=image)
            else:
                fs["play"].configure(text="⏸" if playing else "▶")
        if abs(fs["volume"].get() - self.volume) > 0.01:
            fs["volume"].set(self.volume)
        percent = f"{int(self.volume * 100)}%"
        if fs["percent"].cget("text") != percent:
            fs["percent"].configure(text=percent)

    def fs_tick(self, fs):
        """Every 100 ms: keep the controls up to date and hide them after a few seconds without mouse movement"""
        if self.fs_controls is not fs:
            return
        try:
            win = fs["win"]
            if not win.winfo_exists():
                return
            if self.speed_panel is not None:
                fs["last_move"] = time.monotonic()    # keep the bar while choosing
            if fs["visible"]:
                self.fs_refresh(fs)
                if not fs["dragging"]:
                    bar = fs["bar"]
                    x, y = win.winfo_pointerxy()
                    left, top = bar.winfo_rootx(), bar.winfo_rooty()
                    if left <= x < left + bar.winfo_width() and top <= y < top + bar.winfo_height():
                        fs["last_move"] = time.monotonic()           # the pointer rests on the bar: keep it
                    elif time.monotonic() - fs["last_move"] >= self.FULLSCREEN_HIDE_AFTER:
                        self.fs_hide()
            win.after(100, lambda: self.fs_tick(fs))
        except tk.TclError:
            pass

    def fs_slider_pressed(self, event):
        fs = self.fs_controls
        if fs is not None:
            fs["dragging"] = True
            self.seeking = True

    def fs_slider_moved(self, value):
        fs = self.fs_controls
        if fs is not None and fs["dragging"] and self.track_length > 0:
            fs["start"].configure(text=self.format_time(float(value) / 100 * self.track_length))

    def fs_slider_released(self, event):
        fs = self.fs_controls
        if fs is None or not fs["dragging"]:
            return
        fs["dragging"] = False
        try:
            if self.is_playing and self.track_length > 0:
                self.seek_to(float(fs["slider"].get()) / 100 * self.track_length)
        finally:
            self.seeking = False
            fs["last_move"] = time.monotonic()

    def fs_volume_moved(self, value):
        self.volume_slider.set(float(value))
        self.change_volume(value)

    def nudge_volume(self, step):
        """Louder (positive step) or quieter (negative) by `step` (0.05 = 5%)"""
        value = min(max(self.volume + step, 0.0), 1.0)
        self.volume_slider.set(value)
        self.change_volume(value)

    def change_viz_mode(self, mode):
        LOG.info(f"Visualization mode -> {mode}")
        self.visualization_mode = mode
        self._paused_viz_size = None      # while paused, draw the new visualization once
        # Reinitialize viz_data with appropriate size
        if mode == "waveform":
            self.viz_data = np.zeros(200)
        elif mode == "amplitude":
            self.viz_data = np.zeros(100)
        elif mode == "spectrum":
            self.viz_data = np.zeros(64)
        elif mode == "bars":
            self.viz_data = np.zeros(32)
        elif mode == "earth":
            self.viz_data = np.zeros(64)
        elif mode == "equalizer":
            self.viz_data = np.zeros(48)  # 48 bars for equalizer
        elif mode == "matrix":
            self.matrix_columns = []  # rebuilt on next draw
            self.matrix_size = None
        elif mode == "bubbles":
            self.viz_data = np.zeros(len(self.bubbles))
        elif mode == "space":
            self.viz_data = np.zeros(16)
            self.space_last_frame = None  # don't count time spent in other modes as a frame gap
        elif mode == "rain":
            self.viz_data = np.zeros(16)
            self.rain_last_frame = None

    def update_progress(self):
        if self.is_playing and not self.is_paused and not self.seeking:
            # Check if track ended
            if not pygame.mixer.music.get_busy():
                self._auto_advancing = True
                try:
                    if self.repeat_enabled:
                        # Repeat current track
                        self.load_and_play()
                    elif self.auto_advance:
                        self.next_track()
                    else:
                        self.stop()
                finally:
                    self._auto_advancing = False
            else:
                # Update progress using elapsed time
                if self.track_length > 0:
                    elapsed = self.play_position()
                    elapsed = min(elapsed, self.track_length)  # Cap at track length

                    progress = (elapsed / self.track_length) * 100
                    progress = min(100, max(0, progress))
                    self.progress_slider.set(progress)

                    # Update time labels
                    self.time_label_start.configure(text=self.format_time(elapsed))
                    self.time_label_end.configure(text=self.format_time(self.track_length))

        self.after(100, self.update_progress)

    def format_time(self, seconds):
        if seconds < 0:
            seconds = 0
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins}:{secs:02d}"

    def draw_viz_frame(self):
        """Draw one frame of the selected visualization"""
        if self.visualization_mode == "waveform":
            self.draw_waveform()
        elif self.visualization_mode == "amplitude":
            self.draw_amplitude()
        elif self.visualization_mode == "spectrum":
            self.draw_spectrum()
        elif self.visualization_mode == "bars":
            self.draw_bars()
        elif self.visualization_mode == "earth":
            self.draw_earth()
        elif self.visualization_mode == "equalizer":
            self.draw_equalizer()
        elif self.visualization_mode == "matrix":
            self.draw_matrix()
        elif self.visualization_mode == "bubbles":
            self.draw_bubbles()
        elif self.visualization_mode == "space":
            self.draw_space()
        elif self.visualization_mode == "rain":
            self.draw_rain()

    def update_visualization(self):
        if self.video_player is not None:       # a video owns the canvas: video_tick draws it
            self.after(50, self.update_visualization)
            return
        if self.viz_running:
            self.draw_viz_frame()
        elif self.is_playing and self.is_paused:
            # Paused: the picture stands still; it is only drawn again (once) when the area changes size
            canvas = self.viz_canvas
            size = (canvas.winfo_width(), canvas.winfo_height())
            if size != getattr(self, "_paused_viz_size", None):
                self._paused_viz_size = size
                self.draw_viz_frame()
        else:
            self.draw_idle()

        self.after(50, self.update_visualization)

    def get_bubble_sprite(self, hue):
        """Cached pre-rendered bubble image for the hue bucket nearest `hue` (degrees)"""
        cache = getattr(self, "_bubble_sprites", None)
        if cache is None:
            cache = self._bubble_sprites = {}
        bucket = int(hue / 360.0 * BUBBLE_HUE_BUCKETS) % BUBBLE_HUE_BUCKETS
        sprite = cache.get(bucket)
        if sprite is None:
            rgba = make_bubble_sprite((bucket + 0.5) * 360.0 / BUBBLE_HUE_BUCKETS)
            # Colour and alpha are kept as separate images: resizing an RGBA image
            # makes PIL convert to premultiplied alpha and back on every call, which
            # is slow for big bubbles. The sprite's colours are valid even where it is
            # transparent, so resizing the two apart gives the same look without fringes.
            sprite = cache[bucket] = (rgba.convert("RGB"), rgba.getchannel("A"))
        return sprite

    def draw_bubbles(self):
        """Draw realistic transparent water bubbles that float up and pulse with the music.

        The Tk canvas can't draw translucent shapes, so the frame is composited with
        PIL (bubble images have a real alpha channel) and shown as one canvas image.
        """
        canvas = self.viz_canvas
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        # Underwater backdrop, rebuilt only when the canvas size changes
        if getattr(self, "_bubble_bg_size", None) != (width, height):
            self._bubble_bg = make_water_background(width, height)
            self._bubble_bg_size = (width, height)
        frame = self._bubble_bg.copy()

        # One pulse value per bubble, smoothed like the other visualizations
        num_bubbles = len(self.bubbles)
        if len(self.viz_data) != num_bubbles:
            self.viz_data = np.zeros(num_bubbles)
        self.viz_data = np.random.random(num_bubbles) * 0.3 + 0.7 * self.viz_data
        energy = float(np.mean(self.viz_data))

        # Now and then a bubble pops: it vanishes in a burst and a new one rises later
        now = time.time()
        dt = now - getattr(self, "_bubble_last", now)
        self._bubble_last = now
        pops = getattr(self, "_bubble_pops", None)
        if pops is None:
            pops = self._bubble_pops = []
        if 0.0 < dt < 0.5 and random.random() < dt * BUBBLE_POP_RATE and len(pops) < 6:
            ready = [i for i, b in enumerate(self.bubbles) if 0.1 < b.y < 0.9 and 0.03 < b.x < 0.97]
            if ready:
                self.pop_bubble(random.choice(ready), now)

        # Far bubbles first so nearer ones overlap them
        order = sorted(range(num_bubbles), key=lambda i: self.bubbles[i].z)
        for i in order:
            b = self.bubbles[i]
            b.step(energy)

            r = b.radius * height * (0.8 + 0.5 * self.viz_data[i])
            cx = b.x * width
            cy = b.y * height
            if cy + r < 0 or cy - r > height:
                continue

            # Rising bubbles wobble: squash and stretch slightly out of phase
            wobble = 0.05 * np.sin(b.phase * 3.0)
            w = max(4, int(2 * r * (1.0 + wobble)))
            h = max(4, int(2 * r * (1.0 - wobble)))
            sprite_rgb, sprite_alpha = self.get_bubble_sprite(b.hue)
            color = sprite_rgb.resize((w, h), Image.BILINEAR)

            # Far bubbles are fainter
            opacity = 0.4 + 0.6 * b.z
            lut = [int(v * opacity) for v in range(256)]
            mask = sprite_alpha.resize((w, h), Image.BILINEAR).point(lut)
            frame.paste(color, (int(cx - w / 2), int(cy - h / 2)), mask)

        self.draw_bubble_pops(frame, width, height, now)
        self.show_pil_frame(frame)

    def pop_bubble(self, index, now):
        """Burst bubble `index`: it disappears (a new one rises later) and leaves a pop effect behind"""
        b = self.bubbles[index]
        height_r = b.radius * (0.8 + 0.5 * (self.viz_data[index] if index < len(self.viz_data) else 0.3))
        drops = [(random.uniform(0, 2 * np.pi), random.uniform(1.6, 4.2), random.uniform(0.012, 0.03), random.uniform(0.0, 0.25))
                 for _ in range(random.randint(9, 15))]
        self._bubble_pops.append({"x": b.x, "y": b.y, "r": height_r, "hue": b.hue, "z": b.z, "born": now, "drops": drops})
        b.respawn()

    def draw_bubble_pops(self, frame, width, height, now):
        """The bursts of popped bubbles: the bubble flashes outwards and vanishes, a thin ring of
        water film spreads out and fades, and little droplets fly off and fall. Normalised to the
        canvas height, so a resize doesn't matter."""
        pops = getattr(self, "_bubble_pops", None)
        if not pops:
            return
        alive = [p for p in pops if now - p["born"] < BUBBLE_POP_LIFE]
        self._bubble_pops = alive
        if not alive:
            return
        for p in alive:
            age = now - p["born"]
            u = age / BUBBLE_POP_LIFE
            r = p["r"] * height
            cx, cy = p["x"] * width, p["y"] * height
            opacity = 0.4 + 0.6 * p["z"]
            # the bubble itself swells for an instant as it bursts, and is gone
            if age < 0.14:
                k = age / 0.14
                size = max(4, int(2 * r * (1.0 + 0.16 * k)))
                rgb, alpha = self.get_bubble_sprite(p["hue"])
                lut = [int(v * opacity * (1.0 - k) ** 1.5) for v in range(256)]
                frame.paste(rgb.resize((size, size), Image.BILINEAR), (int(cx - size / 2), int(cy - size / 2)),
                            alpha.resize((size, size), Image.BILINEAR).point(lut))

            # The ring and droplets are drawn into a small mask around the bubble, at double size
            # (then shrunk) so their edges are smooth, and pasted in a light tint of the bubble's colour
            half = int(2.4 * r) + 4
            ss = 2 if half <= 260 else 1
            mask = Image.new("L", (2 * half * ss, 2 * half * ss), 0)
            md = ImageDraw.Draw(mask)
            c0 = half * ss                                           # the bubble's centre in the mask
            # a ring of water film flung outwards
            e = 1.0 - (1.0 - u) ** 2.2
            rr = r * (1.0 + 0.7 * e) * ss
            ring = int(255 * (1.0 - u) ** 1.4 * 0.85 * (0.5 + 0.5 * opacity))
            md.ellipse((c0 - rr, c0 - rr, c0 + rr, c0 + rr), outline=ring,
                       width=max(1, int((r * 0.045 * (1.0 - u) + 0.8) * ss)))
            # droplets: fly off the rim, slow down, then fall
            for ang, speed, size, delay in p["drops"]:
                a_ = age - delay
                if a_ <= 0:
                    continue
                q = a_ / (BUBBLE_POP_LIFE - delay)
                if q >= 1.0:
                    continue
                dist = r * (0.95 + speed * (1.0 - np.exp(-4.0 * a_)) / 4.0)
                dx = c0 + np.cos(ang) * dist * ss
                dy = c0 + (np.sin(ang) * dist + r * 1.6 * a_ * a_) * ss              # gravity
                dr = max(0.9, r * size * (1.0 - 0.4 * q) + 0.7) * ss
                fill = int(255 * (1.0 - q) ** 1.2 * (0.5 + 0.5 * opacity))
                md.ellipse((dx - dr, dy - dr, dx + dr, dy + dr), fill=fill)
            if ss > 1:
                mask = mask.resize((2 * half, 2 * half), Image.LANCZOS)
            tint = tuple(int(255 * v) for v in colorsys.hsv_to_rgb(p["hue"] / 360.0, 0.18, 1.0))
            frame.paste(tint, (int(cx) - half, int(cy) - half), mask)

    def show_pil_frame(self, frame):
        """Show a PIL image covering the whole visualization canvas.

        Creating a full-size PhotoImage and canvas item every frame is slow (very
        noticeable in full screen), so keep both and just paste the new pixels into
        the existing image. Shared by the visualizations that compose their frame in PIL.
        """
        canvas = self.viz_canvas
        # The image lives on the canvas it is shown on: the player's canvas and the
        # full-screen one each keep their own, so swapping canvases never frees (and
        # blanks) the picture the other one is still showing.
        photo = getattr(canvas, "_pil_photo", None)
        if photo is None or (photo.width(), photo.height()) != frame.size:
            # First frame, or the canvas was resized.
            # (A stale item may still point at the old image, so clear the canvas.)
            canvas._pil_photo = photo = ImageTk.PhotoImage(frame)
            canvas.delete("all")
        else:
            photo.paste(frame)
        if not canvas.find_withtag("pil_frame"):
            # Also covers coming back from another mode, which cleared the canvas
            canvas.delete("all")
            canvas.create_image(0, 0, anchor="nw", image=photo, tags="pil_frame")

    def get_space_sprite(self, key, make):
        """Cached (colour image, alpha image, radius fraction) for a planet or galaxy, or None.

        `make()` returns (RGBA image, radius fraction). Rendering takes tens of
        milliseconds, so at most one sprite is created per frame (see draw_space); an
        object whose image isn't ready yet is simply skipped for now.
        """
        cache = getattr(self, "_space_sprites", None)
        if cache is None:
            cache = self._space_sprites = {}
        if key not in cache:
            if self._sprite_budget <= 0:
                return None
            self._sprite_budget -= 1
            rgba, frac = make()
            cache[key] = (rgba.convert("RGB"), rgba.getchannel("A"), frac)
        return cache[key]

    def paste_space_sprite(self, frame, sprite, sprite_size, cx, cy, radius, opacity):
        """Paste a sprite centred on (cx, cy), scaled so its object has `radius` on screen.

        Only the part of the sprite that lands on the canvas is resized, so an object
        swelling past the edges as we fly by doesn't cost a huge resize.
        """
        sprite_rgb, sprite_alpha, frac = sprite
        width, height = frame.size
        d = 2.0 * radius / frac
        x0, y0 = cx - d / 2.0, cy - d / 2.0
        # (rounded inward so the crop box never leaves the sprite)
        vx0, vy0 = max(0, int(np.ceil(x0))), max(0, int(np.ceil(y0)))
        vx1, vy1 = min(width, int(np.floor(x0 + d))), min(height, int(np.floor(y0 + d)))
        if vx1 <= vx0 or vy1 <= vy0 or opacity <= 0.0:
            return
        ss = float(sprite_size)
        box = (max(0.0, (vx0 - x0) / d * ss), max(0.0, (vy0 - y0) / d * ss),
               min(ss, (vx1 - x0) / d * ss), min(ss, (vy1 - y0) / d * ss))
        size = (vx1 - vx0, vy1 - vy0)
        lut = [int(v * opacity) for v in range(256)]
        mask = sprite_alpha.resize(size, Image.BILINEAR, box=box).point(lut)
        frame.paste(sprite_rgb.resize(size, Image.BILINEAR, box=box), (vx0, vy0), mask)

    def rain_drop_patch(self, cx, cy, rx, ry):
        """Render one water drop as a lens: (picture, mask, x, y) to paste onto the glass.

        The picture is a sharp, upside-down view of a RAIN_REFRACTION times larger area
        of the scene around the drop, with the drop's shading laid over it.
        """
        scene_w, scene_h = self._rain_size
        w, h = max(3, int(round(2 * rx))), max(3, int(round(2 * ry)))
        sprite = self._drop_sprites.get((w, h))
        if sprite is None:
            if len(self._drop_sprites) > 600:
                self._drop_sprites.clear()
            sprite = self._drop_sprites[(w, h)] = tuple(
                img.resize((w, h), Image.BILINEAR) for img in self._drop_base)
        overlay_rgb, overlay_alpha, mask = sprite

        sw, sh = min(scene_w, w * RAIN_REFRACTION), min(scene_h, h * RAIN_REFRACTION)
        sx0 = min(max(cx - sw / 2.0, 0.0), scene_w - sw)  # keep the sampled area on the scene
        sy0 = min(max(cy - sh / 2.0, 0.0), scene_h - sh)
        picture = self._rain_sharp.resize((w, h), Image.BILINEAR, box=(sx0, sy0, sx0 + sw, sy0 + sh))
        picture = picture.transpose(Image.ROTATE_180)  # a drop's image is upside down
        picture.paste(overlay_rgb, (0, 0), overlay_alpha)
        return picture, mask, int(round(cx - w / 2.0)), int(round(cy - h / 2.0))

    def draw_rain(self):
        """Rain on a window at night.

        Many small beads of water cling to the glass; every so often a heavy drop breaks
        loose and slides down in fits and starts, swallowing the beads in its way,
        shedding tiny beads and leaving a wet trail. Each drop is a little lens showing an
        upside-down sharp view of the city lights behind the (out of focus) glass. How hard
        it rains swells and eases over time and follows the (simulated) music energy.
        """
        canvas = self.viz_canvas
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1:
            width = 960
        if height <= 1:
            height = 280
        s = rain_scale(height)  # drop and scenery size; sized for a 280 px tall canvas, then scaled
        hs = height / 280.0     # distances (speeds) cover the same share of the canvas at any size

        def new_bead_radius():
            return s * (2.0 + 8.0 * random.random() ** 2.0)  # lots of small ones, a few big

        target_beads = min(1600, int(width * height / (1200 * s * s)))
        if getattr(self, "_rain_size", None) != (width, height):
            # First frame, or the canvas was resized / swapped for full screen
            self._rain_size = (width, height)
            self._rain_sharp, self._rain_blur = make_rain_scene(width, height)
            if getattr(self, "_drop_base", None) is None:
                self._drop_base = make_drop_sprite()
            self._drop_sprites = {}
            self.rain_beads = [RainBead(random.uniform(0, width), random.uniform(0, height),
                                        new_bead_radius(), age=RAIN_GROW_TIME) for _ in range(target_beads)]
            self.rain_sliders = []
            self.rain_trails = []

        now = time.time()
        dt = 0.05 if self.rain_last_frame is None else max(0.0, min(0.1, now - self.rain_last_frame))
        self.rain_last_frame = now
        self.rain_time += dt

        # Simulated "audio" data, smoothed like the other visualizations -> rain intensity
        self.viz_data = np.random.random(16) * 0.3 + 0.7 * (self.viz_data if len(self.viz_data) == 16 else np.zeros(16))
        kick = float(np.mean(self.viz_data[:4]))
        surge = 0.5 + 0.5 * np.sin(self.rain_time * 0.25)  # drizzle <-> downpour
        intensity = max(0.3, 0.55 + 0.9 * surge + 2.5 * (kick - 0.5))

        beads, sliders = self.rain_beads, self.rain_sliders

        # New beads form on the glass while others run together or dry up
        for _ in range(int(np.random.poisson(35 * intensity * dt))):
            if len(beads) < target_beads:
                beads.append(RainBead(random.uniform(0, width), random.uniform(0, height), new_bead_radius()))
        for _ in range(int(np.random.poisson(12 * dt))):
            if beads:
                beads.pop(random.randrange(len(beads)))

        # Now and then a heavy drop forms high on the glass and will start to slide
        max_sliders = min(14, max(1, int((2 + 3 * intensity) * width / 906)))
        if len(sliders) < max_sliders and random.random() < 2.0 * dt:
            sliders.append(RainSlider(random.uniform(0.03, 0.97) * width,
                                      random.uniform(0.02, 0.55) * height,
                                      s * random.uniform(4.5, 8.0)))

        for sl in list(sliders):
            sl.age += dt
            if sl.wait > 0:  # stuck to the glass
                sl.wait -= dt
                if sl.wait <= 0:  # ...until it lets go
                    sl.moving = random.uniform(0.5, 1.6)
                    sl.speed = (60 + 90 * random.random()) * hs * (0.7 + 0.5 * intensity) * np.sqrt(sl.r / (6 * s))
                continue
            if sl.moving <= 0:
                sl.wait = random.uniform(0.3, 1.4)
                continue
            sl.moving -= dt

            dy = sl.speed * dt
            sl.phase += dt * 3.0
            nx = sl.x + np.sin(sl.phase) * 0.15 * dy  # a slight wobble to the side
            self.rain_trails.append((sl.x, sl.y, nx, sl.y + dy, max(1, int(sl.r * 0.4)), now))
            sl.x, sl.y = nx, sl.y + dy
            sl.dist += dy

            # Swallow the beads it runs into, growing heavier
            reach2 = lambda b: (sl.r + 0.6 * b.r) ** 2
            for b in [b for b in beads if b.age >= RAIN_GROW_TIME
                      and (b.x - sl.x) ** 2 + (b.y - sl.y) ** 2 < reach2(b)]:
                beads.remove(b)
                sl.r = min(12 * s, float(np.sqrt(sl.r ** 2 + 0.5 * b.r ** 2)))

            # Shed a tiny bead behind it every so often, getting a little lighter
            if sl.dist > 24 * s:
                sl.dist = 0.0
                beads.append(RainBead(sl.x + random.uniform(-0.3, 0.3) * sl.r,
                                      sl.y - sl.r * random.uniform(0.8, 1.4),
                                      s * random.uniform(1.0, 2.2), age=0.3))
                sl.r *= 0.985

            if sl.y - sl.r > height:
                sliders.remove(sl)
            elif sl.r < 3.0 * s:  # worn down to a bead: it sticks where it is
                beads.append(RainBead(sl.x, sl.y, sl.r, age=RAIN_GROW_TIME))
                sliders.remove(sl)

        frame = self._rain_blur.copy()

        # Wet trails: thin streaks of lighter glass that dry up over a few seconds
        alive = [seg for seg in self.rain_trails if now - seg[5] < RAIN_TRAIL_LIFE]
        self.rain_trails = alive
        if alive:
            trail_mask = Image.new("L", (width, height), 0)
            trail_draw = ImageDraw.Draw(trail_mask)
            for x0, y0, x1, y1, w, born in alive:
                level = int(26 * (1.0 - (now - born) / RAIN_TRAIL_LIFE) ** 1.3)
                trail_draw.line([(x0, y0), (x1, y1)], fill=level, width=w)
            frame.paste((170, 185, 215), (0, 0), trail_mask)

        # Beads: forming ones are re-rendered as they grow; finished ones never change
        for b in beads:
            if b.age >= RAIN_GROW_TIME:
                if b.patch is None:
                    b.patch = self.rain_drop_patch(b.x, b.y, b.r, b.r * b.tall)
                picture, mask, px, py = b.patch
            else:
                b.age += dt
                k = min(1.0, b.age / RAIN_GROW_TIME)
                r = b.r * k * k * (3.0 - 2.0 * k)
                if r < 1.3:
                    continue
                picture, mask, px, py = self.rain_drop_patch(b.x, b.y, r, r * b.tall)
            frame.paste(picture, (px, py), mask)

        # Sliding drops last, on top: taller than wide, like a drop being pulled down
        for sl in sliders:
            k = min(1.0, sl.age / RAIN_GROW_TIME)
            r = sl.r * k * k * (3.0 - 2.0 * k)
            if r >= 1.3:
                picture, mask, px, py = self.rain_drop_patch(sl.x, sl.y, r, r * 1.2)
                frame.paste(picture, (px, py), mask)

        self.show_pil_frame(frame)

    def draw_space(self):
        """Fly through a starfield past lit planets, distant galaxies and the odd black
        hole, Star Wars hyperspace style.

        Stars are projected in perspective and drawn as streaks whose length follows
        the flight speed; planets drift by on the sides, spiral galaxies loom slowly
        in the background and a black hole now and then bends the light around it.
        The speed surges and eases over time and follows the (simulated) music energy.
        """
        canvas = self.viz_canvas
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        if getattr(self, "_space_bg_size", None) != (width, height):
            self._space_bg = make_space_background(width, height)
            self._space_bg_size = (width, height)
        frame = self._space_bg.copy()

        # Time-based motion so the speed doesn't depend on how fast frames render
        now = time.time()
        dt = 0.05 if self.space_last_frame is None else max(0.0, min(0.1, now - self.space_last_frame))
        self.space_last_frame = now
        self.space_time += dt

        # Simulated "audio" data, smoothed like the other visualizations
        self.viz_data = np.random.random(16) * 0.3 + 0.7 * (self.viz_data if len(self.viz_data) == 16 else np.zeros(16))
        kick = float(np.mean(self.viz_data[:4]))
        surge = 0.5 + 0.5 * np.sin(self.space_time * 0.4)
        speed = SPACE_SPEED * max(0.25, 0.6 + 1.0 * surge + 3.0 * (kick - 0.5)) * dt * 20.0
        trail = speed * 5.0  # how far back each star's streak reaches

        # Gentle steering: the camera drifts, nearer things shift more (parallax)
        ox = np.sin(self.space_time * 0.23) * 0.06 * width
        oy = np.sin(self.space_time * 0.17 + 1.0) * 0.05 * height
        hw, hh = width / 2.0, height / 2.0
        kx, ky = hw, hh

        # Galaxies sit furthest back, so they go down first and approach very slowly.
        # At most one new galaxy/planet image is rendered per frame (see get_space_sprite)
        self._sprite_budget = 1
        for g in self.space_galaxies:
            g.z -= speed * 0.12
            if g.z < 0.25:
                g.respawn()
                continue
            inv = 1.0 / g.z
            gx = hw + g.x * kx * inv + ox * (1.0 - g.z) * 0.3  # far away: barely any parallax
            gy = hh + g.y * ky * inv + oy * (1.0 - g.z) * 0.3
            gr = g.size * ky * inv
            if gx + gr < 0 or gx - gr > width or gy + gr < 0 or gy - gr > height:
                if g.z < 0.8:  # it has drifted out of view for good
                    g.respawn()
                continue
            sprite = self.get_space_sprite(
                ("galaxy", g.variant),
                lambda g=g: (make_galaxy_sprite(g.variant), 1.0))
            if sprite is None:
                continue
            opacity = 0.85 * (1.0 if g.z < 0.85 else max(0.0, (1.0 - g.z) / 0.15))
            self.paste_space_sprite(frame, sprite, GALAXY_SPRITE_SIZE, gx, gy, gr, opacity)

        draw = ImageDraw.Draw(frame)
        for s in self.space_stars:
            s.z -= speed
            if s.z < 0.03:
                s.respawn()
                continue
            inv = 1.0 / s.z
            sx = hw + s.x * kx * inv + ox * (1.0 - s.z)
            sy = hh + s.y * ky * inv + oy * (1.0 - s.z)
            if sx < -20 or sx > width + 20 or sy < -20 or sy > height + 20:
                s.respawn()
                continue
            zp = s.z + trail
            invp = 1.0 / zp
            tx = hw + s.x * kx * invp + ox * (1.0 - zp)
            ty = hh + s.y * ky * invp + oy * (1.0 - zp)
            b = min(1.0, (1.0 - s.z) * 1.7 + 0.1)  # brighter as it gets closer
            color = (int(s.tint[0] * b), int(s.tint[1] * b), int(s.tint[2] * b))
            line_width = 1 if s.z > 0.45 else (2 if s.z > 0.15 else 3)
            draw.line([(tx, ty), (sx, sy)], fill=color, width=line_width)

        # Black holes: they bend the stars, nebula and galaxies drawn so far, then draw
        # their own shadow, ring and disk over the result
        for bh in self.space_black_holes:
            if bh.delay > 0:
                bh.delay -= dt
                continue
            bh.z -= speed * 0.3
            if bh.z < 0.15:
                bh.respawn()
                continue
            inv = 1.0 / bh.z
            bx = hw + bh.x * kx * inv + ox * (1.0 - bh.z) * 0.5
            by = hh + bh.y * ky * inv + oy * (1.0 - bh.z) * 0.5
            r = bh.size * ky * inv  # radius of the black shadow
            reach = r / BLACK_HOLE_SHADOW  # half the width of the sprite on screen
            offscreen = bx + reach < 0 or bx - reach > width or by + reach < 0 or by - reach > height
            if offscreen:
                if bh.z < 0.8:  # drifted out of view for good
                    bh.respawn()
                continue
            # Fade in from the distance, and out again just before it would pass the camera
            theta_e = BLACK_HOLE_RING / BLACK_HOLE_SHADOW * r
            fade = min(1.0 if bh.z < 0.85 else max(0.0, (1.0 - bh.z) / 0.15),
                       max(0.0, (bh.z - 0.15) / 0.15))
            if fade <= 0.0:
                continue
            sprite = self.get_space_sprite(
                "black_hole", lambda: (make_black_hole_sprite(), BLACK_HOLE_SHADOW))
            if sprite is None:
                continue
            apply_gravitational_lens(frame, bx, by, theta_e, fade)
            self.paste_space_sprite(frame, sprite, BLACK_HOLE_SPRITE_SIZE, bx, by, r, fade)

        # Planets: far ones first
        for p in sorted(self.space_planets, key=lambda planet: -planet.z):
            p.z -= speed * 0.7
            if p.z < 0.06:
                p.respawn()
                continue
            inv = 1.0 / p.z
            sx = hw + p.x * kx * inv + ox * (1.0 - p.z)
            sy = hh + p.y * ky * inv + oy * (1.0 - p.z)
            r = p.size * ky * inv  # on-screen radius of the planet body
            offscreen = sx + r < 0 or sx - r > width or sy + r < 0 or sy - r > height
            if r > 2.0 * height or (offscreen and p.z < 0.7):
                p.respawn()
                continue
            if offscreen:
                continue
            sprite = self.get_space_sprite(
                (p.kind, p.variant),
                lambda p=p: (make_planet_sprite(p.kind, seed=PLANET_KINDS.index(p.kind) * 10 + p.variant)))
            if sprite is None:
                continue
            # Fade in as it emerges from the distance
            opacity = 1.0 if p.z < 0.8 else max(0.0, (1.0 - p.z) / 0.2)
            self.paste_space_sprite(frame, sprite, PLANET_SPRITE_SIZE, sx, sy, r, opacity)

        self.show_pil_frame(frame)

    def draw_amplitude(self):
        """Draw real-time amplitude waveform visualization based on current playback position"""
        self.viz_canvas.delete("all")
        width = self.viz_canvas.winfo_width()
        height = self.viz_canvas.winfo_height()

        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        center_y = height / 2

        # If we have waveform data, display it based on current position
        if self.current_waveform_data is not None and len(self.current_waveform_data) > 0:
            # Calculate current position in the track
            if self.track_length > 0:
                elapsed = self.play_position()
                elapsed = max(0, min(elapsed, self.track_length))

                # Calculate which portion of the waveform to show
                total_samples = len(self.current_waveform_data)
                samples_to_show = 200  # Number of bars to display (increased for smoother look)

                # Calculate the center position in the waveform
                position_ratio = elapsed / self.track_length
                center_sample = int(position_ratio * total_samples)

                # Get the range of samples to display (centered on current position)
                half_window = samples_to_show // 2
                start_idx = max(0, center_sample - half_window)
                end_idx = min(total_samples, center_sample + half_window)

                # Extract the visible portion of the waveform
                visible_waveform = self.current_waveform_data[start_idx:end_idx]

                # Pad if necessary
                if len(visible_waveform) < samples_to_show:
                    padding = samples_to_show - len(visible_waveform)
                    if start_idx == 0:
                        visible_waveform = np.concatenate([np.zeros(padding), visible_waveform])
                    else:
                        visible_waveform = np.concatenate([visible_waveform, np.zeros(padding)])

                # Interpolate to get exact number of samples for display
                if len(visible_waveform) != samples_to_show:
                    x_old = np.linspace(0, 1, len(visible_waveform))
                    x_new = np.linspace(0, 1, samples_to_show)
                    visible_waveform = np.interp(x_new, x_old, visible_waveform)

                bar_width = width / samples_to_show
                hue_shift = self.rgb_hue_shift()

                # Draw amplitude bars with smooth gradient
                for i in range(len(visible_waveform)):
                    amplitude = abs(visible_waveform[i])
                    bar_height = amplitude * height * 0.45

                    x1 = i * bar_width
                    y1 = center_y - bar_height
                    x2 = x1 + bar_width - 1
                    y2 = center_y + bar_height

                    # Calculate distance from center for color variation
                    distance_from_center = abs(i - samples_to_show // 2) / (samples_to_show // 2)

                    # RGB rainbow along the timeline; the centre (current position) is
                    # picked out in paler, brighter versions of the same colours
                    hue = (i / samples_to_show * 360.0 + hue_shift) % 360.0
                    if abs(i - samples_to_show // 2) < 3:
                        color = self.hsv_to_rgb(hue, 0.30, 1.0)
                    elif distance_from_center < 0.2:
                        color = self.hsv_to_rgb(hue, 0.65, 1.0)
                    else:
                        # Fade based on amplitude and distance
                        level = amplitude * (1 - distance_from_center * 0.3)
                        color = self.hsv_to_rgb(hue, 1.0, 0.55 + 0.45 * min(1.0, level))

                    self.viz_canvas.create_rectangle(
                        x1, y1, x2, y2,
                        fill=color,
                        outline=""
                    )

                # Draw waveform outline for smoother appearance
                points = []
                for i in range(len(visible_waveform)):
                    x = i * bar_width + bar_width / 2
                    amplitude = abs(visible_waveform[i])
                    y = center_y - amplitude * height * 0.45
                    points.append((x, y))

                # Draw smooth line through tops of bars
                if len(points) > 1:
                    for i in range(len(points) - 1):
                        x1, y1 = points[i]
                        x2, y2 = points[i + 1]
                        self.viz_canvas.create_line(
                            x1, y1, x2, y2,
                            fill="#ffffff",
                            width=1,
                            smooth=True
                        )

                # Draw center line
                self.viz_canvas.create_line(
                    0, center_y, width, center_y,
                    fill="#444444",
                    width=1
                )

                # Draw position indicator line, in the colour currently at the rainbow's start
                center_x = width / 2
                indicator_color = self.hsv_to_rgb(hue_shift, 1.0, 1.0)
                self.viz_canvas.create_line(
                    center_x, 0, center_x, height,
                    fill=indicator_color,
                    width=3,
                    dash=(5, 5)
                )

                # Draw time indicator text on the right side of the separator
                time_text = self.format_time(elapsed)
                self.viz_canvas.create_text(
                    center_x + 10, 20,
                    text=f"▶ {time_text}",
                    fill=indicator_color,
                    font=("Arial", 12, "bold"),
                    anchor="w"  # Align text to the left (west) from the position
                )

            else:
                # No track loaded, draw idle state
                self.draw_idle()
        else:
            # No waveform data available, draw idle state
            self.draw_idle()

    def waveform_now(self, points):
        """The audio samples around the current playback position, as `points` values in 0..1
        (0.5 = silence), like an oscilloscope: the trace starts on a rising zero crossing so a
        steady tone stands still instead of scrolling."""
        flat = np.full(points, 0.5)
        if not self.is_playing or self.is_paused or (self.viz_audio is None and self._load is not None):
            return flat
        audio = self.viz_audio
        if audio is None or self.track_length <= 0:
            noise = np.random.random(points) * 0.3 + 0.35          # track couldn't be analysed
            return noise
        rate = self.viz_audio_rate
        window = 440                                               # ~40 ms of sound
        pos = int(self.play_position() * rate)
        if pos < 0 or pos >= len(audio):
            return flat
        seg = audio[pos:pos + window + 256]
        if len(seg) < window:
            seg = np.concatenate([seg, np.zeros(window - len(seg), np.float32)])
        # trigger: first rising zero crossing in the first 256 samples
        head = seg[:257]
        cross = np.nonzero((head[:-1] < 0) & (head[1:] >= 0))[0]
        start = int(cross[0]) + 1 if len(cross) else 0
        part = seg[start:start + window]
        if len(part) < window:
            part = np.concatenate([part, np.zeros(window - len(part), np.float32)])
        gain = 0.95 / self.viz_audio_peak                          # louder songs fill the height, quiet ones don't
        wave_ = (part if points == window else
                 np.interp(np.linspace(0, window - 1, points), np.arange(window), part)) * gain
        return 0.5 + 0.5 * np.clip(wave_, -1.0, 1.0)

    def draw_waveform(self):
        self.viz_canvas.delete("all")
        width = self.viz_canvas.winfo_width()
        height = self.viz_canvas.winfo_height()

        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        # The real wave of the song at the current moment (0.5 is the centre line)
        num_points = 440                                           # one point per sample: no detail is thrown away
        self.viz_data = self.waveform_now(num_points)

        # Draw waveform
        center_y = height / 2
        points = []

        for i in range(num_points):
            x = (i / num_points) * width
            y = center_y + (self.viz_data[i] - 0.5) * height * 0.8
            points.append((x, y))

        # Draw the trace as short coloured runs (one canvas line each) - far cheaper than a line per sample
        run = 8
        for start in range(0, len(points) - 1, run):
            chunk = points[start:start + run + 1]
            # RGB rainbow along the line, brighter where the wave is stronger
            intensity = float(np.max(np.abs(self.viz_data[start:start + run + 1] - 0.5))) * 2
            color = self.rgb_color(start / num_points, intensity)
            self.viz_canvas.create_line(
                [c for pt in chunk for c in pt],
                fill=color,
                width=2,
                joinstyle="round"
            )

    def draw_spectrum(self):
        self.viz_canvas.delete("all")
        width = self.viz_canvas.winfo_width()
        height = self.viz_canvas.winfo_height()

        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        # The real spectrum of the song right now: bass on the left, treble on the right
        num_bars = 64
        levels, vol = self.viz_levels(num_bars, "spectrum", idle=0.02)
        self.viz_data = np.clip(levels ** 1.4 * (0.45 + 0.55 * vol), 0.0, 1.0)

        bar_width = width / num_bars

        for i in range(num_bars):
            bar_height = self.viz_data[i] * height * 0.9
            x1 = i * bar_width
            y1 = height - bar_height
            x2 = x1 + bar_width - 2
            y2 = height

            # RGB rainbow across the bars
            color = self.rgb_color(i / num_bars, self.viz_data[i])

            self.viz_canvas.create_rectangle(
                x1, y1, x2, y2,
                fill=color,
                outline=""
            )

    def draw_bars(self):
        self.viz_canvas.delete("all")
        width = self.viz_canvas.winfo_width()
        height = self.viz_canvas.winfo_height()

        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        # Bars from the centre outwards: bass in the middle, treble at the edges, following the real music
        num_bars = 32
        levels, vol = self.viz_levels(num_bars, "bars", idle=0.02)
        self.viz_data = np.clip(levels ** 1.4 * (0.45 + 0.55 * vol), 0.0, 1.0)

        center_x = width / 2
        center_y = height / 2
        bar_width = (width / 2) / num_bars

        # Draw mirrored bars
        for i in range(num_bars):
            bar_height = self.viz_data[i] * height * 0.4

            # Right side
            x1_r = center_x + i * bar_width
            y1_r = center_y - bar_height / 2
            x2_r = x1_r + bar_width - 2
            y2_r = center_y + bar_height / 2

            # Left side
            x1_l = center_x - (i + 1) * bar_width
            x2_l = x1_l + bar_width - 2

            color = self.rgb_color(i / num_bars, self.viz_data[i])

            self.viz_canvas.create_rectangle(x1_r, y1_r, x2_r, y2_r, fill=color, outline="")
            self.viz_canvas.create_rectangle(x1_l, y1_r, x2_l, y2_r, fill=color, outline="")

    EARTH_TEX_W, EARTH_TEX_H = 1280, 640

    def make_earth_texture(self):
        """Procedurally generate planet maps (once): returns
        (surface, clouds) where surface is (H, W, 5) float32 = [r, g, b, ocean, city lights]
        and clouds is (H, W) float32 0..1, both equirectangular and wrapping in longitude."""
        W, H = self.EARTH_TEX_W, self.EARTH_TEX_H
        rng = np.random.default_rng(11)

        fy = np.fft.fftfreq(H)[:, None].astype(np.float32)
        fx = np.fft.rfftfreq(W)[None, :].astype(np.float32)
        f2 = fx * fx + fy * fy

        def noise(sigma):
            """Smooth z-scored noise. Blurred in the frequency domain in floating point (an
            8-bit blur turns into visible terraces), which also makes it wrap seamlessly."""
            white = rng.standard_normal((H, W)).astype(np.float32)
            blurred = np.fft.irfft2(np.fft.rfft2(white) * np.exp(-2.0 * (np.pi * sigma) ** 2 * f2), s=(H, W))
            return ((blurred - blurred.mean()) / max(float(blurred.std()), 1e-6)).astype(np.float32)

        def smooth(x, lo, hi):
            x = np.clip((x - lo) / (hi - lo), 0.0, 1.0)
            return x * x * (3.0 - 2.0 * x)

        lat = np.abs(np.linspace(1.0, -1.0, H, dtype=np.float32))[:, None]   # 0 equator .. 1 pole

        # Continents: big blobs plus coastline detail, thresholded so ~30% is land
        h = 0.50 * noise(56) + 0.30 * noise(20) + 0.20 * noise(7)
        h = h + 1.6 * smooth(lat, 0.8, 0.95)                  # a polar continent
        thr = float(np.percentile(h, 69))
        land = (h > thr).astype(np.float32)
        land_soft = smooth(h, thr - 0.03, thr + 0.03)
        alt = np.clip((h - thr) / max(float(h.max()) - thr, 1e-6) * 2.2, 0.0, 1.0)

        # Ocean: deep blue, lighter over the shallow shelf near the coasts
        shelf = np.exp(-np.clip(thr - h, 0, None) / 0.30)[..., None]
        deep = np.array([0.012, 0.065, 0.22], np.float32)
        shallow = np.array([0.05, 0.36, 0.55], np.float32)
        ocean = deep + (shallow - deep) * shelf

        # Land: forest / savanna, deserts in the dry subtropics, mountains, tundra, snow
        wet = noise(40)
        patch = noise(14)
        forest = np.array([0.08, 0.27, 0.07], np.float32)
        savanna = np.array([0.38, 0.42, 0.14], np.float32)
        desert = np.array([0.80, 0.65, 0.38], np.float32)
        rock = np.array([0.42, 0.37, 0.32], np.float32)
        tundra = np.array([0.50, 0.52, 0.42], np.float32)
        snow = np.array([0.95, 0.97, 1.0], np.float32)
        veg = forest + (savanna - forest) * smooth(patch, -0.6, 1.0)[..., None]
        dry = smooth(-1.6 * wet + 3.2 * np.exp(-((lat - 0.30) / 0.11) ** 2) - 1.0, 0.0, 1.4)[..., None]
        surf = veg + (desert - veg) * dry
        surf = surf + (rock - surf) * smooth(alt, 0.45, 0.85)[..., None]
        surf = surf + (tundra - surf) * smooth(lat, 0.58, 0.76)[..., None]
        snow_w = np.maximum(smooth(lat, 0.76, 0.86), smooth(alt, 0.8, 1.0) * smooth(lat, 0.3, 0.5))
        surf = surf + (snow - surf) * snow_w[..., None]

        color = ocean + (surf - ocean) * land_soft[..., None]
        ice = smooth(lat + 0.06 * noise(10), 0.82, 0.9)       # sea ice around the poles
        color = color + (snow - color) * ice[..., None]
        ocean_mask = (1.0 - land_soft) * (1.0 - ice)

        # City lights: sparse specks on land away from the poles
        specks = np.clip((noise(1.6) - 1.5) * 2.0, 0.0, 1.0) * (noise(30) > -0.2)
        city = specks * land_soft * (1.0 - smooth(lat, 0.5, 0.7))

        surface = np.concatenate([color, ocean_mask[..., None], city[..., None]], axis=-1).astype(np.float32)
        clouds = smooth(0.5 * noise(46) + 0.3 * noise(17) + 0.2 * noise(6), 0.0, 1.3).astype(np.float32)
        return surface, clouds

    # The solar system: the Sun stands still in the middle and every planet, the Earth included,
    # orbits it; only the Moon orbits the Earth. Each entry: (name, REAL radius as a multiple of
    # the Earth's, orbit radius in AU, mean longitude at J2000 in degrees, degrees moved per day).
    # The orbits are treated as circles in one plane seen from slightly above, with the real
    # periods: the animation starts from today's date, so every planet begins roughly where it
    # really is, and the inner planets whirl round while the outer ones crawl.
    EARTH_ORBIT = (1.0, 100.46, 0.98560)
    SKY_BODIES = (
        ("mercury", 0.38, 0.387, 252.25, 4.09233),
        ("venus",   0.95, 0.723, 181.98, 1.60213),
        ("mars",    0.53, 1.524, 355.43, 0.52403),
        ("jupiter", 11.2, 5.203, 34.35,  0.08309),
        ("saturn",  9.45, 9.537, 50.08,  0.03346),
        ("uranus",  4.0,  19.19, 314.06, 0.01173),
        ("neptune", 3.9,  30.07, 304.35, 0.00598),
    )
    YEAR_SECONDS = 60.0     # one Earth year of orbiting takes this long on screen
    MOON_SIZE = 0.27        # the Moon's real radius, in Earths
    SUN_SIZE = 109.0        # the Sun's real radius, in Earths
    # Real ratios can't be shown (Jupiter is 11 Earths across, the Sun 109: they would hide the
    # Earth), so the bodies larger than the Earth are compressed: shown size = 1 + K * ln(real
    # size). Everything smaller than the Earth is true to scale, and the order is always right.
    # K = 0 would make everything Earth-sized; a large K gets closer to true scale.
    SKY_SIZE_COMPRESSION = 0.10
    SUN_DRAW_SIZE = 2.3     # the Sun's drawn radius, in Earth radii (Jupiter's is about 1.25)

    def sky_orbit_radius(self, au, a_min, a_max):
        """Screen radius of an orbit `au` from the Sun: Mercury's is a_min, Neptune's a_max, the rest
        spaced mostly logarithmically in between (true spacing would crowd the inner planets together)"""
        au = max(au, 1e-3)
        u_log = np.log(au / 0.35) / np.log(30.07 / 0.35)
        u_sqrt = (np.sqrt(au) - np.sqrt(0.35)) / (np.sqrt(30.07) - np.sqrt(0.35))
        u = float(np.clip(0.7 * u_log + 0.3 * u_sqrt, 0.0, 1.0))       # a little more room for the outer planets
        return a_min + u * (a_max - a_min)

    def sky_place(self, a, ang):
        """Screen offset (x right, y down), depth (toward the viewer, in pixels) and sin(ang) of
        something at distance `a` from the Sun in direction `ang` of the orbital plane"""
        sin_e = self.ORBIT_ELEV
        cos_e = float(np.sqrt(1.0 - sin_e * sin_e))
        ox, oy = -np.cos(ang) * a, np.sin(ang) * a * sin_e
        cr, sr = float(np.cos(self.ORBIT_ROLL)), float(np.sin(self.ORBIT_ROLL))
        return ox * cr - oy * sr, ox * sr + oy * cr, float(np.sin(ang) * a * cos_e), float(np.sin(ang))

    def sky_radius(self, real):
        """Drawn radius, in Earth radii, of a body whose real radius is `real` Earths"""
        return real if real <= 1.0 else 1.0 + self.SKY_SIZE_COMPRESSION * float(np.log(real))
    MOON_PERIOD = 26.0      # seconds per Moon orbit around the Earth (not to scale with the year)
    ORBIT_ELEV = 0.28       # sin of the viewing angle above the orbital plane
    ORBIT_ROLL = np.radians(-4.0)

    @staticmethod
    def fft_noise(shape, sigma, rng):
        """Smooth z-scored noise (blurred in the frequency domain, in floating point)"""
        h, w = shape
        fy = np.fft.fftfreq(h)[:, None].astype(np.float32)
        fx = np.fft.rfftfreq(w)[None, :].astype(np.float32)
        white = rng.standard_normal((h, w)).astype(np.float32)
        out = np.fft.irfft2(np.fft.rfft2(white) * np.exp(-2.0 * (np.pi * sigma) ** 2 * (fx * fx + fy * fy)), s=(h, w))
        return ((out - out.mean()) / max(float(out.std()), 1e-6)).astype(np.float32)

    def make_body_sprite(self, kind, radius):
        """A sphere for the sky (moon or a planet), made once per canvas size.

        Returns a dict with the surface colour ('albedo', HxWx3) and sphere normals
        (nx, ny up, nz) so it can be re-lit every frame as the Sun moves, a limb
        darkening factor, an anti-aliased 'alpha' image, and for Saturn its rings
        ('ring_back' / 'ring_front' RGBA images).
        """
        r = max(3.5, float(radius))
        rng = np.random.default_rng(sum(map(ord, kind)))   # same look every run
        S = G = 2 * int(np.ceil(r)) + 4                       # the globe's square
        if kind == "saturn":
            S = 2 * int(np.ceil(r * 2.15)) + 4                # the canvas that also holds the rings
        off = (S - G) // 2
        ys, xs = np.mgrid[0:G, 0:G].astype(np.float32)
        dx, dy = xs - (G - 1) / 2.0, ys - (G - 1) / 2.0
        dist = np.hypot(dx, dy)
        nx, ny = dx / r, -dy / r
        nz = np.sqrt(np.clip(1.0 - nx * nx - ny * ny, 0.0, 1.0))
        smooth = lambda x, lo, hi: (lambda q: q * q * (3.0 - 2.0 * q))(np.clip((x - lo) / (hi - lo), 0.0, 1.0))

        def cratered(base, sea_amp, craters, tint):
            S = G
            blot = self.fft_noise((S, S), max(1.0, r / 4.5), rng)
            sea = np.clip((blot - 0.2) / 0.8, 0.0, 1.0)
            g = base - sea_amp * sea * sea * (3.0 - 2.0 * sea)
            for _ in range(craters):
                ang = rng.random() * 2 * np.pi
                d = np.sqrt(rng.random()) * 0.95 * r
                cx, cy = (S - 1) / 2.0 + np.cos(ang) * d, (S - 1) / 2.0 + np.sin(ang) * d
                cr = max(1.2, (rng.random() ** 2.2) * 0.16 * r + 1.2)
                x0, x1 = max(0, int(cx - cr * 1.5)), min(S, int(cx + cr * 1.5) + 1)
                y0, y1 = max(0, int(cy - cr * 1.5)), min(S, int(cy + cr * 1.5) + 1)
                q = np.hypot(xs[y0:y1, x0:x1] - cx, ys[y0:y1, x0:x1] - cy) / cr
                g[y0:y1, x0:x1] *= 1.0 - 0.20 * np.clip(1.0 - q * q, 0.0, 1.0)        # dark floor
                g[y0:y1, x0:x1] += 0.10 * np.exp(-((q - 1.0) / 0.12) ** 2)             # bright rim
            return g[..., None] * np.array(tint, np.float32)

        def banded(cols, freq, wobble, strength):
            """Horizontal cloud bands (gas giants), perturbed by swirls"""
            swirl = self.fft_noise((G, G), max(1.0, r / 7.0), rng)
            bands = 0.5 + 0.5 * np.sin(ny * freq + wobble * swirl)
            c0, c1 = np.array(cols[0], np.float32), np.array(cols[1], np.float32)
            return c0 + (c1 - c0) * (strength * bands + (1 - strength) * 0.5)[..., None]

        if kind == "moon":
            albedo = cratered(0.74, 0.30, 70, (1.0, 0.98, 0.94))
        elif kind == "mercury":
            albedo = cratered(0.50, 0.12, 60, (1.0, 0.95, 0.90))
        elif kind == "venus":
            sw = self.fft_noise((G, G), max(1.0, r / 3.0), rng)
            albedo = np.array([0.93, 0.82, 0.55], np.float32) * (1.0 + 0.07 * sw)[..., None]
        elif kind == "mars":
            patch = smooth(self.fft_noise((G, G), max(1.0, r / 3.5), rng), 0.1, 0.9)
            albedo = (np.array([0.74, 0.40, 0.22], np.float32) * (1 - patch[..., None])
                      + np.array([0.36, 0.20, 0.12], np.float32) * patch[..., None])
            cap = smooth(np.abs(ny), 0.86, 0.93)[..., None]
            albedo = albedo + (np.array([0.95, 0.95, 0.97], np.float32) - albedo) * cap
        elif kind == "jupiter":
            albedo = banded(((0.93, 0.86, 0.72), (0.66, 0.45, 0.30)), 20.0, 1.4, 0.85)
            spot = np.exp(-(((nx - 0.28) / 0.2) ** 2 + ((ny + 0.30) / 0.1) ** 2))[..., None]
            albedo = albedo + (np.array([0.78, 0.32, 0.20], np.float32) - albedo) * spot * 0.85
        elif kind == "saturn":
            albedo = banded(((0.93, 0.85, 0.62), (0.80, 0.70, 0.50)), 16.0, 0.8, 0.7)
        elif kind == "uranus":
            albedo = banded(((0.62, 0.86, 0.88), (0.55, 0.80, 0.85)), 12.0, 0.4, 0.5)
        else:  # neptune
            albedo = banded(((0.22, 0.38, 0.88), (0.15, 0.28, 0.78)), 14.0, 0.8, 0.6)

        sprite = {
            "phase": sum(map(ord, kind)), "S": S, "G": G, "off": off, "albedo": albedo.astype(np.float32), "nx": nx, "ny": ny, "nz": nz,
            "limb": (0.62 + 0.38 * nz).astype(np.float32),
            "alpha": Image.fromarray((np.clip(r - dist + 0.5, 0.0, 1.0) * 255 + 0.5).astype(np.uint8), "L"),
            "ring_back": None, "ring_front": None,
        }
        if kind == "saturn":
            roll = np.radians(-14.0)                           # the rings are seen at an angle
            ry, rx = np.mgrid[0:S, 0:S].astype(np.float32)
            dx, dy = rx - (S - 1) / 2.0, ry - (S - 1) / 2.0
            u = dx * np.cos(roll) + dy * np.sin(roll)
            v = -dx * np.sin(roll) + dy * np.cos(roll)
            rho = np.sqrt(u * u + (v / 0.40) ** 2) / r
            ring = smooth(rho, 1.22, 1.27) * (1.0 - smooth(rho, 2.02, 2.07))
            ring *= 1.0 - 0.9 * np.exp(-((rho - 1.8) / 0.03) ** 2)        # the Cassini division
            tone = 0.78 + 0.22 * np.sin(rho * 38.0)
            col = (np.array([0.86, 0.76, 0.58], np.float32) * tone[..., None] * 0.9)
            rgb = (np.clip(col, 0.0, 1.0) * 255 + 0.5).astype(np.uint8)
            for name, mask in (("ring_back", v < 0), ("ring_front", v >= 0)):
                a = (ring * 0.88 * mask * 255 + 0.5).astype(np.uint8)
                sprite[name] = Image.fromarray(np.dstack([rgb, a]), "RGBA")
            boxes = [sprite["ring_back"].getbbox(), sprite["ring_front"].getbbox(), (off, off, off + G, off + G)]
            boxes = [b for b in boxes if b is not None]
            box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
            front_box = sprite["ring_front"].getbbox()
            sprite["box"] = box                                         # the rest of the canvas is empty
            sprite["ring_back"] = sprite["ring_back"].crop(box)
            sprite["front_box"] = None if front_box is None else (front_box[0] - box[0], front_box[1] - box[1])
            if front_box is not None:
                sprite["front_crop"] = sprite["ring_front"].crop(front_box)
            sprite["ring_front"] = None
        return sprite

    def build_sun(self, width, height, rs):
        """Everything about the Sun that doesn't change from frame to frame: its soft glow, the
        position of its surface pixels on the globe, a granulated surface map with sunspots, and the
        description of the radiating rays and prominences (which paint_sun animates)."""
        rng = np.random.default_rng(21)
        cx, cy = width / 2.0, height / 2.0

        # ---- soft glow around the disc (static), at reduced resolution and scaled up
        glow_scale = min(1.0, 256.0 / width)
        gh, gw = max(8, int(height * glow_scale)), max(8, int(width * glow_scale))
        gy, gx = np.mgrid[0:gh, 0:gw].astype(np.float32)
        d = np.hypot((gx + 0.5) / glow_scale - cx, (gy + 0.5) / glow_scale - cy) / rs
        halo = 0.9 * np.exp(-np.maximum(d - 1.0, 0.0) / 0.32) * np.clip((3.4 - d) / 1.4, 0.0, 1.0)
        halo = np.where(d < 1.0, 0.0, halo)                   # the disc itself is painted over it
        glow_a = Image.fromarray((np.clip(halo, 0.0, 1.0) * 255 + 0.5).astype(np.uint8), "L").resize((width, height), Image.BILINEAR)

        # ---- the disc: where each pixel sits on the globe (tilted 7 degrees), and its limb darkening
        box = int(2 * rs) + 6
        scale_d = min(1.0, 560.0 / box)
        bw = max(8, int(box * scale_d))
        by, bx = np.mgrid[0:bw, 0:bw].astype(np.float32)
        bdx, bdy = bx - (bw - 1) / 2.0, by - (bw - 1) / 2.0
        Rd = rs * scale_d
        bdist = np.hypot(bdx, bdy)
        inside = np.flatnonzero((bdist < Rd + 1.0).ravel())
        nx = bdx.ravel()[inside] / Rd
        ny = -bdy.ravel()[inside] / Rd
        nz = np.sqrt(np.clip(1.0 - nx * nx - ny * ny, 0.0, 1.0))
        tilt = np.radians(7.0)
        yp = ny * np.cos(tilt) + nz * np.sin(tilt)
        zp = -ny * np.sin(tilt) + nz * np.cos(tilt)
        lat = np.arcsin(np.clip(yp, -1.0, 1.0))
        lon = np.arctan2(nx, zp)
        TW, TH = 1024, 512
        v_row = np.clip(((0.5 - lat / np.pi) * TH).astype(np.intp), 0, TH - 1)
        u0 = (lon / (2 * np.pi) + 0.5).astype(np.float32)
        mu = nz.astype(np.float32)
        limb = (1.0 - 0.62 * (1.0 - mu))[:, None] * np.stack(    # darker and redder toward the edge
            [np.ones_like(mu), 0.50 + 0.50 * np.sqrt(mu), 0.18 + 0.82 * mu ** 1.3], axis=1)
        cover = np.clip(Rd - bdist + 0.5, 0.0, 1.0)
        cover_img = Image.fromarray((cover * 255 + 0.5).astype(np.uint8), "L")
        if bw != box:
            cover_img = cover_img.resize((box, box), Image.BICUBIC)

        # ---- surface map: granules, brighter veins, dark sunspots (periodic, so it can turn)
        fine = self.fft_noise((TH, TW), 3.5, rng)
        mid = self.fft_noise((TH, TW), 11.0, rng)
        big = self.fft_noise((TH, TW), 40.0, rng)
        bright = np.clip(0.52 + 0.20 * fine + 0.13 * mid + 0.06 * big, 0.0, 1.0)
        bright += 0.18 * np.clip(1.0 - np.abs(mid) * 3.0, 0.0, 1.0) * np.clip(0.4 + 0.5 * big, 0.0, 1.0)   # bright veins
        spots = np.clip((big - 1.55) / 0.7, 0.0, 1.0)                                  # sunspots
        spots = spots * spots * (3.0 - 2.0 * spots)
        bright = bright * (1.0 - 0.72 * spots) + 0.0
        pole = np.clip((np.abs(np.linspace(1.0, -1.0, TH)) - 0.72) / 0.28, 0.0, 1.0)[:, None]      # calm the stretched poles
        bright = bright * (1.0 - 0.8 * pole) + 0.5 * 0.8 * pole
        t_ = np.clip(bright, 0.0, 1.0)[..., None]
        dark, mid_c, hot = (np.array(c_, np.float32) for c_ in ((0.62, 0.12, 0.02), (0.98, 0.42, 0.07), (1.0, 0.86, 0.38)))
        tex = np.where(t_ < 0.55, dark + (mid_c - dark) * (t_ / 0.55), mid_c + (hot - mid_c) * ((t_ - 0.55) / 0.45))
        tex = tex.astype(np.float32).reshape(-1, 3)

        # ---- rays: a sum of narrow beams of random angle, width and length, plus wide short
        # prominences. Each ray breathes at its own pace. (angle, width, length in Sun radii, strength, speed, phase)
        def rays(n, width_rng, len_rng, amp_rng):
            return np.stack([rng.uniform(0, 2 * np.pi, n), rng.uniform(*width_rng, n),
                             np.exp(rng.uniform(np.log(len_rng[0]), np.log(len_rng[1]), n)),
                             rng.uniform(*amp_rng, n), rng.uniform(0.25, 0.9, n), rng.uniform(0, 2 * np.pi, n)], axis=1).astype(np.float32)
        classes = [
            (rays(80, (0.010, 0.030), (0.08, 0.18), (0.5, 1.0)), np.array([1.0, 0.80, 0.42], np.float32), 0.45),   # short, bright
            (rays(60, (0.008, 0.026), (0.16, 0.34), (0.4, 1.0)), np.array([1.0, 0.58, 0.20], np.float32), 0.38),
            (rays(36, (0.006, 0.020), (0.30, 0.55), (0.35, 1.0)), np.array([1.0, 0.42, 0.12], np.float32), 0.30),  # longest, faint
        ]
        reach = rs * 2.0
        r_scale = min(1.0, 240.0 / (2 * reach))
        rn = max(16, int(2 * reach * r_scale))
        ry, rx = np.mgrid[0:rn, 0:rn].astype(np.float32)
        rdx, rdy = rx - (rn - 1) / 2.0, ry - (rn - 1) / 2.0
        rdist = np.hypot(rdx, rdy)
        tab_n = 2048
        ridx = ((np.arctan2(rdy, rdx) + np.pi) / (2 * np.pi) * tab_n).astype(np.intp) % tab_n
        e = np.maximum(rdist / (rs * r_scale) - 1.0, 0.0)
        rmax = rn / 2.0
        gate = np.clip((rdist / (rs * r_scale) - 0.96) * 12.0, 0.0, 1.0) * np.clip((rmax - rdist) / (0.3 * rmax), 0.0, 1.0)
        return {
            "glow_a": glow_a, "box": box, "bw": bw, "inside": inside, "u0": u0, "v_row": v_row, "TW": TW,
            "limb": limb.astype(np.float32), "cover_img": cover_img, "tex": tex,
            "classes": classes, "reach": reach, "rn": rn, "r_scale": r_scale, "ridx": ridx, "e": e, "gate": gate,
            "tab_theta": ((np.arange(tab_n) + 0.5) / tab_n * 2 * np.pi - np.pi).astype(np.float32), "core": np.exp(-e / 0.07).astype(np.float32),
            "center": (cx, cy), "rs": rs,
        }

    def paint_sun(self, frame, c, t):
        """Paint the Sun on the frame: its glow, the animated rays and prominences, and the surface
        (granules and sunspots, turning once in about two minutes). Not tied to the music."""
        sun = c["sun"]
        width, height = frame.size
        cx, cy = sun["center"]
        glow_col = Image.new("RGB", (width, height), (255, 150, 52))
        frame.paste(glow_col, (0, 0), sun["glow_a"])

        # The rays, flares and surface change slowly, so each is recomputed ~8 times a second and the
        # finished picture reused in between. At most one stale picture is redone per frame.
        makers = (("rays", lambda: self.render_sun_rays(sun, t, width, height)),
                  ("flares", lambda: self.render_sun_flares(sun, t)),
                  ("disc", lambda: self.render_sun_disc(sun, t)))
        stale = []
        for name, make in makers:
            last = sun.get("t_" + name)
            if last is None or name not in sun:
                sun["t_" + name] = t
                sun[name] = make()
            elif t < last or t - last >= 0.12:
                stale.append((last, name, make))
        if stale:
            last, name, make = min(stale, key=lambda x: x[0])
            sun["t_" + name] = t
            sun[name] = make()
        rays = sun["rays"]
        if rays is not None:
            frame.paste(ImageChops.add(frame.crop(rays[1]), rays[0]), rays[1][:2])
        for img, box in sun["flares"]:
            frame.paste(ImageChops.add(frame.crop(box), img), box[:2])
        frame.paste(sun["disc"], (int(round(cx - sun["box"] / 2.0)), int(round(cy - sun["box"] / 2.0))), sun["cover_img"])

    FLARE_SLOTS = ((23.0, 0.0), (29.0, 9.0), (37.0, 21.0))       # (seconds per flare, offset): a few at a time

    def render_sun_flares(self, sun, t):
        """Solar flares: glowing red-orange loops of plasma that rise off the edge of the Sun, hang
        there as bright strands, then fade. Each slot starts a new flare, at a new spot on the edge
        and of a new size, every few tens of seconds. Returns a list of (RGB image, box)."""
        width, height = sun["center"][0] * 2, sun["center"][1] * 2
        cx, cy = sun["center"]
        rs = sun["rs"]
        out = []
        for slot, (period, offset) in enumerate(self.FLARE_SLOTS):
            ph = (t + offset) / period
            cycle, u = int(ph // 1), ph % 1.0
            life = 0.9
            if u > life:
                continue
            u /= life                                                     # 0..1 over the flare's life
            rng = np.random.default_rng([slot, cycle % 1000003, 7])
            a = rng.uniform(0, 2 * np.pi)
            size = rng.uniform(0.22, 0.45) * rs                          # half-width of the loop at full growth
            tall = rng.uniform(1.1, 1.5)
            lean = rng.uniform(-0.25, 0.25)
            seeds = rng.uniform(0, 2 * np.pi, (6, 3))
            rise = 1.0 - (1.0 - min(u / 0.45, 1.0)) ** 2.2 + 0.08 * u      # shoots up quickly, then lingers
            env = np.sin(np.pi * min(u, 1.0)) ** 0.7
            rw, rh = size * (0.45 + 0.55 * min(rise, 1.0)), size * tall * min(rise, 1.08)
            if rh < 3 or env < 0.02:
                continue
            ux, uy = np.cos(a), np.sin(a)
            vx, vy = -uy, ux
            # the two feet of the loop stand on the Sun's surface: sideways +-rw, so the base is that much lower
            base_r = np.sqrt(max(rs * rs - rw * rw, 0.0)) * 0.985
            base = (cx + ux * base_r, cy + uy * base_r)
            hs = max(rh * 1.3, rw * 1.5) + 4
            sc = min(1.0, 150.0 / (2 * hs))
            n = max(8, int(2 * hs * sc))
            ctr = (base[0] + ux * rh * 0.45, base[1] + uy * rh * 0.45)
            x0, y0 = int(round(ctr[0] - hs)), int(round(ctr[1] - hs))
            x1, y1 = x0 + int(round(2 * hs)), y0 + int(round(2 * hs))
            bx0, by0, bx1, by1 = max(x0, 0), max(y0, 0), min(x1, int(width)), min(y1, int(height))
            if bx1 <= bx0 or by1 <= by0:
                continue
            gy, gx = np.mgrid[0:n, 0:n].astype(np.float32)
            px = (gx + 0.5) / sc + x0 - base[0]                          # pixel offsets from the loop's base point
            py = (gy + 0.5) / sc + y0 - base[1]
            qv = px * vx + py * vy + lean * (px * ux + py * uy)          # along the surface (leaning a little)
            qu = px * ux + py * uy                                       # straight out from the surface
            xn, yn = qv / rw, qu / rh
            rr = np.hypot(xn, np.where(qu > 0, yn, 0.0))                 # the legs run straight down into the Sun
            reff = 0.5 * (rw + rh)
            d_top = (rr - 1.0) * reff
            d_leg = np.abs(np.abs(qv) - rw)
            d0 = np.where(qu > 0, d_top, d_leg)
            fade_leg = np.clip(1.0 + qu / (0.3 * rh), 0.0, 1.0)         # legs fade as they sink behind the Sun
            arc = np.arctan2(np.maximum(qu, 0.0) / rh, qv / rw)
            thin = max(1.2, rs * 0.022)
            col = np.zeros((n, n, 3), np.float32)
            haze = np.exp(-np.square(d0 / (0.34 * reff + 1.0))) * 0.42
            col += haze[..., None] * np.array([0.85, 0.10, 0.02], np.float32)
            for k in range(6):                                            # strands: thin parallel loops, flowing brightness
                off = (k - 2.5) / 2.5
                dk = d0 + off * 0.20 * reff * (1.0 if k % 2 else 0.8)
                flow = 0.55 + 0.45 * np.sin(arc * (3.0 + seeds[k, 0]) + t * (0.6 + 0.3 * seeds[k, 1]) + seeds[k, 2])
                g = np.exp(-np.square(dk / (thin * (0.8 + 0.5 * seeds[k, 1] / 6.3)))) * flow
                heat = np.clip(0.35 + 0.65 * (1.0 - np.minimum(np.maximum(qu, 0.0) / rh, 1.0)), 0.0, 1.0)   # hotter near the base
                col += (g * (1.0 - 0.1 * abs(off)))[..., None] * (np.array([1.0, 0.30, 0.05], np.float32) + heat[..., None] * np.array([0.0, 0.55, 0.35], np.float32))
            col *= (fade_leg * env * 0.5)[..., None]                    # see-through: the flares are half strength
            col = np.clip(col, 0.0, 1.0)
            img = Image.fromarray((col * 255 + 0.5).astype(np.uint8), "RGB")
            img = img.resize((x1 - x0, y1 - y0), Image.BICUBIC).crop((bx0 - x0, by0 - y0, bx1 - x0, by1 - y0))
            out.append((img, (bx0, by0, bx1, by1)))
        return out

    def render_sun_rays(self, sun, t, width, height):
        """The animated rays and prominences as (RGB image, destination box), or None if off screen.
        Every beam breathes at its own pace and the whole pattern drifts very slowly."""
        cx, cy = sun["center"]
        theta = sun["tab_theta"][:, None]
        ridx, e = sun["ridx"], sun["e"]
        light = np.zeros(e.shape + (3,), np.float32)
        for table, col, length in sun["classes"]:
            tb = table.astype(np.float64)                      # per-ray time maths in double precision (t can be large)
            ang = ((tb[:, 0] + 0.004 * t) % (2 * np.pi)).astype(np.float32)[None, :]
            wid, ln, amp = (table[:, k][None, :] for k in (1, 2, 3))
            breathe = (0.55 + 0.45 * np.sin(tb[:, 4] * t + tb[:, 5])).astype(np.float32)[None, :]
            diff = theta - ang
            diff -= np.float32(2 * np.pi) * np.round(diff * np.float32(1 / (2 * np.pi)))
            g = amp * np.exp(-np.square(diff / wid))                                   # each ray's shape across the angle
            tab = (g * breathe).sum(axis=1)                                            # strength by angle
            gs = g.sum(axis=1)
            lens = np.where(gs > 1e-3, (g * ln).sum(axis=1) / np.maximum(gs, 1e-3), float(np.mean(ln)))
            lens = lens * np.float32(0.85 + 0.3 * np.sin(0.3 * t + float(np.sum(tb[:, 5])) % 6.28))
            light += (tab[ridx] * np.exp(-e / np.maximum(lens[ridx], 0.05)))[..., None] * (col * length)
        light += (sun["core"] * 0.5)[..., None] * np.array([1.0, 0.7, 0.3], np.float32)       # bright rim just above the surface
        light *= sun["gate"][..., None]
        light = np.clip(light * (1.55 / (light + 0.55)), 0.0, 1.0)                           # highlights bloom instead of clipping
        rn, reach = sun["rn"], sun["reach"]
        rx0, ry0 = int(round(cx - reach)), int(round(cy - reach))
        size = int(round(2 * reach))
        dx0, dy0, dx1, dy1 = max(rx0, 0), max(ry0, 0), min(rx0 + size, width), min(ry0 + size, height)
        if dx1 <= dx0 or dy1 <= dy0:
            return None
        img = Image.fromarray((light * 255 + 0.5).astype(np.uint8), "RGB")
        k = rn / float(size)
        src = ((dx0 - rx0) * k, (dy0 - ry0) * k, (dx1 - rx0) * k, (dy1 - ry0) * k)
        return img.resize((dx1 - dx0, dy1 - dy0), Image.BICUBIC, box=src), (dx0, dy0, dx1, dy1)

    def render_sun_disc(self, sun, t):
        """The Sun's surface (granules and sunspots, turning once in about two minutes)."""
        TW = sun["TW"]
        col = ((sun["u0"] - (t * 0.008) % 1.0) * TW + 0.5).astype(np.intp) % TW
        rgb = sun["tex"][sun["v_row"] * TW + col] * sun["limb"]
        bw, box = sun["bw"], sun["box"]
        disc = np.zeros((bw * bw, 3), np.float32)
        disc[sun["inside"]] = rgb
        disc_img = Image.fromarray((np.clip(disc * 1.12, 0.0, 1.0).reshape(bw, bw, 3) * 255 + 0.5).astype(np.uint8), "RGB")
        if bw != box:
            disc_img = disc_img.resize((box, box), Image.BICUBIC)
        return disc_img

    ORBIT_OPACITY = 0.38   # how strongly the orbit lines show (1 = solid)
    NEBULA_STRENGTH = 0.5   # how strongly the gas clouds glow behind the planets (1.0 = full, 0 = none)

    def make_nebula(self, width, height):
        """A backdrop of glowing gas clouds (teal and blue, with purple patches, bright wispy
        edges and dark dust lanes) as an HxWx3 uint8 array. Made once, at low resolution and
        scaled up, since the clouds are soft anyway."""
        nw = int(min(width, 480))
        nh = max(48, int(round(height * nw / width)))
        rng = np.random.default_rng(11)

        def field(sigma_frac):
            return self.fft_noise((nh, nw), max(1.0, nw * sigma_frac), rng)

        big, mid, fine = field(0.09), field(0.035), field(0.012)
        shape = 0.62 * big + 0.30 * mid + 0.08 * fine                 # the cloud body
        shape = (shape - shape.mean()) / max(float(shape.std()), 1e-6)
        density = np.clip((shape + 1.0) / 2.4, 0.0, 1.0)
        density = density * density * (3.0 - 2.0 * density)           # smoothstep: clouds with soft edges
        # Bright wisps run along the ridges of the clouds, dark dust lanes cut across them
        ridge = np.clip(1.0 - np.abs(0.7 * mid + 0.3 * big) * 1.1, 0.0, 1.0) ** 2      # broad, soft glow along the cloud ridges
        dust = np.clip((field(0.02) - 0.5) / 1.1, 0.0, 1.0)
        tint = 1.0 / (1.0 + np.exp(-(1.6 * field(0.12) - 0.9)))       # 0 = teal/blue, 1 = purple (patches, not the main colour)
        teal = np.array([0.03, 0.50, 0.58], np.float32)
        blue = np.array([0.05, 0.20, 0.55], np.float32)
        purple = np.array([0.45, 0.13, 0.55], np.float32)
        cyan = np.array([0.30, 0.85, 0.95], np.float32)
        mix_tb = np.clip(0.5 + 0.5 * big, 0.0, 1.0)[..., None]
        body = (teal * (1.0 - mix_tb) + blue * mix_tb) * (1.0 - tint[..., None]) + purple * tint[..., None]
        rgb = body * density[..., None] * 1.15
        rgb += cyan * (ridge * density * 0.30)[..., None]
        rgb *= (1.0 - 0.65 * dust * density)[..., None]
        # fainter toward the edges of the canvas keeps the focus on the system
        yy, xx = np.mgrid[0:nh, 0:nw].astype(np.float32)
        edge = 1.0 - 0.35 * np.clip(np.hypot((xx / nw - 0.5) * 1.6, (yy / nh - 0.5) * 2.0), 0.0, 1.0)
        rgb = np.clip(rgb * edge[..., None] * self.NEBULA_STRENGTH, 0.0, 1.0)
        img = Image.fromarray((rgb * 255 + 0.5).astype(np.uint8), "RGB")
        if (nw, nh) != (width, height):
            img = img.resize((width, height), Image.BICUBIC)
        return np.asarray(img).copy()

    def build_earth_cache(self, width, height):
        """Per-canvas-size data for draw_earth.

        Two layers are rendered separately: a soft one (atmosphere glow + beams) at reduced
        resolution that is smoothly scaled up, and the planet itself at (almost) full
        resolution in a small box, so its edge and surface stay crisp even full screen.
        Everything that doesn't change from frame to frame is worked out here.
        """
        side = min(width, height)
        R = side * 0.09                                       # the Earth's radius, canvas pixels

        # ---- soft layer
        region_w = int(min(width, height * 1.1))
        region_h = int(height)
        scale = min(1.0, 320.0 / max(region_w, region_h))
        ww = max(16, int(region_w * scale))
        hh = max(16, int(region_h * scale))
        ys, xs = np.mgrid[0:hh, 0:ww].astype(np.float32)
        dx = xs - (ww - 1) / 2.0
        dy = ys - (hh - 1) / 2.0
        dist = np.hypot(dx, dy)
        theta = np.arctan2(dy, dx)
        rr = dist / (R * scale)
        e = np.maximum(rr - 1.0, 0.0)

        # Beam lookup tables are indexed by angle. Beams are mirrored left/right with
        # the bass at the top, so what matters is the angle away from straight up.
        tab_n = 2048
        idx = (((theta + np.pi) / (2 * np.pi)) * tab_n).astype(np.intp) % tab_n
        tab_theta = (np.arange(tab_n) + 0.5) / tab_n * 2 * np.pi - np.pi
        away_from_top = np.abs((tab_theta + np.pi / 2 + np.pi) % (2 * np.pi) - np.pi)
        tab_x = (away_from_top / np.pi * self.EARTH_BANDS - 0.5).astype(np.float32)

        near_glow = np.exp(-e * 3.5)
        atmos_shape = 0.9 * np.exp(-e * 22.0) + 0.3 * np.exp(-e * 6.0)
        unit_x = dx / np.maximum(dist, 1.0)                   # direction of each pixel from the centre
        unit_y = dy / np.maximum(dist, 1.0)
        rmax = ww / 2.0

        # ---- planet box
        box = int(2 * R) + 6
        scale_d = min(1.0, 300.0 / box)
        bw = max(8, int(box * scale_d))
        by, bx = np.mgrid[0:bw, 0:bw].astype(np.float32)
        bdx = bx - (bw - 1) / 2.0
        bdy = by - (bw - 1) / 2.0
        Rd = R * scale_d
        bdist = np.hypot(bdx, bdy)
        inside = np.flatnonzero((bdist < Rd + 1.0).ravel())
        nx = (bdx.ravel()[inside] / Rd)
        ny = (-bdy.ravel()[inside] / Rd)                      # up is positive
        nz = np.sqrt(np.clip(1.0 - nx * nx - ny * ny, 0.0, 1.0))

        # Where each pixel is on the planet: tilt the globe 23 deg toward the viewer
        tilt = np.radians(23.4)
        yp = ny * np.cos(tilt) + nz * np.sin(tilt)
        zp = -ny * np.sin(tilt) + nz * np.cos(tilt)
        lat_p = np.arcsin(np.clip(yp, -1.0, 1.0))
        lon_p = np.arctan2(nx, zp)
        W, H = self.EARTH_TEX_W, self.EARTH_TEX_H
        v_row = np.clip(((0.5 - lat_p / np.pi) * H).astype(np.intp), 0, H - 1)

        # Lighting depends on where the Sun is, so it is worked out every frame from these
        rim = (1.0 - nz) ** 2.6

        cover = np.clip(Rd - bdist + 0.5, 0.0, 1.0)           # anti-aliased edge
        cover_img = Image.fromarray((cover * 255 + 0.5).astype(np.uint8), "L")
        if bw != box:
            cover_img = cover_img.resize((box, box), Image.BICUBIC)

        # A few stars, painted once behind everything
        rng = np.random.default_rng(3)
        stars = np.maximum(self.make_nebula(width, height), 10).astype(np.uint8)   # gas clouds first, stars on top
        star_list = []
        for _ in range(max(20, width * height // 2600)):
            sx, sy = int(rng.integers(0, width)), int(rng.integers(0, height))
            b = int(rng.integers(40, 150))
            star_list.append((sx, sy, (b, b, min(255, b + 20))))
            if rng.random() < 0.12 and sx + 1 < width:
                star_list.append((sx + 1, sy, (b // 2, b // 2, b // 2 + 10)))
        for sx, sy, col in star_list:
            stars[sy, sx] = col

        if getattr(self, "_earth_tex", None) is None:
            self._earth_tex = self.make_earth_texture()
        surface, clouds = self._earth_tex

        # ---- the sky: the Moon, the Sun and the planets (sprites at their largest size)
        orbit = R * 2.35                                      # the Moon's orbit round the Earth
        rs = R * self.SUN_DRAW_SIZE
        a_min = rs * 1.6                                      # Mercury's orbit just outside the Sun
        # Neptune's orbit is the widest that fits; the orbit ellipse is squashed by the viewing angle
        # and tilted by the roll, so its height is a * hypot(elev * cos(roll), sin(roll))
        squash = float(np.hypot(self.ORBIT_ELEV * np.cos(self.ORBIT_ROLL), np.sin(self.ORBIT_ROLL)))
        a_max = min(width * 0.47, (height * 0.5 - R * 1.5) / squash)
        a_max = max(a_max, a_min * 1.5)
        sky = [("moon", self.MOON_SIZE, orbit, None)]
        for name, size, au, l0, rate in self.SKY_BODIES:
            sky.append((name, size, None, (au, l0, rate)))
        sprites = {name: self.make_body_sprite(name, R * self.sky_radius(size) * 1.22) for name, size, _, _ in sky}

        sun = self.build_sun(width, height, rs)

        # Faint orbit lines: the half behind the Sun is painted into the background, the half in
        # front of it on top of the Sun (anti-aliased by drawing at double size)
        ring_back = Image.new("L", (width * 2, height * 2), 0)
        ring_front = Image.new("L", (width * 2, height * 2), 0)
        for au in [self.EARTH_ORBIT[0]] + [b[2] for b in self.SKY_BODIES]:
            a_px = self.sky_orbit_radius(au, a_min, a_max)
            pts = [self.sky_place(a_px, ang) for ang in np.linspace(0.0, 2.0 * np.pi, 241)]
            for k in range(len(pts) - 1):
                x1, y1, z1, _ = pts[k]
                x2, y2, z2, _ = pts[k + 1]
                target = ring_front if (z1 + z2) >= 0 else ring_back
                ImageDraw.Draw(target).line([((width / 2.0 + x1) * 2, (height / 2.0 + y1) * 2),
                                             ((width / 2.0 + x2) * 2, (height / 2.0 + y2) * 2)], fill=255, width=2)
        ring_back = ring_back.resize((width, height), Image.LANCZOS)
        ring_front = ring_front.resize((width, height), Image.LANCZOS)
        ring_col = (52, 60, 92)
        stars_img = Image.fromarray(stars, "RGB")
        stars_img.paste(Image.new("RGB", (width, height), ring_col), (0, 0), ring_back.point(lambda v: int(v * self.ORBIT_OPACITY)))
        return {
            "sky": sky, "sprites": sprites, "a_min": a_min, "a_max": a_max, "orbit": orbit,
            "sun": sun,
            "ring_front": ring_front.point(lambda v: int(v * self.ORBIT_OPACITY)), "ring_col": ring_col,
            "unit_x": unit_x, "unit_y": unit_y,
            "nx": nx.astype(np.float32), "ny": ny.astype(np.float32), "nz": nz.astype(np.float32),
            "size": (width, height), "side": side, "R": R,
            "region": (region_w, region_h), "work": (ww, hh), "scale": scale,
            "dist": dist, "idx": idx, "tab_x": tab_x,
            "e": e, "gate": np.clip((rr - 0.9) * 8.0, 0.0, 1.0), "whiten": (0.6 * near_glow)[..., None],
            "atmos_shape": atmos_shape.astype(np.float32),
            "edge_glow": (0.1 * near_glow)[..., None] * np.array([0.5, 0.7, 1.0], np.float32),
            "window": np.clip((rmax - dist) / (0.2 * rmax), 0.0, 1.0)[..., None],
            "box": box,
            "bw": bw, "scale_d": scale_d, "inside": inside, "cover_img": cover_img,
            "u0": (lon_p / (2 * np.pi) + 0.5).astype(np.float32), "v_row": v_row,
            "rim": rim.astype(np.float32),
            "surface": surface.reshape(-1, 5), "clouds": clouds.reshape(-1),
            "stars": stars_img, "star_list": star_list,
        }

    def draw_sky_fx(self, frame, t, width, height, sun_xy):
        """Rare things far away in the background: quick shooting stars.
        They are drawn first, so the Sun, planets and Earth pass in front of them.
        Positions are kept as fractions of the canvas so a resize doesn't break them."""
        fx = getattr(self, "_sky_fx", None)
        if fx is None:
            fx = self._sky_fx = {"objs": [],
                                 "next_meteor": t + random.uniform(2.0, 5.0)}
        if t - fx.get("last", t) > 5.0:                       # the visualization wasn't running: don't catch up
            fx["next_meteor"] = max(fx["next_meteor"], t + 1.5)
        fx["last"] = t

        # ---- now and then, a new one
        if t >= fx["next_meteor"]:
            fx["next_meteor"] = t + random.uniform(5.0, 14.0)
            ang = random.uniform(np.radians(10), np.radians(70)) * random.choice((1, 1, -1)) + random.choice((0.0, np.pi))
            life = random.uniform(0.5, 0.95)
            span = random.uniform(0.18, 0.35)                 # fraction of the width crossed
            fx["objs"].append({"kind": "meteor", "born": t, "life": life,
                               "start": (random.uniform(0.05, 0.95), random.uniform(0.02, 0.7)),
                               "vel": (np.cos(ang) * span / life, np.sin(ang) * span / life * width / height),
                               "size": random.uniform(0.8, 1.2)})

        if not fx["objs"]:
            return
        layer = Image.new("RGB", frame.size, (0, 0, 0))       # drawn apart and added on, so the clouds show through
        draw = ImageDraw.Draw(layer)
        bg = (0, 0, 0)
        side = min(width, height)

        def shade(col, k):
            k = max(0.0, min(1.0, k))
            return (int(bg[0] + (col[0] - bg[0]) * k), int(bg[1] + (col[1] - bg[1]) * k), int(bg[2] + (col[2] - bg[2]) * k))

        alive = []
        for o in fx["objs"]:
            age = (t - o["born"]) / o["life"]
            if age >= 1.0:
                continue
            alive.append(o)
            x = (o["start"][0] + o["vel"][0] * (t - o["born"])) * width
            y = (o["start"][1] + o["vel"][1] * (t - o["born"])) * height
            fade = min(1.0, age / 0.12, (1.0 - age) / 0.12)   # fades in and out
            vx, vy = o["vel"][0] * width, o["vel"][1] * height
            n = float(np.hypot(vx, vy)) or 1.0
            ux, uy = vx / n, vy / n
            length = side * 0.16 * o["size"]
            px0, py0 = x, y
            for i in range(1, 15):
                f = i / 14
                px1, py1 = x - ux * f * length, y - uy * f * length
                draw.line([(px0, py0), (px1, py1)], fill=shade((225, 235, 255), fade * (1.0 - f) ** 1.5),
                          width=2 if i < 4 else 1)
                px0, py0 = px1, py1
            draw.ellipse([x - 1.6, y - 1.6, x + 1.6, y + 1.6], fill=shade((255, 255, 255), fade))
        fx["objs"] = alive
        frame.paste(ImageChops.add(frame, layer))

    def earth_note_sprites(self, c):
        """Three music note pictures (eighth note, quarter note, beamed pair) as (sharp mask, glow mask),
        drawn once per canvas size. White shapes in an 'L' image: the mask says where the note is."""
        sprites = c.get("note_sprites")
        if sprites is not None:
            return sprites
        h = int(max(11, min(46, c["R"] * 0.42)))
        ss = 4
        sprites = []
        for kind in ("eighth", "quarter", "pair"):
            H = h * ss
            W = int(H * (1.0 if kind == "pair" else 0.78))
            m = Image.new("L", (W, H), 0)
            d = ImageDraw.Draw(m)
            lw = max(2, int(H * 0.075))

            def head(cx, cy):
                rx, ry, tilt = H * 0.19, H * 0.135, np.radians(-22)
                pts = [(cx + rx * np.cos(a) * np.cos(tilt) - ry * np.sin(a) * np.sin(tilt),
                        cy + rx * np.cos(a) * np.sin(tilt) + ry * np.sin(a) * np.cos(tilt))
                       for a in np.linspace(0, 2 * np.pi, 48)]
                d.polygon(pts, fill=255)
                return cx + rx * 0.9                           # where the stem stands

            if kind == "pair":
                s1 = head(W * 0.24, H * 0.80)
                s2 = head(W * 0.76, H * 0.70)
                t1, t2 = H * 0.16, H * 0.06
                d.rectangle((s1 - lw, t1, s1, H * 0.80), fill=255)
                d.rectangle((s2 - lw, t2, s2, H * 0.70), fill=255)
                d.polygon([(s1 - lw, t1), (s2, t2), (s2, t2 + H * 0.15), (s1 - lw, t1 + H * 0.15)], fill=255)
            else:
                sx = head(W * 0.34, H * 0.80)
                top = H * 0.08
                d.rectangle((sx - lw, top, sx, H * 0.80), fill=255)
                if kind == "eighth":                           # the flag
                    pts = []
                    for u in np.linspace(0, 1, 20):
                        x0, y0 = sx - lw / 2, top
                        x1, y1 = sx + W * 0.36, top + H * 0.46
                        cx_, cy_ = sx + W * 0.12, top + H * 0.34
                        pts.append(((1 - u) ** 2 * x0 + 2 * (1 - u) * u * cx_ + u * u * x1,
                                    (1 - u) ** 2 * y0 + 2 * (1 - u) * u * cy_ + u * u * y1))
                    d.line(pts, fill=255, width=int(lw * 1.35), joint="curve")
            sharp = m.resize((max(4, W // ss), h), Image.LANCZOS)
            pad = max(3, h // 4)
            big = Image.new("L", (sharp.width + 2 * pad, h + 2 * pad), 0)
            big.paste(sharp, (pad, pad))
            glow = big.filter(ImageFilter.GaussianBlur(max(1.5, h * 0.12))).point(lambda v: min(255, int(v * 1.6)))
            sprites.append((sharp, glow, pad))
        c["note_sprites"] = sprites
        return sprites

    def draw_earth_notes(self, frame, c, t, ex, ey, levels, vol):
        """White music notes that rise off the Earth along its beams while a song plays and fade away.
        A note is born on a beam picked by how strong that tone is, so the notes follow the music;
        it drifts outwards along the beam (with a gentle sway), slowing down as it fades out."""
        st = getattr(self, "_earth_notes", None)
        if st is None:
            st = self._earth_notes = {"objs": [], "last": t, "acc": 0.0}
        dt = t - st["last"]
        st["last"] = t
        if dt > 1.0 or dt < 0.0:                               # the visualization wasn't running: don't catch up
            dt = 0.0
        playing = bool(self.is_playing and not self.is_paused) and vol > 0.01      # (silence: no notes)
        if playing:
            st["acc"] += dt * (1.0 + 7.0 * vol)                # louder music, more notes
            bands = self.EARTH_BANDS
            weights = np.asarray(levels, np.float64) ** 2 + 0.02
            weights /= weights.sum()
            while st["acc"] >= 1.0 and len(st["objs"]) < 40:
                st["acc"] -= 1.0
                k = int(np.random.choice(bands, p=weights))
                side = random.choice((-1, 1))
                st["objs"].append({"born": t, "life": random.uniform(1.8, 2.7), "kind": random.randrange(3),
                                   "theta": -np.pi / 2 + side * (k + 0.5) * np.pi / bands,
                                   "reach": 0.9 + 1.6 * float(levels[k]), "sway": random.uniform(0, 6.28),
                                   "amp": random.uniform(0.05, 0.14)})
            st["acc"] = min(st["acc"], 3.0)
        else:
            st["acc"] = 0.0
        if not st["objs"]:
            return
        R = c["R"]
        sprites = self.earth_note_sprites(c)
        alive = []
        for o in st["objs"]:
            age = t - o["born"]
            p = age / o["life"]
            if p >= 1.0:
                continue
            alive.append(o)
            r = R * (1.2 + o["reach"] * (1.0 - (1.0 - p) ** 1.7))            # fast at first, then easing off
            ux, uy = np.cos(o["theta"]), np.sin(o["theta"])
            off = R * o["amp"] * np.sin(o["sway"] + age * 3.2)               # sways across the beam
            x = ex + ux * r - uy * off
            y = ey + uy * r + ux * off
            alpha = min(1.0, age / 0.15) * min(1.0, (1.0 - p) * 2.0)           # bright for the first half of its life, then fades
            sharp, glow, pad = sprites[o["kind"]]
            gx, gy = int(round(x - glow.width / 2.0)), int(round(y - glow.height / 2.0))
            if gx > frame.width or gy > frame.height or gx + glow.width < 0 or gy + glow.height < 0:
                continue
            white = (255, 255, 255)
            frame.paste(white, (gx, gy), glow.point(lambda v, a=alpha: int(v * a * 0.45)))
            frame.paste(white, (gx + pad, gy + pad), sharp.point(lambda v, a=alpha: int(v * a)))
        st["objs"] = alive

    def draw_earth(self):
        """The solar system: the Sun fixed in the middle, every planet (the Earth too) orbiting it.

        The planets move on circular orbits with their real relative periods and start from where
        they really are today, seen from slightly above, so they pass behind and in front of the Sun.
        Only the Moon orbits the Earth. The Sun is the light: it sets the day and night side of the
        Earth, the Moon and every planet. Only the Earth has RGB beams, and they follow the music:
        each beam is one frequency band (bass at the top, treble at the bottom, mirrored left and
        right); how long and bright it is follows how much of that tone is playing, and the overall
        loudness scales every beam and brightens the atmosphere. White music notes rise along the beams
        while a song plays and fade away.

        The Earth is rendered per pixel with numpy (continents, oceans with a sun glint, drifting
        clouds, city lights on the night side, a blue atmosphere) and everything is composed into
        one image, since the Tk canvas can't draw glows.
        """
        canvas = self.viz_canvas
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        c = getattr(self, "_earth_cache", None)
        if c is None or c["size"] != (width, height):
            c = self._earth_cache = self.build_earth_cache(width, height)
        t = time.time()
        bands = self.EARTH_BANDS
        levels, vol = self.earth_levels()

        # ---- Beam tables, indexed by angle -------------------------------------------
        x = c["tab_x"]                                        # beam k sits at integer x = k
        near = np.clip(np.floor(x + 0.5), 0, bands - 1)
        d_main = np.abs(x - near)
        lev_main = levels[near.astype(np.intp)]
        lo = np.clip(np.floor(x), 0, bands - 1).astype(np.intp)
        hi = np.clip(np.floor(x) + 1, 0, bands - 1).astype(np.intp)
        d_sec = np.abs((x - np.floor(x)) - 0.5)               # short rays between the long ones
        lev_sec = 0.5 * (levels[lo] + levels[hi])
        loud = 0.5 + 0.5 * vol
        shaped_main = lev_main ** 1.3
        shaped_sec = lev_sec ** 1.3
        amp_main = np.exp(-(d_main / 0.22) ** 2) * (0.12 + 0.88 * shaped_main) * (0.55 + 0.45 * vol)
        amp_sec = 0.3 * np.exp(-(d_sec / 0.11) ** 2) * shaped_sec
        inv_len_main = 1.0 / (0.12 + 1.25 * shaped_main * loud)   # fall-off, in planet radii
        inv_len_sec = 1.0 / (0.1 + 0.4 * shaped_sec * loud)

        # Colour follows pitch (red bass .. violet treble) and the whole rainbow drifts
        hue = (np.clip(x, 0, bands - 1) / bands * 0.85 + self.rgb_hue_shift() / 360.0) % 1.0
        rgb_tab = np.stack([
            np.clip(np.abs(hue * 6 - 3) - 1, 0, 1),
            np.clip(2 - np.abs(hue * 6 - 2), 0, 1),
            np.clip(2 - np.abs(hue * 6 - 4), 0, 1),
        ], axis=-1).astype(np.float32)

        def tonemap(a):
            # Highlights bloom instead of clipping (cheap rational curve, 1.0 -> 1.0)
            return a * (1.55 / (a + 0.55))

        # ---- Where everything is. All orbits share one plane seen from slightly above:
        # x across, y up, z toward the viewer (z > 0 is in front of the Sun).
        def direction(ang):
            """Unit vector (x, y up, z toward viewer) pointing in direction `ang` in the plane"""
            x_s, y_s, z_s, _ = self.sky_place(1.0, ang)
            v = np.array([x_s, -y_s, z_s])
            return v / float(np.linalg.norm(v))

        # Where the planets really are, from the (simulated) date, going round the fixed Sun
        t0 = getattr(self, "_sky_t0", None)
        if t0 is None:
            t0 = self._sky_t0 = t
        days = (t0 - 946728000.0) / 86400.0 + (t - t0) * 365.25 / self.YEAR_SECONDS   # days since J2000
        yaw = getattr(self, "_sky_yaw", None)
        if yaw is None:
            # Which way we look at the system is arbitrary; pick it so the Earth starts on the right
            # with its sunlit side toward us (the real relative positions of the planets are kept)
            e0 = np.radians(self.EARTH_ORBIT[1] + self.EARTH_ORBIT[2] * (t0 - 946728000.0) / 86400.0)
            yaw = self._sky_yaw = float(np.radians(150.0) - e0)
        a_min, a_max = c["a_min"], c["a_max"]
        sun_cx, sun_cy = width / 2.0, height / 2.0

        def body_at(au, l0, rate):
            """(depth, screen x, screen y, depth -1..1, direction of the Sun's light) of a planet"""
            a_ = np.radians(l0 + rate * days)
            hx, hy = au * np.cos(a_), au * np.sin(a_)                    # heliocentric position
            ang = float(np.arctan2(hy, hx)) + yaw
            bx, by, bz, bd = self.sky_place(self.sky_orbit_radius(au, a_min, a_max), ang)
            return bz, sun_cx + bx, sun_cy + by, bd, direction(ang + np.pi)   # light travels from the Sun to the planet

        ez, ex, ey, ed, L_earth = body_at(*self.EARTH_ORBIT)             # the Earth round the Sun
        mang = t * 2 * np.pi / self.MOON_PERIOD                          # the Moon round the Earth
        mx, my, mz, md = self.sky_place(c["orbit"], mang)
        moon = (ez + mz, "moon", ex + mx, ey + my, md, L_earth)
        bodies = [(ez, "earth", ex, ey, ed, L_earth)]
        for name, size, orbit_px, params in c["sky"]:
            if params is not None:
                bz, bx, by, bd, lit = body_at(*params)
                bodies.append((bz, name, bx, by, bd, lit))
        # The soft layer (glow + beams) is centred on the Earth, wherever it is
        soft_x0 = int(round(ex - c["region"][0] / 2.0))
        soft_y0 = int(round(ey - c["region"][1] / 2.0))

        # ---- Soft layer: atmosphere glow + beams, at reduced resolution -----------------
        ww, hh = c["work"]
        idx = c["idx"]
        e = c["e"]
        rays = (amp_main[idx] * np.exp(-e * inv_len_main[idx])
                + amp_sec[idx] * np.exp(-e * inv_len_sec[idx]))
        rays *= c["gate"]                                     # nothing inside the planet itself
        whiten = c["whiten"]                                  # the roots of the beams are white-hot
        light = rays[..., None] * (rgb_tab[idx] * (1.0 - whiten) + whiten) * 1.5
        # The atmosphere glows on the side facing the Sun, and all round when it is behind
        l2 = float(np.hypot(L_earth[0], L_earth[1]))
        if l2 > 1e-3:
            lit_side = np.clip(0.5 + 0.5 * (c["unit_x"] * (L_earth[0] / l2) - c["unit_y"] * (L_earth[1] / l2)), 0.0, 1.0)
        else:
            lit_side = np.full_like(c["unit_x"], 0.5)
        backlit = 1.0 + 0.9 * max(-float(L_earth[2]), 0.0)
        glow = c["atmos_shape"] * (0.2 + 0.8 * lit_side * np.sqrt(lit_side)) * backlit
        light += glow[..., None] * np.array([0.30, 0.55, 1.0], np.float32) * (0.7 + 0.6 * vol)
        light += c["edge_glow"]
        light *= c["window"]                                  # fade out before the box edge: no seam
        bg = 10.0 / 255.0
        lit_soft = np.clip(tonemap(light), 0.0, 1.0)
        soft = bg + lit_soft * (1.0 - bg)
        soft_img = Image.fromarray((soft * 255 + 0.5).astype(np.uint8), "RGB")
        region_w, region_h = c["region"]
        if (ww, hh) != (region_w, region_h):
            # A touch of blur first removes the stair-steps along the beam edges
            soft_img = soft_img.filter(ImageFilter.GaussianBlur(0.8)).resize((region_w, region_h), Image.BICUBIC)
        c["frame"] = c.get("frame", 0) + 1
        sky_cache = c.setdefault("sky_img", {})

        def sky_image(item):
            """The body's picture and where it goes. The lighting changes slowly, so each
            picture is re-made only every few frames (staggered), not every frame."""
            z, kind, bx, by, bdepth, L = item
            sp = c["sprites"][kind]
            reach = sp["S"] / 2.0
            if bx + reach < 0 or bx - reach > width or by + reach < 0 or by - reach > height:
                return None, None                             # entirely off screen: nothing to do
            cached = sky_cache.get(kind)
            if cached is None or (c["frame"] + sp["phase"]) % 10 == 0:
                lam = np.clip(sp["nx"] * L[0] + sp["ny"] * L[1] + sp["nz"] * L[2], 0.0, 1.0)
                rgb = sp["albedo"] * ((0.24 + 0.85 * lam) * sp["limb"])[..., None]  # (the night side isn't pitch black)
                sx = int(np.clip((bx - soft_x0) * c["scale"], 0, ww - 1))
                sy = int(np.clip((by - soft_y0) * c["scale"], 0, hh - 1))
                rgb = rgb * (1.0 + 0.7 * min(float(np.max(lit_soft[sy, sx])), 0.6))
                if bdepth < 0:
                    rgb = rgb * 0.85                          # far side: a little dimmer
                globe = Image.fromarray((np.clip(rgb, 0.0, 1.0) * 255 + 0.5).astype(np.uint8), "RGB").convert("RGBA")
                globe.putalpha(sp["alpha"])
                if sp["ring_back"] is not None:               # Saturn: rings behind, globe, rings in front
                    box = sp["box"]
                    img = sp["ring_back"].copy()
                    img.alpha_composite(globe, dest=(sp["off"] - box[0], sp["off"] - box[1]))
                    if sp["front_box"] is not None:
                        img.alpha_composite(sp["front_crop"], dest=sp["front_box"])
                    cx, cy = sp["S"] / 2.0 - box[0], sp["S"] / 2.0 - box[1]
                else:
                    img = globe
                    cx, cy = img.width / 2.0, img.height / 2.0
                if img.width <= 320:                          # (big pictures keep a fixed size: resizing them is slow)
                    k = (1.0 + 0.22 * bdepth) / 1.22          # nearer looks bigger
                    new_size = (max(4, int(round(img.width * k))), max(4, int(round(img.height * k))))
                    if new_size != img.size:
                        cx, cy = cx * new_size[0] / img.width, cy * new_size[1] / img.height
                        img = img.resize(new_size, Image.BICUBIC)
                cached = sky_cache[kind] = (img, cx, cy)
            img, cx, cy = cached
            return img, (int(round(bx - cx)), int(round(by - cy)))

        def paste_sky(items):
            for item in sorted(items, key=lambda i: i[0]):
                img, pos = sky_image(item)
                if img is not None and pos[0] < width and pos[1] < height and pos[0] + img.width > 0 and pos[1] + img.height > 0:
                    frame.paste(img, pos, img)

        # ---- Sharp layer: the planet ----------------------------------------------------
        TW, TH = self.EARTH_TEX_W, self.EARTH_TEX_H
        inside = c["inside"]
        row = c["v_row"] * TW

        def sample(table, turns):
            """Look up the map along longitude (the planet spins); rows are fixed. The map
            has about one texel per screen pixel, so nearest-texel lookup is plenty."""
            col = ((c["u0"] - turns) * TW + 0.5).astype(np.intp) % TW
            return table[row + col]

        spin = (t * 0.012) % 1.0                              # one turn every ~80 s
        tex = sample(c["surface"], spin)
        cloud = sample(c["clouds"], (t * 0.016 + 0.37) % 1.0)[:, None] * 0.92
        # Sunlight on each pixel (the Sun moves, so this is redone every frame)
        facing = c["nx"] * L_earth[0] + c["ny"] * L_earth[1] + c["nz"] * L_earth[2]
        d0 = np.clip(facing * 1.15 + 0.06, 0.0, 1.0)
        day = (d0 * (1.12 - 0.12 * d0))[:, None]               # ~ d0 ** 0.85, without the power
        night = (1.0 - np.clip((facing + 0.02) / 0.22, 0.0, 1.0))[:, None]
        half = L_earth + np.array([0.0, 0.0, 1.0], np.float32)
        half = half / float(np.linalg.norm(half))
        sp = np.clip(c["nx"] * half[0] + c["ny"] * half[1] + c["nz"] * half[2], 0.0, 1.0)
        for _ in range(6):
            sp = sp * sp                                      # ** 64: a tight glint, without a power call
        spec = sp[:, None]
        color, ocean, city = tex[:, :3], tex[:, 3:4], tex[:, 4:5]

        lit = color * (0.06 + 1.05 * day)                    # surface in sunlight (a little earthshine)
        lit += np.array([1.0, 0.97, 0.9], np.float32) * (ocean * spec * 0.9 * (1.0 - cloud))
        cloud_col = (0.05 + 1.0 * day) * np.float32(0.96)
        out = lit * (1.0 - cloud) + cloud_col * cloud
        out += (np.array([1.0, 0.72, 0.33], np.float32) * 0.9) * (city * night * (1.0 - cloud * 0.85))
        out += np.array([0.28, 0.52, 1.0], np.float32) * (c["rim"][:, None] * (0.14 + 1.1 * day + 0.9 * max(-float(L_earth[2]), 0.0)) * (0.8 + 0.5 * vol))

        bw = c["bw"]
        disc = np.zeros((bw * bw, 3), np.float32)
        disc[inside] = out
        disc_img = Image.fromarray((np.clip(disc, 0.0, 1.0).reshape(bw, bw, 3) * 255 + 0.5).astype(np.uint8), "RGB")
        box = c["box"]
        if bw != box:
            disc_img = disc_img.resize((box, box), Image.BICUBIC)
        # ---- Painting, back to front. Things with z < 0 are behind the Sun, z >= 0 in front of it.
        # The Earth's glow and beams are light: they add to whatever is behind them. The Moon
        # goes behind or in front of the Earth. Only the Earth has beams; the other planets just
        # pick up a hint of their colour when they are near.
        frame = c["stars"].copy()                             # stars and the far half of every orbit
        self.draw_sky_fx(frame, t, width, height, (sun_cx, sun_cy))
        earth_pos = (int(round(ex - box / 2.0)), int(round(ey - box / 2.0)))

        def paint_earth():
            if moon[0] < ez:
                paste_sky([moon])
            behind = frame.crop((soft_x0, soft_y0, soft_x0 + region_w, soft_y0 + region_h))
            frame.paste(ImageChops.add(behind, soft_img, 1.0, -10), (soft_x0, soft_y0))
            frame.paste(disc_img, earth_pos, c["cover_img"])
            if moon[0] >= ez:
                paste_sky([moon])
            self.draw_earth_notes(frame, c, t, ex, ey, levels, vol)          # white notes riding the beams

        def paint(items):
            for item in sorted(items, key=lambda i: i[0]):
                if item[1] == "earth":
                    paint_earth()
                else:
                    paste_sky([item])

        paint([b for b in bodies if b[0] < 0])
        self.paint_sun(frame, c, t)
        frame.paste(Image.new("RGB", (width, height), c["ring_col"]), (0, 0), c["ring_front"])   # near half of the orbits
        paint([b for b in bodies if b[0] >= 0])

        self.show_pil_frame(frame)

    def draw_equalizer(self):
        """Draw the equalizer as translucent glass bars standing on a glossy floor.

        Each bar is a see-through glass tube (bright edges, reflections, a glow at its
        base) whose colour is part of the cycling RGB rainbow, with a glass cap that
        floats at the recent peak and falls back slowly, and a mirrored reflection
        in the floor. Composed in PIL because the Tk canvas can't draw translucency.
        """
        canvas = self.viz_canvas
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        # Bars follow the real music: bass on the left, treble on the right, each bar the
        # strength of its own tone, all scaled by how loud the song is right now. Slowly
        # falling peak markers sit on top.
        num_bars = EQ_BAR_COUNT
        levels, vol = self.viz_levels(num_bars, "equalizer", idle=0.02)
        self.viz_data = np.clip(levels ** 1.4 * (0.45 + 0.55 * vol), 0.0, 1.0)
        peaks = getattr(self, "eq_peaks", None)
        if peaks is None or len(peaks) != num_bars:
            peaks = np.zeros(num_bars)
        self.eq_peaks = peaks = np.maximum(self.viz_data, peaks - 0.012)

        if getattr(self, "_eq_bg_size", None) != (width, height):
            self._eq_bg = make_glass_stage_background(width, height)
            self._eq_bg_size = (width, height)
            self._eq_templates = {}  # bar images depend on the canvas size
        frame = self._eq_bg.copy()

        floor = int(height * EQ_FLOOR)
        max_bar = floor * 0.95
        slot = width / num_bars
        gap = max(2, int(slot * 0.12))
        hue_shift = self.rgb_hue_shift()

        for i in range(num_bars):
            x1 = int(i * slot + gap / 2)
            x2 = int((i + 1) * slot - gap / 2)
            bw = x2 - x1
            if bw < 2:
                continue
            bar_h = int(self.viz_data[i] * max_bar)
            cap_y = floor - int(peaks[i] * max_bar)  # top edge of the floating peak cap

            hue_bucket = int(((i / num_bars) * 360.0 + hue_shift) % 360.0 // EQ_HUE_STEP)
            key = (bw, floor, hue_bucket)
            template = self._eq_templates.get(key)
            if template is None:
                color = colorsys.hsv_to_rgb((hue_bucket + 0.5) * EQ_HUE_STEP / 360.0, 1.0, 1.0)
                template = self._eq_templates[key] = make_glass_bar_template(bw, floor, color)
            tmpl_rgb, tmpl_alpha = template

            if bar_h >= 3:
                box = (0, floor - bar_h, bw, floor)
                frame.paste(tmpl_rgb.crop(box), (x1, floor - bar_h), tmpl_alpha.crop(box))
                # bright rim along the top of the glass
                frame.paste(Image.new("RGB", (bw, 2), (255, 255, 255)), (x1, floor - bar_h),
                            Image.new("L", (bw, 2), 200))

            # the peak cap: a small glass block hovering above the bar
            if cap_y < floor - bar_h - 6:
                cap_box = (0, floor - 8, bw, floor)  # the base of the tube makes a nicely glowing block
                frame.paste(tmpl_rgb.crop(cap_box), (x1, cap_y - 8), tmpl_alpha.crop(cap_box).point(lambda a: min(255, int(a * 1.3))))

        # Mirror image of the bars in the glossy floor, fading out with depth
        refl_h = min(height - floor - 1, int(floor * 0.35))
        if refl_h > 2:
            mirror = frame.crop((0, floor - refl_h, width, floor)).transpose(Image.FLIP_TOP_BOTTOM)
            fade = np.linspace(0.38, 0.0, refl_h, dtype=np.float32)[:, None] * np.ones((1, width), dtype=np.float32)
            frame.paste(mirror, (0, floor + 1), Image.fromarray((fade * 255).astype(np.uint8)))

        self.show_pil_frame(frame)

    def draw_matrix(self):
        """Draw Matrix-style digital rain"""
        self.viz_canvas.delete("all")
        width = self.viz_canvas.winfo_width()
        height = self.viz_canvas.winfo_height()

        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        # (Re)build the columns when the canvas size changes
        if getattr(self, "matrix_size", None) != (width, height):
            self.matrix_size = (width, height)
            count = max(1, width // MATRIX_FONT_SIZE)
            rows = height // MATRIX_FONT_SIZE + 1
            self.matrix_columns = [MatrixColumn(rows) for _ in range(count)]

        font = ("Consolas", MATRIX_FONT_SIZE, "bold")
        for i, col in enumerate(self.matrix_columns):
            col.step()
            x = i * MATRIX_FONT_SIZE + MATRIX_FONT_SIZE // 2
            for offset in range(MATRIX_TRAIL_LENGTH):
                row = col.y - offset
                char = col.glyphs.get(row)
                if char is None:
                    continue
                color = MATRIX_HEAD_COLOR if offset == 0 else matrix_trail_color(offset)
                self.viz_canvas.create_text(
                    x, row * MATRIX_FONT_SIZE, text=char, fill=color, font=font, anchor="n"
                )

    def rgb_hue_shift(self):
        """Current rotation of the shared RGB rainbow, in degrees (a full cycle every ~12 s)"""
        return (time.time() * 30.0) % 360.0

    def rgb_color(self, position, level=1.0):
        """Colour for a point at `position` (0..1) along a visualization, taken from the
        cycling RGB rainbow; louder `level` (0..1) is brighter"""
        hue = (position * 360.0 + self.rgb_hue_shift()) % 360.0
        return self.hsv_to_rgb(hue, 1.0, 0.55 + 0.45 * min(1.0, max(0.0, float(level))))

    def hsv_to_rgb(self, h, s, v):
        """Convert HSV color to RGB hex string"""
        h = h / 360.0
        i = int(h * 6.0)
        f = (h * 6.0) - i
        p = v * (1.0 - s)
        q = v * (1.0 - s * f)
        t = v * (1.0 - s * (1.0 - f))
        i = i % 6

        if i == 0:
            r, g, b = v, t, p
        elif i == 1:
            r, g, b = q, v, p
        elif i == 2:
            r, g, b = p, v, t
        elif i == 3:
            r, g, b = p, q, v
        elif i == 4:
            r, g, b = t, p, v
        else:
            r, g, b = v, p, q

        r = int(r * 255)
        g = int(g * 255)
        b = int(b * 255)

        return f"#{r:02x}{g:02x}{b:02x}"

    def draw_idle(self):
        self.viz_canvas.delete("all")
        width = self.viz_canvas.winfo_width()
        height = self.viz_canvas.winfo_height()

        if width <= 1:
            width = 960
        if height <= 1:
            height = 280

        # Draw idle state
        center_y = height / 2
        #self.viz_canvas.create_line(
            #0, center_y, width, center_y,
            #fill="#333333",
            #width=2
        #)

        self.viz_canvas.create_text(
            width / 2, center_y,
            text=("Press Play to start music" if self._load is None else
                  "Preparing the track..." if self._load.starting else "Analysing the track..."),
            fill="#666666",
            font=("Arial", 14)
        )

    def save_playlist_to_file(self):
        """Save current playlist to JSON file"""
        LOG.debug(f"Saving {len(self.playlist)} tracks to {self.playlist_file}")
        try:
            with open(self.playlist_file, 'w') as f:
                json.dump(self.playlist, f, indent=2)
            self.show_status(f"✓ Playlist saved ({len(self.playlist)} tracks)")
        except Exception as e:
            error_msg = f"Error saving playlist: {str(e)}"
            LOG.error(error_msg, exc_info=True)
            self.show_status(f"✗ {error_msg}", duration=5000, status_type="error")

    def load_playlist_from_file(self):
        """Load playlist from JSON file"""
        LOG.debug(f"Loading playlist from {self.playlist_file}")
        try:
            if os.path.exists(self.playlist_file):
                with open(self.playlist_file, 'r') as f:
                    loaded_playlist = json.load(f)

                # Verify files still exist, normalizing legacy mixed-slash entries
                valid_files = [os.path.normpath(f) for f in loaded_playlist if os.path.exists(f)]

                if valid_files:
                    self.playlist = valid_files
                    self.update_playlist_display()
                    self.show_status(f"✓ Loaded {len(valid_files)} tracks from saved playlist")
                else:
                    self.show_status("⚠ No valid files found in saved playlist", status_type="warning")
            else:
                self.show_status("ℹ No saved playlist found")
        except Exception as e:
            error_msg = f"Error loading playlist: {str(e)}"
            LOG.error(error_msg, exc_info=True)
            self.show_status(f"✗ {error_msg}", duration=5000, status_type="error")

    def clear_saved_playlist(self):
        """Clear the saved playlist file"""
        try:
            if os.path.exists(self.playlist_file):
                os.remove(self.playlist_file)
                self.show_status("✓ Saved playlist file deleted")
            else:
                self.show_status("ℹ No saved playlist file to clear")
        except Exception as e:
            error_msg = f"Error clearing saved playlist: {str(e)}"
            LOG.error(error_msg, exc_info=True)
            self.show_status(f"✗ {error_msg}", duration=5000, status_type="error")

    def save_settings(self):
        """Save settings to JSON file"""
        LOG.debug(f"Saving settings to {self.settings_file}")
        try:
            settings = {
                "visualization_mode": self.visualization_mode,
                "auto_advance": self.auto_advance,
                "auto_load_playlist": self.auto_load_playlist,
                "check_updates_on_startup": self.check_updates_on_startup,
                "volume": self.volume,
                "appearance_mode": self.appearance_mode_setting,
                "config_dir": self.config_dir,
                "shuffle_enabled": self.shuffle_enabled,
                "repeat_enabled": self.repeat_enabled,
                "startup_window_state": self.startup_window_state,
                "extractor_output_dir": self.extractor_output_dir,
                "extractor_format": self.extractor_format,
                "extractor_quality": self.extractor_quality,
                "converter_output_dir": self.converter_output_dir,
                "converter_source": self.converter_source,
                "converter_format": self.converter_format,
                "converter_quality": self.converter_quality,
                "converter_same_folder": self.converter_same_folder,
                "converter_recursive": self.converter_recursive,
                "downloader_output_dir": self.downloader_output_dir,
                "downloader_mode": self.downloader_mode,
                "downloader_video_quality": self.downloader_video_quality,
                "downloader_audio_format": self.downloader_audio_format,
                "downloader_audio_quality": self.downloader_audio_quality
            }
            with open(self.settings_file, 'w') as f:
                json.dump(settings, f, indent=2)
        except Exception as e:
            error_msg = f"Error saving settings: {str(e)}"
            LOG.error(error_msg, exc_info=True)
            self.show_status(f"✗ {error_msg}", duration=5000, status_type="error")

    def load_settings(self):
        """Load settings from JSON file"""
        # Set defaults
        self.visualization_mode = "waveform"
        self.auto_advance = True
        self.auto_load_playlist = True
        self.check_updates_on_startup = False
        self.volume = 0.7
        self.appearance_mode_setting = "Dark"
        self.shuffle_enabled = False
        self.repeat_enabled = False
        self.startup_window_state = "Normal"
        self.extractor_output_dir = ""          # "" = the Audio Extractor's own downloads folder
        self.extractor_format = audio_extractor.DEFAULT_FORMAT
        self.extractor_quality = audio_extractor.DEFAULT_QUALITY
        self.converter_output_dir = ""          # "" = the Audio File Converter's own "converted" folder
        self.converter_source = audio_converter.DEFAULT_SOURCE
        self.converter_format = audio_extractor.DEFAULT_FORMAT
        self.converter_quality = audio_extractor.DEFAULT_QUALITY
        self.converter_same_folder = False
        self.converter_recursive = True
        self.downloader_output_dir = ""         # "" = the Media Downloader's own "downloads" folder
        self.downloader_mode = media_downloader.MODE_VIDEO
        self.downloader_video_quality = media_downloader.DEFAULT_VIDEO_QUALITY
        self.downloader_audio_format = audio_extractor.DEFAULT_FORMAT
        self.downloader_audio_quality = audio_extractor.DEFAULT_QUALITY

        try:
            # First check if settings file exists in app directory
            temp_settings_file = os.path.join(self.app_dir, "settings.json")

            if os.path.exists(temp_settings_file):
                with open(temp_settings_file, 'r') as f:
                    settings = json.load(f)

                self.visualization_mode = settings.get("visualization_mode", "waveform")
                if self.visualization_mode == "circle":  # this mode used to be called "circle"
                    self.visualization_mode = "earth"
                self.auto_advance = settings.get("auto_advance", True)
                self.auto_load_playlist = settings.get("auto_load_playlist", True)
                self.check_updates_on_startup = bool(settings.get("check_updates_on_startup", False))
                self.volume = settings.get("volume", 0.7)
                self.appearance_mode_setting = settings.get("appearance_mode", "Dark")
                self.shuffle_enabled = settings.get("shuffle_enabled", False)
                self.repeat_enabled = settings.get("repeat_enabled", False)
                self.startup_window_state = settings.get("startup_window_state", "Normal")
                if self.startup_window_state not in STARTUP_WINDOW_STATES:
                    self.startup_window_state = "Normal"
                self.extractor_output_dir = settings.get("extractor_output_dir", "") or ""
                self.extractor_format = settings.get("extractor_format", audio_extractor.DEFAULT_FORMAT)
                self.extractor_quality = settings.get("extractor_quality", audio_extractor.DEFAULT_QUALITY)
                self.converter_output_dir = settings.get("converter_output_dir", "") or ""
                self.converter_source = settings.get("converter_source", audio_converter.DEFAULT_SOURCE)
                self.converter_format = settings.get("converter_format", audio_extractor.DEFAULT_FORMAT)
                self.converter_quality = settings.get("converter_quality", audio_extractor.DEFAULT_QUALITY)
                self.converter_same_folder = bool(settings.get("converter_same_folder", False))
                self.converter_recursive = bool(settings.get("converter_recursive", True))
                self.downloader_output_dir = settings.get("downloader_output_dir", "") or ""
                self.downloader_mode = settings.get("downloader_mode", self.downloader_mode)
                self.downloader_video_quality = settings.get("downloader_video_quality", self.downloader_video_quality)
                self.downloader_audio_format = settings.get("downloader_audio_format", self.downloader_audio_format)
                self.downloader_audio_quality = settings.get("downloader_audio_quality", self.downloader_audio_quality)

                # Update config directory if specified
                saved_config_dir = settings.get("config_dir")
                if saved_config_dir and os.path.exists(saved_config_dir):
                    self.config_dir = saved_config_dir
                    self.playlist_file = os.path.join(self.config_dir, "playlist.json")
                    self.settings_file = os.path.join(self.config_dir, "settings.json")

                # Apply appearance mode
                ctk.set_appearance_mode(self.appearance_mode_setting)

        except Exception as e:
            error_msg = f"Error loading settings: {str(e)}"
            LOG.error(error_msg, exc_info=True)
            # Don't show error on startup, just use defaults
            ctk.set_appearance_mode(self.appearance_mode_setting)

    def get_gradient_color(self, intensity):
        """Generate color based on intensity (0-1)"""
        # Blue to cyan to white gradient
        intensity = min(1.0, max(0.0, intensity))

        if intensity < 0.5:
            r = int(30 + intensity * 2 * 100)
            g = int(100 + intensity * 2 * 155)
            b = 255
        else:
            r = int(130 + (intensity - 0.5) * 2 * 125)
            g = 255
            b = 255

        return f"#{r:02x}{g:02x}{b:02x}"


def main():
    # Nothing of the app opens until the license has been accepted (asked until it is, then never again)
    if not license_agreement.check_and_show_license_acceptance(APP_DIRECTORY, APP_VERSION):
        if SINGLE_INSTANCE:
            SINGLE_INSTANCE.stop()
        return
    app = MusicPlayer()
    app.mainloop()


if __name__ == "__main__":
    main()
