"""JSON-backed application labels and launch preferences."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_ROOT = ROOT / "settings"
DEFAULT_SETTINGS_ROOT = SETTINGS_ROOT / "default settings"
USER_SETTINGS_ROOT = SETTINGS_ROOT / "user settings"
LANGUAGES_FILE = DEFAULT_SETTINGS_ROOT / "App languages .json"
DEFAULT_MODE_FILE = DEFAULT_SETTINGS_ROOT / "device_discovery.json"
DEFAULT_APP_SETTINGS_FILE = DEFAULT_SETTINGS_ROOT / "app_settings.json"
USER_APP_SETTINGS_FILE = USER_SETTINGS_ROOT / "app_settings.json"

# Kept for older checkouts that stored these resources directly under
# settings/. New installations use the tracked default-settings bundle.
LEGACY_LANGUAGES_FILE = SETTINGS_ROOT / "App languages .json"
LEGACY_DEFAULT_MODE_FILE = SETTINGS_ROOT / "Default mode" / "device_discovery.json"


def _read_json(path: Path, fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return fallback.copy()


def load_default_settings() -> dict[str, Any]:
    """Return tracked defaults, falling back to an empty mapping if absent."""
    return _read_json(DEFAULT_APP_SETTINGS_FILE, {})


def available_languages() -> list[dict[str, str]]:
    catalog = _read_json(LANGUAGES_FILE, {})
    if not catalog:
        catalog = _read_json(LEGACY_LANGUAGES_FILE, {"languages": []})
    return catalog.get("languages", [])


def load_labels(code: str | None = None) -> dict[str, str]:
    catalog = _read_json(LANGUAGES_FILE, {"default": "en", "languages": []})
    if not catalog.get("languages"):
        catalog = _read_json(LEGACY_LANGUAGES_FILE, catalog)
    selected = code or catalog.get("default", "en")
    entry = next((item for item in catalog.get("languages", []) if item.get("code") == selected), None)
    if not entry:
        entry = next(iter(catalog.get("languages", [])), {})
    relative_labels = entry.get("labels", "App labels/english.json")
    path = DEFAULT_SETTINGS_ROOT / relative_labels
    if not path.exists():
        path = SETTINGS_ROOT / relative_labels
    return _read_json(path, {})


def load_discovery_preferences() -> dict[str, Any]:
    preferences = _read_json(DEFAULT_MODE_FILE, {})
    if not preferences:
        preferences = _read_json(LEGACY_DEFAULT_MODE_FILE, {})
    user_override = _read_json(USER_SETTINGS_ROOT / "device_discovery.json", {})
    preferences.update(user_override)
    return preferences or {"mode": "windows_native", "prompt_on_launch": True}


def save_discovery_preferences(mode: str, prompt_on_launch: bool) -> None:
    USER_SETTINGS_ROOT.mkdir(parents=True, exist_ok=True)
    (USER_SETTINGS_ROOT / "device_discovery.json").write_text(
        json.dumps({"mode": mode, "prompt_on_launch": prompt_on_launch}, indent=2) + "\n",
        encoding="utf-8",
    )
