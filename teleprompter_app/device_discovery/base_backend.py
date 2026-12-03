"""Common contract for independently selectable discovery engines."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable

from teleprompter_app.system_profile import SystemProfile

from .capability_models import BackendCapabilities
from .device_models import AudioDevice, CameraDevice

DeviceEventCallback = Callable[[str, str, str], None]


class DeviceDiscoveryBackend(ABC):
    key: str
    label: str
    description: str

    @classmethod
    @abstractmethod
    def availability(cls) -> tuple[bool, str]: ...

    @property
    @abstractmethod
    def capabilities(self) -> BackendCapabilities: ...

    @abstractmethod
    def initialize(self) -> None: ...

    @abstractmethod
    def enumerate_cameras(self) -> tuple[CameraDevice, ...]: ...

    @abstractmethod
    def enumerate_microphones(self) -> tuple[AudioDevice, ...]: ...

    @abstractmethod
    def get_camera_capabilities(self, device_id: str): ...  # noqa: ANN201

    @abstractmethod
    def get_audio_capabilities(self, device_id: str): ...  # noqa: ANN201

    @abstractmethod
    def refresh_devices(self, device_kind: str | None = None) -> SystemProfile: ...

    @abstractmethod
    def build_system_profile(self) -> SystemProfile: ...

    @abstractmethod
    def start_device_monitoring(self, callback: DeviceEventCallback) -> None: ...

    @abstractmethod
    def stop_device_monitoring(self) -> None: ...

    @abstractmethod
    def shutdown(self) -> None: ...
