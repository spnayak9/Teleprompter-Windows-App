import json
import tempfile
import unittest
from pathlib import Path

from teleprompter_app.utils.config import AppSettings, ConfigManager


class SettingsStorageTests(unittest.TestCase):
    def test_tracked_defaults_are_used_when_user_file_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = ConfigManager(Path(directory) / "app_settings.json")
            settings = manager.load()
            self.assertEqual(settings.font_family, "Arial")
            self.assertEqual(settings.preview_resolution, "360p")

    def test_user_file_overrides_only_selected_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app_settings.json"
            path.write_text(json.dumps({"font_size": 54}), encoding="utf-8")
            settings = ConfigManager(path).load()
            self.assertEqual(settings.font_size, 54)
            self.assertEqual(settings.highlight_color, "#ffd166")

    def test_save_creates_user_settings_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app_settings.json"
            manager = ConfigManager(path)
            manager.save(AppSettings(font_size=48))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["font_size"], 48)


if __name__ == "__main__":
    unittest.main()
