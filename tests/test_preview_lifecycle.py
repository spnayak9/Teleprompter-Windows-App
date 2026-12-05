"""Preview thread ownership regressions."""

import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import cv2

from teleprompter_app.preview import PreviewController, release_capture_safely
from teleprompter_app.recording.ffmpeg_process import FFmpegProcessWorker


class PreviewLifecycleTests(unittest.TestCase):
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
        self.assertIsNone(controller._worker)
        self.assertIn(worker, controller._retired_workers)
        worker.deleteLater.assert_not_called()

        worker.isRunning.return_value = False
        controller._on_worker_finished(worker)
        self.assertNotIn(worker, controller._retired_workers)
        worker.deleteLater.assert_called_once_with()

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
