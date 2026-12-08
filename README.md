# AI Teleprompter with Real-Time Speech Highlighting

Python desktop teleprompter built with PySide6, Vosk, sounddevice, and a modular parsing/alignment pipeline.

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Download an offline Vosk model from https://alphacephei.com/vosk/models, unzip it, and either:

- set `VOSK_MODEL_PATH` before launching, or
- choose the model directory in the Settings panel.

## Run

### FFmpeg prerequisite (Windows)

Video/audio recording and legacy device discovery require the **FFmpeg
executables**, installed separately from Python packages. `ffmpeg-python` is
only a wrapper; installing it does not provide `ffmpeg.exe` or `ffprobe.exe`.

This repository uses the bundled executables in `Driver/` by default:

```text
Driver/ffmpeg.exe
Driver/ffprobe.exe
Driver/ffplay.exe
```

The `Driver/` copies take priority over environment variables and PATH. If a
bundled executable is unavailable, the app can still use an explicit path,
the legacy `tools/ffmpeg/bin/` location, or PATH as a fallback:

```powershell
$env:FFMPEG_PATH = 'C:\ffmpeg\bin\ffmpeg.exe'
$env:FFPROBE_PATH = 'C:\ffmpeg\bin\ffprobe.exe'
```

Replace these example paths with your extracted files. FFprobe is also found
automatically beside FFmpeg, so `FFPROBE_PATH` is optional in that layout.
FFprobe is used for post-recording metadata.
At startup, choose **Windows API — Intelligent Device Discovery** or **FFmpeg —
Legacy Device Probing**. The native option does not require FFmpeg for discovery,
although recording and post-processing still do. See
[`docs/device-discovery.md`](docs/device-discovery.md) for the native DLL build,
backend behavior, and hardware-validation checklist.

An alternative packaged layout is `binaries/ffmpeg/ffmpeg.exe` and
`binaries/ffmpeg/ffprobe.exe`. Bundled copies are resolved before configured
paths and `PATH`.

Python 3.13+ needs `audioop-lts` for the speech resampler; the conditional entry
in `requirements.txt` installs it on those Python versions.

### Launch

```powershell
python -m teleprompter_app.main
```

The app supports `.txt`, `.md`, `.markdown`, `.html`, and `.htm` scripts. Every script is normalized to HTML, tokenized word by word, rendered in a scrollable teleprompter view, and aligned against streaming speech recognition.

### WinUI 3 migration shell

The first migration slice is in [`winui/`](winui/). The PySide6 application
starts a localhost-only JSON bridge at `http://127.0.0.1:8765` while it runs:

- `GET /health` reports bridge availability.
- `GET /state` returns the active backend, devices, and preview settings.
- `POST /command` accepts `start_listening`, `stop_listening`, `rewind`, and
  `set_preview` commands.

Open `winui/Teleprompter.WinUI/Teleprompter.WinUI.csproj` in Visual Studio
with the Windows App SDK/WinUI workload installed and run the x64 target. The
shell is intentionally additive; future slices can move script editing,
preview frames, and recording controls behind the same bridge while retaining
the PySide6 fallback.

## Lossless Recording

The Recording panel writes raw microphone PCM directly to disk with no filtering, normalization, AGC, noise suppression, or sample-rate conversion in the recording path.

- Choose a project folder when starting a recording.
- The app creates `audio/` and `subtitles/` folders automatically.
- WAV is raw PCM.
- FLAC is lossless compression of the same PCM stream.
- Subtitle `.srt` and transcript `.txt` files are generated from the existing speech recognition pipeline.

For bit-perfect capture, disable Windows/driver microphone enhancements manually when your device exposes them.
