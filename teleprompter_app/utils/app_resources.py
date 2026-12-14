"""JSON-backed application labels and launch preferences."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_ROOT = ROOT / "settings"
LANGUAGES_FILE = SETTINGS_ROOT / "App languages .json"
DEFAULT_MODE_FILE = SETTINGS_ROOT / "Default mode" / "device_discovery.json"


def _read_json(path: Path, fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return fallback.copy()


def available_languages() -> list[dict[str, str]]:
    return _read_json(LANGUAGES_FILE, {"languages": []}).get("languages", [])


def load_labels(code: str | None = None) -> dict[str, str]:
    catalog = _read_json(LANGUAGES_FILE, {"default": "en", "languages": []})
    selected = code or catalog.get("default", "en")
    entry = next((item for item in catalog.get("languages", []) if item.get("code") == selected), None)
    if not entry:
        entry = next(iter(catalog.get("languages", [])), {})
    path = SETTINGS_ROOT / entry.get("labels", "App labels/english.json")
    return _read_json(path, {})


def load_discovery_preferences() -> dict[str, Any]:
    return _read_json(DEFAULT_MODE_FILE, {"mode": "windows_native", "prompt_on_launch": True})


def save_discovery_preferences(mode: str, prompt_on_launch: bool) -> None:
    DEFAULT_MODE_FILE.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_MODE_FILE.write_text(
        json.dumps({"mode": mode, "prompt_on_launch": prompt_on_launch}, indent=2) + "\n",
        encoding="utf-8",
    )
