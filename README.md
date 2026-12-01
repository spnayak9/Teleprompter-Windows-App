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

Video/audio recording and startup device discovery require the **FFmpeg
executables**, installed separately from Python packages. `ffmpeg-python` is
only a wrapper; installing it does not provide `ffmpeg.exe` or `ffprobe.exe`.

Obtain a Windows build through https://ffmpeg.org/download.html and extract it.
Either add its `bin` directory to PATH (then reopen your terminal), place
`ffmpeg.exe` and `ffprobe.exe` in `tools/ffmpeg/bin/` under this project, or set
their paths in the PowerShell session used to launch the app:

```powershell
$env:FFMPEG_PATH = 'C:\ffmpeg\bin\ffmpeg.exe'
$env:FFPROBE_PATH = 'C:\ffmpeg\bin\ffprobe.exe'
```

Replace these example paths with your extracted files. FFprobe is also found
automatically beside FFmpeg, so `FFPROBE_PATH` is optional in that layout.
Explicit paths take priority over bundled tools and PATH; an invalid override
produces a setup message. FFprobe is used for post-recording metadata.
Missing FFmpeg produces a setup dialog and exits before probing cameras.

Python 3.13+ needs `audioop-lts` for the speech resampler; the conditional entry
in `requirements.txt` installs it on those Python versions.

### Launch

```powershell
python -m teleprompter_app.main
```

The app supports `.txt`, `.md`, `.markdown`, `.html`, and `.htm` scripts. Every script is normalized to HTML, tokenized word by word, rendered in a scrollable teleprompter view, and aligned against streaming speech recognition.

## Lossless Recording

The Recording panel writes raw microphone PCM directly to disk with no filtering, normalization, AGC, noise suppression, or sample-rate conversion in the recording path.

- Choose a project folder when starting a recording.
- The app creates `audio/` and `subtitles/` folders automatically.
- WAV is raw PCM.
- FLAC is lossless compression of the same PCM stream.
- Subtitle `.srt` and transcript `.txt` files are generated from the existing speech recognition pipeline.

For bit-perfect capture, disable Windows/driver microphone enhancements manually when your device exposes them.
