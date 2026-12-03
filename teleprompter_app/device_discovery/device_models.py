"""Backend-neutral discovered device models."""

from __future__ import annotations

from dataclasses import dataclass, field

from .capability_models import AudioCapability, CameraCapability


@dataclass(frozen=True, slots=True)
class CameraDevice:
    device_id: str
    name: str
    symbolic_link: str = ""
    available: bool = True
    recording_name: str = ""
    opencv_index: int = -1
    capabilities: tuple[CameraCapability, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class AudioDevice:
    device_id: str
    name: str
    available: bool = True
    recording_name: str = ""
    portaudio_index: int = -1
    is_default: bool = False
    is_default_communications: bool = False
    capabilities: tuple[AudioCapability, ...] = field(default_factory=tuple)
