"""Preserved FFmpeg/DirectShow discovery implementation."""

from __future__ import annotations

import logging
import time

from teleprompter_app.system_probe import probe_system
from teleprompter_app.system_profile import SystemProfile
from teleprompter_app.utils.media_tools import (
    MediaToolNotFoundError,
    media_tool_version,
    resolve_media_tool,
)

from .base_backend import DeviceDiscoveryBackend, DeviceEventCallback
from .capability_models import AudioCapability, BackendCapabilities, CameraCapability, FrameRate
from .device_models import AudioDevice, CameraDevice

logger = logging.getLogger(__name__)


class LegacyFFmpegBackend(DeviceDiscoveryBackend):
    key = "ffmpeg_legacy"
    label = "FFmpeg Legacy"
    description = "Existing FFmpeg DirectShow discovery and compatibility probing."

    def __init__(self) -> None:
        self._profile = SystemProfile()
        self._initialized = False

    @classmethod
    def availability(cls) -> tuple[bool, str]:
        try:
            path, version = media_tool_version("ffmpeg")
        except MediaToolNotFoundError as exc:
            return False, str(exc)
        return True, f"{path} ({version})"

    @property
    def capabilities(self) -> BackendCapabilities:
        return BackendCapabilities(supplementary_sources=("FFmpeg DirectShow", "OpenCV mapping"))

    def initialize(self) -> None:
        available, detail = self.availability()
        if not available:
            raise MediaToolNotFoundError(detail)
        self._initialized = True
        logger.info("DEVICE_BACKEND_INIT backend=%s ffmpeg=%s", self.key, detail)
        try:
            probe_path, probe_version = media_tool_version("ffprobe")
        except MediaToolNotFoundError as exc:
            logger.warning("FFPROBE_UNAVAILABLE %s", exc)
        else:
            logger.info("FFPROBE_AVAILABLE path=%s version=%s", probe_path, probe_version)

    def build_system_profile(self) -> SystemProfile:
        if not self._initialized:
            self.initialize()
        started = time.perf_counter()
        profile = probe_system(resolve_media_tool("ffmpeg"))
        self._profile = SystemProfile(
            cameras=profile.cameras,
            audio_inputs=profile.audio_inputs,
            video_codecs=profile.video_codecs,
            audio_codecs=profile.audio_codecs,
            containers=profile.containers,
            hardware_accels=profile.hardware_accels,
            video_encoders=profile.video_encoders,
            discovery_backend=self.key,
            discovery_backend_label=self.label,
            backend_capabilities=self.capabilities.enabled_names(),
        )
        logger.info(
            "DEVICE_ENUM_COMPLETE backend=%s cameras=%d microphones=%d duration_ms=%.1f",
            self.key,
            len(self._profile.cameras),
            len(self._profile.audio_inputs),
            (time.perf_counter() - started) * 1000,
        )
        return self._profile

    def enumerate_cameras(self) -> tuple[CameraDevice, ...]:
        return tuple(
            CameraDevice(
                device_id=camera.device_id or f"ffmpeg:camera:{index}",
                name=camera.name,
                recording_name=camera.ffmpeg_name,
                opencv_index=camera.opencv_index,
                capabilities=tuple(
                    CameraCapability(
                        pixel_format=mode.format_name,
                        width=mode.width,
                        height=mode.height,
                        frame_rate=FrameRate(round(mode.fps * 1000), 1000),
                        compressed=mode.format_kind == "vcodec",
                        source="ffmpeg_dshow",
                    )
                    for mode in camera.formats
                ),
            )
            for index, camera in enumerate(self._profile.cameras)
        )

    def enumerate_microphones(self) -> tuple[AudioDevice, ...]:
        return tuple(
            AudioDevice(
                device_id=microphone.device_id or f"ffmpeg:audio:{index}",
                name=microphone.name,
                recording_name=microphone.ffmpeg_name,
                portaudio_index=microphone.device_index,
                capabilities=tuple(
                    AudioCapability(rate, bits, channels, "pcm", "advertised", True)
                    for channels, bits, rate in microphone.formats
                ),
            )
            for index, microphone in enumerate(self._profile.audio_inputs)
        )

    def get_camera_capabilities(self, device_id: str):  # noqa: ANN201
        device = next((item for item in self.enumerate_cameras() if item.device_id == device_id), None)
        return device.capabilities if device else ()

    def get_audio_capabilities(self, device_id: str):  # noqa: ANN201
        device = next((item for item in self.enumerate_microphones() if item.device_id == device_id), None)
        return device.capabilities if device else ()

    def refresh_devices(self, device_kind: str | None = None) -> SystemProfile:
        return self.build_system_profile()

    def start_device_monitoring(self, callback: DeviceEventCallback) -> None:
        logger.info("DEVICE_MONITOR_UNSUPPORTED backend=%s", self.key)

    def stop_device_monitoring(self) -> None:
        return

    def shutdown(self) -> None:
        self._initialized = False
