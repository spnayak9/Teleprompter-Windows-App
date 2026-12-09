"""Small localhost JSON bridge for native front ends.

The bridge deliberately has no Qt dependency.  It can therefore remain alive
while the PySide6 UI is replaced incrementally by a WinUI 3 shell.
"""

from __future__ import annotations

import json
import logging
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any, Callable

logger = logging.getLogger(__name__)


class _Handler(BaseHTTPRequestHandler):
    server_version = "TeleprompterIPC/1"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        logger.debug("IPC %s", format, *args)

    @property
    def bridge(self) -> "TeleprompterIpcServer":
        return self.server.bridge  # type: ignore[attr-defined]

    def _write(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._write(HTTPStatus.OK, {"ok": True, "service": "ai-teleprompter", "protocol": 1})
        elif self.path == "/state":
            self._write(HTTPStatus.OK, self.bridge.snapshot())
        elif self.path.startswith("/preview.jpg"):
            image = self.bridge.preview_jpeg()
            if not image:
                self.send_response(HTTPStatus.NO_CONTENT)
                self.end_headers()
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Content-Length", str(len(image)))
            self.end_headers()
            self.wfile.write(image)
        else:
            self._write(HTTPStatus.NOT_FOUND, {"error": "unknown endpoint"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/command":
            self._write(HTTPStatus.NOT_FOUND, {"error": "unknown endpoint"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(payload, dict) or not isinstance(payload.get("name"), str):
                raise ValueError("command payload must contain a string name")
            request_id = payload.get("request_id") or uuid.uuid4().hex
            self.bridge.dispatch(payload["name"], payload.get("args", {}))
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            self._write(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001 - convert backend failures to protocol errors
            logger.exception("IPC command failed")
            self._write(HTTPStatus.INTERNAL_SERVER_ERROR, {"accepted": False, "error": str(exc)})
            return
        self._write(HTTPStatus.ACCEPTED, {"accepted": True, "request_id": request_id, "protocol": 1})


class TeleprompterIpcServer:
    """Threaded localhost HTTP server for WinUI and future native clients."""

    def __init__(
        self,
        snapshot: Callable[[], dict[str, Any]],
        command: Callable[[str, dict[str, Any]], None],
        preview_jpeg: Callable[[], bytes | None] | None = None,
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        self._snapshot = snapshot
        self._command = command
        self._preview_jpeg = preview_jpeg or (lambda: None)
        self._httpd = ThreadingHTTPServer((host, port), _Handler)
        self._httpd.bridge = self  # type: ignore[attr-defined]
        self._thread: Thread | None = None

    @property
    def address(self) -> tuple[str, int]:
        return self._httpd.server_address

    def snapshot(self) -> dict[str, Any]:
        return self._snapshot()

    def dispatch(self, name: str, args: dict[str, Any]) -> None:
        self._command(name, args)

    def preview_jpeg(self) -> bytes | None:
        return self._preview_jpeg()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = Thread(target=self._httpd.serve_forever, name="TeleprompterIPC", daemon=True)
        self._thread.start()
        logger.info("WinUI IPC bridge listening on http://%s:%s", *self.address)

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        self._thread = None
