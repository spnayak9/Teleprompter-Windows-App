"""Windows Media Foundation/MMDevice discovery backend."""

from __future__ import annotations

import logging
import time

from native.bindings import WindowsMediaBindings
from teleprompter_app.audio.mic_manager import MicrophoneManager
from teleprompter_app.camera_mapper import detect_opencv_cameras
from teleprompter_app.system_probe import probe_recording_capabilities
from teleprompter_app.system_profile import AudioProfile, CameraMode, CameraProfile, SystemProfile
from teleprompter_app.utils.media_tools import MediaToolNotFoundError, resolve_media_tool

from .base_backend import DeviceDiscoveryBackend, DeviceEventCallback
from .capability_models import AudioCapability, BackendCapabilities, CameraCapability, FrameRate
from .device_models import AudioDevice, CameraDevice
from .exceptions import BackendInitializationError, BackendUnavailableError

logger = logging.getLogger(__name__)


class WindowsNativeBackend(DeviceDiscoveryBackend):
    key = "windows_native"
    label = "Windows Native API"
    description = (
        "Media Foundation camera enumeration and MMDevice/WASAPI audio discovery "
        "with event-driven hardware monitoring."
    )

    def __init__(self, bindings: WindowsMediaBindings | None = None) -> None:
        self._bindings = bindings
        self._cameras: tuple[CameraDevice, ...] = ()
        self._microphones: tuple[AudioDevice, ...] = ()
        self._profile = SystemProfile()
        self._initialized = False

    @classmethod
    def availability(cls) -> tuple[bool, str]:
        return WindowsMediaBindings.availability()

    @property
    def capabilities(self) -> BackendCapabilities:
        return BackendCapabilities(
            real_time_monitoring=True,
            native_camera_media_types=True,
            fractional_frame_rates=True,
            audio_shared_mix_format=True,
            audio_exclusive_validation=True,
            device_identifiers=True,
            supplementary_sources=("OpenCV preview-index mapping",),
        )

    def initialize(self) -> None:
        available, detail = self.availability()
        if not available and self._bindings is None:
            raise BackendUnavailableError(detail)
        try:
            self._bindings = self._bindings or WindowsMediaBindings()
            self._bindings.initialize()
            version = self._bindings.version()
        except Exception as exc:
            raise BackendInitializationError(str(exc)) from exc
        self._initialized = True
        logger.info(
            "DEVICE_BACKEND_INIT backend=%s dll=%s version=%s",
            self.key,
            getattr(self._bindings, "dll_path", "injected binding"),
            version,
        )

    @staticmethod
    def _frame_rate(value: dict | None) -> FrameRate | None:
        if not value:
            return None
        return FrameRate(int(value.get("numerator", 0)), int(value.get("denominator", 1)))

    def _camera_from_payload(self, payload: dict, opencv_index: int) -> CameraDevice:
        capabilities = tuple(
            CameraCapability(
                pixel_format=str(item.get("pixel_format", "unknown")),
                width=int(item.get("width", 0)),
                height=int(item.get("height", 0)),
                frame_rate=self._frame_rate(item.get("frame_rate")) or FrameRate(0, 1),
                frame_rate_min=self._frame_rate(item.get("frame_rate_min")),
                frame_rate_max=self._frame_rate(item.get("frame_rate_max")),
                compressed=bool(item.get("compressed", False)),
                native_type_id=str(item.get("native_type_id", "")),
                source=str(item.get("source", "media_foundation")),
                is_default=bool(item.get("default", False)),
            )
            for item in payload.get("capabilities", [])
            if int(item.get("width", 0)) > 0 and int(item.get("height", 0)) > 0
        )
        return CameraDevice(
            device_id=str(payload.get("device_id", payload.get("symbolic_link", ""))),
            name=str(payload.get("name", "Windows camera")),
            symbolic_link=str(payload.get("symbolic_link", "")),
            available=bool(payload.get("available", True)),
            recording_name=str(payload.get("recording_name", payload.get("name", ""))),
            opencv_index=opencv_index,
            capabilities=capabilities,
        )

    def _audio_from_payload(self, payload: dict, portaudio_index: int) -> AudioDevice:
        capabilities = tuple(
            AudioCapability(
                sample_rate=int(item.get("sample_rate", 0)),
                bits_per_sample=int(item.get("bits_per_sample", 0)),
                channels=int(item.get("channels", 0)),
                representation=str(item.get("representation", "pcm")),
                mode=str(item.get("mode", "shared")),
                native=bool(item.get("native", True)),
                conversion_required=bool(item.get("conversion_required", False)),
            )
            for item in payload.get("capabilities", [])
            if int(item.get("sample_rate", 0)) > 0
        )
        return AudioDevice(
            device_id=str(payload.get("device_id", "")),
            name=str(payload.get("name", "Windows microphone")),
            available=bool(payload.get("available", True)),
            recording_name=str(payload.get("recording_name", payload.get("name", ""))),
            portaudio_index=portaudio_index,
            is_default=bool(payload.get("default", False)),
            is_default_communications=bool(payload.get("default_communications", False)),
            capabilities=capabilities,
        )

    def _enumerate(self, device_kind: str | None = None) -> None:
        if not self._initialized or self._bindings is None:
            self.initialize()
        if device_kind in {None, "camera"}:
            opencv = detect_opencv_cameras(max_indices=10)
            camera_payloads = self._bindings.enumerate_cameras()
            self._cameras = tuple(
                self._camera_from_payload(
                    payload, opencv[index].index if index < len(opencv) else -1
                )
                for index, payload in enumerate(camera_payloads)
            )
        if device_kind in {None, "microphone"}:
            portaudio = MicrophoneManager().list_input_devices()
            used_indices: set[int] = set()
            audio_devices: list[AudioDevice] = []
            for payload in self._bindings.enumerate_audio():
                normalized = str(payload.get("name", "")).casefold().strip()
                match = next(
                    (
                        item
                        for item in portaudio
                        if item.index not in used_indices
                        and item.name.casefold().strip() == normalized
                    ),
                    None,
                )
                index = match.index if match else -1
                if match:
                    used_indices.add(match.index)
                audio_devices.append(self._audio_from_payload(payload, index))
            self._microphones = tuple(audio_devices)

    def enumerate_cameras(self) -> tuple[CameraDevice, ...]:
        return self._cameras

    def enumerate_microphones(self) -> tuple[AudioDevice, ...]:
        return self._microphones

    def get_camera_capabilities(self, device_id: str):  # noqa: ANN201
        device = next((item for item in self._cameras if item.device_id == device_id), None)
        return device.capabilities if device else ()

    def get_audio_capabilities(self, device_id: str):  # noqa: ANN201
        device = next((item for item in self._microphones if item.device_id == device_id), None)
        return device.capabilities if device else ()

    def build_system_profile(self, refresh_kind: str | None = None) -> SystemProfile:
        started = time.perf_counter()
        self._enumerate(refresh_kind)
        if refresh_kind and self._profile.containers:
            recording = self._profile
        else:
            try:
                recording = probe_recording_capabilities(resolve_media_tool("ffmpeg"))
            except (MediaToolNotFoundError, OSError, RuntimeError) as exc:
                logger.warning("FFMPEG_RECORDING_CAPABILITIES_UNAVAILABLE %s", exc)
                recording = SystemProfile(containers=("mkv", "mp4"))

        cameras = tuple(
            CameraProfile(
                name=device.name,
                ffmpeg_name=device.recording_name or device.name,
                opencv_index=device.opencv_index,
                formats=tuple(
                    CameraMode(
                        width=capability.width,
                        height=capability.height,
                        fps=capability.frame_rate.value,
                        format_name=capability.pixel_format,
                        format_kind="vcodec" if capability.compressed else "pixel_format",
                    )
                    for capability in device.capabilities
                ),
                device_id=device.device_id,
                symbolic_link=device.symbolic_link,
                available=device.available,
                capability_source="windows_media_foundation",
            )
            for device in self._cameras
        )
        audio_inputs = tuple(
            AudioProfile(
                name=device.name,
                ffmpeg_name=device.recording_name or device.name,
                device_index=device.portaudio_index,
                formats=tuple(
                    sorted(
                        {
                            (item.channels, item.bits_per_sample, item.sample_rate)
                            for item in device.capabilities
                            if item.native and not item.conversion_required
                        },
                        key=lambda value: (value[2], value[1], value[0]),
                        reverse=True,
                    )
                ),
                device_id=device.device_id,
                available=device.available,
                is_default=device.is_default,
                is_default_communications=device.is_default_communications,
                capability_source="windows_wasapi",
                format_details=tuple(
                    {
                        "sample_rate": item.sample_rate,
                        "bits_per_sample": item.bits_per_sample,
                        "channels": item.channels,
                        "representation": item.representation,
                        "mode": item.mode,
                        "native": item.native,
                        "conversion_required": item.conversion_required,
                    }
                    for item in device.capabilities
                ),
            )
            for device in self._microphones
        )
        self._profile = SystemProfile(
            cameras=cameras,
            audio_inputs=audio_inputs,
            video_codecs=recording.video_codecs,
            audio_codecs=recording.audio_codecs,
            containers=recording.containers,
            hardware_accels=recording.hardware_accels,
            video_encoders=recording.video_encoders,
            discovery_backend=self.key,
            discovery_backend_label=self.label,
            backend_capabilities=self.capabilities.enabled_names(),
        )
        logger.info(
            "DEVICE_ENUM_COMPLETE backend=%s cameras=%d microphones=%d duration_ms=%.1f",
            self.key,
            len(cameras),
            len(audio_inputs),
            (time.perf_counter() - started) * 1000,
        )
        return self._profile

    def refresh_devices(self, device_kind: str | None = None) -> SystemProfile:
        return self.build_system_profile(device_kind)

    def start_device_monitoring(self, callback: DeviceEventCallback) -> None:
        if self._bindings is None:
            raise BackendInitializationError("Native backend is not initialized")
        self._bindings.start_monitoring(callback)

    def stop_device_monitoring(self) -> None:
        if self._bindings is not None:
            self._bindings.stop_monitoring()

    def shutdown(self) -> None:
        if self._bindings is not None:
            self._bindings.shutdown()
        self._initialized = False
