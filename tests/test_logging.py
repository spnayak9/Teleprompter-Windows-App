import logging
import tempfile
import unittest
from pathlib import Path

from teleprompter_app.utils.logger import configure_logging, shutdown_logging


class LoggingTests(unittest.TestCase):
    def tearDown(self):
        shutdown_logging()

    def test_creates_unique_session_logs_and_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            context = configure_logging(log_directory=directory)
            logging.getLogger("teleprompter_app.test").warning("diagnostic warning")
            self.assertTrue((context.session_dir / "application.log").exists())
            self.assertTrue((context.session_dir / "errors.log").exists())
            self.assertTrue((context.session_dir / "session_summary.json").exists())
            self.assertIn("diagnostic warning", (context.session_dir / "application.log").read_text(encoding="utf-8"))
            shutdown_logging()
            self.assertIn('"incomplete": false', (context.session_dir / "session_summary.json").read_text(encoding="utf-8"))

    def test_error_log_contains_errors_only(self):
        with tempfile.TemporaryDirectory() as directory:
            context = configure_logging(log_directory=directory)
            logger = logging.getLogger("teleprompter_app.test")
            logger.info("normal")
            logger.error("failure")
            logging.shutdown()
            content = (context.session_dir / "errors.log").read_text(encoding="utf-8")
            self.assertNotIn("normal", content)
            self.assertIn("failure", content)


if __name__ == "__main__":
    unittest.main()
