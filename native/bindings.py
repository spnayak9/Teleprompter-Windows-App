"""ctypes binding for the Windows native discovery DLL."""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
NATIVE_EVENT_CALLBACK = ctypes.CFUNCTYPE(
    None,
    ctypes.c_wchar_p,
    ctypes.c_wchar_p,
    ctypes.c_wchar_p,
    ctypes.c_void_p,
)


def dll_candidates() -> tuple[Path, ...]:
    candidates: list[Path] = []
    configured = os.environ.get("WINDOWS_MEDIA_DLL", "").strip().strip('"')
    if configured:
        candidates.append(Path(configured).expanduser())
    bundle_root = Path(getattr(sys, "_MEIPASS", PROJECT_ROOT))
    candidates.extend(
        (
            bundle_root / "native" / "bin" / "windows_media.dll",
            bundle_root / "binaries" / "native" / "windows_media.dll",
            PROJECT_ROOT / "native" / "bin" / "windows_media.dll",
        )
    )
    return tuple(dict.fromkeys(path.resolve() for path in candidates))


class WindowsMediaBindings:
    """Own the DLL handle and all native callback/string lifetimes."""

    def __init__(self, dll_path: Path | None = None) -> None:
        self.dll_path = dll_path or next((path for path in dll_candidates() if path.is_file()), None)
        if self.dll_path is None:
            raise FileNotFoundError(
                "windows_media.dll was not found. Build native/CMakeLists.txt and copy the "
                "64-bit DLL to native/bin/."
            )
        self._dll = ctypes.WinDLL(str(self.dll_path))
        self._callback_ref = None
        self._configure_signatures()

    @classmethod
    def availability(cls) -> tuple[bool, str]:
        if os.name != "nt":
            return False, "The Windows native backend is available only on Windows."
        if ctypes.sizeof(ctypes.c_void_p) != 8:
            return False, "The native backend requires 64-bit Python."
        path = next((candidate for candidate in dll_candidates() if candidate.is_file()), None)
        if not path:
            return False, (
                "64-bit windows_media.dll is missing from native/bin/. Install Visual Studio "
                "2022 Build Tools with Desktop development with C++, then run "
                "powershell -ExecutionPolicy Bypass -File .\\tools\\build_native.ps1."
            )
        try:
            binding = cls(path)
            version = binding.version()
        except (OSError, AttributeError, RuntimeError) as exc:
            return False, f"Native DLL is incompatible: {exc}"
        return True, f"{path} (version {version})"

    def _configure_signatures(self) -> None:
        self._dll.wm_initialize.argtypes = []
        self._dll.wm_initialize.restype = ctypes.c_int
        self._dll.wm_shutdown.argtypes = []
        self._dll.wm_shutdown.restype = None
        self._dll.wm_enumerate_cameras_json.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        self._dll.wm_enumerate_cameras_json.restype = ctypes.c_int
        self._dll.wm_enumerate_audio_json.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        self._dll.wm_enumerate_audio_json.restype = ctypes.c_int
        self._dll.wm_start_camera_capture.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32]
        self._dll.wm_start_camera_capture.restype = ctypes.c_int
        self._dll.wm_read_camera_frame.argtypes = [
            ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        self._dll.wm_read_camera_frame.restype = ctypes.c_int
        self._dll.wm_stop_camera_capture.argtypes = []
        self._dll.wm_stop_camera_capture.restype = None
        self._dll.wm_free_string.argtypes = [ctypes.c_void_p]
        self._dll.wm_free_string.restype = None
        self._dll.wm_get_last_error.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
        self._dll.wm_get_last_error.restype = ctypes.c_int
        self._dll.wm_get_version.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
        self._dll.wm_get_version.restype = ctypes.c_int
        self._dll.wm_start_monitoring.argtypes = [NATIVE_EVENT_CALLBACK, ctypes.c_void_p]
        self._dll.wm_start_monitoring.restype = ctypes.c_int
        self._dll.wm_stop_monitoring.argtypes = []
        self._dll.wm_stop_monitoring.restype = None

    def _error(self, operation: str, code: int) -> RuntimeError:
        buffer = ctypes.create_unicode_buffer(2048)
        self._dll.wm_get_last_error(buffer, len(buffer))
        return RuntimeError(f"{operation} failed ({code}): {buffer.value or 'unknown native error'}")

    def initialize(self) -> None:
        code = self._dll.wm_initialize()
        if code != 0:
            raise self._error("Native initialization", code)

    def version(self) -> str:
        buffer = ctypes.create_unicode_buffer(128)
        code = self._dll.wm_get_version(buffer, len(buffer))
        if code != 0:
            raise self._error("Version query", code)
        return buffer.value

    def _json_call(self, function, operation: str) -> list[dict[str, Any]]:  # noqa: ANN001
        pointer = ctypes.c_void_p()
        code = function(ctypes.byref(pointer))
        if code != 0:
            raise self._error(operation, code)
        if not pointer.value:
            return []
        try:
            text = ctypes.wstring_at(pointer.value)
            payload = json.loads(text)
            if not isinstance(payload, list):
                raise ValueError("native JSON root must be a list")
            return payload
        finally:
            self._dll.wm_free_string(pointer)

    def enumerate_cameras(self) -> list[dict[str, Any]]:
        return self._json_call(self._dll.wm_enumerate_cameras_json, "Camera enumeration")

    def enumerate_audio(self) -> list[dict[str, Any]]:
        return self._json_call(self._dll.wm_enumerate_audio_json, "Audio enumeration")

    def start_camera_capture(self, symbolic_link: str, width: int, height: int) -> None:
        code = self._dll.wm_start_camera_capture(symbolic_link, width, height)
        if code != 0:
            raise self._error("Camera capture start", code)

    def read_camera_frame(self, buffer: Any) -> tuple[int, int, int]:
        bytes_written = ctypes.c_uint32()
        width = ctypes.c_uint32()
        height = ctypes.c_uint32()
        code = self._dll.wm_read_camera_frame(
            buffer, len(buffer), ctypes.byref(bytes_written), ctypes.byref(width), ctypes.byref(height)
        )
        # MF_SOURCE_READER can legitimately return S_FALSE while waiting for
        # the first sample or when a stream tick carries no sample.
        if code == 1:
            return 0, 0, 0
        if code != 0:
            raise self._error("Camera frame read", code)
        return bytes_written.value, width.value, height.value

    def stop_camera_capture(self) -> None:
        self._dll.wm_stop_camera_capture()

    def start_monitoring(self, callback: Callable[[str, str, str], None]) -> None:
        def dispatch(kind, action, device_id, _context):  # noqa: ANN001
            try:
                callback(kind or "device", action or "changed", device_id or "")
            except Exception:
                return

        self._callback_ref = NATIVE_EVENT_CALLBACK(dispatch)
        code = self._dll.wm_start_monitoring(self._callback_ref, None)
        if code != 0:
            self._callback_ref = None
            raise self._error("Device monitoring", code)

    def stop_monitoring(self) -> None:
        self._dll.wm_stop_monitoring()
        self._callback_ref = None

    def shutdown(self) -> None:
        self.stop_monitoring()
        self._dll.wm_shutdown()
