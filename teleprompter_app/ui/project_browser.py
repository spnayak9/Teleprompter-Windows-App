"""Project selection and project-trash dialogs shown after device discovery."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from teleprompter_app.project_store import ProjectStore, slugify_project_name
from teleprompter_app.ui.app_settings_dialog import AppSettingsDialog
from teleprompter_app.utils.config import AppSettings, ConfigManager


class NewProjectDialog(QDialog):
    def __init__(self, store: ProjectStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.record: dict | None = None
        self.setWindowTitle("New Project")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("My First Project")
        self.path_label = QLabel("Choose a parent directory first")
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow("Project name", self.name)
        form.addRow("Directory", self.path_label)
        form.addRow("Status", self.status)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.create_button = buttons.addButton("Create project", QDialogButtonBox.ButtonRole.AcceptRole)
        self.create_button.setEnabled(False)
        buttons.rejected.connect(self.reject)
        self.create_button.clicked.connect(self._create)
        layout.addWidget(buttons)
        self.name.textChanged.connect(self._update_preview)
        self._update_preview()

    def _update_preview(self) -> None:
        parent = self.store.parent_directory
        slug = slugify_project_name(self.name.text())
        if parent is None:
            self.path_label.setText("Choose a parent directory first")
            self.status.setText("Unavailable — no parent directory is configured.")
            self.status.setStyleSheet("color: #b42318")
            self.create_button.setEnabled(False)
            return
        path = parent / slug
        self.path_label.setText(str(path))
        if not self.name.text().strip():
            self.status.setText("Enter a project name.")
            available = False
        elif path.exists():
            self.status.setText("Unavailable — this project directory already exists.")
            available = False
        else:
            self.status.setText("Available — this directory can be created.")
            available = True
        self.status.setStyleSheet(f"color: {'#18864b' if available else '#b42318'}")
        self.create_button.setEnabled(available)

    def _create(self) -> None:
        try:
            self.record = self.store.create_project(self.name.text())
        except (ValueError, FileExistsError, OSError) as exc:
            QMessageBox.warning(self, "Project unavailable", str(exc))
            self._update_preview()
            return
        self.accept()


class TrashDialog(QDialog):
    def __init__(self, store: ProjectStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.setWindowTitle("Project Trash")
        self.setMinimumSize(620, 380)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Trashed projects can be restored while their directories still exist."))
        self.list = QListWidget()
        layout.addWidget(self.list)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        self._reload()

    def _reload(self) -> None:
        self.list.clear()
        for record in self.store.trash():
            available = self.store.is_available(record)
            item = QListWidgetItem(self.list)
            row = QWidget()
            line = QHBoxLayout(row)
            mark = QLabel("●")
            mark.setStyleSheet(f"color: {'#18864b' if available else '#b42318'}; font-size: 18px")
            label = QLabel(f"{record.get('name', 'Unnamed')}\n{record.get('path', '')}")
            label.setEnabled(available)
            line.addWidget(mark)
            line.addWidget(label, 1)
            actions = QPushButton("⋮")
            menu = QMenu(actions)
            restore = menu.addAction("Restore project")
            restore.setEnabled(available)
            open_dir = menu.addAction("Open with File Explorer")
            open_dir.setEnabled(available)
            actions.clicked.connect(lambda _=False, button=actions: menu.exec(button.mapToGlobal(button.rect().bottomLeft())))
            restore.triggered.connect(lambda _=False, pid=record.get('id'): self._restore(pid))
            open_dir.triggered.connect(lambda _=False, path=record.get('path', ''): QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
            line.addWidget(actions)
            item.setSizeHint(row.sizeHint())
            self.list.addItem(item)
            self.list.setItemWidget(item, row)

    def _restore(self, project_id: str) -> None:
        try:
            self.store.restore_project(project_id)
        except (FileNotFoundError, KeyError) as exc:
            QMessageBox.warning(self, "Project unavailable", str(exc))
        self._reload()


class ProjectBrowserDialog(QDialog):
    """Choose a project before the main teleprompter window is created."""

    project_selected = Signal(str)

    def __init__(
        self,
        store: ProjectStore | None = None,
        settings: AppSettings | None = None,
        config: ConfigManager | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.store = store or ProjectStore()
        self.settings = settings or AppSettings()
        self.config = config or ConfigManager()
        self.selected_project_path = ""
        self.setWindowTitle("Selfprompter Desktop")
        self.setMinimumSize(760, 560)
        self.setModal(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        title = QLabel("Selfprompter Desktop")
        title.setStyleSheet("font-size: 24px; font-weight: 600;")
        layout.addWidget(title)

        top = QHBoxLayout()
        new_button = QPushButton("＋  New Project")
        new_button.setMinimumHeight(42)
        new_button.clicked.connect(self._new_project)
        top.addWidget(new_button)
        top.addStretch(1)
        gear = QPushButton("⚙")
        gear.setToolTip("Project settings and trash")
        gear.clicked.connect(self._settings_menu)
        layout.addLayout(top)

        parent_row = QHBoxLayout()
        self.parent_label = QLineEdit()
        self.parent_label.setReadOnly(True)
        choose = QPushButton("Set parent directory")
        choose.clicked.connect(self._choose_parent)
        parent_row.addWidget(self.parent_label, 1)
        parent_row.addWidget(choose)
        layout.addWidget(QLabel("Projects parent directory"))
        layout.addLayout(parent_row)

        self.empty_label = QLabel("No projects yet. Create a new project to get started.")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self._open_item)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.list, 1)
        # Keep project utilities in the lower-left corner, where they remain
        # discoverable without competing with the primary New Project action.
        bottom = QHBoxLayout()
        bottom.addWidget(gear)
        bottom.addStretch(1)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.reject)
        bottom.addWidget(close_button)
        layout.addLayout(bottom)
        self._reload()

    def _reload(self) -> None:
        parent = self.store.parent_directory
        self.parent_label.setText(str(parent) if parent else "No parent directory configured")
        self.list.clear()
        records = self.store.projects()
        self.empty_label.setVisible(not records)
        self.list.setVisible(bool(records))
        for record in records:
            available = self.store.is_available(record)
            item = QListWidgetItem(self.list)
            row = QFrame()
            line = QHBoxLayout(row)
            mark = QLabel("●")
            mark.setStyleSheet(f"color: {'#18864b' if available else '#b42318'}; font-size: 18px")
            label = QLabel(f"{record.get('name', 'Unnamed')}\n{record.get('path', '')}")
            if not available:
                label.setStyleSheet("color: #777; font-style: italic; text-decoration: line-through;")
            line.addWidget(mark)
            line.addWidget(label, 1)
            open_button = QPushButton("Open")
            open_button.setEnabled(available)
            open_button.clicked.connect(lambda _=False, r=record: self._select(r))
            line.addWidget(open_button)
            more = QPushButton("⋮")
            menu = QMenu(more)
            open_action = menu.addAction("Open with File Explorer")
            open_action.setEnabled(available)
            trash_action = menu.addAction("Remove project from list / Add to trash")
            delete_action = menu.addAction("Remove project directory")
            open_action.triggered.connect(lambda _=False, path=record.get('path', ''): QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
            trash_action.triggered.connect(lambda _=False, pid=record.get('id'): self._trash(pid))
            delete_action.triggered.connect(lambda _=False, pid=record.get('id'): self._delete(pid))
            more.clicked.connect(lambda _=False, button=more: menu.exec(button.mapToGlobal(button.rect().bottomLeft())))
            line.addWidget(more)
            item.setSizeHint(row.sizeHint())
            self.list.addItem(item)
            self.list.setItemWidget(item, row)

    def _choose_parent(self) -> None:
        current = str(self.store.parent_directory or Path.home())
        directory = QFileDialog.getExistingDirectory(self, "Choose projects parent directory", current)
        if directory:
            try:
                self.store.set_parent_directory(directory)
            except OSError as exc:
                QMessageBox.warning(self, "Directory unavailable", str(exc))
            self._reload()

    def _new_project(self) -> None:
        if self.store.parent_directory is None:
            self._choose_parent()
            if self.store.parent_directory is None:
                return
        dialog = NewProjectDialog(self.store, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.record:
            self._select(dialog.record)

    def _select(self, record: dict) -> None:
        if not self.store.is_available(record):
            QMessageBox.warning(self, "Project unavailable", "This project directory no longer exists.")
            self._reload()
            return
        self.selected_project_path = str(Path(record["path"]).expanduser().resolve())
        self.project_selected.emit(self.selected_project_path)
        self.accept()

    def _open_item(self, item: QListWidgetItem) -> None:
        row = self.list.row(item)
        records = self.store.projects()
        if 0 <= row < len(records):
            self._select(records[row])

    def _trash(self, project_id: str) -> None:
        self.store.trash_project(project_id)
        self._reload()

    def _delete(self, project_id: str) -> None:
        answer = QMessageBox.question(self, "Remove project directory", "Delete the entire project directory? This cannot be undone.")
        if answer == QMessageBox.StandardButton.Yes:
            try:
                self.store.delete_project_directory(project_id)
            except (KeyError, ValueError, OSError) as exc:
                QMessageBox.warning(self, "Could not remove project", str(exc))
            self._reload()

    def _settings_menu(self) -> None:
        button = self.sender()
        menu = QMenu(button)
        trash = menu.addAction("Open trash can")
        app_settings = menu.addAction("App settings")
        chosen = menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        if chosen is trash:
            TrashDialog(self.store, self).exec()
        elif chosen is app_settings:
            dialog = AppSettingsDialog(self.settings, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                values = dialog.save_preferences()
                self.settings = self.settings.updated(values)
                self.config.save(self.settings)
