"""Central logging and diagnostics for the desktop application.

The setup is intentionally based on the standard library so it also works in
the packaged application.  A launch gets its own directory and is never
overwritten by a later launch.
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import platform
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_context: "LoggingContext | None" = None


class _SessionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.session_id = _context.session_id[:8] if _context else "no-session"
        return True


class _CountFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if _context:
            if record.levelno >= logging.CRITICAL:
                _context.counts["critical"] += 1
            elif record.levelno >= logging.ERROR:
                _context.counts["error"] += 1
            elif record.levelno >= logging.WARNING:
                _context.counts["warning"] += 1
        return True


class _IsoFormatter(logging.Formatter):
    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:  # noqa: N802
        stamp = datetime.fromtimestamp(record.created, tz=timezone.utc).astimezone()
        return stamp.isoformat(timespec="milliseconds")

    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        return (
            f"{message} | PID={record.process} | Thread={record.threadName} "
            f"| Session={getattr(record, 'session_id', 'no-session')} "
            f"| Module={record.name} | Function={record.funcName} | Line={record.lineno}"
        )


class _LoggerNameFilter(logging.Filter):
    def __init__(self, prefixes: tuple[str, ...]) -> None:
        super().__init__()
        self.prefixes = prefixes

    def filter(self, record: logging.LogRecord) -> bool:
        return record.name.startswith(self.prefixes)


class LoggingContext:
    def __init__(self, root: Path, level: int) -> None:
        self.session_id = uuid.uuid4().hex
        self.started_at = datetime.now().astimezone()
        self.started_monotonic = time.perf_counter()
        date_dir = self.started_at.strftime("%Y-%m-%d")
        stamp = self.started_at.strftime("%Y-%m-%d_%H-%M-%S_%z")
        self.session_dir = root / date_dir / f"session_{stamp}_{self.session_id[:8]}"
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.summary_path = self.session_dir / "session_summary.json"
        self.counts = {"warning": 0, "error": 0, "critical": 0}
        self._handlers: list[logging.Handler] = []
        self._install(level)

    def _install(self, level: int) -> None:
        formatter = _IsoFormatter("%(asctime)s | %(levelname)s | %(message)s")
        session_filter = _SessionFilter()
        count_filter = _CountFilter()
        root_logger = logging.getLogger()
        root_logger.setLevel(level)
        for old in list(root_logger.handlers):
            if getattr(old, "_teleprompter_handler", False):
                root_logger.removeHandler(old)
                old.close()

        def file_handler(name: str, minimum: int = logging.DEBUG, logger_filter: logging.Filter | None = None):
            handler = RotatingFileHandler(
                self.session_dir / name,
                maxBytes=10 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            handler.setLevel(minimum)
            handler.setFormatter(formatter)
            handler.addFilter(session_filter)
            if logger_filter:
                handler.addFilter(logger_filter)
            handler._teleprompter_handler = True  # type: ignore[attr-defined]
            root_logger.addHandler(handler)
            self._handlers.append(handler)
            return handler

        console = logging.StreamHandler()
        console.setLevel(level)
        console.setFormatter(formatter)
        console.addFilter(session_filter)
        console.addFilter(count_filter)
        console._teleprompter_handler = True  # type: ignore[attr-defined]
        root_logger.addHandler(console)
        self._handlers.append(console)
        file_handler("application.log")
        file_handler("errors.log", logging.ERROR)
        file_handler("startup.log", logging.DEBUG, _LoggerNameFilter(("teleprompter_app.main",)))
        for name, prefixes in {
            "device_discovery.log": ("teleprompter_app.device_discovery", "teleprompter_app.system_probe"),
            "camera.log": ("teleprompter_app.preview", "teleprompter_app.camera_mapper"),
            "audio.log": ("teleprompter_app.audio",),
            "recording.log": ("teleprompter_app.recording",),
            "speech_recognition.log": ("teleprompter_app.speech",),
            "teleprompter.log": ("teleprompter_app.app", "teleprompter_app.core"),
            "subtitles.log": ("teleprompter_app.recording.subtitle",),
            "ffmpeg.log": ("teleprompter_app.utils.media_tools", "teleprompter_app.recording.ffmpeg"),
            "native_windows.log": ("teleprompter_app.device_discovery.windows_native",),
            "configuration.log": ("teleprompter_app.utils.config", "teleprompter_app.ui_config"),
        }.items():
            file_handler(name, logging.DEBUG, _LoggerNameFilter(prefixes))

        logging.captureWarnings(True)
        sys.excepthook = _handle_exception
        threading.excepthook = _handle_thread_exception
        self.write_summary(incomplete=True)

    def write_summary(self, incomplete: bool) -> None:
        summary: dict[str, Any] = {
            "session_id": self.session_id,
            "started_at": self.started_at.isoformat(timespec="milliseconds"),
            "ended_at": datetime.now().astimezone().isoformat(timespec="milliseconds") if not incomplete else None,
            "timezone": str(self.started_at.tzinfo),
            "python": sys.version,
            "platform": platform.platform(),
            "pid": os.getpid(),
            "duration_seconds": round(time.perf_counter() - self.started_monotonic, 3),
            "incomplete": incomplete,
            "counts": self.counts,
        }
        # Test fixtures and external cleanup tools can remove a session
        # directory while the process is still shutting down. Recreate it
        # when possible so the final summary remains atomic; if the location
        # is no longer writable, shutdown must still complete cleanly.
        try:
            self.session_dir.mkdir(parents=True, exist_ok=True)
            temporary = self.summary_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(summary, indent=2), encoding="utf-8")
            temporary.replace(self.summary_path)
        except OSError:
            return

    def close(self) -> None:
        try:
            self.write_summary(incomplete=False)
        finally:
            for handler in self._handlers:
                try:
                    handler.flush()
                finally:
                    handler.close()
                    logging.getLogger().removeHandler(handler)
            self._handlers.clear()


def _handle_exception(exc_type, exc_value, exc_traceback) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    logging.getLogger("teleprompter_app.crash").critical(
        "Unhandled exception", exc_info=(exc_type, exc_value, exc_traceback)
    )


def _handle_thread_exception(args: threading.ExceptHookArgs) -> None:
    logging.getLogger("teleprompter_app.thread").critical(
        "Unhandled exception in thread %s", args.thread.name if args.thread else "unknown", exc_info=(args.exc_type, args.exc_value, args.exc_traceback)
    )


def configure_logging(level: int = logging.INFO, log_directory: str | Path | None = None) -> LoggingContext:
    """Configure one diagnostic session and return its context."""
    global _context
    if _context is not None:
        return _context
    root = Path(log_directory) if log_directory else Path(__file__).resolve().parents[2] / "logs"
    try:
        _context = LoggingContext(root, level)
    except OSError:
        # A writable fallback keeps startup diagnostics available in packaged builds.
        fallback = Path(os.environ.get("TEMP", ".")) / "ai-teleprompter-logs"
        _context = LoggingContext(fallback, level)
    logging.getLogger("teleprompter_app.startup").info(
        "Application logging initialized: session=%s directory=%s", _context.session_id, _context.session_dir
    )
    return _context


def shutdown_logging() -> None:
    global _context
    if _context is not None:
        _context.close()
        _context = None


atexit.register(shutdown_logging)
