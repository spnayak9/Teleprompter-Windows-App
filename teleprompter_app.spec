# PyInstaller specification for a Windows x64 distribution.
from pathlib import Path

root = Path(SPECPATH)
datas = [
    (str(root / "native" / "bin" / "windows_media.dll"), "native/bin"),
    (str(root / "settings" / "default settings"), "settings/default settings"),
    (str(root / "assets"), "assets"),
]
for directory in (root / "Driver", root / "binaries" / "ffmpeg"):
    if directory.exists():
        datas.extend((str(path), directory.relative_to(root).as_posix()) for path in directory.glob("*.exe"))

a = Analysis(
    [str(root / "teleprompter_app" / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=["sounddevice", "soundfile", "vosk", "cv2"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="Selfprompter Desktop",
    icon=str(root / "assets" / "app_icon.ico"),
    console=False,
)
