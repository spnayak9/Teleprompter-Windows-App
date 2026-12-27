# Evidence Pack

## Header metadata

- Repository: `https://github.com/spnayak9/Teleprompter-Windows-App.git` (remote observed as `origin`; live URL not configured or verified).
- License: no repository license file was found; license status is **not verified**.
- Agent/CLI version, model, reasoning effort, and Codex thread IDs: **not verified** from local repository evidence.
- Local run: `python -m venv .venv; .\.venv\Scripts\Activate.ps1; python -m pip install -r requirements.txt; python -m teleprompter_app.main`.

## 1. Problem Worth Solving & Architecture

The application provides a Windows teleprompter that follows spoken words, but device capabilities, offline speech models, camera preview, and recording must work together without requiring cloud services. PySide6 is the desktop shell. `teleprompter_app/core/` parses and aligns scripts; `speech/` integrates Vosk; `audio/` manages microphone streams; `device_discovery/` separates Windows-native and FFmpeg probing; `recording/` builds FFmpeg sessions, subtitles, and manifests; `ui/` coordinates the Qt windows. `native/bin/windows_media.dll` supplies the native discovery path, while `Driver/` is an optional FFmpeg tool location.

Safety and privacy controls are local/offline by design: scripts and models are local, device-control IPC is localhost-only per [`AGENTS.md`](AGENTS.md), and repository-relative executable/model paths are preferred. Runtime logs, recordings, models, virtual environments, and user settings are excluded by [`.gitignore`](.gitignore).

## 2. Lifecycle & Engineering Discipline

| Stage | Scope | Model | Effort | Sandbox | Thread ID | Commit | Stage Record |
|---|---|---|---|---|---|---|---|
| Design/spec | Contributor guide and architecture diagram | not verified | not verified | not verified | not verified | `7460be8e994f499d5c6a510ffaa2c1d20121f383` | [`design-spec.md`](evidence/stages/design-spec.md) |
| Core implementation | FFmpeg/tooling and baseline runtime documentation | not verified | not verified | not verified | not verified | `f1718387058e8ffd318efe423bce4c4c2d72f561` | [`core-runtime.md`](evidence/stages/core-runtime.md) |
| Speech/device pass | Vosk highlighting and microphone handling | not verified | not verified | not verified | not verified | `115b3b193d3e0fcf618f4965f2467e4e2ce28cf6` | [`speech-device.md`](evidence/stages/speech-device.md) |
| Diagnostics | Structured logging and logging tests | not verified | not verified | not verified | not verified | `db3563fa7263f9575085a113bdf046103c604949` | [`diagnostics.md`](evidence/stages/diagnostics.md) |
| Settings/localization | JSON labels, default/user settings, Hindi labels | not verified | not verified | not verified | not verified | `9b1e09af136b825c3764abfdc93483aeebdd7186` | [`settings-localization.md`](evidence/stages/settings-localization.md) |
| Project workflow | Project browser, switching, and recording manifest | not verified | not verified | not verified | not verified | `372b6f82960d68f636177f9af3d813713cf8cdb4` | [`project-workflow.md`](evidence/stages/project-workflow.md) |
| UI/docs sync | Project switcher and resolution selector update | not verified | not verified | not verified | not verified | `5cf5d0dc6ebb90d2b22bf132f901e28824f823d6` | [`ui-sync.md`](evidence/stages/ui-sync.md) |
| Packaging fix | PyInstaller Vosk DLL collection and Windows packaging files | not verified | not verified | not verified | not verified | `cb0562a8aff52278b15eba0e9c7021bc7a318c7a` | [`packaging.md`](evidence/stages/packaging.md) |

## 3. Agent Capability Use & Real Review Impact

`AGENTS.md` supplies repository-specific structure, testing, style, and security rules. No local Codex JSONL, `codex exec review` report, PR audit, model metadata, thread IDs, or verified independent `[P1]`/`[P2]` findings were found in the repository. Therefore no review impact or bug-to-review-fix mapping is asserted here; it is **not verified**. The historical commits above are implementation history, not independent review evidence.

## 4. Verified Results (Post-Final Edit)

- Command: `\.venv\Scripts\python.exe -m unittest discover -s tests -q` — observed `Ran 101 tests in 1.682s`, `OK`, process exit code `0`.
- Command: `\.venv\Scripts\python.exe -m compileall -q teleprompter_app` — observed `compileall_exit=0`, process exit code `0`.
- Packaging artifact: `dist/Selfprompter Desktop.exe` exists locally; exact observed size was `244397659` bytes. The bundle table contains `vosk/libvosk.dll`, `libstdc++-6.dll`, `libgcc_s_seh-1.dll`, and `libwinpthread-1.dll` under `vosk/`.
- E2E camera/microphone, native Windows API hardware verification, installer generation, security scan, and live deployment: **not verified** in this evidence run.
