from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout

from teleprompter_app.utils.app_resources import available_languages, load_discovery_preferences, save_discovery_preferences


class AppSettingsDialog(QDialog):
    """Edit preferences stored in the repository settings JSON files."""

    def __init__(self, settings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("App Settings")
        self.setMinimumWidth(420)
        layout = QFormLayout(self)
        self.language = QComboBox()
        for item in available_languages():
            self.language.addItem(item.get("name", item.get("code", "")), item.get("code"))
        index = self.language.findData(getattr(settings, "app_language", "en"))
        if index >= 0:
            self.language.setCurrentIndex(index)
        self.discovery = QComboBox()
        self.discovery.addItem("Windows API — Intelligent Device Discovery", "windows_native")
        self.discovery.addItem("FFmpeg — Legacy Device Probing", "ffmpeg_legacy")
        prefs = load_discovery_preferences()
        index = self.discovery.findData(prefs.get("mode", settings.device_discovery_backend))
        if index >= 0:
            self.discovery.setCurrentIndex(index)
        self.prompt = QComboBox()
        self.prompt.addItem("Set selected mode as default", False)
        self.prompt.addItem("Ask me every time", True)
        self.prompt.setCurrentIndex(1 if prefs.get("prompt_on_launch", True) else 0)
        layout.addRow("Default app language", self.language)
        layout.addRow("Default discovery mode", self.discovery)
        layout.addRow("Launch behavior", self.prompt)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def save_preferences(self) -> dict[str, object]:
        mode = str(self.discovery.currentData())
        prompt = bool(self.prompt.currentData())
        save_discovery_preferences(mode, prompt)
        return {"app_language": self.language.currentData(), "device_discovery_backend": mode, "prompt_discovery_on_launch": prompt}
