# Packaging stage

- Commit: `cb0562a8aff52278b15eba0e9c7021bc7a318c7a`
- Model/reasoning/sandbox/thread: not verified.
- Scope: `.gitignore`, `requirements.txt`, `teleprompter_app.spec`, `teleprompter_app/app.py`, `teleprompter_app/main.py`, `assets/app_icon.svg`, `installer/SelfprompterDesktop.iss`, `installer/TERMS.txt`, `tools/build_windows.ps1`, and `tools/create_icon.py`.
- Verification: post-edit test and compile results are recorded in [`EVIDENCE_PACK.md`](../../EVIDENCE_PACK.md). Current working tree also contains an intentional uncommitted PyInstaller spec change that collects Vosk dynamic libraries; its exact diff is visible with `git diff -- teleprompter_app.spec`.

