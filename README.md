# AI Teleprompter with Real-Time Speech Highlighting

AI Teleprompter is a Windows desktop application built with PySide6. It displays a script while speech recognition follows the speaker and highlights the spoken words in real time. It supports plain text, Markdown, and HTML scripts, Vosk offline speech models, camera preview, microphone selection, subtitles, and audio/video recording.

## Repository layout

```text
teleprompter_app/       Application, UI, speech, audio, recording, and device code
teleprompter_app/core/  Parsing, tokenization, alignment, and application state
teleprompter_app/ui/    PySide6 windows, settings panel, editor, and preview
teleprompter_app/audio/ Microphone streams and sample-rate handling
teleprompter_app/speech/ Vosk recognition adapters
teleprompter_app/recording/ FFmpeg commands, sessions, subtitles, and metadata
teleprompter_app/device_discovery/ Windows API and FFmpeg discovery backends
native/                  C++ Windows Media Foundation/WASAPI discovery DLL
Driver/                  Optional local ffmpeg.exe, ffprobe.exe, and ffplay.exe
Vosk Models/             Local Vosk model directories (not source code)
tests/                   unittest regression and integration tests
tools/                   Native build and compile-check scripts
docs/                    Architecture, device-discovery, and diagnostics notes
logs/                    Runtime session logs (ignored by Git)
```

## Python installation

Use PowerShell from the repository root:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m teleprompter_app.main
```

The requirements include PySide6, Vosk, sounddevice, OpenCV, SoundFile, NumPy, BeautifulSoup, Markdown, RapidFuzz, psutil, and optional Windows/GPU helpers. Python 3.13 also installs `audioop-lts` for speech resampling.

## FFmpeg and Vosk models

Recording and FFmpeg-based device probing require the three executables below. Place them in `Driver/` so the application finds them automatically:

### Install ffmpeg from following powershell command

```powershell
winget install "FFmpeg (Essentials Build)"
```
### Write the following command in cmd to get the ffmpeg path

```cmd
where ffmpeg
```
### Copy the `ffmpeg.exe`, `ffprobe.exe` and `ffplay.exe` and paste them into Driver folder of repository
```text
Driver/ffmpeg.exe
Driver/ffprobe.exe
Driver/ffplay.exe
```

Alternatively configure explicit paths before launch:

```powershell
$env:FFMPEG_PATH = 'C:\ffmpeg\bin\ffmpeg.exe'
$env:FFPROBE_PATH = 'C:\ffmpeg\bin\ffprobe.exe'
```

Download Windows builds from [ffmpeg.org](https://ffmpeg.org/download.html). The Python `ffmpeg-python` package is only a wrapper and does not install the executables.

Download and extract an offline model from [Vosk Models](https://alphacephei.com/vosk/models), then select its directory in the application settings. The repository includes example `vosk-model-small-en-in-0.4` and `vosk-model-small-en-us-0.15` directories; large models should remain outside Git.

## Native Windows device discovery

The Windows API backend uses `native/bin/windows_media.dll` for Media Foundation and WASAPI enumeration. Install **Visual Studio 2022** or Build Tools and select **Desktop development with C++**, including:

- MSVC Build Tools for x64/x86 (Latest)
- Windows 11 SDK (10.0.26100.9457) or a compatible Windows 10/11 SDK
- C++ CMake tools for Windows
- Testing tools core features - Build Tools
- MSVC AddressSanitizer
- vcpkg package manager
- C++ ATL for x64/x86 (Latest MSVC)

Then build the DLL from an x64 developer-capable PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\build_native.ps1
```

The script locates Visual Studio with `vswhere`, configures CMake/Ninja, and writes `native/bin/windows_media.dll`. If the DLL is unavailable, choose the FFmpeg legacy discovery backend. See [`docs/device-discovery.md`](docs/device-discovery.md).

## Testing and checks

```powershell
python -m unittest discover -s tests -v
python -m compileall -q teleprompter_app
python tools/compile_check.py
```

Tests mock hardware where possible, but live camera/microphone tests still require Windows devices. Runtime logs are written under `logs/`; do not commit logs, models, recordings, credentials, or generated cache files.

## Screenshots


