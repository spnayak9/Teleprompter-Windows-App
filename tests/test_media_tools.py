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

    def test_startup_exit_does_not_construct_controller_or_probe_devices(self):
        from teleprompter_app import main

        selector = patch.object(main, "BackendSelectionDialog")
        with patch.object(main, "QApplication"), selector as dialog_type, patch.object(
            main, "TeleprompterController"
        ) as controller, patch.object(main, "DeviceManager") as manager, patch.object(
            main,
            "load_discovery_preferences",
            return_value={"mode": "windows_native", "prompt_on_launch": True},
        ):
            dialog_type.return_value.exec.return_value = main.QDialog.Rejected
            self.assertEqual(main.main(), 0)
            controller.assert_not_called()
            manager.assert_not_called()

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

    def test_video_command_can_return_live_preview_from_same_input(self):
        from teleprompter_app.recording import ffmpeg_commands
        from teleprompter_app.system_profile import CameraProfile
        from teleprompter_app.utils.config import AppSettings

        settings = AppSettings(video_encoder_type="copy", video_codec_mode="copy")
        camera = CameraProfile("Test camera", "Test camera", 0)
        with patch.object(ffmpeg_commands, "resolve_media_tool", return_value=str(self.binary)):
            command = ffmpeg_commands.build_video_command(
                "ffmpeg",
                settings,
                camera,
                Path("test.mkv"),
                preview_size=(640, 360),
            )

        output_index = command.index("test.mkv")
        self.assertEqual(command[output_index + 1:output_index + 5], ["-map", "0:v:0", "-an", "-vf"])
        self.assertTrue(any("scale=640:360" in part for part in command))
        self.assertEqual(command[-2:], ["rawvideo", "pipe:1"])
        self.assertNotIn("-use_wallclock_as_timestamps", command)
        output_index = command.index("test.mkv")
        fps_mode_index = command.index("-fps_mode")
        self.assertLess(fps_mode_index, output_index)
        self.assertEqual(command[fps_mode_index:fps_mode_index + 2], ["-fps_mode", "cfr"])

    def test_video_command_uses_discovered_mode_for_virtual_camera(self):
        from teleprompter_app.recording import ffmpeg_commands
        from teleprompter_app.system_profile import CameraMode, CameraProfile
        from teleprompter_app.utils.config import AppSettings

        settings = AppSettings(
            resolution="1280x720",
            fps=30.0,
            pixel_format="yuv420p",
            input_format_kind="pixel_format",
            video_encoder_type="copy",
            video_codec_mode="copy",
        )
        camera = CameraProfile(
            "Smart Connect Camera",
            "Smart Connect Camera",
            0,
            capability_source="windows_media_foundation",
            formats=(CameraMode(640, 480, 29.97, "mjpeg", "vcodec"),),
        )
        with patch.object(ffmpeg_commands, "resolve_media_tool", return_value=str(self.binary)):
            command = ffmpeg_commands.build_video_command("ffmpeg", settings, camera, Path("test.mkv"))

        self.assertIn("-video_size", command)
        self.assertEqual(command[command.index("-video_size") + 1], "640x480")
        self.assertEqual(command[command.index("-framerate") + 1], "29.97")
        self.assertNotIn("-pixel_format", command)
        self.assertNotIn("-vcodec", command)

    def test_virtual_camera_leaves_directshow_mode_unset(self):
        from teleprompter_app.recording import ffmpeg_commands
        from teleprompter_app.system_profile import CameraProfile
        from teleprompter_app.utils.config import AppSettings

        camera = CameraProfile(
            "Smart Connect Camera",
            "Smart Connect Camera",
            0,
            symbolic_link=r"\\?\root#camera#0000\global",
            capability_source="windows_media_foundation",
        )
        settings = AppSettings(resolution="1280x720", fps=30.0)
        with patch.object(ffmpeg_commands, "resolve_media_tool", return_value=str(self.binary)):
            command = ffmpeg_commands.build_video_command("ffmpeg", settings, camera, Path("test.mkv"))

        self.assertNotIn("-video_size", command)
        self.assertNotIn("-framerate", command)

    def test_camera_transform_is_applied_to_recording_and_live_pipe(self):
        from teleprompter_app.recording import ffmpeg_commands
        from teleprompter_app.system_profile import CameraProfile
        from teleprompter_app.utils.config import AppSettings

        settings = AppSettings(
            video_encoder_type="copy",
            video_codec_mode="copy",
            camera_transform="hflip",
        )
        camera = CameraProfile("Test camera", "Test camera", 0)
        with patch.object(ffmpeg_commands, "resolve_media_tool", return_value=str(self.binary)):
            command = ffmpeg_commands.build_video_command(
                "ffmpeg", settings, camera, Path("test.mkv"), preview_size=(640, 360)
            )

        self.assertEqual(command.count("hflip"), 1)
        self.assertFalse(any(part.startswith("hflip,scale=") for part in command))
        self.assertIn("libx264", command)

    def test_recording_preview_is_bounded_without_changing_aspect_ratio(self):
        from teleprompter_app.recording.ffmpeg_commands import bounded_preview_size

        self.assertEqual(bounded_preview_size((1280, 720)), (640, 360))
        self.assertEqual(bounded_preview_size((640, 360)), (640, 360))
        self.assertEqual(bounded_preview_size((854, 480)), (640, 358))


if __name__ == "__main__":
    unittest.main()
