# Repository Guidelines

## Project Structure & Module Organization

The application is a Python/PySide6 desktop teleprompter. Runtime code is under `teleprompter_app/`, separated into `core/` (parsing, tokenization, alignment), `ui/` (Qt windows and controls), `audio/`, `speech/`, `recording/`, `device_discovery/`, `bridge/`, and `utils/`. Tests are in `tests/`; helper and diagnostic scripts are in `tools/`. Starter content and static resources live in `assets/` and `templates/`. `Driver/` contains optional bundled FFmpeg tools. Treat `logs/`, `__pycache__/`, virtual environments, recordings, and Vosk model directories as local artifacts.

## Build, Test, and Development Commands

Run from the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m teleprompter_app.main
python -m unittest discover -s tests -v
python -m compileall -q teleprompter_app
```

The first commands create the environment and launch the Qt application. The final two commands run tests and catch syntax errors. Recording and probing require `ffmpeg.exe`/`ffprobe.exe` from `Driver/`, `tools/ffmpeg/bin/`, `PATH`, or configured environment variables.

## Coding Style & Naming Conventions

Use four-space indentation, type hints on public APIs, and short docstrings for non-obvious behavior. Name modules, functions, and variables in `snake_case`, classes in `PascalCase`, and constants in `UPPER_SNAKE_CASE`. Keep GUI orchestration separate from parsing, audio, recognition, and recording logic. No repository-wide formatter is configured; match nearby code and group imports as standard library, third-party, then local modules.

## Testing Guidelines

Use standard-library `unittest`. Name files `test_<feature>.py`, classes `<Feature>Tests`, and methods `test_<behavior>`. Mock cameras, microphones, FFmpeg processes, Vosk models, environment variables, and Qt dialogs so tests do not require hardware. Add regression coverage for each bug fix; no formal coverage threshold is configured.

## Commit & Pull Request Guidelines

Use short imperative commit subjects, for example `Fix microphone sample-rate probing`. Keep commits focused. Pull requests should describe user-visible behavior, list verification commands, document hardware/FFmpeg assumptions, and include screenshots for UI changes. Never commit credentials, machine-specific paths, recordings, generated binaries, or downloaded speech models.

## Security & Configuration

Keep IPC bound to localhost. Do not expose device-control endpoints externally, commit secrets, or trust arbitrary model/script paths without validation. Prefer repository-relative bundled tools with explicit fallback diagnostics.
