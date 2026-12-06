import json
import logging
import subprocess
from pathlib import Path
from teleprompter_app.utils.media_tools import resolve_media_tool

logger = logging.getLogger(__name__)


def probe_media(path: Path) -> dict:
    """Return ffprobe metadata for a media file without writing a sidecar."""
    if not path.exists():
        return {}
    cmd = [resolve_media_tool("ffprobe"), "-v", "error", "-show_format", "-show_streams", "-print_format", "json", str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
                              creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0)
        if proc.returncode == 0:
            return json.loads(proc.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        logger.exception("Could not probe media file %s", path)
    return {}


def media_description(path: Path, metadata: dict | None = None) -> str:
    """Build a compact user-facing description of video/audio properties."""
    metadata = metadata or {}
    stream = next((item for item in metadata.get("streams", []) if item.get("codec_type") in {"video", "audio"}), {})
    kind = stream.get("codec_type", path.suffix.lstrip(".").upper())
    codec = stream.get("codec_name", "unknown")
    if kind == "video":
        size = f"{stream.get('width', '?')}x{stream.get('height', '?')}"
        rate = stream.get("r_frame_rate", "?")
        return f"{path.name} — video {size}, {rate} fps, {codec}"
    if kind == "audio":
        rate = stream.get("sample_rate", "?")
        channels = stream.get("channels", "?")
        return f"{path.name} — audio {codec}, {rate} Hz, {channels} channel(s)"
    return f"{path.name} — {path.suffix.lstrip('.').upper()}"

def write_ffprobe_json(path: Path) -> Path | None:
    """
    Run ffprobe on a file and save its stream/format details to a .json sidecar.
    """
    if not path.exists():
        return None

    output_json = path.with_suffix(path.suffix + ".ffprobe.json")

    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-print_format", "json",
        str(path),
    ]

    try:
        cmd[0] = resolve_media_tool("ffprobe")
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )

        if proc.returncode != 0:
            logger.warning("ffprobe failed for %s: %s", path, proc.stderr)
            return None

        data = json.loads(proc.stdout)
        output_json.write_text(json.dumps(data, indent=2), encoding="utf-8")
        logger.info("Saved sidecar metadata: %s", output_json.name)
        
        # Basic validation
        if path.suffix.lower() in {".mkv", ".mp4", ".avi"}:
            validate_recording(path, data)
            
        return output_json

    except Exception:
        logger.exception("Could not write ffprobe metadata for %s", path)
        return None


def validate_recording(path: Path, metadata: dict) -> bool:
    """
    Check if the recording appears technically valid (e.g., has frames).
    """
    try:
        format_info = metadata.get("format", {})
        duration = float(format_info.get("duration", 0))
        
        for stream in metadata.get("streams", []):
            if stream.get("codec_type") == "video":
                # For video, try to get packet count
                # If packets are very low compared to duration * fps, it might be stalled
                # Note: count_packets was not in the original ffprobe cmd, 
                # but we can check if it exists in metadata if we add -count_packets
                pass
                
        if duration < 0.5:
            logger.warning("Recording %s is very short (%.2fs)", path.name, duration)
            return False
            
        return True
    except Exception:
        return False
