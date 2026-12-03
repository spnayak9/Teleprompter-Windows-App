# PyInstaller specification for a Windows x64 distribution.
from pathlib import Path

root = Path(SPECPATH)
datas = [(str(root / "native" / "bin" / "windows_media.dll"), "native/bin")]
for directory in (root / "Driver", root / "binaries" / "ffmpeg"):
    if directory.exists():
        datas.extend((str(path), directory.relative_to(root).as_posix()) for path in directory.glob("*.exe"))

a = Analysis(
    [str(root / "teleprompter_app" / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=[],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="AI-Teleprompter", console=False)
