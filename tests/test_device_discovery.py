"""Backend contract and native payload regression tests."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from PySide6.QtCore import QThread, qInstallMessageHandler
from PySide6.QtWidgets import QApplication

from teleprompter_app.device_discovery.backend_factory import BackendFactory
from teleprompter_app.device_discovery.capability_models import FrameRate
from teleprompter_app.device_discovery.windows_native_backend import WindowsNativeBackend
from native.bindings import WindowsMediaBindings
from teleprompter_app.ui.backend_selection_dialog import (
    BackendSelectionDialog,
    discover_with_progress,
)


class _FakeBindings:
    def initialize(self):
        return None

    def version(self):
        return "test"

    def enumerate_cameras(self):
        return [{
            "name": "Camera A",
            "device_id": "camera-id",
            "symbolic_link": "camera-link",
            "available": True,
            "default_capability": 0,
            "capabilities": [{
                "width": 1920,
                "height": 1080,
                "pixel_format": "MJPEG",
                "compressed": True,
                "native_type_id": "type-1",
                "frame_rate": {"numerator": 30000, "denominator": 1001},
                "frame_rate_min": {"numerator": 30000, "denominator": 1001},
                "frame_rate_max": {"numerator": 60000, "denominator": 1001},
            }],
        }]

    def enumerate_audio(self):
        return [{
            "name": "Microphone A",
            "device_id": "audio-id",
            "recording_name": "Microphone A",
            "available": True,
            "default": True,
            "default_communications": False,
            "capabilities": [{
                "sample_rate": 48000,
                "bits_per_sample": 32,
                "channels": 2,
                "representation": "float",
                "mode": "shared_mix",
                "native": True,
                "conversion_required": False,
            }, {
                "sample_rate": 8000,
                "bits_per_sample": 16,
                "channels": 1,
                "representation": "pcm",
                "mode": "shared",
                "native": False,
                "conversion_required": True,
            }],
        }]

    def start_monitoring(self, callback):
        self.callback = callback

    def stop_monitoring(self):
        return None

    def shutdown(self):
        return None


class DeviceDiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_startup_dialog_preselects_last_available_backend(self):
        with patch.object(
            BackendFactory,
            "availability",
            return_value={
                "windows_native": (True, "native test"),
                "ffmpeg_legacy": (True, "legacy test"),
            },
        ):
            dialog = BackendSelectionDialog("ffmpeg_legacy")
        self.assertEqual(dialog.selected_backend, "ffmpeg_legacy")
        dialog.close()

    def test_progress_dialog_is_closed_on_gui_thread(self):
        warnings: list[str] = []

        def handler(_kind, _context, message):
            warnings.append(message)

        class Manager:
            def initialize_and_discover(self):
                self.worker_thread = QThread.currentThread()
                return {"ok": True}

        manager = Manager()
        previous = qInstallMessageHandler(handler)
        try:
            result = discover_with_progress(manager)
        finally:
            qInstallMessageHandler(previous)
        self.assertEqual(result, {"ok": True})
        self.assertIsNot(manager.worker_thread, self.app.thread())
        self.assertFalse(any("different thread" in warning for warning in warnings))

    def test_fractional_rate_is_not_rounded(self):
        rate = FrameRate(30000, 1001)
        self.assertAlmostEqual(rate.value, 29.97002997)

    def test_missing_native_dll_message_has_build_action(self):
        with patch("native.bindings.dll_candidates", return_value=()):
            available, detail = WindowsMediaBindings.availability()
        self.assertFalse(available)
        self.assertIn("tools\\build_native.ps1", detail)

    def test_native_payload_preserves_capability_relationship(self):
        backend = WindowsNativeBackend(_FakeBindings())
        with patch(
            "teleprompter_app.device_discovery.windows_native_backend.detect_opencv_cameras",
            return_value=[],
        ), patch(
            "teleprompter_app.device_discovery.windows_native_backend.MicrophoneManager.list_input_devices",
            return_value=[],
        ), patch(
            "teleprompter_app.device_discovery.windows_native_backend.probe_recording_capabilities"
        ) as recording:
            from teleprompter_app.system_profile import SystemProfile
            recording.return_value = SystemProfile()
            backend.initialize()
            profile = backend.refresh_devices()
        capability = backend.enumerate_cameras()[0].capabilities[0]
        self.assertEqual((capability.pixel_format, capability.width, capability.height), ("MJPEG", 1920, 1080))
        self.assertEqual((capability.frame_rate.numerator, capability.frame_rate.denominator), (30000, 1001))
        audio_profile = profile.audio_inputs[0]
        self.assertIn(8000, {item["sample_rate"] for item in audio_profile.format_details})

    def test_factory_rejects_unknown_backend(self):
        with self.assertRaisesRegex(ValueError, "Unknown device discovery backend"):
            BackendFactory.create("missing")


if __name__ == "__main__":
    unittest.main()
