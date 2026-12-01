"""Live highlighting regressions without starting audio or a Qt event loop."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from teleprompter_app.app import TeleprompterController
from teleprompter_app.core.alignment import AlignmentMatch
from teleprompter_app.speech.recognizer import RecognizedWord, RecognitionResult
from teleprompter_app.utils.config import SubtitleTimingMode


class LiveHighlightingTests(unittest.TestCase):
    def test_manual_timing_mode_still_highlights_while_listening(self):
        controller = TeleprompterController.__new__(TeleprompterController)
        controller.settings = SimpleNamespace(
            subtitle_timing_mode=SubtitleTimingMode.MANUAL,
            speech_partial_matching=True,
            speech_debounce_ms=0,
            speech_instant_match=True,
            speech_lookahead=20,
            speech_window_size=20,
            speech_fuzzy_threshold=2,
            speech_phrase_match_min=1,
        )
        controller.recognizer = SimpleNamespace(is_running=True)
        controller.current_highlight_index = -1
        controller._last_speech_highlight_time = 0.0
        controller.alignment_engine = Mock()
        controller.alignment_engine.align_in_window.return_value = [
            AlignmentMatch(0, "welcome", "Welcome", 100.0, 0.95)
        ]
        controller.window = Mock()
        controller.window.highlight_word.side_effect = lambda index: setattr(
            controller, "current_highlight_index", index
        )

        result = RecognitionResult(
            "welcome",
            [RecognizedWord("welcome", confidence=0.95, is_final=False)],
            False,
        )
        controller._on_recognition_result(result)

        controller.window.highlight_word.assert_called_once_with(0)

    def test_speech_move_is_ignored_after_listening_stops(self):
        controller = TeleprompterController.__new__(TeleprompterController)
        controller.settings = SimpleNamespace(subtitle_timing_mode=SubtitleTimingMode.MANUAL)
        controller.recognizer = None
        controller.current_highlight_index = -1
        controller.window = Mock()

        controller._move_highlight(0, source="speech")

        controller.window.highlight_word.assert_not_called()


if __name__ == "__main__":
    unittest.main()
