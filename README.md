<p align="center">
  <img src="assets/Clavity-icon.png" alt="Clavity Logo" width="140" />
</p>

<h1 align="center">Clavity — Voiceover & Audio Studio</h1>

<p align="center">
  A lightweight, offline-first Windows desktop audio & voiceover editor built with Python, PySide6, NumPy, SoundDevice, and FFmpeg — designed for YouTube narrators, podcasters, and content creators.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-blue?style=flat-square" alt="Python" />
  <img src="https://img.shields.io/badge/UI-PySide6%20(Qt6)-6D28D9?style=flat-square" alt="PySide6" />
  <img src="https://img.shields.io/badge/Audio-FFmpeg%20%2B%20NumPy-059669?style=flat-square" alt="FFmpeg" />
  <img src="https://img.shields.io/badge/License-MIT-gray?style=flat-square" alt="License" />
</p>

---

## Features

- **Multi-Format Import & Export:** Import `MP4, M4A, MP3, WAV, AAC, FLAC, OGG, MKV, MOV` via drag-and-drop or file dialog; export mastered audio to `MP4`, `M4A`, `MP3 (320kbps)`, or `WAV (24-bit)`.
- **Unlimited Multi-Track Timeline:** Add unlimited tracks with per-track **Mute (`M`)**, **Solo (`S`)**, and real-time mixing.
- **High-Performance Waveform Rendering:** Uses a multi-resolution peak mipmap cache for smooth 60 FPS zooming, horizontal scrolling (mouse wheel, trackpad swipe, and scrollbar), and scrubbing even on long recordings.
- **Precision Playhead Control:** Clicking clips selects them without jumping the playhead; drag the playhead directly (with adjustable **Playhead Speed** and `Shift`-drag micro-precision) or click the top time ruler.
- **One-Click Voiceover Cleanup:**
  - **Auto-Split Sentences:** Automatically splits recordings at silence boundaries into editable sentence clips with draggable trim handles.
  - **Remove Silences & Close Gaps (Ripple):** Removes dead air while keeping a natural configurable pause (`12ms` micro-fades prevent clicks).
  - **De-Breath & Noise Reduction:** Soft noise gate (`agate`) and `afftdn` noise reduction.
  - **Level Peaks (Smooth Lookahead Limiter):** Tames loud spikes cleanly without hard clipping, giving headroom to raise overall gain.
- **Detailed 6-Band Equalizer & Dynamics:**
  - Starts **100% Flat / Original** so you have full control.
  - 6 EQ bands (`60 Hz Sub`, `110 Hz Warmth`, `220 Hz Body`, `450 Hz Mud`, `3.2 kHz Clarity`, `8.5 kHz Air`) + `High-Pass`, `Output Gain`, `De-Esser`, `Compressor`, `Limiter`, and optional YouTube `-14 LUFS` loudness normalization.
  - Built-in & custom saveable presets.
- **Projects Hub & Auto-Save:** Create/reopen projects with automatic periodic saving and crash recovery.
- **Customizable Keyboard Shortcuts:** Remap any shortcut (`Space`, `S`, `Delete`, `Ctrl+Z`, etc.) from the **Shortcuts** dialog.

---

## Download (Ready-to-Use Portable Windows App)

Don't want to install Python or build from source?
1. Go to the [**Releases**](https://github.com/abdelrahman10mohammed-glitch/Clavity/releases/latest) page.
2. Download `Clavity-Portable-Windows.zip`.
3. Extract the folder and double-click **`Clavity.exe`** — works 100% offline with FFmpeg & all libraries bundled!

---

## Quick Start (From Source)

### 1. Prerequisites
- Python 3.11+
- `ffmpeg.exe` and `ffprobe.exe` (either in system `PATH` or placed inside `bin/`)

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Run
```bash
python src/main.py
```

---

## Build Standalone Portable `.exe` (Windows)

Place `ffmpeg.exe` and `ffprobe.exe` inside `bin/`, then run:
```bat
build.bat
```
This packages `Clavity.exe` along with all Python/Qt/FFmpeg dependencies into `dist\Clavity\` for offline use on any Windows machine.

---

## Project Structure

```text
Clavity/
├── assets/
│   ├── Clavity-icon.ico
│   └── Clavity-icon.png
├── bin/                   # Place ffmpeg.exe & ffprobe.exe here for bundling
├── src/
│   ├── main.py            # Application entry point
│   ├── main_window.py     # Studio UI, transport, EQ, & project wiring
│   ├── audio_engine.py    # FFmpeg decoding, mixing, EQ, & lookahead limiter
│   ├── waveform_widget.py # Mipmap-cached multi-track timeline widget
│   ├── player.py          # Thread-safe SoundDevice audio player
│   ├── meter_widget.py    # Peak/RMS dB level meter
│   ├── project_manager.py # Project launcher & auto-save persistence
│   ├── shortcuts_dialog.py# Customizable keyboard shortcuts dialog
│   └── paths.py           # Portable & PyInstaller resource path resolver
├── build.bat
├── requirements.txt
├── LICENSE
└── README.md
```

---

## License

Licensed under the [MIT License](LICENSE).
