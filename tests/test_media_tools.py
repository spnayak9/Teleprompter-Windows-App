"""Discovery regressions; no real camera, FFmpeg process, or GUI is started."""

import os
from pathlib import Path
import unittest
from unittest.mock import patch

from teleprompter_app.utils import media_tools


class MediaToolTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"FFMPEG_PATH": "", "FFPROBE_PATH": ""})
        env.start()
        self.addCleanup(env.stop)
        self.binary = Path.cwd() / "example tools" / "ffmpeg.exe"

    def test_environment_path_with_spaces(self):
        with patch.dict(os.environ, {"FFMPEG_PATH": str(self.binary)}), patch.object(
            media_tools.shutil, "which", return_value=str(self.binary)
        ) as which:
            self.assertEqual(media_tools.resolve_media_tool("ffmpeg"), str(self.binary))
            which.assert_called_once_with(str(self.binary))

    def test_explicit_path_overrides_environment(self):
        with patch.dict(os.environ, {"FFMPEG_PATH": "wrong"}), patch.object(
            media_tools.shutil, "which", return_value=str(self.binary)
        ) as which:
            media_tools.resolve_media_tool("ffmpeg", str(self.binary))
            which.assert_called_once_with(str(self.binary))

    def test_invalid_override_does_not_fall_back(self):
        with patch.dict(os.environ, {"FFMPEG_PATH": "missing.exe"}), patch.object(
            media_tools.shutil, "which", return_value=None
        ) as which:
            with self.assertRaisesRegex(media_tools.MediaToolNotFoundError, "Correct FFMPEG_PATH"):
                media_tools.resolve_media_tool("ffmpeg")
            which.assert_called_once_with("missing.exe")

    def test_bundled_tool_precedes_path(self):
        filename = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        bundled = media_tools.PROJECT_ROOT / "tools" / "ffmpeg" / "bin" / filename
        with patch.object(media_tools.shutil, "which", return_value=str(bundled)) as which:
            self.assertEqual(media_tools.resolve_media_tool("ffmpeg"), str(bundled))
            which.assert_called_once_with(str(bundled))

    def test_path_fallback(self):
        with patch.object(media_tools.shutil, "which", side_effect=[None, str(self.binary)]):
            self.assertEqual(media_tools.resolve_media_tool("ffmpeg"), str(self.binary))

    def test_ffprobe_beside_configured_ffmpeg(self):
        filename = "ffprobe.exe" if os.name == "nt" else "ffprobe"
        probe = self.binary.with_name(filename)
        with patch.dict(os.environ, {"FFMPEG_PATH": str(self.binary)}), patch.object(
            media_tools.shutil, "which", side_effect=[str(self.binary), str(probe)]
        ):
            self.assertEqual(media_tools.resolve_media_tool("ffprobe"), str(probe))

    def test_missing_tool_has_actionable_error(self):
        with patch.object(media_tools.shutil, "which", return_value=None):
            with self.assertRaisesRegex(media_tools.MediaToolNotFoundError, "FFMPEG_PATH"):
                media_tools.resolve_media_tool("ffmpeg")

    def test_startup_reports_missing_tool_without_constructing_controller(self):
        from teleprompter_app import main

        with patch.object(main, "QApplication"), patch.object(main, "QMessageBox") as box, patch.object(
            main, "TeleprompterController"
        ) as controller, patch.object(
            main, "resolve_media_tool", side_effect=media_tools.MediaToolNotFoundError("Install FFmpeg")
        ):
            self.assertEqual(main.main(), 1)
            controller.assert_not_called()
            box.critical.assert_called_once_with(None, "FFmpeg setup required", "Install FFmpeg")

    def test_recording_commands_use_resolved_executable(self):
        from teleprompter_app.recording import ffmpeg_commands
        from teleprompter_app.system_profile import CameraProfile
        from teleprompter_app.utils.config import AppSettings

        settings = AppSettings(audio_device="Test microphone")
        camera = CameraProfile("Test camera", "Test camera", 0)
        with patch.object(ffmpeg_commands, "resolve_media_tool", return_value=str(self.binary)):
            video = ffmpeg_commands.build_video_command("ffmpeg", settings, camera, Path("test.mkv"))
            audio = ffmpeg_commands.build_audio_command("ffmpeg", settings, Path("test.flac"))
        self.assertEqual(video[0], str(self.binary))
        self.assertEqual(audio[0], str(self.binary))


if __name__ == "__main__":
    unittest.main()
