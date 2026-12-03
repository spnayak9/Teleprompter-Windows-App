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
        driver = patch.object(media_tools, "DRIVER_DIR", Path.cwd() / "missing-test-driver")
        driver.start()
        self.addCleanup(driver.stop)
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

    def test_driver_folder_precedes_environment_and_path(self):
        driver = media_tools.PROJECT_ROOT / "Driver"
        expected = driver / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        with patch.object(media_tools, "DRIVER_DIR", driver), patch.dict(
            os.environ, {"FFMPEG_PATH": "C:/wrong/ffmpeg.exe"}
        ), patch.object(media_tools.shutil, "which") as which:
            resolved = media_tools.resolve_media_tool("ffmpeg")

        self.assertEqual(resolved, str(expected.resolve()))
        which.assert_not_called()

    def test_driver_folder_resolves_all_three_programs(self):
        driver = media_tools.PROJECT_ROOT / "Driver"
        with patch.object(media_tools, "DRIVER_DIR", driver):
            for name in ("ffmpeg", "ffprobe", "ffplay"):
                expected = driver / (f"{name}.exe" if os.name == "nt" else name)
                self.assertEqual(media_tools.resolve_media_tool(name), str(expected.resolve()))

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
        with patch.object(media_tools.shutil, "which", return_value=None), patch.object(
            media_tools, "_find_with_windows_where", return_value=None
        ):
            with self.assertRaisesRegex(media_tools.MediaToolNotFoundError, "FFMPEG_PATH"):
                media_tools.resolve_media_tool("ffmpeg")

    def test_windows_where_finds_ffmpeg_on_path(self):
        completed = media_tools.subprocess.CompletedProcess(
            ["where.exe", "ffmpeg"], 0, stdout=f'"{self.binary}"\n', stderr=""
        )
        with patch.object(media_tools.os, "name", "nt"), patch.object(
            media_tools.subprocess, "run", return_value=completed
        ), patch.object(media_tools.Path, "is_file", return_value=True):
            found = media_tools._find_with_windows_where("ffmpeg")

        self.assertEqual(found, str(self.binary.resolve()))

    def test_resolver_uses_windows_where_after_path_lookup(self):
        with patch.object(media_tools.shutil, "which", return_value=None), patch.object(
            media_tools, "_find_with_windows_where", return_value=str(self.binary)
        ) as where:
            found = media_tools.resolve_media_tool("ffmpeg")

        self.assertEqual(found, str(self.binary))
        where.assert_called_once_with("ffmpeg")

    def test_ffmpeg_check_returns_path_when_installed(self):
        with patch.object(media_tools, "resolve_media_tool", return_value=str(self.binary)) as resolve:
            result = media_tools.check_ffmpeg_installation("Windows")

        self.assertEqual(result, str(self.binary))
        self.assertEqual(os.environ["FFMPEG_PATH"], str(self.binary))
        resolve.assert_called_once_with("ffmpeg")

    def test_ffmpeg_check_detects_windows_and_instructs_user(self):
        with patch.object(media_tools.platform, "system", return_value="Windows"), patch.object(
            media_tools, "resolve_media_tool", side_effect=media_tools.MediaToolNotFoundError("missing")
        ):
            with self.assertRaises(media_tools.MediaToolNotFoundError) as raised:
                media_tools.check_ffmpeg_installation()

        message = str(raised.exception)
        self.assertIn("not found on Windows", message)
        self.assertIn("Driver folder", message)
        self.assertIn("ffprobe.exe", message)

    def test_ffmpeg_check_gives_linux_install_command(self):
        with patch.object(
            media_tools, "resolve_media_tool", side_effect=media_tools.MediaToolNotFoundError("missing")
        ):
            with self.assertRaisesRegex(media_tools.MediaToolNotFoundError, "sudo apt install ffmpeg"):
                media_tools.check_ffmpeg_installation("Linux")

    def test_ffmpeg_check_always_runs_finally_block(self):
        with patch.object(media_tools, "resolve_media_tool", return_value=str(self.binary)), patch.object(
            media_tools.logger, "debug"
        ) as debug:
            media_tools.check_ffmpeg_installation("Windows")

        debug.assert_called_once_with("Completed FFmpeg prerequisite check on %s", "Windows")

    def test_startup_reports_missing_tool_without_constructing_controller(self):
        from teleprompter_app import main

        with patch.object(main, "QApplication"), patch.object(main, "QMessageBox") as box, patch.object(
            main, "TeleprompterController"
        ) as controller, patch.object(
            main, "check_ffmpeg_installation", side_effect=media_tools.MediaToolNotFoundError("Install FFmpeg")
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
