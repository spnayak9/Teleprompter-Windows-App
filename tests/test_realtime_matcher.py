"""TalkPrompter-style streaming matcher regressions."""

import unittest

from teleprompter_app.core.alignment import RealtimeScriptMatcher
from teleprompter_app.core.tokenizer import Token
from teleprompter_app.speech.recognizer import RecognizedWord


def token(index: int, text: str) -> Token:
    return Token(index, text, text.casefold(), 0, len(text))


class RealtimeMatcherTests(unittest.TestCase):
    def test_partial_hypotheses_advance_from_complete_utterance(self):
        matcher = RealtimeScriptMatcher([token(0, "hello"), token(1, "world"), token(2, "again")])
        self.assertEqual(matcher.process([RecognizedWord("hello")]), 0)
        self.assertEqual(matcher.process([RecognizedWord("hello"), RecognizedWord("world")]), 1)

    def test_missed_words_reacquire_forward(self):
        matcher = RealtimeScriptMatcher([token(i, w) for i, w in enumerate("one two three four five six".split())])
        matcher.process(["one"])
        for _ in range(8):
            matcher.process(["noise"])
        self.assertEqual(matcher.process(["four", "five"], forward_window=2), 4)


if __name__ == "__main__":
    unittest.main()
