from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, Signal, Slot
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QDoubleSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from teleprompter_app.utils.config import ConfigManager, AppSettings, SubtitleTimingMode
from teleprompter_app.system_profile import CameraProfile, SystemProfile, EncoderState
from teleprompter_app.utils.app_resources import load_labels

logger = logging.getLogger(__name__)


# FFmpeg exposes hundreds of muxers, including checksum, subtitle, device,
# and legacy mobile formats.  The output container field is for the video
# stream, so only contemporary video containers belong in that selector.
MODERN_VIDEO_CONTAINERS = ("mkv", "mp4", "mov", "webm")


def modern_video_containers(profile_containers: object) -> tuple[str, ...]:
    """Return usable modern video containers from the probed capabilities."""

    available = {
        str(value).strip().lower().lstrip(".")
        for value in (profile_containers or ())
        if str(value).strip()
    }
    filtered = tuple(
        container for container in MODERN_VIDEO_CONTAINERS if container in available
    )
    # A partially populated probe should never leave the dialog without a
    # valid choice; MKV/MP4 are supported by the recording pipeline.
    return filtered or MODERN_VIDEO_CONTAINERS[:2]


class ShortcutLineEdit(QLineEdit):
    """A line edit that records the next key sequence pressed."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("Press any key...")
        self.setReadOnly(True)
        self.setClearButtonEnabled(True)

    def keyPressEvent(self, event):
        key = event.key()
        # Ignore modifier-only presses
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
            return

        # Use QKeySequence to get a standard string representation
        try:
            seq = QKeySequence(event.keyCombination())
        except AttributeError:
            # Fallback for older versions if needed
            modifiers = event.modifiers()
            seq = QKeySequence(modifiers | key)

        self.setText(seq.toString())
        self.clearFocus()
        event.accept()

    def mousePressEvent(self, event):
        self.setFocus()
        super().mousePressEvent(event)


# ---------------------------------------------------------------------------
# Preset definitions
# ---------------------------------------------------------------------------

PRESETS = {
    "stable_4k_feed": {
        "label": "Stable 4K Camera Feed",
        "video_encoder_type": "copy",
        "video_codec_mode": "copy",
        "software_encoder": "",
        "hardware_encoder": "",
        "container": "mkv",
        "audio_codec": "flac",
        "audio_bitrate": "",
        "description": "Stream Copy + FLAC. Preserves raw camera MJPEG stream. No re-encoding CPU load. Best choice for 4K.",
    },
    "windows_friendly": {
        "label": "Windows Friendly H.264",
        "video_encoder_type": "software",
        "video_codec_mode": "standard",
        "software_encoder": "libx264",
        "hardware_encoder": "",
        "container": "mp4",
        "audio_codec": "aac",
        "audio_bitrate": "192k",
        "description": "H.264 MP4 + AAC. Maximum compatibility for Windows Media Player and sharing. Heavy on CPU at 4K.",
    },
    "hardware_hq": {
        "label": "Hardware High Quality",
        "video_encoder_type": "hardware",
        "video_codec_mode": "hardware_hq",
        "software_encoder": "",
        "hardware_encoder": "__best__",  # resolved at save time
        "container": "mkv",
        "audio_codec": "flac",
        "audio_bitrate": "",
        "description": "GPU-accelerated H.264 + FLAC. Low CPU usage. Only available if a usable hardware encoder is detected.",
    },
    "archival_lossless": {
        "label": "Archival Lossless",
        "video_encoder_type": "software",
        "video_codec_mode": "lossless_ffv1",
        "software_encoder": "ffv1",
        "hardware_encoder": "",
        "container": "mkv",
        "audio_codec": "flac",
        "audio_bitrate": "",
        "description": "FFV1 Lossless + FLAC. True bit-perfect archival. Very heavy — NOT recommended for 4K on this system.",
    },
    "custom": {
        "label": "Custom",
        "description": "Manual configuration. All fields editable.",
    },
}


SUBTITLE_PRESETS = {
    "effective_detection": {
        "label": "Effective Detection (Default)",
        "description": "Low-latency en-IN settings captured from the proven detection configuration.",
        "subtitle_source": "script",
        "subtitle_mode": "word",
        "subtitle_timing_mode": SubtitleTimingMode.SPEECH_ASSISTED,
        "speech_partial_matching": True,
        "speech_grammar_enabled": True,
        "speech_debounce_ms": 100,
        "speech_window_size": 2,
        "speech_fuzzy_threshold": 2,
        "speech_preset": "turbo",
        "speech_language": "en-in",
        "speech_model_type": "small",
        "speech_filler_words": "[um], [uh], the, a, and, or, of, an",
        "speech_block_size": 128,
        "speech_instant_match": True,
        "speech_beam": 3.0,
        "speech_max_active": 300,
        "speech_phrase_match_min": 2,
        "speech_lookahead": 5,
    },
    "fast_response": {
        "label": "Fast Response",
        "description": "Prioritizes immediate highlighting with a small search window.",
        "subtitle_source": "script",
        "subtitle_mode": "word",
        "subtitle_timing_mode": SubtitleTimingMode.SPEECH_ASSISTED,
        "speech_partial_matching": True,
        "speech_grammar_enabled": True,
        "speech_debounce_ms": 50,
        "speech_window_size": 8,
        "speech_fuzzy_threshold": 1,
        "speech_preset": "turbo",
        "speech_language": "en-us",
        "speech_model_type": "small",
        "speech_filler_words": "[um], [uh], the, a, and, or, of, an",
        "speech_block_size": 256,
        "speech_instant_match": True,
        "speech_beam": 8.0,
        "speech_max_active": 3000,
        "speech_phrase_match_min": 1,
        "speech_lookahead": 25,
    },
    "balanced_tracking": {
        "label": "Balanced Tracking",
        "description": "Balances responsiveness and recovery when speech differs slightly from the script.",
        "subtitle_source": "script",
        "subtitle_mode": "both",
        "subtitle_timing_mode": SubtitleTimingMode.SPEECH_ASSISTED,
        "speech_partial_matching": True,
        "speech_grammar_enabled": True,
        "speech_debounce_ms": 250,
        "speech_window_size": 15,
        "speech_fuzzy_threshold": 2,
        "speech_preset": "balanced",
        "speech_language": "en-us",
        "speech_model_type": "small",
        "speech_filler_words": "[um], [uh], the, a, and, or, of, an",
        "speech_block_size": 512,
        "speech_instant_match": False,
        "speech_beam": 13.0,
        "speech_max_active": 7000,
        "speech_phrase_match_min": 1,
        "speech_lookahead": 20,
    },
    "smooth_large_models": {
        "label": "Smooth Highlighting for Large Models",
        "description": "Balanced en-IN tracking tuned for smoother highlighting with large Vosk models.",
        "subtitle_source": "script",
        "subtitle_mode": "both",
        "subtitle_timing_mode": SubtitleTimingMode.SPEECH_ASSISTED,
        "speech_partial_matching": True,
        "speech_grammar_enabled": True,
        "speech_debounce_ms": 250,
        "speech_window_size": 15,
        "speech_fuzzy_threshold": 5,
        "speech_preset": "balanced",
        "speech_language": "en-in",
        "speech_model_type": "large",
        "speech_filler_words": "[um], [uh]",
        "speech_block_size": 128,
        "speech_instant_match": True,
        "speech_beam": 15.0,
        "speech_max_active": 7000,
        "speech_phrase_match_min": 1,
        "speech_lookahead": 7,
    },
    "stable_accuracy": {
        "label": "Stable Accuracy",
        "description": "Uses a wider search and stricter confirmation to reduce false advances.",
        "subtitle_source": "script",
        "subtitle_mode": "both",
        "subtitle_timing_mode": SubtitleTimingMode.SPEECH,
        "speech_partial_matching": True,
        "speech_grammar_enabled": True,
        "speech_debounce_ms": 500,
        "speech_window_size": 30,
        "speech_fuzzy_threshold": 3,
        "speech_preset": "stable",
        "speech_language": "en-us",
        "speech_model_type": "small",
        "speech_filler_words": "[um], [uh], the, a, and, or, of, an",
        "speech_block_size": 1024,
        "speech_instant_match": False,
        "speech_beam": 18.0,
        "speech_max_active": 10000,
        "speech_phrase_match_min": 2,
        "speech_lookahead": 15,
    },
    "script_locked_vosk": {
        "label": "Script-Locked Vosk",
        "label_key": "subtitle_script_locked_vosk",
        "description": "Constrains Vosk to the script vocabulary for fast, deterministic real-time highlighting.",
        "description_key": "subtitle_script_locked_vosk_description",
        "subtitle_source": "script", "subtitle_mode": "word",
        "subtitle_timing_mode": SubtitleTimingMode.SPEECH_ASSISTED,
        "speech_partial_matching": True, "speech_grammar_enabled": True,
        "speech_debounce_ms": 75, "speech_window_size": 6, "speech_fuzzy_threshold": 1,
        "speech_preset": "turbo", "speech_language": "en-in", "speech_model_type": "small",
        "speech_filler_words": "[um], [uh]", "speech_block_size": 128,
        "speech_instant_match": True, "speech_beam": 3.0, "speech_max_active": 1000,
        "speech_phrase_match_min": 1, "speech_lookahead": 12,
    },
    "live_partial_follow": {
        "label": "Live Partial Follow",
        "label_key": "subtitle_live_partial_follow",
        "description": "Prioritizes the newest partial hypothesis for the smallest perceived speech-to-highlight delay.",
        "description_key": "subtitle_live_partial_follow_description",
        "subtitle_source": "script", "subtitle_mode": "word",
        "subtitle_timing_mode": SubtitleTimingMode.SPEECH_ASSISTED,
        "speech_partial_matching": True, "speech_grammar_enabled": True,
        "speech_debounce_ms": 50, "speech_window_size": 8, "speech_fuzzy_threshold": 1,
        "speech_preset": "turbo", "speech_language": "en-us", "speech_model_type": "small",
        "speech_filler_words": "[um], [uh]", "speech_block_size": 128,
        "speech_instant_match": True, "speech_beam": 8.0, "speech_max_active": 3000,
        "speech_phrase_match_min": 1, "speech_lookahead": 40,
    },
    "pause_stable_tracking": {
        "label": "Pause-Stable Tracking",
        "label_key": "subtitle_pause_stable_tracking",
        "description": "Holds briefly at pauses to avoid false advances while retaining a broad search window.",
        "description_key": "subtitle_pause_stable_tracking_description",
        "subtitle_source": "script", "subtitle_mode": "both",
        "subtitle_timing_mode": SubtitleTimingMode.SPEECH_ASSISTED,
        "speech_partial_matching": True, "speech_grammar_enabled": True,
        "speech_debounce_ms": 300, "speech_window_size": 15, "speech_fuzzy_threshold": 2,
        "speech_preset": "balanced", "speech_language": "en-us", "speech_model_type": "small",
        "speech_filler_words": "[um], [uh]", "speech_block_size": 256,
        "speech_instant_match": False, "speech_beam": 13.0, "speech_max_active": 7000,
        "speech_phrase_match_min": 2, "speech_lookahead": 20,
    },
    "reacquire_after_skip": {
        "label": "Reacquire After Skip",
        "label_key": "subtitle_reacquire_after_skip",
        "description": "Uses a wide look-ahead range to recover after missed, skipped, or reordered words.",
        "description_key": "subtitle_reacquire_after_skip_description",
        "subtitle_source": "script", "subtitle_mode": "both",
        "subtitle_timing_mode": SubtitleTimingMode.SPEECH,
        "speech_partial_matching": True, "speech_grammar_enabled": True,
        "speech_debounce_ms": 200, "speech_window_size": 30, "speech_fuzzy_threshold": 3,
        "speech_preset": "stable", "speech_language": "en-us", "speech_model_type": "small",
        "speech_filler_words": "[um], [uh]", "speech_block_size": 256,
        "speech_instant_match": False, "speech_beam": 18.0, "speech_max_active": 10000,
        "speech_phrase_match_min": 2, "speech_lookahead": 60,
    },
    "custom": {
        "label": "Custom",
        "description": "Manual subtitle and recognition settings.",
    },
}

RECOGNITION_PRESETS = (
    ("balanced", "recognition_balanced", "recognition_balanced_description"),
    ("turbo", "recognition_turbo", "recognition_turbo_description"),
    ("stable", "recognition_stable", "recognition_stable_description"),
    ("custom", "recognition_custom", "recognition_custom_description"),
)


class ConfigDialog(QDialog):
    saved = Signal(AppSettings)
    # Emitted whenever this dialog verifies or updates encoder states so the
    # controller can replace its stale system_profile with the latest version.
    profile_updated = Signal(object)  # carries the updated SystemProfile

    def __init__(
        self,
        system_profile: SystemProfile,
        config_path: Path | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.system_profile = system_profile
        self.manager = ConfigManager(config_path)
        self.settings = self.manager.load()
        self.labels = load_labels(getattr(self.settings, "app_language", "en"))
        self.setWindowTitle(self.labels.get("recording_configuration", "Recording Configuration"))
        self._loading_settings = True
        self._applying_subtitle_preset = False
        self._build_ui()
        self._populate_from_profile()
        self._restore_settings()
        self._loading_settings = False
        self._fit_to_screen()

    def _build_ui(self) -> None:
        self.tabs = QTabWidget(self)

        self.device_tab = QWidget()
        self.video_tab = QWidget()
        self.output_tab = QWidget()
        self.subtitle_tab = QWidget()

        self.device_scroll = self._add_scrollable_tab(self.device_tab, self.labels.get("device", "Device"))
        self.video_scroll = self._add_scrollable_tab(self.video_tab, self.labels.get("video", "Video"))
        self.output_scroll = self._add_scrollable_tab(self.output_tab, self.labels.get("output", "Output"))
        self.subtitle_scroll = self._add_scrollable_tab(self.subtitle_tab, self.labels.get("subtitles", "Subtitles"))

        self._build_device_tab()
        self._build_video_tab()
        self._build_output_tab()
        self._build_subtitle_tab()

        self.save_btn = QPushButton(self.labels.get("save", "Save"))
        self.cancel_btn = QPushButton(self.labels.get("cancel", "Cancel"))

        self.save_btn.clicked.connect(self._save)
        self.cancel_btn.clicked.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        button_layout = QHBoxLayout()
        button_layout.addStretch(1)
        button_layout.addWidget(self.save_btn)
        button_layout.addWidget(self.cancel_btn)
        layout.addLayout(button_layout)

    def _add_scrollable_tab(self, content: QWidget, title: str) -> QScrollArea:
        """Add tab content inside a vertical scroll viewport."""
        scroll = QScrollArea(self.tabs)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        self.tabs.addTab(scroll, title)
        return scroll

    def _fit_to_screen(self) -> None:
        """Choose a useful initial size without exceeding the current screen."""
        available = self.screen().availableGeometry()
        width = min(900, max(560, int(available.width() * 0.85)))
        height = min(720, max(420, int(available.height() * 0.85)))
        self.resize(width, height)

    def _build_device_tab(self) -> None:
        form = QFormLayout(self.device_tab)

        backend = QLabel(self.system_profile.discovery_backend_label)
        backend.setToolTip(
            "Features: " + ", ".join(self.system_profile.backend_capabilities)
            if self.system_profile.backend_capabilities else "No backend-specific features reported"
        )
        form.addRow(self.labels.get("device_discovery_engine", "Device Discovery Engine"), backend)

        self.recording_camera = QComboBox()
        
        self.preview_background_mode = QComboBox()
        self.preview_background_mode.addItem("No Preview", "none")
        self.preview_background_mode.addItem("Color", "color")
        self.preview_background_mode.addItem("Camera Preview", "camera")

        self.preview_camera = QComboBox()
        self.audio_device = QComboBox()
        self.highlight_mic = QComboBox()

        form.addRow(self.labels.get("recording_camera", "Recording Camera"), self.recording_camera)
        form.addRow(self.labels.get("preview_background", "Preview Background"), self.preview_background_mode)
        form.addRow(self.labels.get("preview_camera", "Preview Camera"), self.preview_camera)
        form.addRow(self.labels.get("recording_microphone", "Recording Microphone"), self.audio_device)
        form.addRow(self.labels.get("highlight_microphone", "Highlight Microphone"), self.highlight_mic)

        self.recording_camera.currentIndexChanged.connect(self._on_camera_changed)
        self.preview_background_mode.currentIndexChanged.connect(self._on_preview_background_changed)
        self.audio_device.currentIndexChanged.connect(self._on_audio_device_changed)
        self._on_preview_background_changed()

    def _on_preview_background_changed(self) -> None:
        mode = self.preview_background_mode.currentData()
        self.preview_camera.setEnabled(mode == "camera")

    def _build_video_tab(self) -> None:
        main_layout = QVBoxLayout(self.video_tab)

        # --- Output Preset ---
        preset_group = QGroupBox(self.labels.get("output_preset", "Output Preset"))
        preset_form = QFormLayout(preset_group)
        self.preset_combo = QComboBox()
        for key, info in PRESETS.items():
            self.preset_combo.addItem(info["label"], key)
        self.preset_desc = QLabel()
        self.preset_desc.setWordWrap(True)
        self.preset_desc.setStyleSheet("color: #666; font-size: 11px;")
        preset_form.addRow(self.labels.get("preset", "Preset"), self.preset_combo)
        preset_form.addRow(self.preset_desc)
        main_layout.addWidget(preset_group)

        # --- Capture settings ---
        capture_group = QGroupBox(self.labels.get("capture_source", "Capture Source"))
        capture_form = QFormLayout(capture_group)
        self.resolution = QComboBox()
        self.fps = QComboBox()
        self.pixel_format = QComboBox()
        capture_form.addRow(self.labels.get("pixel_format", "Pixel format"), self.pixel_format)
        capture_form.addRow(self.labels.get("resolution", "Resolution"), self.resolution)
        capture_form.addRow(self.labels.get("advertised_fps", "Advertised FPS"), self.fps)
        main_layout.addWidget(capture_group)

        # --- Encoding Settings ---
        encoding_group = QGroupBox(self.labels.get("video_encoding", "Video Encoding"))
        self.encoding_form = QFormLayout(encoding_group)

        self.encoder_type = QComboBox()
        self.encoder_type.addItem("Camera Stream Copy (Recommended for 4K)", "copy")
        self.encoder_type.addItem("Software Encoding (CPU)", "software")
        self.encoder_type.addItem("Hardware Encoding (GPU)", "hardware")

        self.software_codec = QComboBox()
        self.software_codec.addItem("H.264 Standard (ultrafast, CRF 23)", "standard")
        self.software_codec.addItem("H.264 High Quality (veryfast, CRF 18)", "high_quality")
        self.software_codec.addItem("H.264 Lossless CPU ⚠ High Risk", "lossless_h264")
        self.software_codec.addItem("FFV1 Lossless CPU ⚠ Archival Only", "lossless_ffv1")
        self.software_codec.addItem("MJPEG Software", "mjpeg")

        self.hardware_codec = QComboBox()

        self.quality_preset = QComboBox()
        self.quality_preset.addItem("High Quality (Balanced)", "hq")
        self.quality_preset.addItem("Visually Lossless", "visually_lossless")
        self.quality_preset.addItem("Maximum Performance (Fast)", "fast")

        self.encoding_form.addRow(self.labels.get("encoding_mode", "Encoding Mode"), self.encoder_type)
        self.encoding_form.addRow(self.labels.get("software_codec", "Software Codec"), self.software_codec)
        self.encoding_form.addRow(self.labels.get("hardware_codec", "Hardware Codec"), self.hardware_codec)
        self.encoding_form.addRow(self.labels.get("quality_preset", "Quality Preset"), self.quality_preset)

        self.help_label = QLabel()
        self.help_label.setWordWrap(True)
        self.help_label.setStyleSheet("color: #555; font-size: 11px;")
        self.encoding_form.addRow(self.help_label)

        main_layout.addWidget(encoding_group)
        main_layout.addStretch()

        # Signals
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        self.pixel_format.currentIndexChanged.connect(self._on_pixel_format_changed)
        self.resolution.currentIndexChanged.connect(self._on_resolution_changed)
        self.encoder_type.currentIndexChanged.connect(self._on_encoding_mode_changed)
        self._on_encoding_mode_changed()

    def _on_preset_changed(self) -> None:
        key = self.preset_combo.currentData()
        info = PRESETS.get(key, {})
        self.preset_desc.setText(info.get("description", ""))

        if key == "custom":
            # Enable all fields for manual editing
            self.encoder_type.setEnabled(True)
            self.software_codec.setEnabled(True)
            self.hardware_codec.setEnabled(True)
            return

        # Apply preset values to UI fields
        enc_type = info.get("video_encoder_type", "copy")
        with QSignalBlocker(self.encoder_type):
            self._set_combo_by_data(self.encoder_type, enc_type)

        sw_enc = info.get("software_encoder", "")
        codec_mode = info.get("video_codec_mode", "")
        with QSignalBlocker(self.software_codec):
            self._set_combo_by_data(self.software_codec, sw_enc or codec_mode)

        hw_enc = info.get("hardware_encoder", "")
        if hw_enc == "__best__":
            # Resolve best hardware encoder
            best = self.system_profile.best_hardware_encoder()
            hw_enc = best.name if best else ""
        with QSignalBlocker(self.hardware_codec):
            self._set_combo_by_data(self.hardware_codec, hw_enc)

        self._on_encoding_mode_changed()

    def _on_encoding_mode_changed(self) -> None:
        mode = self.encoder_type.currentData()

        self.software_codec.setEnabled(mode == "software")
        self.hardware_codec.setEnabled(mode == "hardware")
        self.quality_preset.setEnabled(mode != "copy")

        if mode == "copy":
            self.help_label.setText(
                "<b>Stream Copy</b>: Passes the camera's MJPEG stream directly to the file "
                "with no re-encoding. Zero CPU overhead. Best for 4K."
            )
        elif mode == "software":
            self.help_label.setText(
                "<b>Software (CPU)</b>: Re-encodes with libx264 or FFV1. "
                "High compatibility but very heavy at 4K — may drop frames on this system."
            )
        elif mode == "hardware":
            if self.hardware_codec.count() == 0 or self.hardware_codec.currentData() is None:
                self.help_label.setText(
                    "<b>Hardware</b>: No hardware encoders detected. "
                    "Use Stream Copy for smooth 4K."
                )
            else:
                enc = self.hardware_codec.currentData() or ""
                self.help_label.setText(
                    f"<b>Hardware</b>: Uses <code>{enc}</code> for GPU-accelerated encoding. "
                    "Lower CPU usage than software. Must be verified usable before recording."
                )

    def _build_output_tab(self) -> None:
        form = QFormLayout(self.output_tab)

        self.container = QComboBox()
        self.output_dir = QLineEdit()
        browse = QPushButton(self.labels.get("browse", "Browse"))
        browse.clicked.connect(self._choose_output_dir)

        self.recording_sample_rate = QComboBox()
        self.recording_channels = QComboBox()
        self.audio_codec = QComboBox()
        self.recording_bit_depth = QComboBox()

        # Will be dynamically populated in _on_audio_device_changed
        self.recording_sample_rate.addItem("48000 Hz", 48000)
        self.recording_channels.addItem("Mono", 1)

        self.audio_codec.addItem("FLAC (lossless)", "flac")
        self.audio_codec.addItem("WAV / PCM (uncompressed)", "wav_pcm")
        self.audio_codec.addItem("MP3", "libmp3lame")
        self.audio_codec.addItem("AAC", "aac")

        self.recording_bit_depth.addItem("16-bit", 16)
        self.recording_bit_depth.addItem("24-bit", 24)
        self.recording_bit_depth.addItem("32-bit", 32)
        
        self.audio_codec.currentIndexChanged.connect(self._on_audio_codec_changed)
        self.recording_sample_rate.currentIndexChanged.connect(self._on_recording_rate_changed)
        self.recording_bit_depth.currentIndexChanged.connect(self._on_recording_bit_depth_changed)

        self.container.setToolTip(
            "Video container for recordings. Audio format is selected separately "
            "with Audio Codec (MP3, AAC, FLAC, or WAV)."
        )
        form.addRow(
            self.labels.get("video_container", self.labels.get("container", "Video container")),
            self.container,
        )
        form.addRow(self.labels.get("output_directory", "Output directory"), self.output_dir)
        form.addRow("", browse)
        form.addRow(self.labels.get("audio_sample_rate", "Audio Sample Rate"), self.recording_sample_rate)
        form.addRow(self.labels.get("audio_channels", "Audio Channels"), self.recording_channels)
        form.addRow(self.labels.get("audio_codec", "Audio Codec"), self.audio_codec)
        form.addRow(self.labels.get("audio_bit_depth", "Audio Bit Depth"), self.recording_bit_depth)

    def _build_subtitle_tab(self) -> None:
        form = QFormLayout(self.subtitle_tab)

        self.subtitle_preset = QComboBox()
        for key, preset in SUBTITLE_PRESETS.items():
            label = self.labels.get(preset.get("label_key", ""), preset["label"])
            self.subtitle_preset.addItem(label, key)
        self.subtitle_preset_description = QLabel()
        self.subtitle_preset_description.setWordWrap(True)
        self.subtitle_preset_description.setStyleSheet("color: #666; font-size: 11px;")

        self.subtitle_source = QComboBox()
        self.subtitle_source.addItem("Teleprompter Script (Deterministic)", "script")
        self.subtitle_source.addItem("Voice Recognition (Legacy/Disabled)", "voice")
        self.subtitle_source.setEnabled(False) # For now, voice is disabled as per goal

        self.subtitle_mode = QComboBox()
        self.subtitle_mode.addItem("Phrases (v1)", "phrase")
        self.subtitle_mode.addItem("Word-by-word (v2)", "word")
        self.subtitle_mode.addItem("Both (v1 + v2)", "both")

        self.subtitle_timing_mode = QComboBox()
        self.subtitle_timing_mode.addItem("Manual (Space/Arrows)", SubtitleTimingMode.MANUAL)
        self.subtitle_timing_mode.addItem("Automatic (Fixed WPM)", SubtitleTimingMode.AUTO)
        self.subtitle_timing_mode.addItem("Voice-driven (AI Follow)", SubtitleTimingMode.SPEECH)
        self.subtitle_timing_mode.addItem("Speech-Assisted (Voice + Keys)", SubtitleTimingMode.SPEECH_ASSISTED)

        from PySide6.QtWidgets import QSpinBox
        self.words_per_minute = QSpinBox()
        self.words_per_minute.setRange(50, 400)
        self.words_per_minute.setSuffix(" WPM")

        # --- Speech Controls ---
        self.speech_group = QGroupBox(self.labels.get("voice_highlighting_settings", "Voice Highlighting Settings"))
        speech_form = QFormLayout(self.speech_group)
        
        self.speech_partial = QCheckBox(self.labels.get("enable_partial_matching", "Enable Partial Matching (Real-time)"))
        self.speech_partial.setToolTip("Use partial Vosk results for earlier highlighting. Disable if partial results are noisy.")
        self.speech_grammar = QCheckBox(self.labels.get("grammar_constrained", "Grammar Constrained to Script (Faster)"))
        self.speech_grammar.setToolTip("Restrict recognition to script words when the selected Vosk model supports runtime grammar.")
        self.speech_debounce = QSpinBox()
        self.speech_debounce.setRange(0, 2000)
        self.speech_debounce.setSuffix(" ms")
        self.speech_debounce.setToolTip("Delay before accepting a speech update. Lower values respond faster; higher values are steadier.")
        self.speech_window = QSpinBox()
        self.speech_window.setRange(2, 100)
        self.speech_window.setSuffix(" words")
        self.speech_window.setToolTip("Number of nearby script words searched for a match.")
        self.speech_fuzzy = QSpinBox()
        self.speech_fuzzy.setRange(0, 5)
        self.speech_fuzzy.setToolTip("Allowed word mismatch level. Higher values tolerate pronunciation differences but can cause false matches.")
        self.speech_fillers = QLineEdit()
        self.speech_block = QComboBox()
        self.speech_block.addItems(["128", "256", "512", "1024", "2048", "4096"])
        
        self.speech_preset = QComboBox()
        for preset_id, label_key, description_key in RECOGNITION_PRESETS:
            self.speech_preset.addItem(
                self.labels.get(label_key, preset_id.replace("_", " ").title()),
                preset_id,
            )
            self.speech_preset.setItemData(
                self.speech_preset.count() - 1,
                self.labels.get(description_key, ""),
                Qt.ItemDataRole.ToolTipRole,
            )
        self.speech_preset.currentIndexChanged.connect(self._on_speech_preset_changed)
        
        self.speech_language = QComboBox()
        self.speech_language.addItem("English (US)", "en-us")
        self.speech_language.addItem("English (India)", "en-in")
        self.speech_language.addItem("Hindi", "hi")
        self.speech_language.currentIndexChanged.connect(self._on_speech_language_changed)

        self.speech_model_type = QComboBox()
        self.speech_model_type.addItem("Small (Fastest)", "small")
        self.speech_model_type.addItem("Large (Accurate)", "large")
        self.speech_model_type.setToolTip("Large models are more accurate but require more memory and usually respond more slowly.")
        self.speech_model_type.currentIndexChanged.connect(self._on_speech_preset_changed) # Re-eval defaults
        
        self.speech_instant = QCheckBox(self.labels.get("instant_match", "Instant Match (No Debounce)"))
        self.speech_beam = QDoubleSpinBox()
        self.speech_beam.setRange(1.0, 30.0)
        self.speech_beam.setSingleStep(0.5)
        self.speech_max_active = QSpinBox()
        self.speech_max_active.setRange(100, 10000)
        self.speech_max_active.setSingleStep(100)
        self.speech_lookahead = QSpinBox()
        self.speech_lookahead.setRange(5, 100)
        self.speech_match_min = QSpinBox()
        self.speech_match_min.setRange(1, 5)
        self.speech_match_min.setToolTip("Minimum consecutive words to confirm a match (1 = fastest)")

        speech_form.addRow(self.speech_partial)
        speech_form.addRow(self.speech_grammar)
        speech_form.addRow(self.labels.get("speech_debounce", "Speech Debounce"), self.speech_debounce)
        speech_form.addRow(self.labels.get("search_window", "Search Window"), self.speech_window)
        speech_form.addRow(self.labels.get("fuzzy_threshold", "Fuzzy Threshold"), self.speech_fuzzy)
        speech_form.addRow(self.labels.get("recognition_preset", "Recognition Preset"), self.speech_preset)
        speech_form.addRow(self.labels.get("language", "Language"), self.speech_language)
        speech_form.addRow(self.labels.get("model_size", "Model Size"), self.speech_model_type)
        speech_form.addRow(self.labels.get("filter_words", "Filter Words"), self.speech_fillers)
        speech_form.addRow(self.labels.get("audio_chunk_size", "Audio Chunk Size"), self.speech_block)
        speech_form.addRow(self.speech_instant)
        speech_form.addRow(self.labels.get("search_beam", "Search Beam (Speed/Acc)"), self.speech_beam)
        speech_form.addRow(self.labels.get("max_active_states", "Max Active States"), self.speech_max_active)
        speech_form.addRow(self.labels.get("match_stability", "Match Stability (Words)"), self.speech_match_min)
        speech_form.addRow(self.labels.get("lookahead_depth", "Lookahead Depth"), self.speech_lookahead)

        self.subtitle_help = QLabel(
            "<b>Manual</b>: Highlights follow your keys.<br/>"
            "<b>Automatic</b>: Highlights follow a timer.<br/>"
            "<b>Voice-driven</b>: Highlights follow your voice (AI).<br/>"
            "<b>Speech-Assisted</b>: Voice moves forward; keys can override/correct."
        )
        self.subtitle_help.setWordWrap(True)
        self.subtitle_help.setStyleSheet("color: #666; font-size: 11px;")

        self.subtitle_timing_mode.currentIndexChanged.connect(self._on_subtitle_timing_changed)
        self.subtitle_preset.currentIndexChanged.connect(self._on_subtitle_preset_changed)

        form.addRow(self.labels.get("subtitle_preset", "Subtitle Preset"), self.subtitle_preset)
        form.addRow("", self.subtitle_preset_description)
        form.addRow(self.labels.get("source", "Source"), self.subtitle_source)
        form.addRow(self.labels.get("display_mode", "Display Mode"), self.subtitle_mode)
        form.addRow(self.labels.get("timing_mode", "Timing Mode"), self.subtitle_timing_mode)
        form.addRow(self.labels.get("reading_speed", "Reading Speed"), self.words_per_minute)
        
        # --- Shortcuts ---
        self.shortcut_group = QGroupBox(self.labels.get("navigation_shortcuts", "Navigation Shortcuts"))
        short_form = QFormLayout(self.shortcut_group)
        self.short_next_word = ShortcutLineEdit()
        self.short_prev_word = ShortcutLineEdit()
        self.short_next_phrase = ShortcutLineEdit()
        self.short_prev_phrase = ShortcutLineEdit()
        short_form.addRow(self.labels.get("next_word", "Next Word"), self.short_next_word)
        short_form.addRow(self.labels.get("previous_word", "Previous Word"), self.short_prev_word)
        short_form.addRow(self.labels.get("next_phrase", "Next Phrase"), self.short_next_phrase)
        short_form.addRow(self.labels.get("previous_phrase", "Previous Phrase"), self.short_prev_phrase)

        form.addRow(self.speech_group)
        form.addRow(self.shortcut_group)
        form.addRow(self.subtitle_help)

        tracked_combos = (
            self.subtitle_mode,
            self.subtitle_timing_mode,
            self.speech_preset,
            self.speech_language,
            self.speech_model_type,
            self.speech_block,
        )
        for combo in tracked_combos:
            combo.currentIndexChanged.connect(self._mark_subtitle_preset_custom)
        for checkbox in (self.speech_partial, self.speech_grammar, self.speech_instant):
            checkbox.toggled.connect(self._mark_subtitle_preset_custom)
        for spinbox in (
            self.speech_debounce,
            self.speech_window,
            self.speech_fuzzy,
            self.speech_beam,
            self.speech_max_active,
            self.speech_match_min,
            self.speech_lookahead,
        ):
            spinbox.valueChanged.connect(self._mark_subtitle_preset_custom)
        self.speech_fillers.textEdited.connect(self._mark_subtitle_preset_custom)

    def _on_subtitle_preset_changed(self, _index: int = -1) -> None:
        key = str(self.subtitle_preset.currentData() or "custom")
        preset = SUBTITLE_PRESETS.get(key, SUBTITLE_PRESETS["custom"])
        description = self.labels.get(preset.get("description_key", ""), preset["description"])
        self.subtitle_preset_description.setText(str(description))
        if key == "custom" or self._loading_settings:
            return

        self._applying_subtitle_preset = True
        blockers = [
            QSignalBlocker(widget)
            for widget in (
                self.subtitle_source,
                self.subtitle_mode,
                self.subtitle_timing_mode,
                self.speech_partial,
                self.speech_grammar,
                self.speech_debounce,
                self.speech_window,
                self.speech_fuzzy,
                self.speech_preset,
                self.speech_language,
                self.speech_model_type,
                self.speech_fillers,
                self.speech_block,
                self.speech_instant,
                self.speech_beam,
                self.speech_max_active,
                self.speech_match_min,
                self.speech_lookahead,
            )
        ]
        try:
            self._set_combo_by_data(self.subtitle_source, preset["subtitle_source"])
            self._set_combo_by_data(self.subtitle_mode, preset["subtitle_mode"])
            self._set_combo_by_data(self.subtitle_timing_mode, preset["subtitle_timing_mode"])
            self.speech_partial.setChecked(bool(preset["speech_partial_matching"]))
            self.speech_grammar.setChecked(bool(preset["speech_grammar_enabled"]))
            self.speech_debounce.setValue(int(preset["speech_debounce_ms"]))
            self.speech_window.setValue(int(preset["speech_window_size"]))
            self.speech_fuzzy.setValue(int(preset["speech_fuzzy_threshold"]))
            self._set_combo_by_data(self.speech_preset, str(preset["speech_preset"]))
            self._set_combo_by_data(self.speech_language, preset["speech_language"])
            self._set_combo_by_data(self.speech_model_type, preset["speech_model_type"])
            self.speech_fillers.setText(str(preset["speech_filler_words"]))
            self._set_combo_by_data(self.speech_block, str(preset["speech_block_size"]))
            self.speech_instant.setChecked(bool(preset["speech_instant_match"]))
            self.speech_beam.setValue(float(preset["speech_beam"]))
            self.speech_max_active.setValue(int(preset["speech_max_active"]))
            self.speech_match_min.setValue(int(preset["speech_phrase_match_min"]))
            self.speech_lookahead.setValue(int(preset["speech_lookahead"]))
        finally:
            del blockers
            self._applying_subtitle_preset = False
        self._on_subtitle_timing_changed()

    def _mark_subtitle_preset_custom(self, *_args) -> None:
        if self._loading_settings or self._applying_subtitle_preset:
            return
        custom_index = self.subtitle_preset.findData("custom")
        if custom_index >= 0 and self.subtitle_preset.currentIndex() != custom_index:
            with QSignalBlocker(self.subtitle_preset):
                self.subtitle_preset.setCurrentIndex(custom_index)
            custom = SUBTITLE_PRESETS["custom"]
            self.subtitle_preset_description.setText(
                self.labels.get(custom.get("description_key", ""), custom["description"])
            )

    def _on_subtitle_timing_changed(self) -> None:
        mode = self.subtitle_timing_mode.currentData()
        is_auto = mode == SubtitleTimingMode.AUTO
        is_speech = mode in (SubtitleTimingMode.SPEECH, SubtitleTimingMode.SPEECH_ASSISTED)
        
        self.words_per_minute.setVisible(is_auto)
        self.speech_group.setVisible(is_speech)
        
        # Hide labels as well
        layout = self.subtitle_tab.layout()
        if isinstance(layout, QFormLayout):
            for field in [self.words_per_minute, self.speech_group]:
                label = layout.labelForField(field)
                if label:
                    label.setVisible(field.isVisible())

    def _on_audio_codec_changed(self) -> None:
        codec = self.audio_codec.currentData()
        # Only WAV/PCM directly maps bit depth via pcm_s16le, etc.
        # FLAC uses 16/24 internally but we can allow it to be visible.
        # MP3/AAC do not use PCM bit depths.
        is_lossless = codec in ("flac", "wav_pcm")
        self.recording_bit_depth.setEnabled(is_lossless)

    def _populate_from_profile(self) -> None:
        self.recording_camera.clear()
        self.preview_camera.clear()
        self.audio_device.clear()
        self.highlight_mic.clear()
        self.container.clear()

        # Lazy verify any remaining UNSUPPORTED encoders before showing them
        unsupported = [e for e in self.system_profile.video_encoders if e.kind == "hardware" and e.state == EncoderState.UNSUPPORTED]
        if unsupported:
            from teleprompter_app.recording.encoder_probe import verify_encoder_usable
            from PySide6.QtWidgets import QApplication
            from PySide6.QtCore import Qt
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                for enc in unsupported:
                    usable, reason = verify_encoder_usable("ffmpeg", enc.name)
                    if usable:
                        self.system_profile = self.system_profile.with_encoder_verification(enc.name, EncoderState.AVAILABLE, "")
                    else:
                        self.system_profile = self.system_profile.with_encoder_verification(enc.name, EncoderState.UNAVAILABLE, reason)
                self.system_profile.save_encoder_cache()
            finally:
                QApplication.restoreOverrideCursor()

        # Preview camera: None + Same as Recording + actual cameras
        self.preview_camera.addItem("None (No Preview)", "__none__")
        self.preview_camera.addItem("Same as Recording Camera", "__same_as_recording__")
        for cam in self.system_profile.cameras:
            label = cam.name if cam.available else f"{cam.name} (unavailable)"
            identity = cam.device_id or cam.symbolic_link or cam.ffmpeg_name
            self.recording_camera.addItem(label, identity)
            self.preview_camera.addItem(label, identity)
            if not cam.available:
                self.recording_camera.model().item(self.recording_camera.count() - 1).setEnabled(False)
                self.preview_camera.model().item(self.preview_camera.count() - 1).setEnabled(False)

        for mic in self.system_profile.audio_inputs:
            label = mic.name if mic.available else f"{mic.name} (unavailable)"
            self.audio_device.addItem(label, mic.ffmpeg_name)
            self.highlight_mic.addItem(label, mic.device_index)
            if not mic.available:
                self.audio_device.model().item(self.audio_device.count() - 1).setEnabled(False)
                self.highlight_mic.model().item(self.highlight_mic.count() - 1).setEnabled(False)

        if self.audio_device.count() > 0:
            self._on_audio_device_changed()
        
        # Hardware encoders — run lazy verification for any UNSUPPORTED entries
        unsupported = [
            e for e in self.system_profile.video_encoders
            if e.kind == "hardware" and e.state == EncoderState.UNSUPPORTED
        ]
        if unsupported:
            from teleprompter_app.recording.encoder_probe import verify_encoder_usable
            from PySide6.QtWidgets import QApplication
            from PySide6.QtCore import Qt
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                for enc in unsupported:
                    usable, reason = verify_encoder_usable("ffmpeg", enc.name)
                    if usable:
                        self.system_profile = self.system_profile.with_encoder_verification(
                            enc.name, EncoderState.AVAILABLE, ""
                        )
                    else:
                        self.system_profile = self.system_profile.with_encoder_verification(
                            enc.name, EncoderState.UNAVAILABLE, reason
                        )
                self.system_profile.save_encoder_cache()
            finally:
                QApplication.restoreOverrideCursor()

        # Propagate the verified profile back to the controller immediately
        self.profile_updated.emit(self.system_profile)

        # Populate hardware encoder combo:
        #   AVAILABLE   → selectable
        #   UNAVAILABLE → greyed out with tooltip (shows failure reason)
        #   UNSUPPORTED → hidden (never shown)
        self.hardware_codec.clear()
        hw_encoders = [
            e for e in self.system_profile.hardware_encoders()
            if e.state != EncoderState.UNSUPPORTED
        ]
        if not hw_encoders:
            self.hardware_codec.addItem("No verified hardware encoders available", None)
            self.hardware_codec.setEnabled(False)
        else:
            for enc in hw_encoders:
                self.hardware_codec.addItem(enc.display_label, enc.name)
                if enc.state == EncoderState.UNAVAILABLE:
                    idx = self.hardware_codec.count() - 1
                    item_model = self.hardware_codec.model()
                    if hasattr(item_model, "item"):
                        item = item_model.item(idx)
                        if item:
                            item.setEnabled(False)
                            item.setToolTip(enc.failure_reason)

        for container in modern_video_containers(self.system_profile.containers):
            self.container.addItem(container.upper(), container)

        self._on_camera_changed()
        # Set initial preset description
        self._on_preset_changed()

    def _selected_camera(self) -> CameraProfile | None:
        selection = self.recording_camera.currentData()
        if not selection:
            return None
        for camera in self.system_profile.cameras:
            if selection in {
                camera.device_id,
                camera.symbolic_link,
                camera.ffmpeg_name,
                camera.name,
            }:
                return camera
        return None

    def _on_camera_changed(self) -> None:
        cam = self._selected_camera()

        with QSignalBlocker(self.resolution), QSignalBlocker(self.fps), QSignalBlocker(self.pixel_format):
            self.resolution.clear()
            self.fps.clear()
            self.pixel_format.clear()

            if cam is None:
                return

            formats = sorted({(mode.format_name, mode.format_kind) for mode in cam.formats})
            for fmt_name, fmt_kind in formats:
                self.pixel_format.addItem(
                    fmt_name, {"format_name": fmt_name, "format_kind": fmt_kind}
                )

        self._on_pixel_format_changed()

    def _on_pixel_format_changed(self) -> None:
        cam = self._selected_camera()
        data = self.pixel_format.currentData() or {}
        selected = (data.get("format_name"), data.get("format_kind"))
        with QSignalBlocker(self.resolution), QSignalBlocker(self.fps):
            self.resolution.clear()
            self.fps.clear()
            if cam is None or not selected[0]:
                return
            resolutions = sorted(
                {
                    mode.resolution for mode in cam.formats
                    if (mode.format_name, mode.format_kind) == selected
                },
                key=lambda value: tuple(int(part) for part in value.split("x")),
                reverse=True,
            )
            for resolution in resolutions:
                self.resolution.addItem(resolution, resolution)
        self._on_resolution_changed()

    def _on_resolution_changed(self) -> None:
        cam = self._selected_camera()
        resolution = self.resolution.currentData()

        data = self.pixel_format.currentData() or {}
        selected = (data.get("format_name"), data.get("format_kind"))
        with QSignalBlocker(self.fps):
            self.fps.clear()

            if cam is None or not resolution or not selected[0]:
                return

            fps_values = sorted(
                {
                    float(mode.fps)
                    for mode in cam.formats
                    if mode.resolution == resolution
                    and (mode.format_name, mode.format_kind) == selected
                },
                reverse=True,
            )

            for fps in fps_values:
                label = str(int(fps)) if fps.is_integer() else f"{fps:g}"
                self.fps.addItem(label, fps)

            if self.fps.count() > 0:
                self.fps.setCurrentIndex(0)

    def _on_speech_preset_changed(self) -> None:
        preset = str(self.speech_preset.currentData() or "custom")
        model = self.speech_model_type.currentData()
        
        if preset == "custom":
            return
            
        # Optimization logic: Small models can handle tighter beams
        is_small = (model == "small")
        
        if preset == "turbo":
            self.speech_beam.setValue(8.0 if is_small else 10.0)
            self.speech_max_active.setValue(3000 if is_small else 4000)
            self.speech_instant.setChecked(True)
            self.speech_match_min.setValue(1)
            self.speech_lookahead.setValue(40)
        elif preset == "balanced":
            self.speech_beam.setValue(13.0 if is_small else 15.0)
            self.speech_max_active.setValue(7000)
            self.speech_instant.setChecked(False)
            self.speech_match_min.setValue(1)
            self.speech_lookahead.setValue(20)
        elif preset == "stable":
            self.speech_beam.setValue(18.0 if is_small else 20.0)
            self.speech_max_active.setValue(10000)
            self.speech_instant.setChecked(False)
            self.speech_match_min.setValue(2)
            self.speech_lookahead.setValue(15)
        elif preset == "script_locked_vosk":
            self.speech_partial.setChecked(True); self.speech_grammar.setChecked(True)
            self.speech_debounce.setValue(75); self.speech_window.setValue(6); self.speech_fuzzy.setValue(1)
            self.speech_beam.setValue(3.0 if is_small else 5.0); self.speech_max_active.setValue(1000 if is_small else 2000)
            self.speech_instant.setChecked(True); self.speech_match_min.setValue(1); self.speech_lookahead.setValue(12)
        elif preset == "live_partial_follow":
            self.speech_partial.setChecked(True); self.speech_grammar.setChecked(True)
            self.speech_debounce.setValue(50); self.speech_window.setValue(8); self.speech_fuzzy.setValue(1)
            self.speech_beam.setValue(8.0 if is_small else 10.0); self.speech_max_active.setValue(3000 if is_small else 4000)
            self.speech_instant.setChecked(True); self.speech_match_min.setValue(1); self.speech_lookahead.setValue(40)
        elif preset == "pause_stable_tracking":
            self.speech_partial.setChecked(True); self.speech_grammar.setChecked(True)
            self.speech_debounce.setValue(300); self.speech_window.setValue(15); self.speech_fuzzy.setValue(2)
            self.speech_beam.setValue(13.0 if is_small else 15.0); self.speech_max_active.setValue(7000)
            self.speech_instant.setChecked(False); self.speech_match_min.setValue(2); self.speech_lookahead.setValue(20)
        elif preset == "reacquire_after_skip":
            self.speech_partial.setChecked(True); self.speech_grammar.setChecked(True)
            self.speech_debounce.setValue(200); self.speech_window.setValue(30); self.speech_fuzzy.setValue(3)
            self.speech_beam.setValue(18.0 if is_small else 20.0); self.speech_max_active.setValue(10000)
            self.speech_instant.setChecked(False); self.speech_match_min.setValue(2); self.speech_lookahead.setValue(60)

    def _on_speech_language_changed(self) -> None:
        lang = self.speech_language.currentData()
        fillers = {
            "en-us": "[um], [uh], the, a, and, or, of, an",
            "en-in": "[um], [uh], the, a, and, or, of, an",
            "hi": "[um], [uh], और, का, के, की, में, से"
        }
        self.speech_fillers.setText(fillers.get(lang, fillers["en-us"]))

    def _on_audio_device_changed(self) -> None:
        mic_name = self.audio_device.currentData()
        if not mic_name:
            return

        mic = next((a for a in self.system_profile.audio_inputs if a.ffmpeg_name == mic_name), None)
        if not mic or not getattr(mic, 'formats', None):
            return

        with QSignalBlocker(self.recording_sample_rate):
            prev_sr = self.recording_sample_rate.currentData()
            self.recording_sample_rate.clear()

            rates = sorted(list(set(f[2] for f in mic.formats)), reverse=True)

            for sr in rates:
                label = f"{sr} Hz"
                self.recording_sample_rate.addItem(label, sr)
            if prev_sr:
                self._set_combo_by_data(self.recording_sample_rate, prev_sr)
        self._on_recording_rate_changed()

    def _selected_audio_profile(self):  # noqa: ANN201
        name = self.audio_device.currentData()
        return next((a for a in self.system_profile.audio_inputs if a.ffmpeg_name == name), None)

    def _on_recording_rate_changed(self) -> None:
        mic = self._selected_audio_profile()
        rate = self.recording_sample_rate.currentData()
        previous = self.recording_bit_depth.currentData()
        with QSignalBlocker(self.recording_bit_depth):
            self.recording_bit_depth.clear()
            if mic and rate:
                for bits in sorted({f[1] for f in mic.formats if f[2] == rate}):
                    self.recording_bit_depth.addItem(f"{bits}-bit", bits)
            if previous:
                self._set_combo_by_data(self.recording_bit_depth, previous)
        self._on_recording_bit_depth_changed()

    def _on_recording_bit_depth_changed(self) -> None:
        mic = self._selected_audio_profile()
        rate = self.recording_sample_rate.currentData()
        bits = self.recording_bit_depth.currentData()
        previous = self.recording_channels.currentData()
        with QSignalBlocker(self.recording_channels):
            self.recording_channels.clear()
            if mic and rate and bits:
                for channels in sorted(
                    {f[0] for f in mic.formats if f[2] == rate and f[1] == bits}, reverse=True
                ):
                    label = "Mono" if channels == 1 else "Stereo" if channels == 2 else f"{channels} channels"
                    self.recording_channels.addItem(label, channels)
            if previous:
                self._set_combo_by_data(self.recording_channels, previous)

    def _restore_settings(self) -> None:
        rec_cam = self.settings.recording_video_device or self.settings.video_device
        pre_cam = self.settings.preview_video_device or "__same_as_recording__"

        self._set_combo_by_data(self.recording_camera, rec_cam)
        self._set_combo_by_data(self.preview_camera, pre_cam)
        # Migrate persisted FFmpeg names to the stable identity used by the
        # current device lists (important when two cameras share a name).
        for combo, saved in ((self.recording_camera, rec_cam), (self.preview_camera, pre_cam)):
            if combo.currentData() != saved and saved:
                for camera in self.system_profile.cameras:
                    if camera.ffmpeg_name == saved:
                        identity = camera.device_id or camera.symbolic_link or camera.ffmpeg_name
                        self._set_combo_by_data(combo, identity)
                        break
        self._set_combo_by_data(self.preview_background_mode, getattr(self.settings, "preview_background_mode", "color"))
        self._on_preview_background_changed()
        self._on_camera_changed()

        desired_format = {
            "format_name": self.settings.pixel_format,
            "format_kind": self.settings.input_format_kind,
        }
        self._set_combo_by_data(self.pixel_format, desired_format)
        self._on_pixel_format_changed()
        self._set_combo_by_data(self.resolution, self.settings.resolution)
        self._on_resolution_changed()

        try:
            fps_val = float(self.settings.fps)
            self._set_combo_by_data(self.fps, fps_val)
        except (ValueError, TypeError):
            pass

        # Encoding Mode & Codecs
        self._set_combo_by_data(self.encoder_type, self.settings.video_encoder_type)
        codec_key = self.settings.software_encoder or self.settings.video_codec_mode or "standard"
        self._set_combo_by_data(self.software_codec, codec_key)
        self._set_combo_by_data(self.hardware_codec, self.settings.hardware_encoder)
        self._set_combo_by_data(self.quality_preset, self.settings.quality_preset)
        self._on_encoding_mode_changed()

        self._set_combo_by_data(self.audio_device, self.settings.audio_device)
        self._on_audio_device_changed()
        self._set_combo_by_data(self.container, self.settings.container)
        self._set_combo_by_data(self.recording_sample_rate, self.settings.recording_sample_rate)
        self._on_recording_rate_changed()
        self._set_combo_by_data(self.recording_bit_depth, self.settings.recording_bit_depth)
        self._on_recording_bit_depth_changed()
        self._set_combo_by_data(self.recording_channels, self.settings.recording_channels)
        self._set_combo_by_data(self.audio_codec, self.settings.audio_codec)
        self._on_audio_codec_changed()

        # Subtitles
        with QSignalBlocker(self.subtitle_preset):
            self._set_combo_by_data(
                self.subtitle_preset,
                getattr(self.settings, "subtitle_preset", "effective_detection"),
            )
        preset_key = str(self.subtitle_preset.currentData() or "custom")
        self.subtitle_preset_description.setText(SUBTITLE_PRESETS[preset_key]["description"])
        self._set_combo_by_data(self.subtitle_source, self.settings.subtitle_source)
        self._set_combo_by_data(self.subtitle_mode, self.settings.subtitle_mode)
        self._set_combo_by_data(self.subtitle_timing_mode, self.settings.subtitle_timing_mode)
        self.words_per_minute.setValue(self.settings.words_per_minute)
        
        # Speech Controls
        self._set_combo_by_data(self.highlight_mic, self.settings.highlight_microphone_index)
        self.speech_debounce.setValue(self.settings.speech_debounce_ms)
        self.speech_window.setValue(self.settings.speech_window_size)
        self.speech_fuzzy.setValue(self.settings.speech_fuzzy_threshold)
        self.speech_partial.setChecked(self.settings.speech_partial_matching)
        self.speech_grammar.setChecked(self.settings.speech_grammar_enabled)
        self._set_combo_by_data(self.speech_block, str(self.settings.speech_block_size))
        
        self._set_combo_by_data(self.speech_preset, self.settings.speech_preset)
        self._set_combo_by_data(self.speech_language, self.settings.speech_language)
        self._set_combo_by_data(self.speech_model_type, self.settings.speech_model_type)
        # Language changes provide convenient defaults, but persisted or
        # preset-specific filler words are authoritative.
        self.speech_fillers.setText(self.settings.speech_filler_words)
        
        self.speech_instant.setChecked(self.settings.speech_instant_match)
        self.speech_beam.setValue(self.settings.speech_beam)
        self.speech_max_active.setValue(self.settings.speech_max_active)
        self.speech_lookahead.setValue(self.settings.speech_lookahead)
        self.speech_match_min.setValue(self.settings.speech_phrase_match_min)
        
        # Shortcuts
        self.short_next_word.setText(self.settings.shortcut_next_word)
        self.short_prev_word.setText(self.settings.shortcut_prev_word)
        self.short_next_phrase.setText(self.settings.shortcut_next_phrase)
        self.short_prev_phrase.setText(self.settings.shortcut_prev_phrase)
        
        self._on_subtitle_timing_changed()
        self.output_dir.setText(self.settings.output_dir)
        # Preset defaults to custom since we're restoring existing settings
        self._set_combo_by_data(self.preset_combo, "custom")

    @staticmethod
    def _set_combo_by_data(combo: QComboBox, value) -> None:
        for i in range(combo.count()):
            if combo.itemData(i) == value:
                combo.setCurrentIndex(i)
                return

    def _choose_output_dir(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Select output directory")
        if directory:
            self.output_dir.setText(directory)

    def _save(self) -> None:
        current = self.settings

        try:
            fps_val = float(self.fps.currentData() or 30.0)
        except (ValueError, TypeError):
            fps_val = 30.0

        fmt_data = self.pixel_format.currentData() or {}
        if isinstance(fmt_data, dict):
            fmt_name = fmt_data.get("format_name", "")
            fmt_kind = fmt_data.get("format_kind", "pixel_format")
        else:
            fmt_name = str(fmt_data or "")
            fmt_kind = "pixel_format"

        enc_type = self.encoder_type.currentData() or "copy"
        hw_enc = self.hardware_codec.currentData() or ""
        sw_enc = self.software_codec.currentData() or "standard"

        # Correctness guard: hardware mode requires a real encoder name
        if enc_type == "hardware":
            if not hw_enc or hw_enc.lower() == "none":
                QMessageBox.warning(
                    self,
                    "No Hardware Encoder",
                    "Hardware encoding is selected but no hardware encoder is available.\n\n"
                    "Please switch to 'Camera Stream Copy' or 'Software Encoding'.",
                )
                return
            
            enc_prof = self.system_profile.encoder_by_name(hw_enc)
            if not enc_prof or enc_prof.state == EncoderState.UNSUPPORTED:
                QMessageBox.warning(self, "Invalid Encoder", f"The encoder {hw_enc} is unsupported.")
                return

            if enc_prof.state != EncoderState.AVAILABLE:
                from teleprompter_app.recording.encoder_probe import verify_encoder_usable
                from PySide6.QtWidgets import QApplication
                from PySide6.QtCore import Qt
                QApplication.setOverrideCursor(Qt.WaitCursor)
                try:
                    usable, reason = verify_encoder_usable("ffmpeg", hw_enc)
                    if not usable:
                        self.system_profile = self.system_profile.with_encoder_verification(hw_enc, EncoderState.UNAVAILABLE, reason)
                        self.system_profile.save_encoder_cache()
                        # Propagate failure so controller profile is also updated
                        self.profile_updated.emit(self.system_profile)
                        QMessageBox.warning(self, "Encoder Verification Failed", f"The encoder {hw_enc} failed to verify:\n{reason}")
                        return
                    self.system_profile = self.system_profile.with_encoder_verification(hw_enc, EncoderState.AVAILABLE, "")
                    self.system_profile.save_encoder_cache()
                    # Propagate success so controller marks this encoder AVAILABLE
                    self.profile_updated.emit(self.system_profile)
                finally:
                    QApplication.restoreOverrideCursor()

        # Derive video_codec_mode from encoder type
        if enc_type == "copy":
            video_codec_mode = "copy"
        elif enc_type == "hardware":
            video_codec_mode = hw_enc
        else:
            video_codec_mode = sw_enc

        updates = {
            "recording_video_device": self.recording_camera.currentData() or "",
            "preview_video_device": self.preview_camera.currentData() or "__same_as_recording__",
            "preview_background_mode": self.preview_background_mode.currentData() or "color",
            "use_camera_background": (self.preview_background_mode.currentData() == "camera"),
            "video_device": self.recording_camera.currentData() or "",  # compat
            "audio_device": self.audio_device.currentData() or "",
            "resolution": self.resolution.currentData() or "",
            "fps": fps_val,
            "pixel_format": fmt_name,
            "input_format_kind": fmt_kind,

            # Encoding
            "video_encoder_type": enc_type,
            "software_encoder": sw_enc if enc_type == "software" else "",
            "hardware_encoder": hw_enc if enc_type == "hardware" else "",
            "video_codec_mode": video_codec_mode,
            "quality_preset": self.quality_preset.currentData() or "hq",

            # Output
            "audio_device": self.audio_device.currentData() or "",
            "container": self.container.currentData() or "mkv",
            "recording_sample_rate": self.recording_sample_rate.currentData() or 48000,
            "recording_channels": self.recording_channels.currentData() or 1,
            "audio_codec": self.audio_codec.currentData() or "flac",
            "recording_bit_depth": self.recording_bit_depth.currentData() or 16,
            "output_dir": self.output_dir.text().strip(),

            # Subtitles
            "subtitle_preset": self.subtitle_preset.currentData() or "custom",
            "subtitle_source": self.subtitle_source.currentData() or "script",
            "subtitle_mode": self.subtitle_mode.currentData() or "both",
            "subtitle_timing_mode": self.subtitle_timing_mode.currentData() or SubtitleTimingMode.MANUAL,
            "words_per_minute": self.words_per_minute.value(),
            
            # Speech Highlighting
            "highlight_microphone_index": self.highlight_mic.currentData() if self.highlight_mic.currentData() is not None else -1,
            "speech_debounce_ms": self.speech_debounce.value(),
            "speech_window_size": self.speech_window.value(),
            "speech_fuzzy_threshold": self.speech_fuzzy.value(),
            "speech_partial_matching": self.speech_partial.isChecked(),
            "speech_grammar_enabled": self.speech_grammar.isChecked(),
            "speech_filler_words": self.speech_fillers.text().strip(),
            "speech_block_size": int(self.speech_block.currentText() or 1024),
            
            "speech_preset": self.speech_preset.currentData() or "custom",
            "speech_language": self.speech_language.currentData() or "en-us",
            "speech_model_type": self.speech_model_type.currentData() or "small",
            
            "speech_instant_match": self.speech_instant.isChecked(),
            "speech_beam": self.speech_beam.value(),
            "speech_max_active": self.speech_max_active.value(),
            "speech_lookahead": self.speech_lookahead.value(),
            "speech_phrase_match_min": self.speech_match_min.value(),

            # Shortcuts
            "shortcut_next_word": self.short_next_word.text().strip(),
            "shortcut_prev_word": self.short_prev_word.text().strip(),
            "shortcut_next_phrase": self.short_next_phrase.text().strip(),
            "shortcut_prev_phrase": self.short_prev_phrase.text().strip(),
        }

        settings = current.updated(updates)
        self.manager.save(settings)
        self.saved.emit(settings)
        self.accept()
