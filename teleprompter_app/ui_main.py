"""Enhanced main view components: preview overlay and recording controls.

This module provides a `PreviewOverlay` widget that places a live camera
preview behind a teleprompter widget, and a `RecordingControls` widget
that exposes recording mode selection and start/stop buttons.

These are intended to be integrated into the existing `MainWindow` by the
application wiring code (they are provided as reusable components).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QSize, Signal, QSignalBlocker
from PySide6.QtGui import QPixmap, QImage, QColor, QFont, QTransform
from PySide6.QtWidgets import (
    QLabel,
    QWidget,
    QHBoxLayout,
    QPushButton,
    QComboBox,
    QGroupBox,
    QSizePolicy,
    QStackedLayout,
    QColorDialog,
)
import numpy as np
from teleprompter_app.utils.app_resources import load_labels


class PreviewLabel(QLabel):
    """Camera layer whose frame dimensions never influence window layout."""

    def sizeHint(self) -> QSize:
        return QSize(0, 0)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 0)


class PreviewOverlay(QWidget):
    def __init__(self, teleprompter_widget: QWidget, parent=None) -> None:
        super().__init__(parent)
        self.teleprompter = teleprompter_widget
        self.preview_label = PreviewLabel()
        self.preview_label.setScaledContents(False)
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Ignored,
        )
        self.preview_label.setMinimumSize(0, 0)
        self.preview_label.hide()
        
        # let mouse events pass through to the teleprompter widget
        try:
            self.preview_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        except Exception:
            pass

        self.fps_label = QLabel(self)
        self.fps_label.setStyleSheet("color: #00ff00; background: rgba(0,0,0,0.5); padding: 4px;")
        self.fps_label.setFont(QFont("monospace", 10))
        self.fps_label.hide()

        labels = load_labels()
        self.paused_label = QLabel(labels.get("preview_paused", "Preview paused during video recording"), self)
        self.paused_label.setStyleSheet("color: #ffffff; background: rgba(255,0,0,0.6); padding: 10px; border-radius: 4px;")
        self.paused_label.setFont(QFont("Arial", 14, QFont.Weight.Bold))
        self.paused_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.paused_label.hide()

        # Use StackedLayout to layer the teleprompter over the background
        self._stacked_layout = QStackedLayout(self)
        self._stacked_layout.setStackingMode(QStackedLayout.StackAll)
        self._stacked_layout.setContentsMargins(0, 0, 0, 0)
        
        # Index 0: background (preview), Index 1: foreground (teleprompter)
        self._stacked_layout.addWidget(self.preview_label)
        self._stacked_layout.addWidget(self.teleprompter)
        self._stacked_layout.setCurrentIndex(1) # Bring teleprompter to front

        self._preview_enabled = False
        self._background_color = "#000000"
        self._source_pixmap: QPixmap | None = None
        self._camera_transform = "none"

    def set_camera_transform(self, transform: str) -> None:
        """Apply the same orientation choice used by the recorder."""
        self._camera_transform = transform or "none"
        self._render_source_pixmap()

    def enable_preview(self, enabled: bool) -> None:
        self._preview_enabled = bool(enabled)
        if not self._preview_enabled:
            self.preview_label.hide()
            self.fps_label.hide()
            self.paused_label.hide()
        else:
            # show current background color until frames arrive
            self.set_background_color(self._background_color)

    def set_background_color(self, color: str) -> None:
        self._background_color = color
        self._source_pixmap = None
        self.preview_label.setStyleSheet(f"background-color: {color};")
        # create a solid color pixmap as fallback background
        try:
            pix = QPixmap(self.size())
            pix.fill(QColor(color))
            self.preview_label.setPixmap(pix)
            if self._preview_enabled and not self.preview_label.isVisible():
                self.preview_label.show()
            if self._preview_enabled:
                self.teleprompter.raise_()
        except Exception:
            pass

    def set_frame(self, image: QImage) -> None:
        # image expected as QImage (already converted to RGB)
        if not self._preview_enabled:
            return
        self.paused_label.hide()
        self._source_pixmap = QPixmap.fromImage(image)
        self._render_source_pixmap()
        if not self.preview_label.isVisible():
            self.preview_label.show()
            self.fps_label.show()
        self.teleprompter.raise_()

    def _render_source_pixmap(self) -> None:
        """Fit the camera frame inside the viewfinder without distortion."""
        if self._source_pixmap is None or self._source_pixmap.isNull():
            return
        target = self.preview_label.size()
        if target.isEmpty():
            target = self.size()
        transform = QTransform()
        if self._camera_transform == "hflip":
            transform.scale(-1, 1)
        elif self._camera_transform == "vflip":
            transform.scale(1, -1)
        elif self._camera_transform == "rotate_180":
            transform.rotate(180)
        elif self._camera_transform == "rotate_90_cw":
            transform.rotate(90)
        elif self._camera_transform == "rotate_90_ccw":
            transform.rotate(-90)
        source = self._source_pixmap.transformed(
            transform, Qt.TransformationMode.SmoothTransformation
        )
        fitted = source.scaled(
            target,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setPixmap(fitted)

    def set_preview_paused(self, paused: bool, message: str = "") -> None:
        if message:
            self.paused_label.setText(message)
        
        if paused:
            self.paused_label.show()
            self.fps_label.hide()
            self._update_paused_pos()
        else:
            self.paused_label.hide()

    def clear_preview_frame(self) -> None:
        # Show black background or current background color
        self.set_background_color(self._background_color)
        self.fps_label.hide()

    def _update_paused_pos(self) -> None:
        self.paused_label.adjustSize()
        x = (self.width() - self.paused_label.width()) // 2
        y = (self.height() - self.paused_label.height()) // 2
        self.paused_label.move(x, y)

    def set_fps(self, fps: float) -> None:
        self.fps_label.setText(f"FPS: {fps:.1f}")
        # position top-right
        self.fps_label.adjustSize()
        self.fps_label.move(self.width() - self.fps_label.width() - 12, 8)

    def resizeEvent(self, event) -> None:  # noqa: ANN001
        super().resizeEvent(event)
        self._render_source_pixmap()
        self.fps_label.move(self.width() - self.fps_label.width() - 12, 8)
        self._update_paused_pos()


class MainToolbarControls(QWidget):
    start_recording_requested = Signal()
    stop_recording_requested = Signal()
    mode_changed = Signal(str)
    background_changed = Signal(str)
    preview_resolution_changed = Signal(str)
    preview_camera_changed = Signal(str)
    background_color_changed = Signal(str)
    camera_transform_changed = Signal(str)

    def __init__(self, parent=None, language: str = "en") -> None:
        super().__init__(parent)
        self.labels = load_labels(language)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        
        self.mode = QComboBox()
        self.mode.addItem("SRT only", "srt only")
        self.mode.addItem("Audio only", "audio only")
        self.mode.addItem("Video only", "video only")
        self.mode.addItem("Audio + SRT", "audio + srt")
        self.mode.addItem("Video + SRT", "video + srt")
        self.mode.addItem("Audio + Video", "audio + video")
        self.mode.addItem("Audio + Video + SRT", "audio + video + srt")
            
        self.background_selector = QComboBox()
        self.background_selector.addItem("No Preview", "none")
        self.background_selector.addItem("Color", "color")
        self.background_selector.addItem("Camera Preview", "camera")
        self.background_selector.setCurrentIndex(1)  # Default: Color
        self.background_color_button = QPushButton(self.labels.get("color_picker", "Color…"))
        self.background_color_button.setToolTip("Choose the solid preview background color")
        self.background_color_button.setMaximumWidth(70)
        
        self.preview_res_selector = QComboBox()
        # Populated from the selected camera's discovered media types.  The
        # compatibility entries are used only before discovery has supplied a
        # camera profile (for example, while the application is starting).
        self._preview_cameras = []
        self._preview_resolution_compatibility = (
            ("240p", "240p"),
            ("360p", "360p"),
            ("480p", "480p"),
            ("720p", "720p"),
        )
        self._populate_preview_resolutions()

        self.preview_camera_selector = QComboBox()
        self.preview_camera_selector.addItem("None (No Preview)", "__none__")
        self.preview_camera_selector.addItem("Same as Recording", "__same_as_recording__")

        self.camera_transform_selector = QComboBox()
        self.camera_transform_selector.addItem("Normal", "none")
        self.camera_transform_selector.addItem("Flip horizontal", "hflip")
        self.camera_transform_selector.addItem("Flip vertical", "vflip")
        self.camera_transform_selector.addItem("Rotate 180°", "rotate_180")
        self.camera_transform_selector.addItem("Rotate 90° right", "rotate_90_cw")
        self.camera_transform_selector.addItem("Rotate 90° left", "rotate_90_ccw")

        self.start_btn = QPushButton(self.labels.get("start_recording", "Start Recording"))
        self.stop_btn = QPushButton(self.labels.get("stop_recording", "Stop Recording"))
        self.stop_btn.setEnabled(False)

        self.mode.setMaximumWidth(190)
        self.background_selector.setMaximumWidth(125)
        # Keep the complete discovered mode visible (for example, 1280x720).
        self.preview_res_selector.setMinimumWidth(110)
        self.preview_res_selector.setMaximumWidth(125)
        self.preview_camera_selector.setMaximumWidth(220)
        self.camera_transform_selector.setMaximumWidth(150)

        layout.addWidget(QLabel(f"{self.labels.get('mode', 'Mode')}:"))
        layout.addWidget(self.mode)
        layout.addWidget(QLabel(f"{self.labels.get('background', 'Background')}:"))
        layout.addWidget(self.background_selector)
        layout.addWidget(self.background_color_button)
        layout.addWidget(QLabel(f"{self.labels.get('resolution', 'Resolution')}:"))
        layout.addWidget(self.preview_res_selector)
        layout.addWidget(QLabel(f"{self.labels.get('camera', 'Camera')}:"))
        layout.addWidget(self.preview_camera_selector)
        layout.addWidget(QLabel(f"{self.labels.get('transform', 'Transform')}:"))
        layout.addWidget(self.camera_transform_selector)
        layout.addWidget(self.start_btn)
        layout.addWidget(self.stop_btn)
        layout.addStretch(1)
        
        # Connect internal signals
        self.start_btn.clicked.connect(lambda _checked=False: self.start_recording_requested.emit())
        self.stop_btn.clicked.connect(lambda _checked=False: self.stop_recording_requested.emit())
        self.mode.currentIndexChanged.connect(
            lambda _i: self.mode_changed.emit(self.mode.currentData())
        )
        self.background_selector.currentIndexChanged.connect(lambda _idx: self.background_changed.emit(str(self.background_selector.currentData())))
        self.background_selector.currentIndexChanged.connect(self._update_background_color_button)
        self.background_color_button.clicked.connect(self._choose_background_color)
        self.preview_res_selector.currentTextChanged.connect(self.preview_resolution_changed.emit)
        self.preview_camera_selector.currentIndexChanged.connect(
            self._on_preview_camera_selection_changed
        )
        self.camera_transform_selector.currentIndexChanged.connect(
            lambda _idx: self.camera_transform_changed.emit(
                str(self.camera_transform_selector.currentData())
            )
        )
        self._background_color = "#000000"
        self._update_background_color_button()

    def _choose_background_color(self) -> None:
        color = QColorDialog.getColor(QColor(self._background_color), self, "Choose preview background color")
        if not color.isValid():
            return
        self._background_color = color.name()
        self.background_color_button.setStyleSheet(
            f"QPushButton {{ background: {self._background_color}; }}"
        )
        self.background_color_changed.emit(self._background_color)

    def _update_background_color_button(self, _index: int = -1) -> None:
        self.background_color_button.setVisible(self.background_selector.currentData() == "color")

    def apply_preview_settings(
        self, mode: str, resolution: str, camera: str, color: str, transform: str
    ) -> None:
        self._background_color = color or "#000000"
        self._populate_preview_resolutions(camera_value=camera)
        with QSignalBlocker(self.background_selector), QSignalBlocker(self.preview_res_selector), QSignalBlocker(self.preview_camera_selector), QSignalBlocker(self.camera_transform_selector):
            mode_index = self.background_selector.findData(mode)
            self.background_selector.setCurrentIndex(mode_index if mode_index >= 0 else 1)
            res_index = self.preview_res_selector.findData(resolution)
            if res_index < 0 and resolution:
                # Migrate old persisted values such as "360p" to the closest
                # discovered height without inventing a new camera mode.
                digits = "".join(ch for ch in str(resolution) if ch.isdigit())
                if digits:
                    target_height = int(digits)
                    candidates = []
                    for index in range(self.preview_res_selector.count()):
                        value = str(self.preview_res_selector.itemData(index) or "")
                        if "x" in value:
                            try:
                                candidates.append((abs(int(value.split("x", 1)[1]) - target_height), index))
                            except ValueError:
                                pass
                    if candidates:
                        res_index = min(candidates)[1]
            self.preview_res_selector.setCurrentIndex(res_index if res_index >= 0 else 0)
            camera_index = self.preview_camera_selector.findData(camera)
            if camera_index < 0 and camera:
                # Accept settings written by older versions that persisted
                # the non-unique FFmpeg display name instead of native ID.
                for index, profile in enumerate(self._preview_cameras):
                    if getattr(profile, "ffmpeg_name", "") == camera:
                        camera_index = self.preview_camera_selector.findData(
                            getattr(profile, "device_id", "")
                            or getattr(profile, "symbolic_link", "")
                            or profile.ffmpeg_name
                        )
                        if camera_index >= 0:
                            break
            self.preview_camera_selector.setCurrentIndex(camera_index if camera_index >= 0 else 0)
            transform_index = self.camera_transform_selector.findData(transform)
            self.camera_transform_selector.setCurrentIndex(
                transform_index if transform_index >= 0 else 0
            )
        self.background_color_button.setStyleSheet(
            f"QPushButton {{ background: {self._background_color}; }}"
        )
        self._update_background_color_button()

    def populate_preview_cameras(self, cameras) -> None:
        self._preview_cameras = list(cameras or [])
        selected = self.preview_camera_selector.currentData() or "__same_as_recording__"
        with QSignalBlocker(self.preview_camera_selector):
            self.preview_camera_selector.clear()
            self.preview_camera_selector.addItem("Same as Recording", "__same_as_recording__")
            for cam in cameras:
                # FFmpeg names are not guaranteed to be unique (virtual and
                # native backends can expose the same display name). Keep a
                # stable native identity in the selector so preview cannot
                # silently resolve to the recording camera.
                identity = cam.device_id or cam.symbolic_link or cam.ffmpeg_name
                self.preview_camera_selector.addItem(cam.name, identity)
            for index in range(self.preview_camera_selector.count()):
                data = self.preview_camera_selector.itemData(index)
                if data == selected or any(
                    data == getattr(cam, "ffmpeg_name", "")
                    and selected == getattr(cam, "ffmpeg_name", "")
                    for cam in cameras
                ):
                    self.preview_camera_selector.setCurrentIndex(index)
                    break
        self._populate_preview_resolutions(camera_value=selected)

    def _on_preview_camera_selection_changed(self, _index: int) -> None:
        camera_value = self.preview_camera_selector.currentData() or "__same_as_recording__"
        self._populate_preview_resolutions(camera_value=camera_value)
        self.preview_camera_changed.emit(camera_value)

    def _populate_preview_resolutions(self, camera_value: str = "__same_as_recording__") -> None:
        """Expose only resolutions reported by the active camera backend."""
        profiles = self._preview_cameras
        if camera_value not in {"__none__", "__same_as_recording__", None, ""}:
            profiles = [
                camera for camera in profiles
                if camera_value in {
                    getattr(camera, "device_id", ""),
                    getattr(camera, "symbolic_link", ""),
                    getattr(camera, "ffmpeg_name", ""),
                }
            ]

        discovered = sorted(
            {
                (mode.width, mode.height)
                for camera in profiles
                for mode in getattr(camera, "formats", ())
                if mode.width > 0 and mode.height > 0
            },
            key=lambda size: (size[1], size[0]),
        )
        with QSignalBlocker(self.preview_res_selector):
            current = self.preview_res_selector.currentData()
            self.preview_res_selector.clear()
            if discovered:
                for width, height in discovered:
                    value = f"{width}x{height}"
                    self.preview_res_selector.addItem(value, value)
            else:
                # Keep startup and legacy-config behavior usable until a
                # backend reports capabilities; discovered values replace this
                # list as soon as a camera profile is available.
                for label, value in self._preview_resolution_compatibility:
                    self.preview_res_selector.addItem(label, value)
            restored = self.preview_res_selector.findData(current)
            self.preview_res_selector.setCurrentIndex(restored if restored >= 0 else 0)

    def current_preview_camera(self) -> str:
        return self.preview_camera_selector.currentData() or "__same_as_recording__"

    def set_recording_state(self, is_recording: bool) -> None:
        self.start_btn.setEnabled(not is_recording)
        self.stop_btn.setEnabled(is_recording)
        self.mode.setEnabled(not is_recording)

    def current_recording_mode(self) -> str:
        return self.mode.currentData() or "srt only"
