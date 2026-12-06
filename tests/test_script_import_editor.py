"""Script import and explicit editor-transform regressions."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from teleprompter_app.app import TeleprompterController
from teleprompter_app.core.parser import InputType, ScriptParser
from teleprompter_app.core.tokenizer import ScriptTokenizer
from teleprompter_app.ui.script_editor import ScriptEditorDialog


class ScriptImportTests(unittest.TestCase):
    def test_markdown_is_rendered_without_raw_markers(self):
        parsed = ScriptParser().parse_text(
            "# Result\n\n- `hevc_nvenc` detected\n- Recording started",
            InputType.MARKDOWN,
        )

        self.assertIn("<h1>Result</h1>", parsed.html)
        self.assertIn("<code>hevc_nvenc</code>", parsed.html)
        self.assertNotIn("`", parsed.html)
        self.assertIn("- hevc_nvenc detected", parsed.plain_text)
        tokenized = ScriptTokenizer().tokenize_html(parsed.html)
        self.assertIn("hevc_nvenc", [token.text for token in tokenized.tokens])

    def test_plain_text_preserves_special_characters_and_newlines(self):
        source = "First <camera> & value!\n\nSecond_line?"

        parsed = ScriptParser().parse_text(source, InputType.PLAIN)

        self.assertEqual(parsed.plain_text, source)
        self.assertIn("&lt;camera&gt;", parsed.html)
        self.assertIn("&amp;", parsed.html)

    def test_html_is_extracted_to_plain_paragraphs_for_view_and_editor(self):
        source = (
            "<html><body><h1>Heading</h1><p>First <b>paragraph</b>.</p>"
            "<p>Second<br>line.</p></body></html>"
        )

        parsed = ScriptParser().parse_text(source, InputType.HTML)

        self.assertEqual(
            parsed.plain_text,
            "Heading\n\nFirst paragraph.\n\nSecond\nline.",
        )
        self.assertNotIn("<html", parsed.html.lower())
        self.assertNotIn("<b>", parsed.html.lower())
        self.assertIn("<p>Heading</p>", parsed.html)

    def test_markdown_extension_overrides_persisted_plain_mode(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "script.md"
            path.write_text("# Heading\n\n- **Rendered** item", encoding="utf-8")
            controller = SimpleNamespace(
                parser=ScriptParser(),
                tokenizer=ScriptTokenizer(),
                alignment_engine=Mock(),
                window=Mock(),
            )

            TeleprompterController.load_script(
                controller, str(path), InputType.PLAIN.value
            )

        rendered_html, _tokens, editable_text = (
            controller.window.set_document.call_args.args
        )
        self.assertIn("<h1>", rendered_html)
        self.assertNotIn("**", rendered_html)
        self.assertIn("Heading", editable_text)


class ScriptEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_editor_does_not_normalize_text_until_action_is_clicked(self):
        source = "Mixed CASE! <keep-this>\nSecond_line?"
        dialog = ScriptEditorDialog(source)

        self.assertEqual(dialog.editor.toPlainText(), source)

        dialog.lowercase_btn.click()
        self.assertEqual(
            dialog.editor.toPlainText(),
            "mixed case! <keep-this>\nsecond_line?",
        )
        dialog.undo_btn.click()
        self.assertEqual(dialog.editor.toPlainText(), source)
        dialog.close()

    def test_cleanup_buttons_are_explicit_and_undoable(self):
        source = "Hello, WORLD!\nNext_line."
        dialog = ScriptEditorDialog(source)

        dialog.remove_special_btn.click()
        self.assertEqual(dialog.editor.toPlainText(), "Hello WORLD \nNext line ")
        dialog.undo_btn.click()
        self.assertEqual(dialog.editor.toPlainText(), source)

        dialog.remove_lines_btn.click()
        self.assertEqual(dialog.editor.toPlainText(), "Hello, WORLD! Next_line.")
        dialog.close()


if __name__ == "__main__":
    unittest.main()
