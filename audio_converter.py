"""
Audio File Converter tool for Sonara.

Converts audio files (or every audio file of a folder) from one format to another: the user
picks the original format, the format to convert to and where the results go. It reuses the
engine (ExtractJob, convert_audio, FORMATS) and the table/queue user interface of the Audio
Extractor, so both tools look and behave alike.
"""

import os
import re
import traceback
from datetime import datetime

import customtkinter as ctk
from tkinter import filedialog

import audio_extractor as ae
from audio_extractor import (FORMATS, QUALITIES, DEFAULT_FORMAT, DEFAULT_QUALITY, LOG, ExtractError, ExtractCancelled,
                             QUEUED, CONVERTING, DONE, WARNING, ERROR, CANCELLED, SKIPPED)

# ----------------------------------------------------------------------------------------
# Formats
# ----------------------------------------------------------------------------------------
ALL_FORMATS = "All audio formats"
# original format -> file extensions that belong to it
SOURCE_FORMATS = {
    ALL_FORMATS: None,
    "MP3": (".mp3",),
    "WAV": (".wav", ".wave"),
    "FLAC": (".flac",),
    "M4A / AAC": (".m4a", ".aac"),
    "OGG (Vorbis)": (".ogg", ".oga"),
    "OPUS": (".opus",),
    "WMA": (".wma",),
    "AIFF": (".aiff", ".aif", ".aifc"),
}
ALL_EXTENSIONS = tuple(ext for exts in SOURCE_FORMATS.values() if exts for ext in exts)
DEFAULT_SOURCE = ALL_FORMATS
LOSSY_EXTENSIONS = {".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wma"}


def extensions_for(source_label):
    return SOURCE_FORMATS.get(source_label) or ALL_EXTENSIONS


def default_output_dir(app_dir):
    """The converter's own folder, used until the user picks another one"""
    return os.path.join(app_dir, "converted")


def find_audio_files(folder, extensions, recursive=True):
    """Audio files of `folder` (and its subfolders) with one of `extensions`, in a natural order"""
    found = []
    if recursive:
        for root, dirs, files in os.walk(folder):
            dirs.sort(key=str.lower)
            found.extend(os.path.join(root, f) for f in files if f.lower().endswith(extensions))
    else:
        found = [os.path.join(folder, f) for f in os.listdir(folder)
                 if f.lower().endswith(extensions) and os.path.isfile(os.path.join(folder, f))]

    def natural(path):
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path)]
    return sorted(found, key=natural)


# ----------------------------------------------------------------------------------------
# Running a job
# ----------------------------------------------------------------------------------------
def run_convert_job(job, fmt_label, quality, out_dir, same_folder=False):
    """Convert one file completely. Never raises: the outcome is stored on the job."""
    spec = FORMATS[fmt_label]
    kbps = int(re.sub(r"\D", "", quality) or 192)
    job.format_label = fmt_label
    job.quality = quality if spec["lossy"] else ""
    job.started = datetime.now()
    job.progress = 0.0
    try:
        path = job.source
        if os.path.isdir(path):
            raise ExtractError("This is a folder. Use 'Add folder' to add the files inside it.")
        if not os.path.isfile(path):
            raise ExtractError("The file was not found. It may have been moved, renamed or deleted.")
        stem, ext = os.path.splitext(os.path.basename(path))
        job.title = stem
        if ext.lower() == "." + spec["ext"]:
            job.state = SKIPPED
            job.log("WARNING", f"Skipped: the file already is in {fmt_label} format. Pick a different target format "
                               f"if you want to convert it.")
            return

        dest_dir = os.path.dirname(os.path.abspath(path)) if same_folder else out_dir
        os.makedirs(dest_dir, exist_ok=True)
        if not os.access(dest_dir, os.W_OK):
            raise ExtractError(f"The output folder is not writable: {dest_dir}")
        dest = ae.unique_path(dest_dir, ae.clean_filename(stem), spec["ext"])
        if os.path.basename(dest) != f"{ae.clean_filename(stem)}.{spec['ext']}":
            job.log("WARNING", f"A file named '{ae.clean_filename(stem)}.{spec['ext']}' already exists, so this one was "
                               f"saved as '{os.path.basename(dest)}'.")
        if ext.lower() in LOSSY_EXTENSIONS and not spec["lossy"]:
            job.log("INFO", f"The original is lossy ({ext.lstrip('.').upper()}): converting it to {fmt_label} gives a "
                            f"bigger file but does not bring back the quality that was already lost.")

        job.state = CONVERTING
        job.log("INFO", f"Converting {ext.lstrip('.').upper() or 'the file'} to {fmt_label}"
                        + (f" at {kbps} kbps" if spec["lossy"] else "") + "...")
        ae.convert_audio(job, path, dest, spec, kbps)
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
        job.progress = 1.0 if job.state in (DONE, WARNING) else job.progress
        job.finished = datetime.now()


# ----------------------------------------------------------------------------------------
# User interface
# ----------------------------------------------------------------------------------------
class AudioConverterPanel(ae.AudioExtractorPanel):
    """The Audio File Converter tool: add files or a folder, pick the original and the target format."""

    COLUMNS = (("num", "#", 40, "center"), ("source", "File", 290, "w"), ("status", "Status", 135, "w"),
               ("output", "Converted file", 270, "w"), ("details", "Details", 85, "center"))
    START_ICON = "convert"
    START_TEXT, START_TIP = " Convert", "Convert every waiting file in the list to the chosen format"
    STOP_TIP = "Stop the conversion that is running"
    OPEN_TIP = "Open the folder where the converted files are saved"
    BUSY_TEXT = "A conversion is already running; new files are picked up automatically"
    EMPTY_TEXT = "Add files or a folder to the list first"
    FINISHED = "Audio conversion finished"

    def __init__(self, master, app):
        # the variables the layout methods need, before the parent builds the layout
        self.source_var = ctk.StringVar(value=getattr(app, "converter_source", DEFAULT_SOURCE))
        if self.source_var.get() not in SOURCE_FORMATS:
            self.source_var.set(DEFAULT_SOURCE)
        self.same_var = ctk.BooleanVar(value=bool(getattr(app, "converter_same_folder", False)))
        self.recursive_var = ctk.BooleanVar(value=bool(getattr(app, "converter_recursive", True)))
        self._same_folder = False
        super().__init__(master, app)
        fmt = getattr(app, "converter_format", DEFAULT_FORMAT)
        quality = getattr(app, "converter_quality", DEFAULT_QUALITY)
        self.format_var.set(fmt if fmt in self.formats else self.formats[0])
        self.quality_var.set(quality if quality in QUALITIES else DEFAULT_QUALITY)
        self._on_format_change()
        self.refresh_output_label()

    # ---------------------------------------------------------------- layout
    def _build_input(self):
        box = ctk.CTkFrame(self)
        box.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(box, text="Audio files to convert:", font=ctk.CTkFont(size=12, weight="bold")
                     ).pack(anchor="w", padx=10, pady=(8, 2))
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(0, 8))
        self._button(row, " Add files...", "add_files", "Pick one or more audio files to convert",
                     width=140, command=self.browse_files).pack(side="left")
        self._button(row, " Add folder...", "add_folder",
                     "Add every audio file found in a folder (in the original format chosen below)",
                     width=140, command=self.browse_folder).pack(side="left", padx=8)
        ctk.CTkCheckBox(row, text="Include subfolders", variable=self.recursive_var, command=self._save_choice
                        ).pack(side="left", padx=(8, 0))
        self.hint_label = ctk.CTkLabel(row, text="", anchor="e", font=ctk.CTkFont(size=11))
        self.hint_label.pack(side="right", fill="x", expand=True, padx=(8, 0))

    def _build_options(self):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(row, text="Original format:").pack(side="left", padx=(2, 4))
        ctk.CTkOptionMenu(row, values=list(SOURCE_FORMATS), variable=self.source_var, width=150,
                          command=lambda _: self._on_source_change()).pack(side="left")
        ctk.CTkLabel(row, text="  ➜  ", font=ctk.CTkFont(size=16, weight="bold")).pack(side="left")
        ctk.CTkLabel(row, text="Convert to:").pack(side="left", padx=(0, 4))
        ctk.CTkOptionMenu(row, values=self.formats, variable=self.format_var, width=130,
                          command=lambda _: self._on_format_change(save=True)).pack(side="left")
        self.quality_label = ctk.CTkLabel(row, text="Quality:")
        self.quality_label.pack(side="left", padx=(14, 4))
        self.quality_menu = ctk.CTkOptionMenu(row, values=QUALITIES, variable=self.quality_var, width=110,
                                              command=lambda _: self._save_choice())
        self.quality_menu.pack(side="left")

        row2 = ctk.CTkFrame(self, fg_color="transparent")
        row2.pack(fill="x", pady=(0, 8))
        self._button(row2, " Open folder", "open_folder", self.OPEN_TIP, width=110,
                     command=self.open_output_folder).pack(side="right")
        self._button(row2, " Change folder...", "browse", "Choose the folder where the converted files are saved",
                     width=140, command=self.choose_output_folder).pack(side="right", padx=8)
        ctk.CTkCheckBox(row2, text="Save next to the original file", variable=self.same_var,
                        command=self._on_same_change).pack(side="left", padx=(2, 10))
        self.output_label = ctk.CTkLabel(row2, text="", anchor="w", font=ctk.CTkFont(size=11))
        self.output_label.pack(side="left", fill="x", expand=True)
        self._on_source_change(save=False)

    # ---------------------------------------------------------------- options
    def _on_source_change(self, save=True):
        label = self.source_var.get()
        self.hint_label.configure(text="Every audio format is accepted" if SOURCE_FORMATS[label] is None else
                                  f"Only {label} files ({', '.join(SOURCE_FORMATS[label])}) are added")
        if save:
            self._save_choice()

    def _on_same_change(self):
        self.refresh_output_label()
        self._save_choice()

    def _save_choice(self):
        a = self.app
        a.converter_source = self.source_var.get()
        a.converter_format = self.format_var.get()
        a.converter_quality = self.quality_var.get()
        a.converter_same_folder = bool(self.same_var.get())
        a.converter_recursive = bool(self.recursive_var.get())
        try:
            a.save_settings()
        except Exception:
            pass

    def output_dir(self):
        d = getattr(self.app, "converter_output_dir", "") or default_output_dir(self.app.app_dir)
        return os.path.normpath(d)

    def refresh_output_label(self):
        if self.same_var.get():
            self.output_label.configure(text="Each converted file is saved in the folder of its original")
            return
        d = self.output_dir()
        if len(d) > 60:
            d = d[:16] + " ... " + d[-38:]
        self.output_label.configure(text=f"Saved to: {d}")

    def choose_output_folder(self):
        d = self.output_dir()
        folder = filedialog.askdirectory(title="Folder for the converted files",
                                         initialdir=d if os.path.isdir(d) else self.app.app_dir)
        if not folder:
            return
        folder = os.path.normpath(folder)
        self.app.converter_output_dir = "" if folder == os.path.normpath(default_output_dir(self.app.app_dir)) else folder
        self.same_var.set(False)
        self.refresh_output_label()
        self._save_choice()
        self.notify(f"Converted files will be saved in {folder}")

    def open_output_folder(self):
        if self.same_var.get():
            job = next((j for j in self._selected_jobs() + self.jobs if j.outputs or os.path.isfile(j.source)), None)
            if job is None:
                self.notify("Add a file first: the converted files are saved next to the originals", level="warning")
                return
            ae.open_in_explorer(job.outputs[0] if job.outputs else job.source, select=True)
            return
        super().open_output_folder()

    # ---------------------------------------------------------------- adding
    def browse_files(self):
        label = self.source_var.get()
        exts = extensions_for(label)
        patterns = " ".join("*" + e for e in exts)
        types = [(f"{label} files" if SOURCE_FORMATS[label] else ALL_FORMATS, patterns)]
        if SOURCE_FORMATS[label]:
            types.append((ALL_FORMATS, " ".join("*" + e for e in ALL_EXTENSIONS)))
        types.append(("All files", "*.*"))
        files = filedialog.askopenfilenames(title="Select the audio files to convert", filetypes=types)
        if files:
            self.add_audio(list(files))

    def browse_folder(self):
        folder = filedialog.askdirectory(title="Select a folder with the audio files to convert")
        if not folder:
            return
        label = self.source_var.get()
        try:
            files = find_audio_files(os.path.normpath(folder), extensions_for(label), self.recursive_var.get())
        except OSError as e:
            self.notify(f"Cannot read the folder: {e}", level="error")
            return
        if not files:
            what = "audio" if SOURCE_FORMATS[label] is None else label
            where = "that folder or its subfolders" if self.recursive_var.get() else "that folder"
            self.notify(f"No {what} files found in {where}", level="warning")
            return
        self.add_audio(files)

    def add_audio(self, paths):
        """Add files to the list; those that are not in the chosen original format are skipped"""
        label = self.source_var.get()
        exts = extensions_for(label)
        wanted = [os.path.normpath(p) for p in paths if p.lower().endswith(exts)]
        wrong = len(paths) - len(wanted)
        added, dup = self._add_jobs(wanted)
        msg = f"Added {added} file(s) to the list"
        level = "info"
        if dup:
            msg += f", {dup} already in the list"
        if wrong:
            msg += f", {wrong} skipped (not {label})"
        if not added and (dup or wrong):
            level = "warning"
        self.notify(msg, level=level)
        self._update_summary()

    def add_sources(self, items):
        """(Used by the parent class) add by path, no filtering"""
        added, dup = self._add_jobs([os.path.normpath(i) for i in items])
        self._update_summary()
        return added

    def _add_jobs(self, paths):
        existing = {os.path.normcase(j.source) for j in self.jobs}
        added = dup = 0
        for src in paths:
            if os.path.normcase(src) in existing:
                dup += 1
                continue
            existing.add(os.path.normcase(src))
            job = ae.ExtractJob(src)
            job.kind = "File"
            self.jobs.append(job)
            self._insert_row(job)
            added += 1
        return added, dup

    # ---------------------------------------------------------------- running
    def start(self):
        if not self.running:
            target = FORMATS[self.format_var.get()]["ext"]
            if self.source_var.get() != ALL_FORMATS and ("." + target) in SOURCE_FORMATS[self.source_var.get()]:
                self.notify("The original and the target format are the same: pick a different 'Convert to' format",
                            level="warning")
                return
        self._same_folder = bool(self.same_var.get())
        super().start()

    def run_one(self, job, fmt, quality, out_dir):
        run_convert_job(job, fmt, quality, out_dir, same_folder=self._same_folder)
