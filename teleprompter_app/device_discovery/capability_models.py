"""Backend-neutral device capability models."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class FrameRate:
    numerator: int
    denominator: int

    @property
    def value(self) -> float:
        return self.numerator / self.denominator if self.denominator else 0.0


@dataclass(frozen=True, slots=True)
class CameraCapability:
    pixel_format: str
    width: int
    height: int
    frame_rate: FrameRate
    frame_rate_min: FrameRate | None = None
    frame_rate_max: FrameRate | None = None
    compressed: bool = False
    native_type_id: str = ""
    source: str = ""
    is_default: bool = False


@dataclass(frozen=True, slots=True)
class AudioCapability:
    sample_rate: int
    bits_per_sample: int
    channels: int
    representation: str
    mode: str
    native: bool
    conversion_required: bool = False


@dataclass(frozen=True, slots=True)
class BackendCapabilities:
    real_time_monitoring: bool = False
    native_camera_media_types: bool = False
    fractional_frame_rates: bool = False
    audio_shared_mix_format: bool = False
    audio_exclusive_validation: bool = False
    device_identifiers: bool = False
    supplementary_sources: tuple[str, ...] = field(default_factory=tuple)

    def enabled_names(self) -> tuple[str, ...]:
        return tuple(
            name
            for name in (
                "real_time_monitoring",
                "native_camera_media_types",
                "fractional_frame_rates",
                "audio_shared_mix_format",
                "audio_exclusive_validation",
                "device_identifiers",
            )
            if getattr(self, name)
        )
