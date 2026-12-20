import json
import tempfile
import unittest
from pathlib import Path

from teleprompter_app.project_store import ProjectStore, slugify_project_name
from teleprompter_app.recording.manifest import append_recording_manifest


class ProjectStoreTests(unittest.TestCase):
    def test_slugify_project_name(self):
        self.assertEqual(slugify_project_name("My First Project"), "My-First-Project")

    def test_create_trash_and_restore_project(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            store = ProjectStore(root / "settings" / "projects.json")
            parent = store.set_parent_directory(root / "projects")
            record = store.create_project("My First Project")
            self.assertEqual(Path(record["path"]), parent / "My-First-Project")
            self.assertTrue(store.is_available(record))
            store.trash_project(record["id"])
            self.assertEqual(store.projects(), [])
            self.assertEqual(len(store.trash()), 1)
            restored = store.restore_project(record["id"])
            self.assertEqual(restored["id"], record["id"])
            self.assertEqual(len(store.projects()), 1)

    def test_manifest_tracks_relative_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            media = root / "video" / "1.mkv"
            media.parent.mkdir()
            media.write_bytes(b"sample")
            manifest = append_recording_manifest(root, 1, [media], mode="video only", return_code=0)
            data = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(data["recordings"][0]["files"][0]["path"], str(Path("video") / "1.mkv"))
            self.assertTrue(data["recordings"][0]["files"][0]["exists"])


if __name__ == "__main__":
    unittest.main()
