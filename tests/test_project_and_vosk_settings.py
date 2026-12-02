"""Regressions for home-screen project and Vosk model settings."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from teleprompter_app.app import TeleprompterController
from teleprompter_app.ui.settings_panel import SettingsPanel, discover_vosk_presets
from teleprompter_app.utils.config import AppSettings


class ProjectAndVoskSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_project_directory_selection_is_applied(self):
        controller = TeleprompterController.__new__(TeleprompterController)
        controller.settings = AppSettings(output_dir="C:/old-project")
        controller.window = Mock()
        controller.window.choose_project_folder.return_value = "C:/new-project"
        controller.apply_settings = Mock()

        controller._select_recording_directory()

        controller.window.choose_project_folder.assert_called_once_with("C:/old-project")
        controller.apply_settings.assert_called_once_with({"output_dir": "C:/new-project"})

    def test_discovers_both_language_presets_without_versioned_paths(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            en_in = root / "vosk-model-small-en-in-0.4"
            en_us = root / "vosk-model-small-en-us-0.15"
            en_in.mkdir()
            en_us.mkdir()

            presets = discover_vosk_presets((root,))

            self.assertEqual(presets["en-in"], en_in.resolve())
            self.assertEqual(presets["en-us"], en_us.resolve())

    def test_selecting_preset_updates_model_path(self):
        panel = SettingsPanel(AppSettings())
        en_in_index = next(
            index
            for index in range(panel.model_preset.count())
            if "English (India)" in panel.model_preset.itemText(index)
        )

        panel.model_preset.setCurrentIndex(en_in_index)

        self.assertIn("vosk-model-small-en-in", panel.model_path.text().casefold())
        panel.close()

    def test_browse_applies_custom_model_directory(self):
        panel = SettingsPanel(AppSettings())
        with TemporaryDirectory() as directory:
            with patch(
                "teleprompter_app.ui.settings_panel.QFileDialog.getExistingDirectory",
                return_value=directory,
            ):
                panel._browse_model()

            self.assertEqual(panel.model_path.text(), directory)
            self.assertEqual(panel.model_preset.currentIndex(), -1)
        panel.close()


if __name__ == "__main__":
    unittest.main()
