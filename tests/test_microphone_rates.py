"""Microphone capability probing and speech-rate UI regressions."""

import os
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from teleprompter_app.audio.mic_manager import MicrophoneDevice, MicrophoneManager
from teleprompter_app.app import (
    HIGHLIGHTER_SAMPLE_RATE_CANDIDATES,
    TeleprompterController,
)
from teleprompter_app.system_profile import AudioProfile, SystemProfile
from teleprompter_app.ui.settings_panel import SettingsPanel
from teleprompter_app.utils.config import AppSettings


class FakeSoundDevice:
    def query_hostapis(self):
        return [{"name": "Test API"}]

    def query_devices(self):
        return [
            {
                "name": "Test microphone",
                "hostapi": 0,
                "max_input_channels": 1,
                "default_samplerate": 48000,
            }
        ]

    def check_input_settings(self, **kwargs):
        if kwargs["samplerate"] not in {8000, 48000}:
            raise ValueError("unsupported")


class MicrophoneProbeTests(unittest.TestCase):
    def test_native_highlighter_probes_shared_mode_rates_only_for_ui(self):
        manager = Mock()
        manager.list_input_devices.return_value = [
            MicrophoneDevice(
                3,
                "Test microphone",
                "MME",
                1,
                48000,
                (8000, 48000),
            )
        ]
        profile = SystemProfile(
            audio_inputs=(
                AudioProfile(
                    "Test microphone",
                    "Test microphone",
                    formats=((1, 16, 48000),),
                    format_details=(
                        {"sample_rate": 8000, "conversion_required": True},
                        {"sample_rate": 48000, "conversion_required": False},
                    ),
                ),
            ),
            discovery_backend="windows_native",
        )
        controller = SimpleNamespace(
            system_profile=profile,
            mic_manager=manager,
            settings=AppSettings(),
            window=Mock(),
        )

        TeleprompterController._refresh_microphones(controller)

        candidates = manager.list_input_devices.call_args.args[0]
        self.assertTrue(HIGHLIGHTER_SAMPLE_RATE_CANDIDATES.issubset(candidates))
        devices = controller.window.set_microphones.call_args.args[0]
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].supported_sample_rates, (8000, 48000))
        # The native profile powers recording configuration and is untouched.
        self.assertEqual(profile.audio_inputs[0].formats, ((1, 16, 48000),))

    def test_only_successfully_probed_rates_are_returned(self):
        fake = FakeSoundDevice()
        with patch.dict(sys.modules, {"sounddevice": fake}):
            devices = MicrophoneManager().list_input_devices({8000, 16000, 44100})

        self.assertEqual(len(devices), 1)
        # 48000 comes from the device report; 8000 comes from the system probe.
        self.assertEqual(devices[0].supported_sample_rates, (8000, 48000))

    def test_duplicate_host_api_variants_collapse_to_one_name(self):
        variants = [
            MicrophoneDevice(1, "Microphone (Realtek Audio)", "MME", 1, 44100, (8000, 44100)),
            MicrophoneDevice(3, "Microphone (Realtek Audio)", "Windows WASAPI", 1, 48000, (48000,)),
            MicrophoneDevice(5, "Microsoft Sound Mapper - Input", "MME", 1, 44100, (44100,)),
        ]

        devices = MicrophoneManager._collapse_host_api_variants(variants)

        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].label, "Microphone (Realtek Audio)")
        self.assertEqual(devices[0].supported_sample_rates, (8000, 44100, 48000))
        self.assertEqual(devices[0].device_index_for_rate(8000), 1)
        self.assertEqual(devices[0].device_index_for_rate(48000), 3)


class MicrophoneRateUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_selected_device_controls_visible_probe_rates(self):
        panel = SettingsPanel(AppSettings(speech_sample_rate=8000))
        device = MicrophoneDevice(
            4,
            "Test microphone",
            "Test API",
            1,
            48000,
            (8000, 16000, 48000),
            (4,),
            ((8000, 4), (16000, 4), (48000, 4)),
        )

        panel.set_microphones([device], selected_index=4)

        self.assertEqual(panel.microphone.currentData(), 4)
        self.assertEqual(panel.speech_sample_rate.currentData(), 8000)
        self.assertEqual(
            [panel.speech_sample_rate.itemData(i) for i in range(panel.speech_sample_rate.count())],
            [8000, 16000, 48000],
        )


if __name__ == "__main__":
    unittest.main()
