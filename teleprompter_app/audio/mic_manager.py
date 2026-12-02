"""Microphone device discovery."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable


@dataclass(slots=True)
class MicrophoneDevice:
    """Input-capable audio device."""

    index: int
    name: str
    host_api: str
    max_input_channels: int
    default_sample_rate: int
    supported_sample_rates: tuple[int, ...] = ()
    device_indices: tuple[int, ...] = ()
    rate_device_indices: tuple[tuple[int, int], ...] = ()

    @property
    def label(self) -> str:
        return self.name

    def device_index_for_rate(self, sample_rate: int) -> int:
        """Return a probed PortAudio variant that supports ``sample_rate``."""
        return dict(self.rate_device_indices).get(sample_rate, self.index)

    def includes_index(self, device_index: int | None) -> bool:
        return device_index == self.index or device_index in self.device_indices


class MicrophoneManager:
    """List audio input devices through sounddevice/PortAudio."""

    def list_input_devices(
        self, candidate_sample_rates: Iterable[int] | None = None
    ) -> list[MicrophoneDevice]:
        """Return inputs and rates verified by PortAudio for each device.

        Candidate rates come from the system capability probe. Device-reported
        defaults are also included, so this method does not assume a fixed list.
        """
        try:
            import sounddevice as sd
        except ImportError:
            return []

        devices: list[MicrophoneDevice] = []
        host_apis = sd.query_hostapis()
        queried_devices = list(sd.query_devices())
        rates = {
            int(float(rate))
            for rate in (candidate_sample_rates or ())
            if rate and float(rate) > 0
        }
        rates.update(
            int(float(device.get("default_samplerate", 0)))
            for device in queried_devices
            if int(device.get("max_input_channels", 0)) > 0
            and float(device.get("default_samplerate", 0) or 0) > 0
        )

        for index, device in enumerate(queried_devices):
            max_channels = int(device.get("max_input_channels", 0))
            if max_channels <= 0:
                continue

            host_api_index = int(device.get("hostapi", 0))
            host_api = host_apis[host_api_index]["name"] if host_api_index < len(host_apis) else "Unknown"
            supported_rates = self._probe_sample_rates(sd, index, rates)
            devices.append(
                MicrophoneDevice(
                    index=index,
                    name=str(device.get("name", f"Device {index}")),
                    host_api=host_api,
                    max_input_channels=max_channels,
                    default_sample_rate=int(device.get("default_samplerate", 16000)),
                    supported_sample_rates=supported_rates,
                )
            )

        return self._collapse_host_api_variants(devices)

    @staticmethod
    def _probe_sample_rates(sd, device_index: int, rates: Iterable[int]) -> tuple[int, ...]:  # noqa: ANN001
        supported: list[int] = []
        for rate in sorted(set(rates)):
            try:
                sd.check_input_settings(
                    device=device_index,
                    samplerate=rate,
                    channels=1,
                    dtype="int16",
                )
            except Exception:
                continue
            supported.append(rate)
        return tuple(supported)

    @classmethod
    def _collapse_host_api_variants(
        cls, devices: list[MicrophoneDevice]
    ) -> list[MicrophoneDevice]:
        """Combine duplicate PortAudio host-API entries into physical inputs."""
        real_devices = [device for device in devices if not cls._is_system_alias(device.name)]
        source = real_devices or devices
        groups: dict[str, list[MicrophoneDevice]] = {}
        for device in source:
            key = cls._logical_name(device.name).casefold()
            groups.setdefault(key, []).append(device)

        collapsed: list[MicrophoneDevice] = []
        for variants in groups.values():
            variants.sort(key=lambda device: cls._host_api_priority(device.host_api))
            representative = variants[0]
            rates = sorted({rate for device in variants for rate in device.supported_sample_rates})
            rate_map: list[tuple[int, int]] = []
            for rate in rates:
                supporting = next(
                    device for device in variants if rate in device.supported_sample_rates
                )
                rate_map.append((rate, supporting.index))
            collapsed.append(
                MicrophoneDevice(
                    index=representative.index,
                    name=cls._logical_name(representative.name),
                    host_api=representative.host_api,
                    max_input_channels=max(device.max_input_channels for device in variants),
                    default_sample_rate=representative.default_sample_rate,
                    supported_sample_rates=tuple(rates),
                    device_indices=tuple(device.index for device in variants),
                    rate_device_indices=tuple(rate_map),
                )
            )
        return collapsed

    @staticmethod
    def _logical_name(name: str) -> str:
        """Normalize cosmetic PortAudio numbering without altering device names."""
        return re.sub(r"^Microphone \(\d+-\s*", "Microphone (", name).strip()

    @staticmethod
    def _is_system_alias(name: str) -> bool:
        normalized = name.strip().casefold()
        return normalized in {
            "microsoft sound mapper - input",
            "primary sound capture driver",
        }

    @staticmethod
    def _host_api_priority(host_api: str) -> int:
        """Prefer broadly compatible Windows variants for each verified rate."""
        normalized = host_api.casefold()
        order = ("mme", "directsound", "wasapi", "wdm-ks")
        return next((index for index, name in enumerate(order) if name in normalized), len(order))
