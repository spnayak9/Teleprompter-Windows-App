"""Microphone device discovery."""

from __future__ import annotations

from dataclasses import dataclass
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

    @property
    def label(self) -> str:
        return f"{self.name} ({self.host_api}, {self.default_sample_rate} Hz)"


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

        return devices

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
