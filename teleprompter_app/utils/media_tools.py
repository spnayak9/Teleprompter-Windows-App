"""Resolve the external FFmpeg tools without depending on the launch directory."""

from __future__ import annotations

import os
from pathlib import Path
import shutil


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class MediaToolNotFoundError(RuntimeError):
    """A required external executable could not be located."""


def resolve_media_tool(name: str, executable: str | None = None) -> str:
    """Honor explicit paths/env overrides, then bundled binaries, then PATH.

    FFprobe also searches beside the resolved FFmpeg executable. An invalid
    explicit override is an error, rather than silently using another build.
    """
    if name not in {"ffmpeg", "ffprobe"}:
        raise ValueError(f"Unsupported media tool: {name}")

    env_name = f"{name.upper()}_PATH"
    override = executable if executable and executable != name else os.environ.get(env_name)
    if override:
        candidate = os.path.expandvars(os.path.expanduser(override.strip().strip('"')))
        found = shutil.which(candidate)
        if found:
            return str(Path(found).resolve())
        raise MediaToolNotFoundError(
            f"Cannot find {name} at {candidate!r}. Correct {env_name} to point "
            f"to {name}.exe, or unset it to use automatic discovery."
        )

    filename = f"{name}.exe" if os.name == "nt" else name
    candidates = []
    if name == "ffprobe":
        try:
            candidates.append(Path(resolve_media_tool("ffmpeg")).with_name(filename))
        except MediaToolNotFoundError:
            pass
    candidates.append(PROJECT_ROOT / "tools" / "ffmpeg" / "bin" / filename)
    for candidate in candidates:
        found = shutil.which(str(candidate))
        if found:
            return str(Path(found).resolve())
    found = shutil.which(name)
    if found:
        return str(Path(found).resolve())
    raise MediaToolNotFoundError(
        f"{name} was not found. Install/extract the FFmpeg Windows binaries "
        f"and set {env_name} to the full path of {name}.exe, add their bin "
        "folder to PATH, or place them in tools/ffmpeg/bin under this project. "
        "Restart the app after configuring the path. The ffmpeg-python pip "
        "package does not install these executables. See README.md."
    )
