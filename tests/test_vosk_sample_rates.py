"""Vosk model-rate detection and microphone resampling regressions."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from teleprompter_app.speech.vosk_engine import (
    Pcm16Resampler,
    VoskSpeechRecognizer,
    detect_model_sample_rate,
)


class VoskSampleRateTests(unittest.TestCase):
    def _model(self, root: Path, sample_rate: int) -> Path:
        model = root / "vosk-model-test"
        config = model / "conf"
        config.mkdir(parents=True)
        (config / "mfcc.conf").write_text(
            f"--sample-frequency={sample_rate}\n--use-energy=false\n",
            encoding="utf-8",
        )
        return model

    def test_reads_sample_rate_from_model_configuration(self):
        with TemporaryDirectory() as directory:
            model = self._model(Path(directory), 16000)

            self.assertEqual(detect_model_sample_rate(model), 16000)

    def test_capture_rate_is_separate_from_model_rate(self):
        with TemporaryDirectory() as directory:
            model = self._model(Path(directory), 16000)

            recognizer = VoskSpeechRecognizer(
                model_path=model,
                device_index=1,
                sample_rate=8000,
            )

            self.assertEqual(recognizer.capture_sample_rate, 8000)
            self.assertEqual(recognizer.model_sample_rate, 16000)

    def test_upsamples_8khz_pcm_for_a_16khz_model(self):
        source = b"\x00\x00" * 400
        resampler = Pcm16Resampler(8000, 16000)

        converted = resampler.convert(source)

        self.assertGreater(len(converted), len(source))
        self.assertEqual(len(converted) % 2, 0)

    def test_en_in_style_model_can_remain_at_8khz(self):
        with TemporaryDirectory() as directory:
            model = self._model(Path(directory), 8000)
            recognizer = VoskSpeechRecognizer(
                model_path=model,
                device_index=1,
                sample_rate=8000,
            )

            self.assertEqual(recognizer.model_sample_rate, 8000)
            self.assertFalse(Pcm16Resampler(8000, recognizer.model_sample_rate).is_needed)


if __name__ == "__main__":
    unittest.main()
