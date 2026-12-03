"""Resolve the external FFmpeg tools without depending on the launch directory."""

from __future__ import annotations

import os
from pathlib import Path
import logging
import platform
import shutil
import subprocess
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DRIVER_DIR = PROJECT_ROOT / "Driver"
BUNDLED_FFMPEG_DIR = PROJECT_ROOT / "binaries" / "ffmpeg"
logger = logging.getLogger(__name__)


class MediaToolNotFoundError(RuntimeError):
    """A required external executable could not be located."""


def media_tool_version(name: str) -> tuple[str, str]:
    """Resolve a bundled/configured tool and return its first version line."""

    path = resolve_media_tool(name)
    try:
        completed = subprocess.run(
            [path, "-version"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise MediaToolNotFoundError(f"Could not execute {path}: {exc}") from exc
    first_line = next((line.strip() for line in completed.stdout.splitlines() if line.strip()), "")
    if completed.returncode != 0 or not first_line:
        detail = completed.stderr.strip() or "no version output"
        raise MediaToolNotFoundError(f"{path} is not a compatible {name} executable: {detail}")
    return path, first_line


def ffmpeg_installation_instructions(system_name: str) -> str:
    """Return concise FFmpeg setup instructions for the detected OS."""
    normalized = system_name.strip().lower()
    if normalized == "windows":
        return (
            "Place ffmpeg.exe, ffprobe.exe, and ffplay.exe in the project's "
            "Driver folder. Alternatively, install FFmpeg from "
            "https://ffmpeg.org/download.html and configure PATH."
        )
    if normalized == "darwin":
        return "Install FFmpeg on macOS with `brew install ffmpeg`, then restart the app."
    if normalized == "linux":
        return (
            "Install FFmpeg with your package manager (for example, "
            "`sudo apt install ffmpeg` or `sudo dnf install ffmpeg`), then restart the app."
        )
    return (
        "Install FFmpeg from https://ffmpeg.org/download.html, ensure `ffmpeg` is on PATH, "
        "then restart the app."
    )


def check_ffmpeg_installation(system_name: str | None = None) -> str:
    """Detect the OS and return the FFmpeg path, or raise actionable guidance."""
    detected_os = system_name or platform.system() or "Unknown"
    try:
        ffmpeg_path = resolve_media_tool("ffmpeg")
    except MediaToolNotFoundError as exc:
        instructions = ffmpeg_installation_instructions(detected_os)
        raise MediaToolNotFoundError(
            f"FFmpeg is required but was not found on {detected_os}.\n\n{instructions}\n\nDetails: {exc}"
        ) from exc
    else:
        # Make the detected executable authoritative for system probing,
        # preview, and recording commands created later in the application.
        os.environ["FFMPEG_PATH"] = ffmpeg_path
        return ffmpeg_path
    finally:
        logger.debug("Completed FFmpeg prerequisite check on %s", detected_os)


def _find_with_windows_where(name: str) -> str | None:
    """Return the first executable reported by Windows ``where.exe``."""
    if os.name != "nt":
        return None
    try:
        completed = subprocess.run(
            ["where.exe", name],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    for line in completed.stdout.splitlines():
        candidate = Path(line.strip().strip('"'))
        if candidate.is_file():
            return str(candidate.resolve())
    return None


def resolve_media_tool(name: str, executable: str | None = None) -> str:
    """Use an explicit path or the project Driver folder before fallbacks.

    The repository's Driver folder is authoritative over environment variables
    and PATH. FFprobe also searches beside a resolved fallback FFmpeg binary.
    """
    if name not in {"ffmpeg", "ffprobe", "ffplay"}:
        raise ValueError(f"Unsupported media tool: {name}")

    env_name = f"{name.upper()}_PATH"
    filename = f"{name}.exe" if os.name == "nt" else name
    bundled_dirs = [DRIVER_DIR, BUNDLED_FFMPEG_DIR]
    packaged_root = getattr(sys, "_MEIPASS", None)
    if packaged_root:
        root = Path(packaged_root)
        bundled_dirs[0:0] = [root / "Driver", root / "binaries" / "ffmpeg"]
    for bundled_dir in bundled_dirs:
        bundled_candidate = bundled_dir / filename
        if bundled_candidate.is_file():
            return str(bundled_candidate.resolve())

    explicit = executable if executable and executable != name else None
    if explicit:
        candidate = os.path.expandvars(os.path.expanduser(explicit.strip().strip('"')))
        found = shutil.which(candidate)
        if found:
            return str(Path(found).resolve())
        raise MediaToolNotFoundError(
            f"Cannot find {name} at {candidate!r}. Correct {env_name} to point "
            f"to {name}.exe, or use a bundled executable."
        )

    override = os.environ.get(env_name)
    if override:
        candidate = os.path.expandvars(os.path.expanduser(override.strip().strip('"')))
        found = shutil.which(candidate)
        if found:
            return str(Path(found).resolve())
        raise MediaToolNotFoundError(
            f"Cannot find {name} at {candidate!r}. Correct {env_name}, unset it, "
            "or restore the executable in the project Driver folder."
        )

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
    found = _find_with_windows_where(name)
    if found:
        return found
    raise MediaToolNotFoundError(
        f"{name} was not found. Install/extract the FFmpeg Windows binaries "
        f"and place {name}.exe in the project Driver folder, set {env_name} "
        "to its full path, or add the FFmpeg bin folder to PATH. "
        "Restart the app after configuring the path. The ffmpeg-python pip "
        "package does not install these executables. See README.md."
    )
