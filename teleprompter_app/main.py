"""Application entry point for AI Teleprompter."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

if __package__ in {None, ""}:
    sys.path.append(str(Path(__file__).resolve().parents[1]))

from teleprompter_app.app import TeleprompterController
from teleprompter_app.device_discovery.backend_factory import BackendFactory
from teleprompter_app.device_discovery.device_manager import DeviceManager
from teleprompter_app.ui.backend_selection_dialog import (
    BackendSelectionDialog,
    discover_with_progress,
)
from teleprompter_app.utils.config import ConfigManager
from teleprompter_app.utils.logger import configure_logging, shutdown_logging
from teleprompter_app.utils.app_resources import load_discovery_preferences, save_discovery_preferences
from teleprompter_app.project_store import ProjectStore
from teleprompter_app.ui.project_browser import ProjectBrowserDialog


def main() -> int:
    """Create the Qt application and launch the main controller."""

    logging_context = configure_logging()
    logger = logging.getLogger(__name__)
    logger.info("Application startup: Python=%s platform=%s session=%s", sys.version.split()[0], sys.platform, logging_context.session_id)
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("AI Teleprompter with Real-Time Speech Highlighting")
    qt_app.setOrganizationName("Teleprompter App")
    # Use the bundled brand mark for the taskbar, title bar, and shortcuts.
    icon_candidates = (
        Path(__file__).resolve().parents[1] / "assets" / "app_icon.svg",
        Path(sys.executable).resolve().parent / "assets" / "app_icon.svg",
    )
    for icon_path in icon_candidates:
        if icon_path.exists():
            qt_app.setWindowIcon(QIcon(str(icon_path)))
            break

    config = ConfigManager()
    settings = config.load()
    discovery_preferences = load_discovery_preferences()
    prompt_on_launch = bool(discovery_preferences.get("prompt_on_launch", settings.prompt_discovery_on_launch))
    preferred_backend = discovery_preferences.get("mode") or settings.device_discovery_backend
    manager = None
    while True:
        if prompt_on_launch:
            selector = BackendSelectionDialog(preferred_backend, prompt_on_launch=True)
            if selector.exec() != QDialog.Accepted:
                shutdown_logging()
                return 0
            selected = selector.selected_backend
            prompt_on_launch = selector.prompt_on_launch
            preferred_backend = selected
            save_discovery_preferences(selected, prompt_on_launch)
        else:
            selected = preferred_backend
            if not BackendFactory.availability().get(selected, (False, ""))[0]:
                # A configured backend can become unavailable after an
                # update; give the user a chance to select a working one.
                prompt_on_launch = True
                continue
        settings = settings.updated({"device_discovery_backend": selected})
        config.save(settings)
        switch_backend = False
        while True:
            manager = DeviceManager(BackendFactory.create(selected))
            try:
                profile = discover_with_progress(manager)
                break
            except Exception as exc:
                logging.getLogger(__name__).exception("Backend initialization failed: %s", selected)
                manager.shutdown()
                message = QMessageBox(QMessageBox.Critical, "Device discovery failed", str(exc))
                retry = message.addButton("Retry", QMessageBox.AcceptRole)
                switch = message.addButton("Switch backend", QMessageBox.ActionRole)
                message.addButton("Exit", QMessageBox.RejectRole)
                message.exec()
                if message.clickedButton() is retry:
                    continue
                if message.clickedButton() is switch:
                    switch_backend = True
                    break
                shutdown_logging()
                return 1
        if switch_backend:
            continue
        break

    # Device discovery must complete before the project browser is shown, so
    # the user never opens a project against an uninitialized device backend.
    projects = ProjectBrowserDialog(ProjectStore(), settings, config)
    if projects.exec() != QDialog.Accepted or not projects.selected_project_path:
        manager.shutdown()
        shutdown_logging()
        return 0
    settings = settings.updated({"output_dir": projects.selected_project_path})
    config.save(settings)
    controller = TeleprompterController(qt_app, manager, profile)
    controller.show()
    manager.start_monitoring()

    code = qt_app.exec()
    controller.shutdown()
    logger.info("Application shutdown complete")
    shutdown_logging()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
