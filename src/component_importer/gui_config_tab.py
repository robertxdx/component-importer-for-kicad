from dataclasses import replace

# Import widgets
from PyQt6.QtWidgets import QWidget
from PyQt6.QtWidgets import QScrollArea
from component_importer import gui_design as ui
from PyQt6.QtWidgets import QVBoxLayout
from PyQt6.QtWidgets import QHBoxLayout
from PyQt6.QtWidgets import QLineEdit
from PyQt6.QtWidgets import QPushButton
from PyQt6.QtWidgets import QFileDialog
from PyQt6.QtWidgets import QCheckBox
from PyQt6.QtWidgets import QLabel

# Import signals and timers
from PyQt6.QtCore import QTimer
from PyQt6.QtCore import Qt
from PyQt6.QtCore import pyqtSignal

# Import config helpers
from component_importer.gui_config_manager import GuiConfig
from component_importer.gui_config_manager import save_gui_config
from component_importer.gui_config_manager import validate_gui_config
from component_importer.startup_manager import startup_supported


# Configuration tab
class ConfigTab(QWidget):
    # Emitted when config is saved
    configSaved = pyqtSignal(object, bool)

    # Emitted for log messages
    logMessage = pyqtSignal(str)

    # Create tab
    def __init__(self, config: GuiConfig):
        # Initialize QWidget
        super().__init__()

        # Store config
        self.config = config

        # Track when fields are being populated programmatically
        self.loading_config = False

        # Build UI
        self.build_ui()

        # Load config into fields
        self.load_config_to_fields()

        # Autosave config when fields are edited
        self.setup_auto_save()

    # Update tab state from a config object
    def update_config(self, config: GuiConfig) -> None:
        self.config = config
        self.load_config_to_fields()

    # Build UI widgets
    def build_ui(self) -> None:
        # Configuration autosaves on every edit; there is no Save button.
        main_layout = ui.page(
            self,
            "Configuration",
            "Choose where KiCad stores components and how new ZIP files are imported. "
            "Changes are saved automatically.",
        )
        scroll = QScrollArea()
        scroll.setObjectName("plain")
        scroll.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("plain")
        scroll.setWidget(body)
        main_layout.addWidget(scroll)
        sections = QVBoxLayout(body)
        sections.setContentsMargins(0, 0, 0, 0)
        sections.setSpacing(12)
        self.setup_notice = ui.label("", "setupWarning")
        self.setup_notice.setWordWrap(True)
        self.setup_notice.setTextFormat(Qt.TextFormat.PlainText)
        sections.addWidget(self.setup_notice)
        libraries = QHBoxLayout()
        libraries.setSpacing(16)
        sections.addLayout(libraries)

        # Project root field
        self.project_root_edit = QLineEdit()
        self.project_root_edit.setPlaceholderText(
            "Folder containing the .kicad_pro file"
        )
        self.project_root_button = ui.button("Browse", "folder")

        # Project root row
        project_row = QHBoxLayout()
        project_row.addWidget(self.project_root_edit)
        project_row.addWidget(self.project_root_button)

        # Downloads folder field
        self.downloads_folder_edit = QLineEdit()
        self.downloads_folder_edit.setPlaceholderText(
            "Folder where your component ZIP files are saved, for example Downloads"
        )
        self.downloads_folder_button = ui.button("Browse", "folder")

        # Downloads row
        downloads_row = QHBoxLayout()
        downloads_row.addWidget(self.downloads_folder_edit)
        downloads_row.addWidget(self.downloads_folder_button)

        # Library fields
        self.library_name_edit = QLineEdit()
        self.library_name_edit.setPlaceholderText("Example: Project_Components")

        # Optional global-library destination
        self.import_to_global_checkbox = QCheckBox(
            "Enable global imports"
        )
        self.global_library_root_edit = QLineEdit()
        self.global_library_root_edit.setPlaceholderText(
            "External folder that will contain the global library"
        )
        self.global_library_root_button = ui.button("Browse", "folder")
        global_library_row = QHBoxLayout()
        global_library_row.addWidget(self.global_library_root_edit)
        global_library_row.addWidget(self.global_library_root_button)

        self.global_library_name_edit = QLineEdit()
        self.global_library_name_edit.setPlaceholderText(
            "Example: My_Global_Library"
        )

        self.kicad_config_dir_edit = QLineEdit()
        self.kicad_config_dir_edit.setPlaceholderText(
            "No global library tables detected. Open KiCad to set them up."
        )
        self.kicad_config_dir_button = ui.button("Browse", "folder")
        self.kicad_config_detect_button = QPushButton("Auto-detect")
        self.kicad_config_detect_button.setToolTip(
            "Use the newest KiCad version with both global library tables"
        )
        kicad_config_row = QHBoxLayout()
        kicad_config_row.addWidget(self.kicad_config_dir_edit)
        kicad_config_row.addWidget(self.kicad_config_dir_button)
        kicad_config_row.addWidget(self.kicad_config_detect_button)

        self.kicad_config_confirmation = QWidget()
        confirmation_row = QHBoxLayout(self.kicad_config_confirmation)
        confirmation_row.setContentsMargins(0, 0, 0, 0)
        confirmation_label = QLabel(
            "An earlier version saved this folder. Keep it or use Auto-detect "
            "before importing into a global library."
        )
        confirmation_label.setWordWrap(True)
        self.keep_kicad_config_button = QPushButton("Keep Folder")
        confirmation_row.addWidget(confirmation_label, 1)
        confirmation_row.addWidget(self.keep_kicad_config_button)

        # Auto import checkbox
        self.auto_import_checkbox = QCheckBox("Automatically import new ZIP files")

        # Startup checkbox
        self.start_with_windows_checkbox = QCheckBox(
            "Start automatically on login"
        )
        self.start_with_windows_checkbox.setEnabled(startup_supported())
        self.start_with_windows_checkbox.setToolTip(
            "When started automatically, the app opens minimized to the tray "
            "when a system tray is available."
        )

        project, local = ui.card("Project library", "folder")
        shared, shared_layout = ui.card("Global library", "library", self.import_to_global_checkbox)
        libraries.addWidget(project, 1)
        libraries.addWidget(shared, 1)
        local.setSpacing(10)
        shared_layout.setSpacing(10)
        local_hint = ui.label("Use the project folder containing your .kicad_pro file.", "muted")
        local_hint.setWordWrap(True)
        local.addWidget(local_hint)
        shared_hint = ui.label("Also copy each import to a shared folder and register it with KiCad.", "muted")
        shared_hint.setWordWrap(True)
        shared_layout.addWidget(shared_hint)

        for layout, title, field in (
            (local, "KiCad project root", project_row),
            (local, "Library name", self.library_name_edit),
            (shared_layout, "Global library folder", global_library_row),
            (shared_layout, "Global library name", self.global_library_name_edit),
            (shared_layout, "KiCad global config folder", kicad_config_row),
        ):
            group = QVBoxLayout()
            group.setSpacing(5)
            group.addWidget(ui.label(title, "field"))
            if isinstance(field, QLineEdit):
                group.addWidget(field)
            else:
                group.addLayout(field)
            layout.addLayout(group)
        shared_layout.addWidget(self.kicad_config_confirmation)
        local.addStretch()
        shared_layout.addStretch()

        automation, options = ui.card("Automation", "bolt")
        options.setSpacing(8)

        # Downloads/watch folder belongs with the automatic-import settings it feeds
        watch_group = QVBoxLayout()
        watch_group.setSpacing(5)
        watch_group.addWidget(ui.label("Downloads / watch folder", "field"))
        watch_group.addLayout(downloads_row)
        watch_hint = ui.label(
            "Where your component ZIP files are saved, for example your Downloads folder. "
            "New ZIPs in this folder are imported automatically when the option below is on, "
            "and the newest ones are listed under Manual Import \u2192 Recent downloads.",
            "muted",
        )
        watch_hint.setWordWrap(True)
        watch_group.addWidget(watch_hint)
        options.addLayout(watch_group)

        row = QVBoxLayout()
        row.setSpacing(12)
        for checkbox, caption in (
            (self.auto_import_checkbox, "Import new ZIP files from the watch folder automatically."),
            (self.start_with_windows_checkbox, "Open in the system tray when available."),
        ):
            column = QVBoxLayout()
            column.setSpacing(3)
            column.addWidget(checkbox)
            note = ui.label(caption, "muted")
            note.setWordWrap(True)
            note.setIndent(26)
            column.addWidget(note)
            row.addLayout(column, 1)
        options.addLayout(row)
        sections.addWidget(automation)
        sections.addStretch()

        # Connect buttons
        self.project_root_button.clicked.connect(self.browse_project_root)
        self.downloads_folder_button.clicked.connect(self.browse_downloads_folder)
        self.global_library_root_button.clicked.connect(self.browse_global_library_root)
        self.kicad_config_dir_button.clicked.connect(self.browse_kicad_config_dir)
        self.kicad_config_detect_button.clicked.connect(self.detect_kicad_config_dir)
        self.keep_kicad_config_button.clicked.connect(self.keep_kicad_config_dir)
        self.import_to_global_checkbox.stateChanged.connect(
            self.update_global_fields_enabled
        )

    # Connect field changes to a short autosave timer
    def setup_auto_save(self) -> None:
        # Timer coalesces rapid edits into one save
        self.auto_save_timer = QTimer(self)
        self.auto_save_timer.setSingleShot(True)
        self.auto_save_timer.setInterval(300)
        self.auto_save_timer.timeout.connect(self.auto_save_config_from_fields)

        # Text fields save after editing is finished
        for line_edit in [
            self.project_root_edit,
            self.downloads_folder_edit,
            self.library_name_edit,
            self.global_library_root_edit,
            self.global_library_name_edit,
            self.kicad_config_dir_edit,
        ]:
            line_edit.editingFinished.connect(self.schedule_auto_save)

        # Discrete controls save shortly after changing
        self.auto_import_checkbox.stateChanged.connect(self.schedule_auto_save)
        self.start_with_windows_checkbox.stateChanged.connect(self.schedule_auto_save)
        self.import_to_global_checkbox.stateChanged.connect(self.schedule_auto_save)

    # Start autosave unless fields are being loaded
    def schedule_auto_save(self, *args) -> None:
        if self.loading_config:
            return

        self.auto_save_timer.start()

    # Load config values into fields
    def load_config_to_fields(self) -> None:
        # Avoid autosaving while applying loaded config values
        self.loading_config = True

        # Set text fields
        self.project_root_edit.setText(self.config.project_root)
        self.downloads_folder_edit.setText(self.config.downloads_folder)
        self.library_name_edit.setText(self.config.library_name)
        self.global_library_root_edit.setText(self.config.global_library_root)
        self.global_library_name_edit.setText(self.config.global_library_name)
        self.load_kicad_config_dir(self.config)

        # Set checkboxes
        self.auto_import_checkbox.setChecked(self.config.auto_import_enabled)
        self.start_with_windows_checkbox.setChecked(self.config.start_with_windows)
        self.import_to_global_checkbox.setChecked(
            self.config.import_to_global_library
        )
        self.update_global_fields_enabled()

        # Field population is complete
        self.loading_config = False
        errors = validate_gui_config(self.config)
        self.setup_notice.setText("\n".join(errors))
        self.setup_notice.setVisible(bool(errors))

    # Browse project root
    def browse_project_root(self) -> None:
        # Open folder chooser
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select KiCad project root",
            self.project_root_edit.text(),
        )

        # Store folder if selected
        if folder:
            self.project_root_edit.setText(folder)
            self.schedule_auto_save()

    # Browse downloads folder
    def browse_downloads_folder(self) -> None:
        # Open folder chooser
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select downloads / watch folder",
            self.downloads_folder_edit.text(),
        )

        # Store folder if selected
        if folder:
            self.downloads_folder_edit.setText(folder)
            self.schedule_auto_save()

    # Browse persistent global library storage folder
    def browse_global_library_root(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select global library storage folder",
            self.global_library_root_edit.text(),
        )

        if folder:
            self.global_library_root_edit.setText(folder)
            self.schedule_auto_save()

    # Browse the versioned KiCad folder containing global library tables
    def browse_kicad_config_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select KiCad global configuration folder",
            self.kicad_config_dir_edit.text() or self.config.resolved_kicad_config_dir,
        )

        if folder:
            self.kicad_config_dir_edit.setText(folder)
            self.kicad_config_dir_edit.setModified(True)
            self.schedule_auto_save()

    def detect_kicad_config_dir(self) -> None:
        self.kicad_config_dir_edit.clear()
        self.auto_save_timer.stop()
        self.auto_save_config_from_fields()

    def keep_kicad_config_dir(self) -> None:
        self.kicad_config_dir_edit.setText(self.config.kicad_config_dir)
        self.kicad_config_dir_edit.setModified(True)
        self.auto_save_timer.stop()
        self.auto_save_config_from_fields()

    def load_kicad_config_dir(self, config: GuiConfig) -> None:
        path = config.resolved_kicad_config_dir
        self.kicad_config_dir_edit.setText(path)
        self.kicad_config_dir_edit.setModified(False)
        self.kicad_config_dir_edit.setCursorPosition(0)

        if config.kicad_config_dir_needs_confirmation:
            hint = "Previously saved folder. Choose Keep Folder or Auto-detect."
        elif config.kicad_config_dir:
            hint = "Manually selected. Click Auto-detect to use the newest KiCad version."
        elif path:
            hint = "Automatically detected. Use Browse to choose a different folder."
        else:
            hint = self.kicad_config_dir_edit.placeholderText()

        self.kicad_config_dir_edit.setToolTip(hint)

    # Keep global-only path controls quiet when the feature is disabled
    def update_global_fields_enabled(self, *args) -> None:
        enabled = self.import_to_global_checkbox.isChecked()
        self.kicad_config_confirmation.setVisible(
            enabled and self.config.kicad_config_dir_needs_confirmation
        )

        for widget in [
            self.global_library_root_edit,
            self.global_library_root_button,
            self.global_library_name_edit,
            self.kicad_config_dir_edit,
            self.kicad_config_dir_button,
            self.kicad_config_detect_button,
        ]:
            widget.setEnabled(enabled)

    # Build a config object from current field values
    def build_config_from_fields(self) -> GuiConfig:
        library_name = self.library_name_edit.text().strip()
        kicad_config_dir = self.kicad_config_dir_edit.text().strip()
        kicad_config_dir_edited = self.kicad_config_dir_edit.isModified()
        # A displayed automatic path is only saved as an override after editing or browsing.
        if not self.config.kicad_config_dir and not kicad_config_dir_edited:
            kicad_config_dir = ""

        return replace(
            self.config,
            project_root=self.project_root_edit.text().strip(),
            library_name=library_name,
            symbol_library_name=library_name,
            footprint_library_name=library_name,
            downloads_folder=self.downloads_folder_edit.text().strip(),
            import_to_global_library=self.import_to_global_checkbox.isChecked(),
            global_library_root=self.global_library_root_edit.text().strip(),
            global_library_name=self.global_library_name_edit.text().strip(),
            kicad_config_dir=kicad_config_dir,
            kicad_config_dir_needs_confirmation=(
                self.config.kicad_config_dir_needs_confirmation
                and not kicad_config_dir_edited
            ),
            create_backups=True,
            auto_import_enabled=self.auto_import_checkbox.isChecked(),
            start_with_windows=self.start_with_windows_checkbox.isChecked(),
        )

    # Commit config fields explicitly with log output (used by automation/tests)
    def save_config_from_fields(self) -> None:
        self.commit_config_from_fields(show_log=True)

    # Autosave config without noisy log messages
    def auto_save_config_from_fields(self) -> None:
        self.commit_config_from_fields(show_log=False)

    # Save current fields and notify the main window
    def commit_config_from_fields(self, show_log: bool = False) -> None:
        # Build config
        config = self.build_config_from_fields()

        # Reflect normalized values, such as safe library-name cleanup
        self.loading_config = True
        self.library_name_edit.setText(config.library_name)
        self.load_kicad_config_dir(config)
        self.loading_config = False

        # Validate config
        errors = validate_gui_config(config)

        # Log warnings or success
        if show_log:
            if errors:
                for error in errors:
                    self.logMessage.emit(f"Config warning: {error}")
            else:
                self.logMessage.emit("Configuration looks valid.")

        # Save config. A write failure (locked/read-only file, full disk) must not
        # escape a Qt slot: PyQt6 terminates the process on an unhandled exception.
        try:
            save_gui_config(config)
        except OSError as exc:
            self.logMessage.emit(f"Could not save configuration: {exc}")
            return

        # Store config
        self.config = config
        self.update_global_fields_enabled()

        # Emit config
        self.configSaved.emit(config, show_log)

        # Log message
        if show_log:
            self.logMessage.emit("Configuration saved.")
