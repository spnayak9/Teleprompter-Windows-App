# Logging and Diagnostics

The application configures Python’s standard `logging` package once at startup through `teleprompter_app.utils.logger.configure_logging`. Each launch receives a unique session directory under `logs/YYYY-MM-DD/session_<timestamp>_<id>/`; existing sessions are never overwritten.

Every entry uses a local, timezone-aware ISO-8601 timestamp with milliseconds, process ID, thread name, session ID, logger name, function, and source line. The consolidated `application.log` receives all events, while `errors.log` contains `ERROR` and `CRITICAL` records. Rotating handlers use a 10 MB limit and five backups.

Module-specific files are routed for startup, device discovery, camera/preview, audio, recording, speech recognition, teleprompter alignment, subtitles, FFmpeg, native Windows discovery, and configuration. Modules should continue to use `logging.getLogger(__name__)`; they should not install their own handlers.

Unhandled main-thread and worker-thread exceptions are recorded with complete tracebacks. A session summary is written atomically at startup and shutdown and includes platform, Python version, timezone, duration, and warning/error counts. If the process terminates unexpectedly, the last summary remains marked `incomplete`.

Logging defaults to `INFO`; pass a different level to `configure_logging` for development diagnostics. A custom directory can be supplied for packaged or portable deployments. The logging system falls back to the system temporary directory if the configured location is unavailable.

Do not log raw audio/video, complete scripts, recognized speech, credentials, or secrets. FFmpeg commands and device paths should be sanitized before adding new diagnostic messages. Logs remain local and are excluded from Git by `.gitignore`.

Known limitation: native C++ faults and forced process termination cannot be captured reliably by Python exception hooks; native components should report HRESULTs or structured diagnostics through their existing boundary.
