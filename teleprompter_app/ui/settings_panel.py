"""Settings panel for rendering, audio, and recognition options."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import QUrl, Signal, Qt
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from teleprompter_app.audio.mic_manager import MicrophoneDevice
from teleprompter_app.core.parser import InputType
from teleprompter_app.utils.config import AppSettings
from teleprompter_app.speech.vosk_engine import detect_model_sample_rate
from teleprompter_app.utils.app_resources import load_labels


PROJECT_ROOT = Path(__file__).resolve().parents[2]
VOSK_MODEL_ROOTS = (
    PROJECT_ROOT / "Vosk Models",
    PROJECT_ROOT / "models",
    PROJECT_ROOT,
)
VOSK_LANGUAGE_PRESETS = (
    ("en-in", "English (India)"),
    ("en-us", "English (US)"),
)
VOSK_MODELS_URL = "https://alphacephei.com/vosk/models"


def discover_vosk_presets(
    search_roots: Iterable[Path] = VOSK_MODEL_ROOTS,
) -> dict[str, Path]:
    """Find the newest bundled model folder for each supported preset."""
    discovered: dict[str, Path] = {}
    for root in search_roots:
        if not root.is_dir():
            continue
        try:
            children = [path for path in root.iterdir() if path.is_dir()]
        except OSError:
            continue
        for language, _label in VOSK_LANGUAGE_PRESETS:
            if language in discovered:
                continue
            matches = [
                path
                for path in children
                if "vosk-model" in path.name.casefold()
                and language in path.name.casefold()
            ]
            if matches:
                discovered[language] = sorted(
                    matches,
                    key=lambda path: path.name.casefold(),
                )[-1].resolve()
    return discovered


class SettingsPanel(QWidget):
    """Control panel that emits normalized setting dictionaries."""

    settings_changed = Signal(dict)
    refresh_microphones_requested = Signal()
    start_requested = Signal()
    stop_requested = Signal()
    start_recording_requested = Signal()
    stop_recording_requested = Signal()
    select_recording_dir_requested = Signal()

    def __init__(self, settings: AppSettings, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self.settings = settings
        self.labels = load_labels(getattr(settings, "app_language", "en"))
        self._devices: list[MicrophoneDevice] = []
        self._building = False
        self._build_ui()
        self.apply_settings(settings)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        text_group = QGroupBox(self.labels.get("text", "Text"))
        text_form = QFormLayout(text_group)

        self.font_family = QFontComboBox()
        self.font_size = QSpinBox()
        self.font_size.setRange(18, 120)
        self.font_size.setSingleStep(2)

        self.text_color_button = QPushButton()
        self.text_color_button.setToolTip("Choose text color")

        self.bold = QCheckBox(self.labels.get("bold", "Bold"))
        self.italic = QCheckBox(self.labels.get("italic", "Italic"))
        self.underline = QCheckBox(self.labels.get("underline", "Underline"))

        style_row = QHBoxLayout()
        style_row.addWidget(self.bold)
        style_row.addWidget(self.italic)
        style_row.addWidget(self.underline)

        text_form.addRow(self.labels.get("font", "Font"), self.font_family)
        text_form.addRow(self.labels.get("size", "Size"), self.font_size)
        text_form.addRow(self.labels.get("color", "Color"), self.text_color_button)
        text_form.addRow(self.labels.get("style", "Style"), style_row)

        render_group = QGroupBox(self.labels.get("highlighting", "Highlighting"))
        render_form = QFormLayout(render_group)
        self.highlight_color_button = QPushButton()
        self.highlight_color_button.setToolTip("Choose highlight color")
        self.scroll_speed = QSlider(Qt.Orientation.Horizontal)
        self.scroll_speed.setRange(1, 100)
        self.scroll_speed.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.scroll_speed.setTickInterval(10)
        render_form.addRow(self.labels.get("highlight", "Highlight"), self.highlight_color_button)
        render_form.addRow(self.labels.get("scroll_speed", "Scroll speed"), self.scroll_speed)

        # Input group
        input_group = QGroupBox(self.labels.get("input", "Input"))
        input_form = QFormLayout(input_group)
        self.input_mode = QComboBox()
        self.input_mode.addItem("Auto from file", "")
        self.input_mode.addItem("Plain text", InputType.PLAIN.value)
        self.input_mode.addItem("Markdown", InputType.MARKDOWN.value)
        self.input_mode.addItem("HTML", InputType.HTML.value)
        input_form.addRow(self.labels.get("mode", "Mode"), self.input_mode)

        # Audio group
        audio_group = QGroupBox(self.labels.get("audio", "Audio"))
        audio_form = QFormLayout(audio_group)
        self.microphone = QComboBox()
        self.speech_sample_rate = QComboBox()
        self.model_profile = QLabel(self.labels.get("model_profile_not_loaded", "Model profile: not loaded"))
        self.model_profile.setWordWrap(True)
        self.model_profile.setStyleSheet("color: #555; font-size: 11px;")
        self.refresh_mics = QPushButton(self.labels.get("refresh", "Refresh"))
        mic_row = QHBoxLayout()
        mic_row.addWidget(self.microphone, 1)
        mic_row.addWidget(self.refresh_mics)

        self.model_path = QLineEdit()
        self.model_path.setPlaceholderText("Path to Vosk model directory")
        self.model_preset = QComboBox()
        self._populate_model_presets()
        self.browse_model = QPushButton(self.labels.get("browse", "Browse"))
        self.download_models = QPushButton(self.labels.get("download", "Download"))
        self.download_models.setToolTip("Open the official Vosk model download page")
        model_row = QHBoxLayout()
        model_row.addWidget(self.model_path, 1)
        model_row.addWidget(self.browse_model)
        model_row.addWidget(self.download_models)

        audio_form.addRow(self.labels.get("listening_microphone", "Listening microphone"), mic_row)
        audio_form.addRow(self.labels.get("listening_sample_rate", "Listening sample rate"), self.speech_sample_rate)
        audio_form.addRow(self.labels.get("model_guidance", "ⓘ Model guidance"), self.model_profile)
        audio_form.addRow(self.labels.get("vosk_preset", "Vosk preset"), self.model_preset)
        audio_form.addRow(self.labels.get("vosk_model_path", "Vosk model path"), model_row)

        # Project group
        project_group = QGroupBox(self.labels.get("project", "Project"))
        project_form = QFormLayout(project_group)
        self.recording_dir = QLineEdit()
        self.recording_dir.setReadOnly(True)
        self.recording_dir.setPlaceholderText("Choose project folder before recording")
        self.select_recording_dir = QPushButton(self.labels.get("select", "Select"))
        recording_dir_row = QHBoxLayout()
        recording_dir_row.addWidget(self.recording_dir, 1)
        recording_dir_row.addWidget(self.select_recording_dir)
        project_form.addRow(self.labels.get("directory", "Directory"), recording_dir_row)

        controls = QGroupBox(self.labels.get("session", "Session"))
        controls_layout = QHBoxLayout(controls)
        self.start_button = QPushButton(self.labels.get("start_listening", "Start Listening"))
        self.stop_button = QPushButton(self.labels.get("stop", "Stop"))
        self.stop_button.setEnabled(False)
        controls_layout.addWidget(self.start_button)
        controls_layout.addWidget(self.stop_button)

        root.addWidget(text_group)
        root.addWidget(render_group)
        root.addWidget(project_group)
        root.addWidget(input_group)
        root.addWidget(audio_group)
        root.addWidget(controls)
        root.addStretch(1)

        self.font_family.currentFontChanged.connect(lambda _font: self._emit_settings())
        self.font_size.valueChanged.connect(lambda _value: self._emit_settings())
        self.text_color_button.clicked.connect(lambda _checked=False: self._choose_color("text_color"))
        self.highlight_color_button.clicked.connect(lambda _checked=False: self._choose_color("highlight_color"))
        self.bold.toggled.connect(lambda _checked: self._emit_settings())
        self.italic.toggled.connect(lambda _checked: self._emit_settings())
        self.underline.toggled.connect(lambda _checked: self._emit_settings())
        self.scroll_speed.valueChanged.connect(lambda _value: self._emit_settings())
        self.input_mode.currentIndexChanged.connect(lambda _index: self._emit_settings())
        self.speech_sample_rate.currentIndexChanged.connect(lambda _index: self._emit_settings())
        self.model_preset.currentIndexChanged.connect(self._on_model_preset_changed)

        self.microphone.currentIndexChanged.connect(lambda _index: self._on_microphone_selection_changed())
        self.model_path.editingFinished.connect(self._refresh_model_profile)
        # recording format controls moved to Configure dialog
        self.browse_model.clicked.connect(lambda _checked=False: self._browse_model())
        self.download_models.clicked.connect(lambda _checked=False: self._open_vosk_models_page())
        self.refresh_mics.clicked.connect(lambda _checked=False: self.refresh_microphones_requested.emit())
        self.start_button.clicked.connect(lambda _checked=False: self.start_requested.emit())
        self.stop_button.clicked.connect(lambda _checked=False: self.stop_requested.emit())
        self.select_recording_dir.clicked.connect(lambda _checked=False: self.select_recording_dir_requested.emit())
        self.microphone.setToolTip("Select the microphone used for live speech highlighting.")
        self.speech_sample_rate.setToolTip("Capture rate for the selected highlighter microphone. Prefer the model rate shown below when the device supports it.")
        self.model_path.setToolTip("Folder containing the Vosk model. The model profile below is read from this folder.")
        self.input_mode.setToolTip("Choose how the script is parsed. Markdown and HTML are converted to readable text while preserving structure.")
        # recording start/stop handled from Configure dialog now

    def apply_settings(self, settings: AppSettings) -> None:
        self._building = True
        self.settings = settings
        self.font_family.setCurrentFont(QFont(settings.font_family))
        self.font_size.setValue(settings.font_size)
        self.bold.setChecked(settings.bold)
        self.italic.setChecked(settings.italic)
        self.underline.setChecked(settings.underline)
        self.scroll_speed.setValue(settings.scroll_speed)
        self.model_path.setText(settings.vosk_model_path)
        self._update_model_profile(settings.vosk_model_path)
        self._select_model_preset_for_path(settings.vosk_model_path)
        self.recording_dir.setText(settings.output_dir)
        self._set_button_color(self.text_color_button, settings.text_color, "Text color")
        self._set_button_color(self.highlight_color_button, settings.highlight_color, "Highlight color")



        index = self.input_mode.findData(settings.input_mode)
        self.input_mode.setCurrentIndex(index if index >= 0 else 0)
        self._building = False

    def set_microphones(self, devices: list[MicrophoneDevice], selected_index: int | None) -> None:
        self._building = True
        self._devices = devices
        self.microphone.clear()
        if not devices:
            self.microphone.addItem("No microphones found", -1)
            self.microphone.setEnabled(False)
        else:
            self.microphone.setEnabled(True)
            for device in devices:
                self.microphone.addItem(device.label, device.index)
            selected = next(
                (
                    index
                    for index, device in enumerate(devices)
                    if device.includes_index(selected_index)
                ),
                -1,
            )
            self.microphone.setCurrentIndex(selected if selected >= 0 else 0)
            # Populate only rates verified for the selected device.
            cur_index = self.microphone.currentIndex()
            if cur_index >= 0:
                device_index = self.microphone.currentData()
                for dev in devices:
                    if dev.index == device_index:
                        self._update_speech_rates_for_device(dev)
                        break
        self._building = False

    def _on_microphone_selection_changed(self) -> None:
        if self._building:
            return
        idx = self.microphone.currentIndex()
        if idx < 0:
            return
        device_index = self.microphone.currentData()
        for dev in getattr(self, "_devices", []):
            if dev.index == device_index:
                self._update_speech_rates_for_device(dev)
                break

    def _update_speech_rates_for_device(self, device: MicrophoneDevice) -> None:
        """Populate the speech-rate selector from this device's probe results."""
        rates = device.supported_sample_rates
        was_building = self._building
        self._building = True
        self.speech_sample_rate.clear()
        for rate in rates:
            self.speech_sample_rate.addItem(f"{rate} Hz", rate)
        if rates:
            # Prefer 8 kHz only when the selected device's probe verified it.
            selected = self.speech_sample_rate.findData(8000)
            if selected < 0:
                selected = self.speech_sample_rate.findData(self.settings.speech_sample_rate)
            if selected < 0:
                selected = self.speech_sample_rate.findData(device.default_sample_rate)
            self.speech_sample_rate.setCurrentIndex(selected if selected >= 0 else 0)
            self.speech_sample_rate.setEnabled(True)
        else:
            self.speech_sample_rate.addItem("No verified rates", -1)
            self.speech_sample_rate.setEnabled(False)
        self._building = was_building
        if not was_building:
            self._emit_settings()

    def _update_model_profile(self, model_path: str) -> None:
        path = Path(model_path).expanduser() if model_path else None
        if path is None or not path.exists():
            self.model_profile.setText("Model profile: path not found")
            self.model_profile.setToolTip("Choose a valid Vosk model folder to inspect its sample rate and capabilities.")
            return
        try:
            rate = detect_model_sample_rate(path)
            size_mb = sum(item.stat().st_size for item in path.rglob("*") if item.is_file()) / (1024 * 1024)
            grammar = (path / "graph" / "HCLr.fst").exists() and (path / "graph" / "Gr.fst").exists()
            guidance = "lowercase/punctuation/newlines are accepted; matching is normalized by the app"
            grammar_note = "script grammar supported" if grammar else "full-model decoding"
            self.model_profile.setText(
                f"Input: {rate:,} Hz PCM16 mono · {size_mb:.0f} MB · {grammar_note}. Recommended: capture at {rate:,} Hz when available; {guidance}."
            )
            self.model_profile.setToolTip(
                f"Detected Vosk model rate: {rate:,} Hz. The app resamples other microphone rates automatically. "
                f"{grammar_note.capitalize()}; punctuation and line breaks do not need to be removed from scripts."
            )
        except OSError as exc:
            self.model_profile.setText(f"Model profile unavailable: {exc}")

    def _refresh_model_profile(self) -> None:
        self._update_model_profile(self.model_path.text().strip())
        self._emit_settings()

    def set_listening(self, listening: bool) -> None:
        self.start_button.setEnabled(not listening)
        self.stop_button.setEnabled(listening)

    def set_recording(self, recording: bool, status: str = "") -> None:
        # disable selection while recording
        try:
            self.select_recording_dir.setEnabled(not recording)
        except Exception:
            pass
        if status:
            # update tooltip with status
            try:
                self.select_recording_dir.setToolTip(status)
            except Exception:
                pass

    def set_recording_status(self, status: str) -> None:
        try:
            self.select_recording_dir.setToolTip(status)
        except Exception:
            pass

    def set_recording_directory(self, directory: str) -> None:
        self.recording_dir.setText(directory)
        self._emit_settings()

    def current_input_mode(self) -> str:
        return str(self.input_mode.currentData() or "")

    def _emit_settings(self) -> None:
        if self._building:
            return
        microphone_index = self.microphone.currentData()
        speech_sample_rate = self.speech_sample_rate.currentData()
        for device in self._devices:
            if device.index == microphone_index and speech_sample_rate:
                microphone_index = device.device_index_for_rate(int(speech_sample_rate))
                break
        self.settings_changed.emit(
            {
                "font_family": self.font_family.currentFont().family(),
                "font_size": self.font_size.value(),
                "text_color": self.settings.text_color,
                "bold": self.bold.isChecked(),
                "italic": self.italic.isChecked(),
                "underline": self.underline.isChecked(),
                "highlight_color": self.settings.highlight_color,
                "scroll_speed": self.scroll_speed.value(),
                "input_mode": self.current_input_mode(),
                "microphone_index": int(microphone_index) if microphone_index is not None else -1,
                "highlight_microphone_index": int(microphone_index) if microphone_index is not None else -1,
                "speech_sample_rate": int(speech_sample_rate) if speech_sample_rate and speech_sample_rate > 0 else self.settings.speech_sample_rate,
                "vosk_model_path": self.model_path.text().strip(),
                "output_dir": self.recording_dir.text().strip(),
            }
        )

    def _choose_color(self, field_name: str) -> None:
        current = QColor(getattr(self.settings, field_name))
        color = QColorDialog.getColor(current, self, "Choose color")
        if not color.isValid():
            return

        value = color.name()
        self.settings = self.settings.updated({field_name: value})
        button = self.text_color_button if field_name == "text_color" else self.highlight_color_button
        label = "Text color" if field_name == "text_color" else "Highlight color"
        self._set_button_color(button, value, label)
        self._emit_settings()

    def _browse_model(self) -> None:
        current_path = Path(self.model_path.text()).expanduser() if self.model_path.text() else None
        bundled_root = VOSK_MODEL_ROOTS[0]
        initial_directory = current_path if current_path and current_path.is_dir() else bundled_root
        directory = QFileDialog.getExistingDirectory(
            self,
            "Select Vosk model directory",
            str(initial_directory if initial_directory.is_dir() else Path.home()),
        )
        if directory:
            self.model_path.setText(directory)
            self._update_model_profile(directory)
            self._select_model_preset_for_path(directory)
            self._emit_settings()

    def _populate_model_presets(self) -> None:
        discovered = discover_vosk_presets()
        for language, label in VOSK_LANGUAGE_PRESETS:
            path = discovered.get(language)
            if path is None:
                self.model_preset.addItem(f"{label} — not installed", "")
            else:
                self.model_preset.addItem(f"{label} — {path.name}", str(path))

    def _on_model_preset_changed(self, _index: int) -> None:
        if self._building:
            return
        path = str(self.model_preset.currentData() or "")
        if not path:
            return
        self.model_path.setText(path)
        self._update_model_profile(path)
        self._emit_settings()

    def _select_model_preset_for_path(self, model_path: str) -> None:
        if not model_path:
            self.model_preset.setCurrentIndex(-1)
            return
        target = str(Path(model_path).expanduser().resolve())
        index = self.model_preset.findData(target)
        self.model_preset.setCurrentIndex(index)

    def _open_vosk_models_page(self) -> None:
        QDesktopServices.openUrl(QUrl(VOSK_MODELS_URL))

    def _set_button_color(self, button: QPushButton, color: str, label: str) -> None:
        button.setText(color)
        button.setStyleSheet(
            f"QPushButton {{ background: {color}; color: {self._contrast_color(color)}; padding: 6px; }}"
        )
        button.setAccessibleName(label)

    def _set_combo_by_data(self, combo: QComboBox, value: object) -> None:
        index = combo.findData(value)
        combo.setCurrentIndex(index if index >= 0 else 0)

    def _contrast_color(self, color: str) -> str:
        qcolor = QColor(color)
        if not qcolor.isValid():
            return "#ffffff"
        luminance = 0.299 * qcolor.red() + 0.587 * qcolor.green() + 0.114 * qcolor.blue()
        return "#111111" if luminance > 150 else "#ffffff"
