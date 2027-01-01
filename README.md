# Sonara

A Windows desktop music and video player with **10 live audio visualizations** that move with the song you are playing, plus three built-in tools: an **Audio Extractor** (save the audio of video files or web links such as YouTube), an **Audio File Converter** and a **Media Downloader** (save videos or music from web links to play without internet). Built with Python, CustomTkinter and Pygame.

![Sonara player with the Solar system visualization](documentation/images/player.png)

---

## Standalone version

A standalone Windows desktop tool with no Python installation required - just extract the ZIP and run `Sonara.exe`.

To play a song straight from Windows, right-click an audio file, choose **Open with** and pick `Sonara.exe` (the first time: **Choose another app**, **More apps**, **Look for another app on this PC**). The song is added to the playlist and plays right away.

### Download

Get Sonara from the [release notes of the latest version](https://github.com/marian-platonov/Sonara/releases/latest):

1. Open the [latest release](https://github.com/marian-platonov/Sonara/releases/latest). Earlier versions are on the [Releases page](https://github.com/marian-platonov/Sonara/releases).
2. Under **Assets**, download `Sonara_vX.Y.zip`. The **Source code** files listed there are not the app.
3. Extract the ZIP into a folder of your choice and run `Sonara.exe`. The first time, Sonara asks you to accept its [license](LICENSE).

From version 1.1, **Check for updates** on the About tab tells you when a newer version is published and downloads it for you.

---

## Features

### Player
- Play, pause, stop, previous, next, shuffle, repeat, volume and a seekable progress bar
- **Playback speed** from 0.25x to 3x for music and video, without changing the pitch (also in Full Screen)
- MP3, WAV, OGG, FLAC, AIFF, M4A and AAC (M4A / AAC are decoded with PyAV)
- **Video files** (MP4, MKV, AVI, MOV, WebM, WMV and more): add them to the playlist and watch them in the player, with Full Screen, seeking and all the usual controls (decoded with PyAV)
- **Copy image to clipboard** and **Save Image As...** in the right-click menu of the video / visualization (also in Full Screen): pause a video and take a still of the exact frame, as PNG, JPEG or BMP, or paste it into another program
- Playlist with search, multi-select (Ctrl+Click, Shift+Click, Ctrl+A), a right-click menu and [keyboard shortcuts](#keyboard-shortcuts)
- **Open with Sonara.exe**: choose Sonara in Windows' Open with menu and the song is added to the playlist and played right away. One window is kept: songs opened later go to the running Sonara
- **Rename a song** from the right-click menu: the file on disk and the playlist entry are renamed together, with a message box for any warning or error
- A song name or status message that is too long for the window scrolls by itself
- The playlist and settings are saved automatically
- Lyrics from `.lrc` files, or fetched from the internet
- **Track information** tab with the details of the playing track
- Dark, Light or System appearance

### Visualizations
Waveform, Amplitude, Spectrum, Bars, **Solar system**, Equalizer, Matrix, Bubbles, Space and Rain, with a Full Screen mode (a control bar that hides when the mouse stands still: seek, play / pause, volume) and an Enlarge / Restore size option, also in the right-click menu of the picture, together with **Copy image to clipboard** and **Save Image As...** (a still of the video or visualization, handy after pausing). The first five follow the real audio of the song.

The Solar system has a turning, fiery Sun with rays and solar flares, planets that start where they really are today, the Moon orbiting the Earth, and music beams and rising notes on the Earth.

### Tools
- **Audio Extractor** - saves the audio of video files, audio files or web links (yt-dlp) as MP3, M4A (AAC), OGG (Vorbis), OPUS, FLAC or WAV, with a status table and a details window for every item
- **Audio File Converter** - converts audio files, or a whole folder, from one format to another, saving the results in a folder of your choice or next to the originals
- **Media Downloader** - saves videos or music from web links (YouTube, other video platforms, web pages with a video and direct file links) to a folder of your choice, so you can play them without internet

### Help
The round **?** button (or **Alt+I**) opens the local documentation on the page that matches the current tab. The documentation covers every feature and has a troubleshooting page.

The **About** tab has **Check for updates**. Sonara can also check by itself when it starts: switch on **Check for updates on startup** in Settings (off by default).

### Keyboard shortcuts
The same list is shown at the bottom of the **Settings** tab.

| Shortcut | What it does | Where it works |
|---|---|---|
| Space | Play / Pause | Every tab, except while typing in a text box |
| Up / Down | Move the selection in the playlist | Player tab (also from the search box) |
| Enter | Play / Pause the selected song | Player tab (also from the search box) |
| Double-click | Play the song | Playlist |
| Ctrl+Click / Shift+Click | Add a song to the selection / select a range | Playlist |
| Ctrl+A | Select all songs | Player tab, except in a text box (there it selects the text) |
| Esc | Close the Playback speed panel if it is open, otherwise deselect the selected songs | Player tab, except while typing in a text box |
| Delete | Remove the selected songs from the playlist | Player tab, except while typing in a text box |
| Alt+R (or Alt+r) / Menu key | Open the playlist right-click menu | Playlist |
| Double-click / Right-click | Open Full Screen / show a menu: Full Screen, Enlarge, Restore original size, Copy image to clipboard, Save Image As... | Visualization or video area |
| Esc / Double-click | Leave Full Screen | Full Screen visualization or video |
| Space / Left / Right / Up / Down | Play / Pause, jump back or forward 5 seconds, volume up or down | Full Screen visualization or video |
| Move the mouse | Show the playback controls again (they hide after 3 seconds without movement) | Full Screen visualization or video |
| Alt+I (or Alt+i) | Open the documentation page for the tab you are on | Every tab, from anywhere in the window |

---

## Screenshots

### Settings and Track information

<table>
<tr>
<td width="50%"><b>Settings</b><br><img src="documentation/images/settings.png" alt="Settings tab" width="100%"></td>
<td width="50%"><b>Keyboard Shortcuts (bottom of Settings)</b><br><img src="documentation/images/settings_shortcuts.png" alt="Keyboard Shortcuts in the Settings tab" width="100%"></td>
</tr>
<tr>
<td width="50%"><b>Track information</b><br><img src="documentation/images/track_information.png" alt="Track information tab" width="100%"></td>
<td width="50%"><b>Playlist right-click menu</b><br><img src="documentation/images/playlist_menu.png" alt="Playlist right-click menu with Rename" width="100%"></td>
</tr>
</table>

### Full Screen, Enlarge and the visualization menu

<table>
<tr>
<td colspan="2"><b>Full Screen with the control bar</b> (hides after 3 seconds without mouse movement, returns when the mouse moves)<br><img src="documentation/images/fullscreen_controls.png" alt="Full Screen with the control bar" width="100%"></td>
</tr>
<tr>
<td width="50%"><b>Right-click on the visualization or video</b><br><img src="documentation/images/viz_menu.png" alt="Visualization right-click menu" width="100%"></td>
<td width="50%"><b>Right-click in Full Screen</b><br><img src="documentation/images/fullscreen_menu.png" alt="Full Screen right-click menu" width="100%"></td>
</tr>
<tr>
<td colspan="2" align="center"><b>Enlarge</b> (click <b>Restore size</b> to go back)<br><img src="documentation/images/viz_enlarged.png" alt="Enlarged visualization" width="50%"></td>
</tr>
</table>

### Tools

<table>
<tr>
<td width="50%"><b>Audio Extractor</b><br><img src="documentation/images/audio_extractor.png" alt="Audio Extractor" width="100%"></td>
<td width="50%"><b>Audio File Converter</b><br><img src="documentation/images/audio_converter.png" alt="Audio File Converter" width="100%"></td>
</tr>
</table>

### Documentation

The local documentation, opened by the round **?** button, with a page for every tab and tool and a troubleshooting page.

![Sonara documentation - Home page](documentation/images/documentation_home.png)

### Visualizations

<table>
<tr><td width="50%"><b>Waveform</b><br><img src="documentation/images/viz_waveform.png" alt="Waveform visualization" width="100%"></td><td width="50%"><b>Amplitude</b><br><img src="documentation/images/viz_amplitude.png" alt="Amplitude visualization" width="100%"></td></tr>
<tr><td width="50%"><b>Spectrum</b><br><img src="documentation/images/viz_spectrum.png" alt="Spectrum visualization" width="100%"></td><td width="50%"><b>Bars</b><br><img src="documentation/images/viz_bars.png" alt="Bars visualization" width="100%"></td></tr>
<tr><td width="50%"><b>Solar system</b><br><img src="documentation/images/viz_earth.png" alt="Solar system visualization" width="100%"></td><td width="50%"><b>Equalizer</b><br><img src="documentation/images/viz_equalizer.png" alt="Equalizer visualization" width="100%"></td></tr>
<tr><td width="50%"><b>Matrix</b><br><img src="documentation/images/viz_matrix.png" alt="Matrix visualization" width="100%"></td><td width="50%"><b>Bubbles</b><br><img src="documentation/images/viz_bubbles.png" alt="Bubbles visualization" width="100%"></td></tr>
<tr><td width="50%"><b>Space</b><br><img src="documentation/images/viz_space.png" alt="Space visualization" width="100%"></td><td width="50%"><b>Rain</b><br><img src="documentation/images/viz_rain.png" alt="Rain visualization" width="100%"></td></tr>
</table>

---

## Installation from source

The [standalone version](#standalone-version) needs no installation. To run from source you need Windows 10/11 and Python 3.11 or newer.

```bash
pip install -r requirements.txt
python music_player.py
```

Or run `python launcher.py`, which checks the required libraries, offers to install what is missing and then starts the player.

| Library | Used for |
|---|---|
| customtkinter | Windows, buttons and themes |
| pygame-ce | Audio playback |
| numpy, Pillow | Audio analysis and drawing the visualizations |
| scipy | Hilbert transform for the Amplitude visualization (optional, a simpler method is used without it) |
| mutagen | Track length, sample rate and tags |
| av (PyAV) | Playing M4A / AAC and converting audio |
| yt-dlp, yt-dlp-ejs | Downloading audio and video from web links (Node.js is recommended for YouTube) |

---

## Documentation

Open `documentation/home.html` in a browser, or click the **?** button in the app. Pages: Home, Release Notes, Player, Visualizations, Settings, Audio Extractor, Audio File Converter, Media Downloader and Troubleshooting.

Sonara keeps its settings, playlist, logs, lyrics and extracted / converted files in its own folder (see [Troubleshooting](documentation/troubleshooting.html) for the log location). None of this is part of the repository.

---

## Project structure

```
music_player.py      Main application (player, visualizations, settings, Open with, help)
audio_extractor.py   Audio Extractor tool
audio_converter.py   Audio File Converter tool
media_downloader.py  Media Downloader tool
update_checker.py    Check for updates (About tab)
license_agreement.py License agreement shown on the first start
playback_speed.py    Playback speed: the sound at another tempo, and its panel
launcher.py          Checks the dependencies, then starts the player
requirements.txt     Python dependencies
images/              Icons used by the program
documentation/       Local HTML documentation (opened by the Help button)
```

### Tool diagram

How the parts of Sonara fit together:

```mermaid
flowchart TB
    user(["User"])
    explorer["Windows Explorer<br/>Open with Sonara.exe"]
    single["Single instance check<br/>one window, later songs are handed over"]
    launcher["launcher.py<br/>optional start-up check"]
    license{"license_agreement.py<br/>license accepted?"}
    closed(["Sonara closes"])

    subgraph app ["music_player.py - the Sonara application"]
        window["Main window<br/>CustomTkinter"]
        player["Player<br/>playlist, controls, lyrics"]
        settings["Settings<br/>options, shortcuts"]
        info["Track information"]
        tools["Tools"]
        about["About"]
    end

    engine["Sound playback<br/>pygame-ce, PyAV"]
    video["Video pictures<br/>PyAV, Pillow"]
    viz["10 visualizations<br/>numpy, scipy, Pillow"]
    speed["playback_speed.py<br/>Playback speed"]
    extractor["audio_extractor.py<br/>yt-dlp, PyAV"]
    converter["audio_converter.py<br/>PyAV"]
    downloader["media_downloader.py<br/>yt-dlp, PyAV"]
    updates["update_checker.py<br/>Check for updates"]
    releases[("GitHub releases")]
    docs["documentation/<br/>local HTML help"]
    music[("Audio and video files")]
    data[("settings.json, playlist.json<br/>license acceptance, logs, lyrics")]
    out[("downloads/, converted/")]

    user --> window
    explorer --> single --> license
    launcher --> license
    license -- "yes, or accepted now" --> window
    license -- "declined" --> closed
    license --> data
    window --> player & settings & info & tools & about
    player --> engine & viz & video
    player --> speed --> engine
    engine --> music
    video --> music
    tools --> extractor & converter & downloader
    extractor & converter & downloader --> out
    about --> updates --> releases
    player & settings --> data
    window -. "Help button, Alt+I" .-> docs
```

---

## License

[MIT](LICENSE)
