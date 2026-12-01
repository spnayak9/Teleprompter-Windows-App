# Repository Guidelines

## Project Structure & Module Organization

Application code lives in `teleprompter_app/`. Keep domain logic in `core/`, Qt widgets in `ui/`, microphone handling in `audio/`, speech recognition adapters in `speech/`, and capture/export logic in `recording/`. Shared helpers belong in `utils/`. Static CSS and starter documents are stored in `assets/` and `templates/`. Tests live in `tests/`; developer checks belong in `tools/`. Files under `logs/`, generated `__pycache__/` directories, local Vosk models, recordings, and virtual environments are runtime artifacts and should not be committed.

## Build, Test, and Development Commands

Run these commands from the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m teleprompter_app.main
python -m unittest discover -s tests -v
python -m compileall -q teleprompter_app
```

The first three commands create the environment and install dependencies. The module command launches the desktop app; the final two run the automated tests and catch syntax errors. Recording and device discovery also require `ffmpeg.exe` (and preferably `ffprobe.exe`) on `PATH`, under `tools/ffmpeg/bin/`, or configured through `FFMPEG_PATH` and `FFPROBE_PATH`.

## Coding Style & Naming Conventions

Follow standard Python conventions: four-space indentation, `snake_case` for modules/functions/variables, `PascalCase` for classes, and `UPPER_SNAKE_CASE` for constants. Add type hints to public APIs and concise docstrings where behavior or side effects are not obvious. Keep GUI orchestration separate from parsing, alignment, audio, and recording logic. There is no repository-wide formatter or linter configuration; match nearby code and keep imports grouped as standard library, third-party, then local modules.

## Testing Guidelines

Tests use the standard-library `unittest` framework. Name files `test_<feature>.py`, classes `<Feature>Tests`, and methods `test_<behavior>`. Mock cameras, microphones, FFmpeg processes, environment variables, and Qt dialogs so tests remain deterministic and do not require physical devices. Add regression coverage for bug fixes. No formal coverage threshold is configured; prioritize core parsing and recording command paths.

## Commit & Pull Request Guidelines

The history is currently minimal, so use short, imperative commit subjects such as `Handle missing FFmpeg at startup`. Keep commits focused. Pull requests should explain the user-visible change, list verification commands, note hardware or FFmpeg assumptions, and link relevant issues. Include screenshots for UI changes and sample output details for recording or subtitle changes. Never commit credentials, machine-specific paths, media captures, or downloaded speech models.
