"""Main window composition for the teleprompter desktop app."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QMainWindow,
    QDialog,
    QDockWidget,
    QScrollArea,
    QSizePolicy,
)

from teleprompter_app.audio.mic_manager import MicrophoneDevice
from teleprompter_app.core.tokenizer import Token
from teleprompter_app.ui.settings_panel import SettingsPanel
from teleprompter_app.ui.teleprompter_view import TeleprompterView
from teleprompter_app.ui_main import PreviewOverlay, MainToolbarControls
from teleprompter_app.utils.config import AppSettings
from teleprompter_app.system_profile import SystemProfile
from teleprompter_app.system_probe import probe_recording_capabilities
from teleprompter_app.ui_config import ConfigDialog
from teleprompter_app.ui.script_editor import ScriptEditorDialog
from teleprompter_app.ui.app_settings_dialog import AppSettingsDialog
from teleprompter_app.utils.media_tools import resolve_media_tool
from teleprompter_app.utils.app_resources import load_labels


logger = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    """Application shell with teleprompter view, settings dock, and toolbar."""

    script_file_selected = Signal(str, str)
    start_requested = Signal()
    stop_requested = Signal()
    rewind_requested = Signal()
    settings_changed = Signal(dict)
    microphones_refresh_requested = Signal()
    start_recording_requested = Signal()
    stop_recording_requested = Signal()
    recording_mode_changed = Signal(str)
    background_mode_changed = Signal(str)
    preview_resolution_changed = Signal(str)
    preview_camera_changed = Signal(str)
    background_color_changed = Signal(str)
    camera_transform_changed = Signal(str)
    select_recording_dir_requested = Signal()
    config_saved = Signal()
    app_settings_changed = Signal(dict)
    # Emitted when the config dialog verifies encoders so the controller
    # can update its system_profile with the latest verification state.
    profile_updated = Signal(object)  # carries the updated SystemProfile
    script_pasted = Signal(str)
    projects_requested = Signal()
    
    # Manual navigation for subtitles
    next_word_requested = Signal()
    prev_word_requested = Signal()
    next_phrase_requested = Signal()
    prev_phrase_requested = Signal()

    def __init__(self, settings: AppSettings, system_profile: SystemProfile) -> None:
        super().__init__()
        self.settings = settings
        self.system_profile = system_profile
        self.labels = load_labels(getattr(settings, "app_language", "en"))
        self._script_source_text = ""
        self.set_project_name(settings.output_dir)
        self._fit_to_available_screen()

        self.teleprompter = TeleprompterView(settings)
        # Wrap teleprompter in preview overlay (preview hidden by default)
        self.preview_overlay = PreviewOverlay(self.teleprompter)
        self.setCentralWidget(self.preview_overlay)

        self.settings_panel = SettingsPanel(settings)
        self.settings_dock = QDockWidget(self.labels.get("settings", "Settings"), self)
        settings_scroll = QScrollArea(self.settings_dock)
        settings_scroll.setWidgetResizable(True)
        settings_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        settings_scroll.setWidget(self.settings_panel)
        self.settings_dock.setWidget(settings_scroll)
        self.settings_dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        self.settings_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetMovable
        )
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.settings_dock)

        self.settings_action = self.settings_dock.toggleViewAction()
        self.settings_action.setText(self.labels.get("view_settings", "View Settings"))
        self.settings_action.setShortcut("Ctrl+Shift+S")
        self.settings_action.setToolTip("Show or hide Settings")
        self.settings_action.triggered.connect(self._on_settings_action)

        self._build_toolbar()
        self.main_controls.populate_preview_cameras(system_profile.cameras)
        self._connect_signals()
        self.statusBar().showMessage("Ready")

    def _fit_to_available_screen(self) -> None:
        """Choose a useful initial size without exceeding the current display."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(1280, 820)
            return
        available = screen.availableGeometry()
        width = min(1280, available.width(), max(640, int(available.width() * 0.9)))
        height = min(820, available.height(), max(480, int(available.height() * 0.9)))
        self.resize(width, height)
        self.move(
            available.x() + max(0, (available.width() - width) // 2),
            available.y() + max(0, (available.height() - height) // 2),
        )

    def _build_toolbar(self) -> None:
        toolbar = self.addToolBar("Controls")
        toolbar.setMovable(False)

        self.projects_action = QAction(self.labels.get("go_to_projects", "Go to Projects"), self)
        self.projects_action.setShortcut("Ctrl+Shift+P")
        self.projects_action.triggered.connect(self.projects_requested.emit)
        self.open_action = QAction(self.labels.get("open_script", "Open Script"), self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.start_action = QAction(self.labels.get("start", "Start"), self)
        self.start_action.setShortcut("Ctrl+R")
        self.stop_action = QAction(self.labels.get("stop", "Stop"), self)
        self.stop_action.setShortcut("Ctrl+.")
        self.stop_action.setEnabled(False)
        self.rewind_action = QAction(self.labels.get("rewind", "Rewind"), self)
        self.rewind_action.setShortcut("Ctrl+Home")

        self.edit_script_action = QAction(self.labels.get("edit_script", "Edit Script / Paste"), self)
        self.edit_script_action.setShortcut("Ctrl+E")
        self.edit_script_action.triggered.connect(self._on_edit_script)

        toolbar.addAction(self.projects_action)
        toolbar.addAction(self.open_action)
        toolbar.addAction(self.edit_script_action)
        toolbar.addAction(self.settings_action)
        self.config_action = QAction(self.labels.get("configure", "Configure"), self)
        toolbar.addAction(self.config_action)
        self.app_settings_action = QAction(self.labels.get("app_settings", "App Settings"), self)
        self.app_settings_action.triggered.connect(self._on_app_settings)
        toolbar.addAction(self.app_settings_action)
        toolbar.addSeparator()
        toolbar.addAction(self.start_action)
        toolbar.addAction(self.stop_action)
        toolbar.addAction(self.rewind_action)
        
        # Navigation actions (shortcuts only)
        self.next_word_action = QAction(self.labels.get("next_word", "Next Word"), self)
        self._apply_shortcut(self.next_word_action, self.settings.shortcut_next_word, [Qt.Key.Key_Right, Qt.Key.Key_Space])
        self.next_word_action.triggered.connect(self.next_word_requested.emit)
        self.addAction(self.next_word_action)
        
        self.prev_word_action = QAction(self.labels.get("previous_word", "Previous Word"), self)
        self._apply_shortcut(self.prev_word_action, self.settings.shortcut_prev_word, [Qt.Key.Key_Left])
        self.prev_word_action.triggered.connect(self.prev_word_requested.emit)
        self.addAction(self.prev_word_action)
        
        self.next_phrase_action = QAction(self.labels.get("next_phrase", "Next Phrase"), self)
        self._apply_shortcut(self.next_phrase_action, self.settings.shortcut_next_phrase, [Qt.Key.Key_PageDown])
        self.next_phrase_action.triggered.connect(self.next_phrase_requested.emit)
        self.addAction(self.next_phrase_action)
        
        self.prev_phrase_action = QAction(self.labels.get("previous_phrase", "Previous Phrase"), self)
        self._apply_shortcut(self.prev_phrase_action, self.settings.shortcut_prev_phrase, [Qt.Key.Key_PageUp])
        self.prev_phrase_action.triggered.connect(self.prev_phrase_requested.emit)
        self.addAction(self.prev_phrase_action)
        
        self.main_controls = MainToolbarControls(self)
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.recording_toolbar = self.addToolBar("Recording Controls")
        self.recording_toolbar.setMovable(False)
        self.recording_controls_scroll = QScrollArea(self.recording_toolbar)
        self.recording_controls_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.recording_controls_scroll.setWidgetResizable(False)
        self.recording_controls_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.recording_controls_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.recording_controls_scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.recording_controls_scroll.setWidget(self.main_controls)
        self.recording_controls_scroll.horizontalScrollBar().rangeChanged.connect(
            self._sync_recording_controls_height
        )
        self._sync_recording_controls_height(0, 0)
        self.recording_toolbar.addWidget(self.recording_controls_scroll)

    def _sync_recording_controls_height(self, _minimum: int, maximum: int) -> None:
        """Reserve scrollbar height only when horizontal scrolling is needed."""
        scrollbar_height = 0
        if maximum > 0:
            scrollbar_height = (
                self.recording_controls_scroll.horizontalScrollBar().sizeHint().height()
            )
        self.recording_controls_scroll.setFixedHeight(
            self.main_controls.sizeHint().height() + scrollbar_height
        )

    def _on_settings_action(self, visible: bool) -> None:
        """Restore a closed/floating Settings pane into the main window."""
        if not visible:
            return
        self.settings_dock.setFloating(False)
        self.settings_dock.show()
        self.settings_dock.raise_()

    def set_project_name(self, directory: str | Path) -> None:
        """Show the active project in the native window title bar."""
        value = str(directory).strip()
        name = Path(value).name if value else "No project selected"
        self.setWindowTitle(f"Project: {name}")

    def _on_edit_script(self) -> None:
        dialog = ScriptEditorDialog(self._script_source_text, self)
        dialog.script_updated.connect(self.script_pasted.emit)
        dialog.exec()

    def _on_app_settings(self) -> None:
        dialog = AppSettingsDialog(self.settings, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.save_preferences()
            self.settings = self.settings.updated(values)
            self.app_settings_changed.emit(values)

    def _apply_shortcut(self, action: QAction, shortcut_str: str, defaults: list) -> None:
        if not shortcut_str:
            action.setShortcuts([QKeySequence(d) for d in defaults])
            return
        
        parts = [p.strip() for p in shortcut_str.split(",") if p.strip()]
        if not parts:
            action.setShortcuts([QKeySequence(d) for d in defaults])
            return
            
        action.setShortcuts([QKeySequence(p) for p in parts])

    def _connect_signals(self) -> None:
        self.open_action.triggered.connect(lambda _checked=False: self._choose_script())
        self.config_action.triggered.connect(lambda _checked=False: self._open_config())
        self.start_action.triggered.connect(lambda _checked=False: self.start_requested.emit())
        self.stop_action.triggered.connect(lambda _checked=False: self.stop_requested.emit())
        self.rewind_action.triggered.connect(lambda _checked=False: self.rewind_requested.emit())

        self.settings_panel.start_requested.connect(self.start_requested.emit)
        self.settings_panel.stop_requested.connect(self.stop_requested.emit)
        self.settings_panel.settings_changed.connect(self.settings_changed.emit)
        self.settings_panel.refresh_microphones_requested.connect(self.microphones_refresh_requested.emit)
        
        # Connect new MainToolbarControls signals
        self.main_controls.start_recording_requested.connect(self.start_recording_requested.emit)
        self.main_controls.stop_recording_requested.connect(self.stop_recording_requested.emit)
        self.main_controls.mode_changed.connect(self.recording_mode_changed.emit)
        self.main_controls.background_changed.connect(self.background_mode_changed.emit)
        self.main_controls.preview_resolution_changed.connect(self.preview_resolution_changed.emit)
        self.main_controls.preview_camera_changed.connect(self.preview_camera_changed.emit)
        self.main_controls.background_color_changed.connect(self.background_color_changed.emit)
        self.main_controls.camera_transform_changed.connect(self.camera_transform_changed.emit)
        
        self.settings_panel.select_recording_dir_requested.connect(self.select_recording_dir_requested.emit)

    def _choose_script(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Open teleprompter script",
            "",
            "Scripts (*.txt *.md *.markdown *.html *.htm);;All files (*.*)",
        )
        if file_path:
            self.script_file_selected.emit(file_path, self.settings_panel.current_input_mode())

    def set_document(
        self, html: str, tokens: list[Token], source_text: str | None = None
    ) -> None:
        if source_text is not None:
            self._script_source_text = source_text
        self.teleprompter.set_tokenized_html(html, tokens)

    def highlight_word(self, index: int, confidence: float | None = None) -> None:
        self.teleprompter.highlight_word(index, confidence)
        if index >= 0:
            conf = "" if confidence is None else f" confidence {confidence:.2f}"
            self.statusBar().showMessage(f"Matched word {index + 1}{conf}")

    def apply_settings(self, settings: AppSettings) -> None:
        self.settings = settings
        self.set_project_name(settings.output_dir)
        self.settings_panel.apply_settings(settings)
        self.teleprompter.apply_settings(settings)
        self.main_controls.apply_preview_settings(
            settings.preview_background_mode,
            settings.preview_resolution,
            settings.preview_video_device,
            settings.background_color,
            settings.camera_transform,
        )
        self.preview_overlay.set_camera_transform(settings.camera_transform)
        
        # Update shortcuts
        self._apply_shortcut(self.next_word_action, settings.shortcut_next_word, [Qt.Key.Key_Right, Qt.Key.Key_Space])
        self._apply_shortcut(self.prev_word_action, settings.shortcut_prev_word, [Qt.Key.Key_Left])
        self._apply_shortcut(self.next_phrase_action, settings.shortcut_next_phrase, [Qt.Key.Key_PageDown])
        self._apply_shortcut(self.prev_phrase_action, settings.shortcut_prev_phrase, [Qt.Key.Key_PageUp])

    def set_microphones(self, devices: list[MicrophoneDevice], selected_index: int | None) -> None:
        self.settings_panel.set_microphones(devices, selected_index)

    def set_listening(self, listening: bool) -> None:
        self.start_action.setEnabled(not listening)
        self.stop_action.setEnabled(listening)
        self.settings_panel.set_listening(listening)

    def set_recording(self, recording: bool, status: str = "") -> None:
        self.settings_panel.set_recording(recording, status)
        self.main_controls.set_recording_state(recording)

    def set_recording_status(self, status: str) -> None:
        self.settings_panel.set_recording_status(status)

    def set_recording_directory(self, directory: str) -> None:
        self.settings_panel.set_recording_directory(directory)

    def choose_project_folder(self, initial_directory: str = "") -> str:
        directory = QFileDialog.getExistingDirectory(
            self,
            "Select or create recording project folder",
            initial_directory,
            QFileDialog.Option.ShowDirsOnly,
        )
        return directory

    def _open_config(self) -> None:
        self.system_profile = self._ensure_recording_capabilities(self.system_profile)
        dialog = ConfigDialog(self.system_profile, parent=self)
        dialog.saved.connect(lambda s: self.config_saved.emit())
        # When the dialog verifies encoders, propagate the updated profile to
        # the controller AND keep our own copy in sync so re-opening the dialog
        # doesn't lose the verification results.
        def _on_profile_updated(new_profile):
            self.system_profile = new_profile
            self.profile_updated.emit(new_profile)
        dialog.profile_updated.connect(_on_profile_updated)
        # Encoder verification happens during ConfigDialog construction,
        # before this signal can be connected. Publish the resulting profile
        # explicitly so recording does not retain a stale device-only profile.
        _on_profile_updated(dialog.system_profile)
        dialog.exec()

    @staticmethod
    def _ensure_recording_capabilities(profile: SystemProfile) -> SystemProfile:
        """Load encoder/muxer support without changing the discovery backend."""
        if profile.video_encoders:
            return profile
        try:
            recording = probe_recording_capabilities(resolve_media_tool("ffmpeg"))
        except Exception:
            logger.exception("Could not probe FFmpeg recording capabilities")
            return profile
        return profile.with_recording_capabilities(recording)

    def set_status(self, message: str) -> None:
        self.statusBar().showMessage(message)
