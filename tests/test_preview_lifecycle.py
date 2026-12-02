"""Preview thread ownership regressions."""

import unittest
from unittest.mock import Mock

from teleprompter_app.preview import PreviewController


class PreviewLifecycleTests(unittest.TestCase):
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
