import unittest
from pathlib import Path

from teleprompter_app.recording.media_probe import media_description


class MediaMetadataTests(unittest.TestCase):
    def test_video_description_contains_resolution_rate_and_codec(self):
        description = media_description(
            Path("1.mkv"),
            {"streams": [{"codec_type": "video", "width": 1280, "height": 720, "r_frame_rate": "30/1", "codec_name": "h264"}]},
        )
        self.assertIn("1280x720", description)
        self.assertIn("30/1", description)
        self.assertIn("h264", description)

    def test_audio_description_contains_rate_channels_and_codec(self):
        description = media_description(
            Path("1.flac"),
            {"streams": [{"codec_type": "audio", "sample_rate": "48000", "channels": 1, "codec_name": "flac"}]},
        )
        self.assertIn("48000 Hz", description)
        self.assertIn("1 channel", description)
        self.assertIn("flac", description)


if __name__ == "__main__":
    unittest.main()
