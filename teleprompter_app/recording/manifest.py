"""Project recording manifest persistence for future editing workflows."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


MANIFEST_NAME = "recordings.json"


def append_recording_manifest(
    project_directory: str | Path,
    session_id: int,
    files: Iterable[Path],
    *,
    mode: str = "",
    duration_seconds: float | None = None,
    return_code: int | None = None,
) -> Path:
    """Append a recording session and its relative files to the project JSON."""

    root = Path(project_directory).expanduser().resolve()
    manifest_path = root / MANIFEST_NAME
    try:
        data: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    sessions = data.setdefault("recordings", [])
    if not isinstance(sessions, list):
        sessions = []
        data["recordings"] = sessions
    entries = []
    for path in files:
        candidate = Path(path)
        try:
            relative = str(candidate.resolve().relative_to(root))
        except ValueError:
            relative = str(candidate)
        entry: dict[str, Any] = {"path": relative, "exists": candidate.exists()}
        if candidate.exists():
            entry["size_bytes"] = candidate.stat().st_size
        entries.append(entry)
    sessions.append(
        {
            "session_id": session_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "mode": mode,
            "duration_seconds": duration_seconds,
            "return_code": return_code,
            "files": entries,
        }
    )
    manifest_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest_path
