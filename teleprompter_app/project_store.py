"""Persistent project catalog used by the pre-launch project browser."""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from teleprompter_app.utils.app_resources import SETTINGS_ROOT


PROJECT_SETTINGS_ROOT = SETTINGS_ROOT / "project settings"
PROJECTS_FILE = PROJECT_SETTINGS_ROOT / "projects.json"


def slugify_project_name(name: str) -> str:
    """Convert a display name to a safe, readable directory name."""

    value = re.sub(r"[^A-Za-z0-9]+", "-", name.strip()).strip("-")
    return value or "Untitled-Project"


class ProjectStore:
    """Read and write the project catalog and its trash list."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or PROJECTS_FILE

    def load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data.setdefault("parent_directory", "")
        data.setdefault("projects", [])
        data.setdefault("trash", [])
        return data

    def save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(self.path)

    @property
    def parent_directory(self) -> Path | None:
        value = str(self.load().get("parent_directory", "")).strip()
        return Path(value).expanduser() if value else None

    def set_parent_directory(self, directory: str | Path) -> Path:
        path = Path(directory).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        data = self.load()
        data["parent_directory"] = str(path)
        self.save(data)
        return path

    def projects(self) -> list[dict[str, Any]]:
        return list(self.load().get("projects", []))

    def trash(self) -> list[dict[str, Any]]:
        return list(self.load().get("trash", []))

    @staticmethod
    def is_available(record: dict[str, Any]) -> bool:
        path = Path(str(record.get("path", ""))).expanduser()
        return path.is_dir()

    def create_project(self, name: str) -> dict[str, Any]:
        display_name = name.strip()
        if not display_name:
            raise ValueError("Project name is required.")
        parent = self.parent_directory
        if parent is None:
            raise ValueError("Choose a parent directory first.")
        slug = slugify_project_name(display_name)
        directory = (parent / slug).resolve()
        if directory != parent and parent not in directory.parents:
            raise ValueError("The project directory must remain inside the parent directory.")
        if directory.exists():
            raise FileExistsError(f"Project directory already exists: {directory}")
        directory.mkdir(parents=True)
        record = {
            "id": f"{slug}-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
            "name": display_name,
            "slug": slug,
            "path": str(directory),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        data = self.load()
        data["projects"].append(record)
        self.save(data)
        return record

    def trash_project(self, project_id: str) -> None:
        data = self.load()
        for index, record in enumerate(data["projects"]):
            if record.get("id") == project_id:
                data["trash"].append({**record, "trashed_at": datetime.now(timezone.utc).isoformat()})
                del data["projects"][index]
                self.save(data)
                return
        raise KeyError(project_id)

    def delete_project_directory(self, project_id: str) -> Path:
        data = self.load()
        for record in data["projects"]:
            if record.get("id") == project_id:
                path = Path(str(record.get("path", ""))).expanduser().resolve()
                parent = self.parent_directory
                if parent and path != parent and parent not in path.parents:
                    raise ValueError("Refusing to delete a directory outside the project parent.")
                if path.exists():
                    shutil.rmtree(path)
                self.save(data)
                return path
        raise KeyError(project_id)

    def restore_project(self, project_id: str) -> dict[str, Any]:
        data = self.load()
        for index, record in enumerate(data["trash"]):
            if record.get("id") == project_id:
                path = Path(str(record.get("path", ""))).expanduser()
                if not path.is_dir():
                    raise FileNotFoundError(path)
                restored = {key: value for key, value in record.items() if key != "trashed_at"}
                data["projects"].append(restored)
                del data["trash"][index]
                self.save(data)
                return restored
        raise KeyError(project_id)
