"""Subtitle configuration preset regressions."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from teleprompter_app.system_profile import SystemProfile
from teleprompter_app.ui_config import ConfigDialog
from teleprompter_app.utils.config import AppSettings, ConfigManager, SubtitleTimingMode


class SubtitlePresetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _dialog(self, root: str) -> ConfigDialog:
        return ConfigDialog(SystemProfile(), Path(root) / "missing-settings.json")

    def test_effective_detection_is_the_application_default(self):
        settings = AppSettings()

        self.assertEqual(settings.subtitle_preset, "effective_detection")
        self.assertEqual(settings.subtitle_mode, "word")
        self.assertEqual(settings.subtitle_timing_mode, SubtitleTimingMode.SPEECH_ASSISTED)
        self.assertEqual(settings.speech_language, "en-in")
        self.assertEqual(settings.speech_sample_rate, 8000)
        self.assertEqual(settings.speech_block_size, 128)
        self.assertEqual(settings.speech_beam, 3.0)
        self.assertEqual(settings.speech_max_active, 300)

    def test_effective_detection_matches_captured_ui_settings(self):
        with TemporaryDirectory() as directory:
            dialog = self._dialog(directory)

            self.assertEqual(dialog.subtitle_preset.currentData(), "effective_detection")
            self.assertEqual(dialog.subtitle_mode.currentData(), "word")
            self.assertEqual(dialog.subtitle_timing_mode.currentData(), SubtitleTimingMode.SPEECH_ASSISTED)
            self.assertEqual(dialog.speech_debounce.value(), 100)
            self.assertEqual(dialog.speech_window.value(), 2)
            self.assertEqual(dialog.speech_language.currentData(), "en-in")
            self.assertFalse(hasattr(dialog, "speech_rate"))
            self.assertEqual(dialog.speech_block.currentText(), "128")
            self.assertEqual(dialog.speech_beam.value(), 3.0)
            self.assertEqual(dialog.speech_max_active.value(), 300)
            self.assertEqual(dialog.speech_match_min.value(), 2)
            self.assertEqual(dialog.speech_lookahead.value(), 5)
            dialog.close()

    def test_switching_presets_applies_the_complete_group(self):
        with TemporaryDirectory() as directory:
            dialog = self._dialog(directory)
            dialog.subtitle_preset.setCurrentIndex(
                dialog.subtitle_preset.findData("balanced_tracking")
            )

            self.assertEqual(dialog.subtitle_mode.currentData(), "both")
            self.assertEqual(dialog.speech_debounce.value(), 250)
            self.assertEqual(dialog.speech_window.value(), 15)
            self.assertEqual(dialog.speech_preset.currentText(), "Balanced")
            self.assertEqual(dialog.speech_beam.value(), 13.0)
            self.assertEqual(dialog.speech_max_active.value(), 7000)
            dialog.close()

    def test_smooth_large_model_preset_matches_requested_settings(self):
        with TemporaryDirectory() as directory:
            dialog = self._dialog(directory)
            dialog.subtitle_preset.setCurrentIndex(
                dialog.subtitle_preset.findData("smooth_large_models")
            )

            self.assertEqual(
                dialog.subtitle_preset.currentText(),
                "Smooth Highlighting for Large Models",
            )
            self.assertEqual(dialog.subtitle_mode.currentData(), "both")
            self.assertEqual(
                dialog.subtitle_timing_mode.currentData(),
                SubtitleTimingMode.SPEECH_ASSISTED,
            )
            self.assertTrue(dialog.speech_partial.isChecked())
            self.assertTrue(dialog.speech_grammar.isChecked())
            self.assertEqual(dialog.speech_debounce.value(), 250)
            self.assertEqual(dialog.speech_window.value(), 15)
            self.assertEqual(dialog.speech_fuzzy.value(), 5)
            self.assertEqual(dialog.speech_preset.currentText(), "Balanced")
            self.assertEqual(dialog.speech_language.currentData(), "en-in")
            self.assertEqual(dialog.speech_model_type.currentData(), "large")
            self.assertEqual(dialog.speech_fillers.text(), "[um], [uh]")
            self.assertEqual(dialog.speech_block.currentText(), "128")
            self.assertTrue(dialog.speech_instant.isChecked())
            self.assertEqual(dialog.speech_beam.value(), 15.0)
            self.assertEqual(dialog.speech_max_active.value(), 7000)
            self.assertEqual(dialog.speech_match_min.value(), 1)
            self.assertEqual(dialog.speech_lookahead.value(), 7)
            dialog.close()

    def test_smooth_large_model_filler_words_survive_reload(self):
        with TemporaryDirectory() as directory:
            settings_path = Path(directory) / "settings.json"
            ConfigManager(settings_path).save(
                AppSettings(
                    subtitle_preset="smooth_large_models",
                    speech_language="en-in",
                    speech_model_type="large",
                    speech_filler_words="[um], [uh]",
                )
            )

            dialog = ConfigDialog(SystemProfile(), settings_path)

            self.assertEqual(dialog.speech_fillers.text(), "[um], [uh]")
            dialog.close()

    def test_manual_change_marks_subtitle_preset_custom(self):
        with TemporaryDirectory() as directory:
            dialog = self._dialog(directory)

            dialog.speech_debounce.setValue(350)

            self.assertEqual(dialog.subtitle_preset.currentData(), "custom")
            dialog.close()

    def test_home_highlighter_rate_is_not_overridden_by_subtitle_dialog(self):
        with TemporaryDirectory() as directory:
            settings_path = Path(directory) / "settings.json"
            ConfigManager(settings_path).save(AppSettings(speech_sample_rate=44100))
            dialog = ConfigDialog(SystemProfile(), settings_path)
            saved = []
            dialog.saved.connect(saved.append)

            self.assertFalse(hasattr(dialog, "speech_rate"))
            dialog.subtitle_preset.setCurrentIndex(
                dialog.subtitle_preset.findData("fast_response")
            )
            dialog._save()

            self.assertEqual(saved[0].speech_sample_rate, 44100)
            self.assertEqual(ConfigManager(settings_path).load().speech_sample_rate, 44100)
            dialog.close()

    def test_realtime_presets_are_available_only_in_subtitle_selector(self):
        with TemporaryDirectory() as directory:
            dialog = self._dialog(directory)
            subtitle_ids = {
                dialog.subtitle_preset.itemData(i)
                for i in range(dialog.subtitle_preset.count())
            }
            recognition_ids = {
                dialog.speech_preset.itemData(i)
                for i in range(dialog.speech_preset.count())
            }
            for preset_id in (
                "script_locked_vosk",
                "live_partial_follow",
                "pause_stable_tracking",
                "reacquire_after_skip",
            ):
                self.assertIn(preset_id, subtitle_ids)
                self.assertNotIn(preset_id, recognition_ids)
            dialog.close()


if __name__ == "__main__":
    unittest.main()
