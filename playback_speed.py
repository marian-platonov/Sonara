"""
Playback speed: a copy of a track's sound at another tempo, and the panel that chooses the speed

pygame's mixer has no speed control, so FFmpeg's "atempo" filter (through PyAV) writes a temporary WAV that is
faster or slower with the same pitch, and the mixer plays that. The player keeps counting in the seconds of the
original track: a position p there is at p / speed in the temporary file.
"""

import ctypes
import os
import sys
import wave
from ctypes import wintypes
from fractions import Fraction

import customtkinter as ctk

try:
    import av
    import av.filter
except ImportError:
    av = None

MIN_SPEED, MAX_SPEED, STEP = 0.25, 3.0, 0.05
PRESETS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0)
MAX_BYTES = 4_000_000_000       # a WAV file can't be larger than 4 GB


def clamp(speed):
    """The nearest step within the allowed range"""
    return round(min(max(round(float(speed) / STEP) * STEP, MIN_SPEED), MAX_SPEED), 2)


def label(speed):
    return "Normal" if speed == 1.0 else f"{speed:g}x"


def stretched_path(folder, source, speed):
    """Where the copy of `source` at `speed` is kept. Named by size and time, so it survives a rename"""
    stat = os.stat(source)
    return os.path.join(folder, f"{stat.st_size}_{stat.st_mtime_ns}_{int(round(speed * 100))}.wav")


def stretch(source, target, speed, check=lambda: None, progress=lambda done: None):
    """Write the sound of `source` to `target` (16-bit stereo WAV) at `speed`, without changing the pitch.

    `check` is called between packets and may raise to stop; `progress` gets 0..1"""
    # one atempo covers 0.5 to 2; outside that, two in a row also sound better
    factors = [speed] if 0.5 <= speed <= 2.0 else [speed ** 0.5] * 2
    os.makedirs(os.path.dirname(target), exist_ok=True)
    temp = target + ".part"
    out = None
    try:
        with av.open(source) as container:
            stream = container.streams.audio[0]
            total = container.duration / 1e6 if container.duration else 0.0
            resampler = entry = sink = None

            def drain():
                while True:
                    try:
                        frame = sink.pull()
                    except (av.error.BlockingIOError, av.error.EOFError):
                        return
                    out.writeframes(frame.to_ndarray().tobytes())

            for packet in container.demux(stream):
                check()
                if total and packet.pts is not None:
                    progress(min(1.0, max(0.0, float(packet.pts * packet.time_base) / total)))
                try:
                    frames = packet.decode()
                except av.error.InvalidDataError:
                    continue                            # a corrupt packet: skip it
                for frame in frames:
                    if entry is None:
                        rate = frame.sample_rate
                        if total / speed * rate * 4 > MAX_BYTES:    # 4 bytes for each stereo 16-bit sample
                            raise RuntimeError(f"the file is too long to play at {speed:g}x, choose a faster speed")
                        resampler = av.AudioResampler(format="s16", layout="stereo", rate=rate)
                        graph = av.filter.Graph()
                        entry = node = graph.add_abuffer(sample_rate=rate, format="s16", layout="stereo",
                                                         time_base=Fraction(1, rate))
                        for factor in factors:
                            following = graph.add("atempo", f"{factor:.6f}")
                            node.link_to(following)
                            node = following
                        shape = graph.add("aformat", "sample_fmts=s16:channel_layouts=stereo")
                        node.link_to(shape)
                        sink = graph.add("abuffersink")
                        shape.link_to(sink)
                        graph.configure()
                        out = wave.open(temp, "wb")
                        out.setnchannels(2)
                        out.setsampwidth(2)
                        out.setframerate(rate)
                    for piece in resampler.resample(frame):
                        entry.push(piece)
                        drain()
            if entry is None:
                raise RuntimeError("No playable audio found in this file")
            for piece in resampler.resample(None):      # what the resampler and the filters still hold
                entry.push(piece)
            entry.push(None)
            drain()
            out.close()
            out = None
        os.replace(temp, target)
    finally:
        if out is not None:
            out.close()
        if os.path.exists(temp):
            os.remove(temp)


class SpeedPanel(ctk.CTkFrame):
    """The floating card: the speed in large figures, - slider +, and buttons for the usual speeds.

    `choose(speed)` is called when a speed is picked; dragging and repeated -/+ clicks settle first"""

    CARD = ("#f4f5f7", "#232628")
    BORDER = ("#c9ced3", "#4a5053")
    PILL = ("#e2e8ef", "#353a3d")
    PILL_HOVER = ("#d2dae4", "#454b4f")
    TEXT = ("#1a1a1a", "#ffffff")
    MUTED = ("#5c6670", "#9aa7b2")
    CHOSEN = ("#1f6aa5", "#1f6aa5")
    RADIUS = 14

    def clip_corners(self):
        """Cut the card's window to its rounded shape, so whatever it lies over shows in the corners.

        Without this the corners are small squares in the window's colour."""
        if sys.platform != "win32" or not self.winfo_exists():
            return
        gdi32, user32 = ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")
        gdi32.CreateRoundRectRgn.restype = wintypes.HRGN
        user32.SetWindowRgn.argtypes = (wintypes.HWND, wintypes.HRGN, wintypes.BOOL)
        diameter = int(2 * self._apply_widget_scaling(self.RADIUS))
        region = gdi32.CreateRoundRectRgn(0, 0, self.winfo_width() + 1, self.winfo_height() + 1, diameter, diameter)
        user32.SetWindowRgn(self.winfo_id(), region, True)      # Windows owns the region from here on

    def __init__(self, master, speed, choose, close):
        super().__init__(master, fg_color=self.CARD, border_color=self.BORDER, border_width=1,
                         corner_radius=self.RADIUS)
        self.bind("<Configure>", lambda event: self.after_idle(self.clip_corners), add="+")
        self.choose, self.value = choose, speed
        self._pending = None
        self._dragging = False

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(header, text="Playback speed", font=ctk.CTkFont(size=13, weight="bold")).pack(side="left")
        ctk.CTkButton(header, text="✕", width=26, height=26, corner_radius=13, fg_color="transparent",
                      hover_color=self.PILL, text_color=self.MUTED, command=close).pack(side="right")

        self.figure = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=24, weight="bold"))
        self.figure.pack(pady=(6, 4))

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=4)

        def round_button(text, step):
            return ctk.CTkButton(row, text=text, width=34, height=34, corner_radius=17, fg_color=self.PILL,
                                 hover_color=self.PILL_HOVER, text_color=self.TEXT,
                                 font=ctk.CTkFont(size=18, weight="bold"), command=lambda: self.nudge(step))

        round_button("−", -STEP).pack(side="left")
        round_button("+", STEP).pack(side="right")
        self.slider = ctk.CTkSlider(row, from_=MIN_SPEED, to=MAX_SPEED, width=220,
                                    number_of_steps=int(round((MAX_SPEED - MIN_SPEED) / STEP)),
                                    command=self.slid)
        self.slider.pack(side="left", fill="x", expand=True, padx=10)
        self.slider.bind("<ButtonPress-1>", self.press)
        self.slider.bind("<ButtonRelease-1>", self.release)

        pills = ctk.CTkFrame(self, fg_color="transparent")
        pills.pack(padx=11, pady=(8, 12))
        self.pills = {}
        for column, preset in enumerate(PRESETS):
            pill = ctk.CTkButton(pills, text=f"{preset:.2f}".rstrip("0").rstrip(".") + ("" if preset % 1 else ".0"),
                                 width=46, height=30, corner_radius=15, hover_color=self.PILL_HOVER,
                                 font=ctk.CTkFont(size=12, weight="bold"), command=lambda s=preset: self.pick(s))
            pill.grid(row=0, column=column, padx=3)
            self.pills[preset] = pill
        ctk.CTkLabel(pills, text="Normal", font=ctk.CTkFont(size=10), text_color=self.MUTED, height=14
                     ).grid(row=1, column=PRESETS.index(1.0))
        self.set_value(speed)

    def set_value(self, speed, move_slider=True):
        """Show `speed` (without choosing it)"""
        self.value = speed
        self.figure.configure(text=f"{speed:.2f}x")
        if move_slider:
            self.slider.set(speed)
        for preset, pill in self.pills.items():
            chosen = preset == speed
            pill.configure(fg_color=self.CHOSEN if chosen else self.PILL,
                           text_color=("#ffffff", "#ffffff") if chosen else self.TEXT)

    def pick(self, speed):
        self._cancel_pending()
        self.set_value(speed)
        self.choose(speed)

    def nudge(self, step):
        self.set_value(clamp(self.value + step))
        self._cancel_pending()
        self._pending = self.after(350, self._commit)

    def press(self, event=None):
        self._dragging = True

    def slid(self, value):
        self.set_value(clamp(value), move_slider=False)
        if not self._dragging:
            self._cancel_pending()
            self._pending = self.after(350, self._commit)

    def release(self, event=None):
        self._dragging = False
        self.pick(self.value)

    def _commit(self):
        self._pending = None
        self.choose(self.value)

    def _cancel_pending(self):
        if self._pending is not None:
            self.after_cancel(self._pending)
            self._pending = None

    def destroy(self):
        if self._pending is not None:       # closed before the clicks settled: still use them
            self._cancel_pending()
            self.choose(self.value)
        super().destroy()
