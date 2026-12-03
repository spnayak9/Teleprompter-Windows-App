"""Create and inspect selectable discovery backends."""

from __future__ import annotations

from .base_backend import DeviceDiscoveryBackend
from .legacy_ffmpeg_backend import LegacyFFmpegBackend
from .windows_native_backend import WindowsNativeBackend


class BackendFactory:
    _types = {
        WindowsNativeBackend.key: WindowsNativeBackend,
        LegacyFFmpegBackend.key: LegacyFFmpegBackend,
    }

    @classmethod
    def create(cls, key: str) -> DeviceDiscoveryBackend:
        backend_type = cls._types.get(key)
        if backend_type is None:
            raise ValueError(f"Unknown device discovery backend: {key}")
        return backend_type()

    @classmethod
    def availability(cls) -> dict[str, tuple[bool, str]]:
        return {key: backend_type.availability() for key, backend_type in cls._types.items()}

    @classmethod
    def backend_types(cls):  # noqa: ANN206
        return tuple(cls._types.values())
