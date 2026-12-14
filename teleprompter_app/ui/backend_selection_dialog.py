"""Startup selection and progress UI for device discovery backends."""

from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QComboBox,
    QGroupBox,
    QLabel,
    QProgressDialog,
    QRadioButton,
    QVBoxLayout,
)

from teleprompter_app.device_discovery.backend_factory import BackendFactory
from teleprompter_app.device_discovery.device_manager import DeviceManager
from teleprompter_app.utils.app_resources import load_labels


class BackendSelectionDialog(QDialog):
    """Require an explicit backend choice before any hardware is queried."""

    def __init__(self, last_selected: str = "windows_native", prompt_on_launch: bool = True, parent=None) -> None:
        super().__init__(parent)
        labels = load_labels()
        self.setWindowTitle(labels.get("select_discovery_method", "Select Device Discovery Method"))
        self.setMinimumWidth(610)
        layout = QVBoxLayout(self)
        heading = QLabel(labels.get("discovery_prompt", "Select how cameras and microphones are discovered."))
        heading.setStyleSheet("font-size: 16px; font-weight: 600")
        layout.addWidget(heading)

        self.preference_combo = QComboBox()
        self.preference_combo.addItem(labels.get("set_default", "Set as default device discovery mode"), False)
        self.preference_combo.addItem(labels.get("ask_each_time", "Ask me every time"), True)
        self.preference_combo.setCurrentIndex(1 if prompt_on_launch else 0)
        layout.addWidget(self.preference_combo)

        self._group = QButtonGroup(self)
        self._buttons: dict[str, QRadioButton] = {}
        availability = BackendFactory.availability()
        descriptions = {
            "windows_native": (
                "Windows API — Intelligent Device Discovery (Recommended)",
                "Native Media Foundation and WASAPI enumeration with real-time hardware monitoring.",
            ),
            "ffmpeg_legacy": (
                "FFmpeg — Legacy Device Probing",
                "The existing FFmpeg discovery implementation retained for compatibility.",
            ),
        }
        for key, (title, description) in descriptions.items():
            available, detail = availability[key]
            box = QGroupBox()
            box_layout = QVBoxLayout(box)
            button = QRadioButton(title)
            button.setEnabled(available)
            self._group.addButton(button)
            self._buttons[key] = button
            box_layout.addWidget(button)
            box_layout.addWidget(QLabel(description))
            state = "Available" if available else "Unavailable"
            status = QLabel(f"{state}: {detail}")
            status.setWordWrap(True)
            status.setStyleSheet("color: #287a3d" if available else "color: #a32626")
            box_layout.addWidget(status)
            layout.addWidget(box)

        preferred = last_selected if availability.get(last_selected, (False, ""))[0] else "windows_native"
        if not availability.get(preferred, (False, ""))[0]:
            preferred = "ffmpeg_legacy"
        if availability.get(preferred, (False, ""))[0]:
            self._buttons[preferred].setChecked(True)

        buttons = QDialogButtonBox()
        self.continue_button = buttons.addButton("Continue", QDialogButtonBox.AcceptRole)
        buttons.addButton("Exit", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._group.buttonToggled.connect(self._update_continue)
        layout.addWidget(buttons)
        self._update_continue()

    @property
    def selected_backend(self) -> str:
        for key, button in self._buttons.items():
            if button.isChecked():
                return key
        return ""

    @property
    def prompt_on_launch(self) -> bool:
        return bool(self.preference_combo.currentData())

    @Slot()
    def _update_continue(self) -> None:
        self.continue_button.setEnabled(bool(self.selected_backend))


class _DiscoveryWorker(QObject):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, manager: DeviceManager) -> None:
        super().__init__()
        self.manager = manager

    @Slot()
    def run(self) -> None:
        try:
            profile = self.manager.initialize_and_discover()
        except Exception as exc:  # translated to a user-facing startup choice
            self.failed.emit(str(exc))
        else:
            self.succeeded.emit(profile)


class _DiscoveryResult(QObject):
    """Receive worker results on the GUI thread and close the modal dialog."""

    def __init__(self, dialog: QProgressDialog) -> None:
        super().__init__(dialog)
        self.dialog = dialog
        self.values: dict[str, object] = {}

    @Slot(object)
    def succeeded(self, profile) -> None:  # noqa: ANN001
        self.values["profile"] = profile
        self.dialog.accept()

    @Slot(str)
    def failed(self, message: str) -> None:
        self.values["error"] = message
        self.dialog.reject()


def discover_with_progress(manager: DeviceManager, parent=None):  # noqa: ANN201
    """Run potentially expensive enumeration outside the GUI thread."""

    dialog = QProgressDialog("Discovering cameras and microphones…", "", 0, 0, parent)
    dialog.setWindowTitle("Device Discovery")
    dialog.setCancelButton(None)
    dialog.setMinimumDuration(0)
    thread = QThread(dialog)
    worker = _DiscoveryWorker(manager)
    worker.moveToThread(thread)
    result = _DiscoveryResult(dialog)

    thread.started.connect(worker.run)
    worker.succeeded.connect(result.succeeded)
    worker.failed.connect(result.failed)
    worker.succeeded.connect(thread.quit)
    worker.failed.connect(thread.quit)
    thread.finished.connect(worker.deleteLater)
    thread.start()
    dialog.exec()
    thread.quit()
    thread.wait()
    if "error" in result.values:
        raise RuntimeError(str(result.values["error"]))
    return result.values["profile"]
