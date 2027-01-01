"""
The license agreement, shown before Sonara is used for the first time

Accepting is remembered in settings\\license_acceptance.ini in Sonara's folder. Declining, or closing the window,
means Sonara does not start. The window is plain tkinter, so that it is gone before the CustomTkinter app is made.
"""

import ctypes
import gc
import logging
import os
import sys
import tkinter as tk
import webbrowser
from configparser import ConfigParser, Error as ConfigError
from datetime import date
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

LOG = logging.getLogger("music_player")

LICENSE_URL = "https://github.com/marian-platonov/Sonara/blob/main/LICENSE"

BACKGROUND, TEXT_BACKGROUND, TEXT, TITLE = "#1c1c1c", "#141414", "silver", "#5aa9e6"
ACCEPT, DECLINE = "#2e7d32", "#c62828"              # the two buttons: green and red
THUMB, THUMB_ACTIVE = "#4a4a4a", "#6a6a6a"          # the scrollbar's handle


def acceptance_file(app_dir):
    return os.path.join(app_dir, "settings", "license_acceptance.ini")


def is_accepted(path):
    config = ConfigParser()
    try:
        config.read(path, encoding="utf-8")
    except (ConfigError, UnicodeDecodeError, OSError):
        return False        # a damaged file: ask again
    return config.get("acceptance", "accepted", fallback="false").strip().lower() == "true"


def save_acceptance(path, version):
    config = ConfigParser()
    config["acceptance"] = {"accepted": "true", "accepted_date": str(date.today()), "version": version}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            config.write(file)
    except OSError:
        # e.g. a folder that can't be written to: Sonara runs, and asks again next time
        LOG.warning(f"Could not save the license acceptance to {path}", exc_info=True)


def license_text(app_dir):
    """What the window shows: an introduction, Sonara's license file and a note about the bundled components"""
    own = f"Sonara is released under the MIT License:\n{LICENSE_URL}"
    for name in ("LICENSE.txt", "LICENSE"):         # LICENSE.txt in the app, LICENSE in the source repository
        try:
            with open(os.path.join(app_dir, name), encoding="utf-8-sig") as file:
                # the file's lines are hard-wrapped: join them, so the text follows the window's width
                own = "\n\n".join(" ".join(part.split()) for part in file.read().split("\n\n"))
            break
        except (OSError, UnicodeDecodeError):
            continue
    return ("By clicking 'I Accept' you agree to the license below. Please read it before you continue.\n\n"
            "If you do not agree, click 'I Decline'. Sonara will close, and you should delete it from your computer.\n\n"
            f"{own}\n\n"
            "Third-party software\n\n"
            "Sonara includes open-source components that come with their own licenses, among them CustomTkinter, "
            "pygame-ce, PyAV with FFmpeg, mutagen and yt-dlp.")


def rounded_image(root, size, radius, colour, background, inset=0):
    """A smooth rounded rectangle as a Tk picture: drawn 4x larger, then scaled down"""
    width, height = size
    large = Image.new("RGB", (width * 4, height * 4), background)
    ImageDraw.Draw(large).rounded_rectangle(
        (inset * 4, 0, (width - inset) * 4 - 1, height * 4 - 1), radius * 4, fill=colour)
    return ImageTk.PhotoImage(large.resize(size, Image.LANCZOS), master=root)


def dark_scrollbar(root, parent, zoom, pictures):
    """A slim scrollbar with a rounded handle, in the window's colours.

    (Windows' own tk.Scrollbar ignores colours and stays white.) The handle's pictures are added to `pictures`,
    which must live as long as the window."""
    style = ttk.Style(root)
    style.theme_use("clam")     # the built-in theme whose colours can be changed
    width, inset = int(12 * zoom), int(2 * zoom)
    radius = (width - 2 * inset) // 2
    handle, active = (rounded_image(root, (width, width * 3), radius, colour, TEXT_BACKGROUND, inset)
                      for colour in (THUMB, THUMB_ACTIVE))
    pictures += [handle, active]
    # the ends of the picture keep their shape, the middle stretches to the handle's length
    style.element_create("Sonara.thumb", "image", handle, ("pressed", active), ("active", active),
                         border=(0, radius), sticky="ns")
    name = "Sonara.Vertical.TScrollbar"
    style.layout(name, [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Sonara.thumb", {"expand": "1", "sticky": "nswe"})]})])       # no arrow buttons
    style.configure(name, borderwidth=0, troughcolor=TEXT_BACKGROUND, background=TEXT_BACKGROUND,
                    bordercolor=TEXT_BACKGROUND, lightcolor=TEXT_BACKGROUND, darkcolor=TEXT_BACKGROUND)
    return ttk.Scrollbar(parent, orient="vertical", style=name)


def rounded_button(parent, zoom, pictures, caption, command, colour, darker):
    """A button with rounded corners: a plain tk.Button showing the caption on a rounded picture"""
    size, radius = (int(170 * zoom), int(40 * zoom)), int(12 * zoom)
    normal, hover = (rounded_image(parent, size, radius, shade, BACKGROUND) for shade in (colour, darker))
    pictures += [normal, hover]
    button = tk.Button(parent, text=caption, command=command, image=normal, compound="center", fg="white",
                       bg=BACKGROUND, activebackground=BACKGROUND, activeforeground="white", relief="flat",
                       bd=0, highlightthickness=0, cursor="hand2", font=("Segoe UI", 11, "bold"))
    button.bind("<Enter>", lambda event: button.configure(image=hover))
    button.bind("<Leave>", lambda event: button.configure(image=normal))
    return button


def ask(app_dir):
    """Show the window and wait. True only if 'I Accept' was clicked"""
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)      # what CustomTkinter does: sharp text when zoomed
        except (AttributeError, OSError):
            pass
    accepted = []
    root = tk.Tk()
    root.title("Sonara - License Agreement")
    root.configure(bg=BACKGROUND)
    try:
        root.iconbitmap(os.path.join(app_dir, "images", "wave.ico"))
    except tk.TclError:
        LOG.warning("License window: icon not loaded", exc_info=True)

    # Sizes are for 100% zoom; they grow with Windows' display scaling, but never past the screen
    zoom = max(1.0, root.winfo_fpixels("1i") / 96)
    screen_width, screen_height = root.winfo_screenwidth(), root.winfo_screenheight()
    width, height = min(int(700 * zoom), screen_width - 40), min(int(640 * zoom), screen_height - 80)
    root.geometry(f"{width}x{height}+{max(0, (screen_width - width) // 2)}+{max(0, (screen_height - height) // 2 - 20)}")
    root.minsize(min(width, int(420 * zoom)), min(height, int(320 * zoom)))

    def answer(yes):
        if yes:
            accepted.append(True)
        root.quit()

    # The buttons and link are packed first, from the bottom, so a short window never cuts them off
    buttons = tk.Frame(root, bg=BACKGROUND)
    buttons.pack(side="bottom", pady=(0, 14))
    pictures = []       # Tk pictures of the rounded shapes
    for column, (caption, yes, colour, darker) in enumerate(
            (("I Accept", True, ACCEPT, "#1b5e20"), ("I Decline", False, DECLINE, "#8e1c1c"))):
        rounded_button(buttons, zoom, pictures, caption, lambda yes=yes: answer(yes), colour, darker
                       ).grid(row=0, column=column, padx=12)
    link = tk.Label(root, text="View Full License Agreement \u2192", fg=TITLE, bg=BACKGROUND, cursor="hand2",
                    font=("Segoe UI", 10, "underline"))
    link.pack(side="bottom", pady=(0, 8))
    link.bind("<Button-1>", lambda event: webbrowser.open_new(LICENSE_URL))

    tk.Label(root, text="Sonara", font=("Segoe UI", 22, "bold"), fg=TITLE, bg=BACKGROUND).pack(pady=(12, 0))
    tk.Label(root, text="License Agreement", font=("Segoe UI", 13), fg=TEXT, bg=BACKGROUND).pack(pady=(0, 8))

    frame = tk.Frame(root, bg=TEXT_BACKGROUND)
    frame.pack(fill="both", expand=True, padx=20, pady=(0, 10))
    scrollbar = dark_scrollbar(root, frame, zoom, pictures)
    scrollbar.pack(side="right", fill="y")
    text = tk.Text(frame, font=("Segoe UI", 11), fg=TEXT, bg=TEXT_BACKGROUND, wrap="word", bd=0, padx=12, pady=10,
                   yscrollcommand=scrollbar.set)
    text.pack(fill="both", expand=True)
    scrollbar.config(command=text.yview)
    text.insert("1.0", license_text(app_dir))
    text.configure(state="disabled")

    root.protocol("WM_DELETE_WINDOW", lambda: answer(False))
    root.lift()
    root.focus_force()
    root.mainloop()             # until one of the buttons (or the close button) calls quit
    root.destroy()
    pictures.clear()
    gc.collect()        # free the window's objects here, not later on one of the app's background threads
    return bool(accepted)


def check_and_show_license_acceptance(app_dir, version):
    """True if Sonara may start: the license was accepted earlier, or is accepted now"""
    path = acceptance_file(app_dir)
    if is_accepted(path):
        return True
    LOG.info("Showing the license agreement")
    if not ask(app_dir):
        LOG.info("License agreement declined - Sonara is closing")
        return False
    save_acceptance(path, version)
    LOG.info("License agreement accepted")
    return True
