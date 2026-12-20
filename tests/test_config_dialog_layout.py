"""Configure-dialog layout regressions."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QScrollArea

from teleprompter_app.app import TeleprompterController
from teleprompter_app.system_profile import SystemProfile, VideoEncoderProfile
from teleprompter_app.ui.main_window import MainWindow
from teleprompter_app.ui_config import ConfigDialog, modern_video_containers


class ConfigDialogLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_each_configuration_tab_is_scrollable(self):
        dialog = ConfigDialog(SystemProfile())

        self.assertEqual(dialog.tabs.count(), 4)
        for index in range(dialog.tabs.count()):
            scroll = dialog.tabs.widget(index)
            self.assertIsInstance(scroll, QScrollArea)
            self.assertTrue(scroll.widgetResizable())
            self.assertEqual(
                scroll.horizontalScrollBarPolicy(),
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
            )
            self.assertIsNotNone(scroll.widget())

        dialog.close()

    def test_dialog_fits_available_screen_height(self):
        dialog = ConfigDialog(SystemProfile())

        self.assertLessEqual(dialog.height(), dialog.screen().availableGeometry().height())

        dialog.close()

    def test_container_choices_are_modern_video_formats(self):
        choices = modern_video_containers(("3gp", "mcc", "mp3", "mkv", "mp4"))

        self.assertEqual(choices, ("mkv", "mp4"))
        self.assertNotIn("3gp", choices)
        self.assertNotIn("mp3", choices)

    def test_native_profile_loads_recording_encoders_without_changing_backend(self):
        native = SystemProfile(
            discovery_backend="windows_native",
            discovery_backend_label="Windows Native API",
        )
        encoder = VideoEncoderProfile(
            "h264_nvenc",
            "NVIDIA H.264",
            "hardware",
            "nvidia",
            "h264",
            False,
            True,
        )
        recording = SystemProfile(
            containers=("mkv", "mp4"),
            hardware_accels=("cuda",),
            video_encoders=(encoder,),
        )

        with (
            patch(
                "teleprompter_app.ui.main_window.resolve_media_tool",
                return_value="Driver/ffmpeg.exe",
            ),
            patch(
                "teleprompter_app.ui.main_window.probe_recording_capabilities",
                return_value=recording,
            ),
        ):
            merged = MainWindow._ensure_recording_capabilities(native)

        self.assertEqual(merged.discovery_backend, "windows_native")
        self.assertEqual(merged.video_encoders, (encoder,))
        self.assertEqual(merged.hardware_accels, ("cuda",))

    def test_controller_loads_profile_for_persisted_hardware_encoder(self):
        native = SystemProfile(discovery_backend="windows_native")
        encoder = VideoEncoderProfile(
            "hevc_nvenc",
            "NVIDIA HEVC",
            "hardware",
            "nvidia",
            "hevc",
            False,
            True,
        )
        recording = SystemProfile(video_encoders=(encoder,))
        controller = type("Controller", (), {})()
        controller.system_profile = native
        controller.window = type("Window", (), {})()

        with (
            patch(
                "teleprompter_app.app.resolve_media_tool",
                return_value="Driver/ffmpeg.exe",
            ),
            patch(
                "teleprompter_app.app.probe_recording_capabilities",
                return_value=recording,
            ),
        ):
            TeleprompterController._ensure_recording_capabilities(
                controller, "hevc_nvenc"
            )

        self.assertIsNotNone(
            controller.system_profile.encoder_by_name("hevc_nvenc")
        )
        self.assertEqual(controller.window.system_profile, controller.system_profile)


if __name__ == "__main__":
    unittest.main()
