import re

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QTextEdit, QPushButton, QHBoxLayout, QLabel
)
from PySide6.QtCore import Signal
from PySide6.QtGui import QTextCursor
from teleprompter_app.utils.app_resources import load_labels

class ScriptEditorDialog(QDialog):
    """Simple editor for pasting or typing scripts directly."""
    script_updated = Signal(str)

    def __init__(self, current_text: str = "", parent=None) -> None:
        super().__init__(parent)
        self.labels = load_labels()
        self.setWindowTitle(self.labels.get("script_editor", "Script Editor"))
        self.setMinimumSize(600, 400)
        
        layout = QVBoxLayout(self)
        
        layout.addWidget(QLabel(self.labels.get("script_prompt", "Paste or type your script below:")))
        
        self.editor = QTextEdit()
        self.editor.setPlainText(current_text)
        self.editor.setPlaceholderText("Enter your script here...")
        layout.addWidget(self.editor)

        edit_layout = QHBoxLayout()
        self.undo_btn = QPushButton(self.labels.get("undo", "Undo"))
        self.redo_btn = QPushButton(self.labels.get("redo", "Redo"))
        self.remove_special_btn = QPushButton(self.labels.get("remove_special", "Remove Special Characters"))
        self.remove_lines_btn = QPushButton(self.labels.get("remove_lines", "Remove Line Breaks"))
        self.lowercase_btn = QPushButton(self.labels.get("lowercase", "Lowercase"))

        self.undo_btn.clicked.connect(self.editor.undo)
        self.redo_btn.clicked.connect(self.editor.redo)
        self.remove_special_btn.clicked.connect(self._remove_special_characters)
        self.remove_lines_btn.clicked.connect(self._remove_line_breaks)
        self.lowercase_btn.clicked.connect(self._lowercase)
        self.editor.undoAvailable.connect(self.undo_btn.setEnabled)
        self.editor.redoAvailable.connect(self.redo_btn.setEnabled)
        self.undo_btn.setEnabled(self.editor.document().isUndoAvailable())
        self.redo_btn.setEnabled(self.editor.document().isRedoAvailable())

        edit_layout.addWidget(self.undo_btn)
        edit_layout.addWidget(self.redo_btn)
        edit_layout.addStretch(1)
        edit_layout.addWidget(self.remove_special_btn)
        edit_layout.addWidget(self.remove_lines_btn)
        edit_layout.addWidget(self.lowercase_btn)
        layout.addLayout(edit_layout)
        
        btn_layout = QHBoxLayout()
        self.apply_btn = QPushButton(self.labels.get("apply_script", "Apply Script"))
        self.apply_btn.clicked.connect(self._on_apply)
        
        self.clear_btn = QPushButton(self.labels.get("clear", "Clear"))
        self.clear_btn.clicked.connect(self.editor.clear)
        
        self.close_btn = QPushButton(self.labels.get("close", "Close"))
        self.close_btn.clicked.connect(self.close)
        
        btn_layout.addWidget(self.clear_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.apply_btn)
        btn_layout.addWidget(self.close_btn)
        
        layout.addLayout(btn_layout)

    def _on_apply(self) -> None:
        text = self.editor.toPlainText()
        if text:
            self.script_updated.emit(text)
            self.accept()

    def _replace_editor_text(self, text: str) -> None:
        """Replace the document as one undoable user operation."""
        if text == self.editor.toPlainText():
            return
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)

    def _remove_special_characters(self) -> None:
        text = re.sub(r"[^\w\s]|_", " ", self.editor.toPlainText())
        text = re.sub(r"[^\S\r\n]+", " ", text)
        self._replace_editor_text(text)

    def _remove_line_breaks(self) -> None:
        self._replace_editor_text(re.sub(r"\s+", " ", self.editor.toPlainText()).strip())

    def _lowercase(self) -> None:
        self._replace_editor_text(self.editor.toPlainText().lower())
