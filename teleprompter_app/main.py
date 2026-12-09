"""Application entry point for AI Teleprompter."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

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
from teleprompter_app.utils.logger import configure_logging
from teleprompter_app.bridge import TeleprompterIpcServer


def main() -> int:
    """Create the Qt application and launch the main controller."""

    configure_logging()
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("AI Teleprompter with Real-Time Speech Highlighting")
    qt_app.setOrganizationName("Teleprompter App")

    config = ConfigManager()
    settings = config.load()
    manager = None
    # The WinUI shell launches this process as a headless service.  Do not
    # show the interactive backend selector in that mode: it would block the
    # IPC server from starting and leave the shell showing "bridge unavailable".
    bridge_only = "--bridge-only" in sys.argv
    if bridge_only:
        selected = settings.device_discovery_backend
        manager = DeviceManager(BackendFactory.create(selected))
        try:
            profile = manager.initialize_and_discover()
        except Exception:
            logging.getLogger(__name__).exception(
                "Headless backend initialization failed: %s", selected
            )
            manager.shutdown()
            return 1
    else:
        while True:
            selector = BackendSelectionDialog(settings.device_discovery_backend)
            if selector.exec() != QDialog.Accepted:
                return 0
            selected = selector.selected_backend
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
                    return 1
            if switch_backend:
                continue
            break
    controller = TeleprompterController(qt_app, manager, profile)
    ipc_server = None
    try:
        ipc_server = TeleprompterIpcServer(
            controller.ipc_snapshot,
            controller.request_ipc_command,
            controller.ipc_preview_jpeg,
            port=int(os.environ.get("TELEPROMPTER_IPC_PORT", "8765")),
        )
        ipc_server.start()
    except (OSError, ValueError) as exc:
        logging.getLogger(__name__).warning("WinUI IPC bridge unavailable: %s", exc)
    # During the WinUI migration, keep Qt alive as a service host without
    # showing its legacy window. Normal launches retain the existing UI.
    if bridge_only:
        controller.window.hide()
    else:
        controller.show()
    manager.start_monitoring()

    code = qt_app.exec()
    if ipc_server is not None:
        ipc_server.close()
    controller.shutdown()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
