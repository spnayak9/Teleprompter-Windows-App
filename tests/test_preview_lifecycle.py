"""Preview thread ownership regressions."""

import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2

from teleprompter_app.app import TeleprompterController
from teleprompter_app.preview import (
    PreviewController,
    PreviewWorker,
    release_capture_safely,
)
from teleprompter_app.recording.ffmpeg_process import FFmpegProcessWorker
from teleprompter_app.utils.config import AppSettings


class PreviewLifecycleTests(unittest.TestCase):
    def test_black_color_then_camera_reapplies_transparent_document(self):
        controller = SimpleNamespace(
            settings=AppSettings(
                preview_background_mode="color",
                background_color="#000000",
                use_camera_background=False,
            ),
            settings_manager=Mock(),
            window=Mock(),
            _preview_initialized=True,
            _update_preview_state=Mock(),
        )
        controller.apply_settings = lambda updates: TeleprompterController.apply_settings(
            controller, updates
        )

        TeleprompterController._on_background_mode_changed(controller, "camera")

        applied = controller.window.apply_settings.call_args.args[0]
        self.assertEqual(applied.preview_background_mode, "camera")
        self.assertTrue(applied.use_camera_background)
        controller._update_preview_state.assert_called_once_with()

    def test_stop_requested_before_camera_open_prevents_late_restart(self):
        worker = PreviewWorker(0)
        worker.request_stop()

        with patch("teleprompter_app.preview.cv2.VideoCapture") as video_capture:
            worker.run()

        video_capture.assert_not_called()

    def test_audio_setting_change_does_not_restart_camera_preview(self):
        controller = SimpleNamespace(
            settings=AppSettings(preview_background_mode="camera"),
            settings_manager=Mock(),
            window=Mock(),
            _preview_initialized=True,
            _update_preview_state=Mock(),
        )

        TeleprompterController.apply_settings(
            controller, {"speech_sample_rate": 44100}
        )

        controller._update_preview_state.assert_not_called()

    def test_config_save_reapplies_loaded_preview_changes(self):
        loaded = AppSettings(preview_background_mode="camera")
        controller = SimpleNamespace(
            settings_manager=Mock(load=Mock(return_value=loaded)),
            apply_settings=Mock(),
        )

        TeleprompterController._on_config_saved(controller)

        controller.apply_settings.assert_called_once_with(loaded.to_dict())

    def test_camera_release_error_does_not_escape_shutdown(self):
        capture = Mock()
        capture.release.side_effect = cv2.error("camera driver already stopped")

        with self.assertLogs("teleprompter_app.preview", level="WARNING") as logs:
            release_capture_safely(capture)

        capture.release.assert_called_once_with()
        self.assertIn("OpenCV camera release failed", logs.output[0])

    def test_ffmpeg_preview_reader_reassembles_partial_pipe_reads(self):
        class PartialStream(BytesIO):
            def read(self, size=-1):
                return super().read(min(size, 2))

        self.assertEqual(
            FFmpegProcessWorker._read_exact(PartialStream(b"abcdef"), 6),
            b"abcdef",
        )

    def test_ffmpeg_preview_reader_drains_pipe_after_stop(self):
        stream = BytesIO(b"abcdef")
        worker = FFmpegProcessWorker([], preview_size=(1, 1))
        worker.process = SimpleNamespace(stdout=stream)
        worker._stop_requested = True

        worker._read_preview_frames()

        self.assertEqual(stream.tell(), 6)

    def test_nonblocking_stop_retains_running_worker_until_finished(self):
        controller = PreviewController()
        worker = Mock()
        worker.isRunning.return_value = True
        controller._worker = worker

        controller.stop(wait=False)

        worker.request_stop.assert_called_once_with()
        self.assertIs(controller._worker, worker)
        self.assertFalse(controller.is_running())
        worker.deleteLater.assert_not_called()

        worker.isRunning.return_value = False
        controller._on_worker_finished(worker)
        self.assertIsNone(controller._worker)
        worker.deleteLater.assert_called_once_with()

    def test_camera_switch_waits_for_previous_worker_to_finish(self):
        controller = PreviewController()
        worker = Mock()
        worker.isRunning.return_value = True
        controller._worker = worker
        controller._worker_config = (0, 640, 360)

        controller.start(1, 640, 360)

        worker.request_stop.assert_called_once_with()
        self.assertIs(controller._worker, worker)
        self.assertEqual(controller._pending_start, (1, 640, 360))

    def test_unchanged_camera_configuration_does_not_restart_worker(self):
        controller = PreviewController()
        worker = Mock()
        worker.isRunning.return_value = True
        controller._worker = worker
        controller._worker_config = (0, 640, 360)
        controller._accept_frames = True

        controller.start(0, 640, 360)

        worker.request_stop.assert_not_called()
        self.assertIsNone(controller._pending_start)

    def test_camera_mode_restarts_worker_that_color_mode_is_stopping(self):
        controller = PreviewController()
        worker = Mock()
        worker.isRunning.return_value = True
        controller._worker = worker
        controller._worker_config = (0, 640, 360)
        controller._accept_frames = False

        controller.start(0, 640, 360)

        worker.request_stop.assert_called_once_with()
        self.assertEqual(controller._pending_start, (0, 640, 360))
        self.assertFalse(controller._accept_frames)

    def test_shutdown_joins_active_and_retired_workers(self):
        controller = PreviewController()
        active = Mock()
        retired = Mock()
        active.isRunning.return_value = True
        retired.isRunning.return_value = True
        controller._worker = active
        controller._retired_workers.add(retired)

        controller.shutdown()

        active.request_stop.assert_called_once_with()
        retired.request_stop.assert_called_once_with()
        active.wait.assert_called_once_with()
        retired.wait.assert_called_once_with()
        self.assertIsNone(controller._worker)
        self.assertFalse(controller._retired_workers)


if __name__ == "__main__":
    unittest.main()
