"""Lifecycle and refresh coordination for the active discovery backend."""

from __future__ import annotations

import logging
from threading import Lock, Thread, current_thread

from PySide6.QtCore import QObject, Signal

from teleprompter_app.system_profile import SystemProfile

from .base_backend import DeviceDiscoveryBackend

logger = logging.getLogger(__name__)


class DeviceManager(QObject):
    devices_changed = Signal(str, str, str)
    profile_refreshed = Signal(object)
    refresh_failed = Signal(str)

    def __init__(self, backend: DeviceDiscoveryBackend) -> None:
        super().__init__()
        self.backend = backend
        self.profile = SystemProfile()
        self._refresh_lock = Lock()
        self._refresh_thread: Thread | None = None

    def initialize_and_discover(self) -> SystemProfile:
        self.backend.initialize()
        self.profile = self.backend.build_system_profile()
        return self.profile

    def start_monitoring(self) -> None:
        if not self.backend.capabilities.real_time_monitoring:
            return
        self.backend.start_device_monitoring(self._on_native_event)

    def _on_native_event(self, kind: str, action: str, device_id: str) -> None:
        logger.info(
            "DEVICE_NOTIFICATION backend=%s kind=%s action=%s id=%s",
            self.backend.key,
            kind,
            action,
            device_id,
        )
        self.devices_changed.emit(kind, action, device_id)
        self.refresh_async(kind)

    def refresh_async(self, device_kind: str | None = None) -> None:
        if not self._refresh_lock.acquire(blocking=False):
            return

        def refresh() -> None:
            try:
                self.profile = self.backend.refresh_devices(device_kind)
            except Exception as exc:
                logger.exception("DEVICE_REFRESH_FAILED backend=%s", self.backend.key)
                self.refresh_failed.emit(str(exc))
            else:
                self.profile_refreshed.emit(self.profile)
            finally:
                self._refresh_lock.release()

        self._refresh_thread = Thread(
            target=refresh, name="DeviceDiscoveryRefresh", daemon=True
        )
        self._refresh_thread.start()

    def shutdown(self) -> None:
        self.backend.stop_device_monitoring()
        thread = self._refresh_thread
        if thread and thread.is_alive() and thread is not current_thread():
            thread.join()
        self.backend.shutdown()
