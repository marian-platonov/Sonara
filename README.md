# Sonara

A Windows desktop music player with **10 live audio visualizations** that move with the song you are playing, plus two built-in tools: an **Audio Extractor** (save the audio of video files or web links such as YouTube) and an **Audio File Converter**. Built with Python, CustomTkinter and Pygame.

![Sonara player with the Solar system visualization](documentation/images/player.png)

---

## Standalone version

A standalone Windows desktop tool with no Python installation required - just extract the ZIP and run `Sonara.exe`.

**Download:** [Sonara]([https://drive.google.com/file/d/1DTIHkEALIquiHa8s2kF0ANodf5mYPmFj/view?usp=sharing](https://drive.google.com/file/d/1-T6bWMBxrDCmB9u8MhraI-PXcEhtAh4_/view?usp=sharing))

---

## Features

### Player
- Play, pause, stop, previous, next, shuffle, repeat, volume and a seekable progress bar
- MP3, WAV, OGG, FLAC, AIFF, M4A and AAC (M4A / AAC are decoded with PyAV)
- Playlist with search, multi-select (Ctrl+Click, Shift+Click, Ctrl+A), a right-click menu and keyboard shortcuts
- The playlist and settings are saved automatically
- Lyrics from `.lrc` files, or fetched from the internet
- **Track information** tab with the details of the playing track
- Dark, Light or System appearance

### Visualizations
Waveform, Amplitude, Spectrum, Bars, **Solar system**, Equalizer, Matrix, Bubbles, Space and Rain, with a Full Screen mode. The first five follow the real audio of the song.

The Solar system has a turning, fiery Sun with rays and solar flares, planets that start where they really are today, the Moon orbiting the Earth, and music beams and rising notes on the Earth.

### Tools
- **Audio Extractor** - saves the audio of video files, audio files or web links (yt-dlp) as MP3, M4A (AAC), OGG (Vorbis), OPUS, FLAC or WAV, with a status table and a details window for every item
- **Audio File Converter** - converts audio files, or a whole folder, from one format to another, saving the results in a folder of your choice or next to the originals

### Help
The round **?** button opens the local documentation on the page that matches the current tab. The documentation covers every feature and has a troubleshooting page.

---

## Screenshots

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
| mutagen | Track length, sample rate and tags |
| av (PyAV) | Playing M4A / AAC and converting audio |
| yt-dlp, yt-dlp-ejs | Downloading audio from web links (Node.js is recommended for YouTube) |

---

## Documentation

Open `documentation/home.html` in a browser, or click the **?** button in the app. Pages: Home, Release Notes, Player, Visualizations, Settings, Audio Extractor, Audio File Converter and Troubleshooting.

Sonara keeps its settings, playlist, logs, lyrics and extracted / converted files in its own folder (see [Troubleshooting](documentation/troubleshooting.html) for the log location). None of this is part of the repository.

---

## Project structure

```
music_player.py      Main application (player, visualizations, settings)
audio_extractor.py   Audio Extractor tool
audio_converter.py   Audio File Converter tool
launcher.py          Checks the dependencies, then starts the player
requirements.txt     Python dependencies
images/              Icons used by the program
documentation/       Local HTML documentation (opened by the Help button)
```

---

## License

[MIT](LICENSE)
