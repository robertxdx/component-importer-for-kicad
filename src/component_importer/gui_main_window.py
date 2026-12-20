# Import Qt core classes
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtCore import QThread
from PyQt6.QtCore import QTimer

# Import widgets
from PyQt6.QtWidgets import QApplication
from PyQt6.QtWidgets import QMainWindow
from PyQt6.QtWidgets import QWidget
from PyQt6.QtWidgets import QVBoxLayout
from PyQt6.QtWidgets import QPushButton, QFrame, QHBoxLayout, QPlainTextEdit, QStackedWidget, QTabBar
from PyQt6.QtGui import QShortcut
from component_importer import gui_design as ui
from component_importer.gui_style import apply_theme, colors
from component_importer.gui_updates import UpdateButton
from PyQt6.QtWidgets import QSplitter
from PyQt6.QtWidgets import QSystemTrayIcon
from PyQt6.QtWidgets import QMenu
from PyQt6.QtWidgets import QStyle
from PyQt6.QtWidgets import QMessageBox
from PyQt6.QtWidgets import QLabel

# Import actions and icons
from PyQt6.QtGui import QAction
from PyQt6.QtGui import QIcon

# Import datetime for log timestamps
from datetime import datetime

# Import config helpers
from component_importer.gui_config_manager import load_gui_config
from component_importer.gui_config_manager import ConfigReadError
from component_importer.gui_config_manager import save_gui_config
from component_importer.gui_config_manager import infer_part_name_from_zip
from component_importer.gui_config_manager import RECOMMENDED_STABLE_ZIP_DELAY_SECONDS
from component_importer.gui_config_manager import validate_gui_config

# Import app path helpers
from component_importer.app_paths import APP_NAME
from component_importer.app_paths import runtime_icon_path

# Import library initializer
from component_importer.project_library_initializer import initialize_project_libraries
from component_importer.project_library_initializer import initialize_global_libraries

# Import tabs
from component_importer.gui_config_tab import ConfigTab
from component_importer.gui_search_tab import SearchTab
from component_importer.gui_import_tab import ImportTab
from component_importer.gui_how_to_use_tab import HowToUseTab
from component_importer.gui_symbol_style_tab import SymbolStyleTab

# Import worker classes
from component_importer.gui_import_worker import ImportComponentWorker

# Import folder watcher
from component_importer.gui_scan_watcher import ZipFolderWatcher

# Import startup helper
from component_importer.startup_manager import set_startup_enabled


# Main GUI window
class MainWindow(QMainWindow):
    # Create main window
    def __init__(self):
        # Initialize QMainWindow
        super().__init__()

        # Set title
        self.setWindowTitle(APP_NAME)

        # Set application icon
        self.app_icon = QIcon(str(runtime_icon_path()))
        self.setWindowIcon(self.app_icon)

        # Set size
        self.resize(1200, 800)

        # Load config
        try:
            self.config = load_gui_config()
        except ConfigReadError as exc:
            # Never continue with defaults after a read error: the next autosave
            # would overwrite the user's real settings with them.
            QMessageBox.critical(
                None,
                APP_NAME,
                f"{exc}\n\nClose the program that is locking the file (or fix its "
                "permissions) and start the app again.",
            )
            raise SystemExit(1) from exc
        apply_theme(self.config.dark_mode)

        # Worker state
        self.current_thread = None
        self.current_worker = None
        self.current_import_context = None
        self.import_busy = False
        self.import_queue = []
        self.active_popups = []
        self.closing_from_tray = False
        self.exit_pending = False

        # Build UI
        self.build_ui()

        # Build tray icon
        self.build_tray_icon()

        # Build folder watcher
        self.build_folder_watcher()
        self.refresh_theme_controls()

        # Start watcher if enabled
        self.restart_watcher()
        self.show_library_name()

        # Apply startup setting if enabled in config
        self.apply_startup_setting(show_log=False)

        # Prepare project libraries for the loaded config if possible
        self.prepare_project_libraries(show_log=False)

    # Build UI
    def build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("workspace")
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        masthead = QFrame()
        masthead.setObjectName("masthead")
        bar = QHBoxLayout(masthead)
        bar.setContentsMargins(22, 0, 18, 0)
        bar.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(self.app_icon.pixmap(34, 34))
        bar.addWidget(logo)
        bar.addWidget(ui.label("Component Importer", "brand"))
        bar.addSpacing(12)
        self.navigation = QTabBar()
        self.navigation.setDrawBase(False)
        self.navigation.setExpanding(False)
        self.navigation.setUsesScrollButtons(True)
        bar.addWidget(self.navigation, 1)
        self.theme_button = QPushButton()
        self.theme_button.setObjectName("theme")
        self.theme_button.setCheckable(True)
        self.theme_button.setChecked(self.config.dark_mode)
        self.theme_button.setFixedSize(36, 34)
        self.theme_button.setIconSize(QSize(20, 20))
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.toggled.connect(self.switch_theme)
        bar.addWidget(self.theme_button)
        layout.addWidget(masthead)

        self.tabs = QStackedWidget()
        self.config_tab = ConfigTab(self.config)
        self.symbol_style_tab = SymbolStyleTab(self.config)
        self.import_tab = ImportTab(self.config)
        self.search_tab = SearchTab(config=self.config)
        self.how_to_use_tab = HowToUseTab()
        for widget, title, glyph in (
            (self.config_tab, "Configuration", "settings"),
            (self.search_tab, "Search", "search"),
            (self.symbol_style_tab, "Symbol Style", "style"),
            (self.import_tab, "Manual Import", "archive"),
            (self.how_to_use_tab, "How to use", "book"),
        ):
            self.tabs.addWidget(widget)
            self.navigation.addTab(ui.icon(glyph, "#d5e8ff"), title)
        self.navigation.currentChanged.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self.navigation.setCurrentIndex)
        for key, step in (("Ctrl+Tab", 1), ("Ctrl+Shift+Tab", -1)):
            QShortcut(key, self, activated=lambda delta=step: self.tabs.setCurrentIndex(
                (self.tabs.currentIndex() + delta) % self.tabs.count()
            ))

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.tabs)
        self.log_output = QPlainTextEdit()
        self.log_output.setObjectName("log")
        self.log_output.setReadOnly(True)
        self.log_output.setMaximumBlockCount(3000)
        self.splitter.addWidget(self.log_output)
        self.splitter.setStretchFactor(0, 1)
        self.log_output.hide()
        layout.addWidget(self.splitter, 1)

        footer = QFrame()
        footer.setObjectName("footer")
        status = QHBoxLayout(footer)
        status.setContentsMargins(24, 6, 18, 6)
        status.setSpacing(18)
        self.watch_status = QLabel()
        status.addWidget(self.watch_status)
        self.status_message = ui.PathLabel()
        self.status_timer = QTimer(self)
        self.status_timer.setSingleShot(True)
        self.status_timer.timeout.connect(self.show_library_name)
        status.addWidget(self.status_message, 1)
        self.support_link_label = QLabel()
        self.support_link_label.setOpenExternalLinks(True)
        self.updates = UpdateButton()
        status.addWidget(self.updates)
        status.addWidget(self.support_link_label)
        self.log_button = ui.button("Activity log", "activity", "link")
        self.log_button.setCheckable(True)
        self.log_button.toggled.connect(self.update_log_visibility)
        status.addWidget(self.log_button)
        layout.addWidget(footer)

        # Connect tab signals
        self.config_tab.configSaved.connect(self.on_config_saved)
        self.config_tab.logMessage.connect(self.log)
        self.symbol_style_tab.configSaved.connect(self.on_config_saved)
        self.symbol_style_tab.logMessage.connect(self.log)
        self.import_tab.logMessage.connect(self.log)
        self.import_tab.importRequested.connect(self.start_import)
        self.search_tab.logMessage.connect(self.log)
        self.search_tab.importRequested.connect(self.import_search_download)
        self.current_tab_index = self.tabs.currentIndex()
        self.tabs.currentChanged.connect(self.on_current_tab_changed)

    def switch_theme(self, dark: bool) -> None:
        # Keep pending form edits, current results, and the folder watcher in place.
        self.config.dark_mode = dark
        self.config_tab.config.dark_mode = dark
        self.symbol_style_tab.config.dark_mode = dark
        apply_theme(dark)
        self.refresh_theme_controls()
        self.update_watch_status()
        try:
            save_gui_config(self.config)
        except OSError as error:
            self.log(f"Theme save error: {error}")

    def refresh_theme_controls(self) -> None:
        dark = self.config.dark_mode
        theme = colors(dark)
        target = "light" if dark else "dark"
        self.theme_button.setIcon(ui.icon("sun", "#ffda84") if dark else ui.icon("moon", "#e0edff"))
        self.theme_button.setToolTip(f"Switch to {target} mode")
        self.theme_button.setAccessibleName("Dark mode")
        for button in self.findChildren(QPushButton):
            if glyph := button.property("glyph"):
                button.setIcon(ui.icon(glyph, theme["accent"], gap=3))
        self.support_link_label.setText(
            '<a href="https://buymeacoffee.com/rtrtechlabs">'
            f'<span style="color:{theme["muted"]}; text-decoration:none">Buy me a coffee</span></a>'
        )
        self.how_to_use_tab.apply_theme(theme)

    # Handle tab changes and commit pending config edits before leaving config
    def on_current_tab_changed(self, index: int) -> None:
        previous_widget = self.tabs.widget(self.current_tab_index)

        if previous_widget == self.config_tab:
            self.sync_pending_config_from_fields(show_log=False)
        elif previous_widget == self.symbol_style_tab:
            self.sync_pending_symbol_style_from_fields(show_log=False)

        self.current_tab_index = index
        if self.tabs.currentWidget() == self.search_tab:
            self.search_tab.query_edit.setFocus()

    def update_log_visibility(self, visible: bool) -> None:
        self.log_output.setVisible(visible)
        if visible:
            height = self.splitter.height()
            self.splitter.setSizes([max(0, height - 160), 160])

    def show_library_name(self) -> None:
        self.status_timer.stop()
        self.status_message.set_value(f"Project library   ·   {self.config.library_name}")

    def update_watch_status(self) -> None:
        theme = colors(self.config.dark_mode)
        if self.watcher.is_active():
            color, status = theme["success"], "Auto-import on"
        elif self.config.auto_import_enabled:
            color, status = theme["warning"], "Watch folder unavailable"
        else:
            color, status = theme["muted"], "Auto-import off"
        self.watch_status.setText(f'<b style="color:{color}">● &nbsp;{status}</b>')
        self.watch_status.setToolTip(self.config.downloads_folder)

    # Build tray icon
    def build_tray_icon(self) -> None:
        self.tray_icon = None

        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        # Create tray icon
        self.tray_icon = QSystemTrayIcon(self.app_icon, self)

        # Create menu
        menu = QMenu()

        # Show action
        show_action = QAction("Show", self)
        show_action.triggered.connect(self.show_from_tray)

        # Exit action
        exit_action = QAction("Exit", self)
        exit_action.triggered.connect(self.exit_app)

        # Add actions
        menu.addAction(show_action)
        menu.addAction(exit_action)

        # Set menu
        self.tray_icon.setContextMenu(menu)

        # Connect activation
        self.tray_icon.activated.connect(self.on_tray_activated)

        # Show tray icon
        self.tray_icon.show()

    # Build folder watcher
    def build_folder_watcher(self) -> None:
        # Create watcher
        self.watcher = ZipFolderWatcher(self)

        # Connect watcher
        self.watcher.zipDetected.connect(self.on_zip_detected)
        self.watcher.message.connect(self.log)
        self.watcher.file_watcher.directoryChanged.connect(self.update_watch_status)

    # Restart watcher based on config
    def restart_watcher(self, show_disabled_log: bool = False) -> None:
        # Stop old watcher
        self.watcher.stop()

        # Start only if enabled
        if not self.config.auto_import_enabled:
            self.update_watch_status()
            if show_disabled_log:
                self.log("Auto import watcher is disabled.")

            return

        # Start watcher
        self.watcher.start(
            folder=self.config.downloads_folder,
            stable_delay_seconds=RECOMMENDED_STABLE_ZIP_DELAY_SECONDS,
        )

        self.update_watch_status()

    # Handle saved config
    def on_config_saved(self, config, show_log: bool = False) -> None:
        # Store old config so watcher restarts only when watcher settings changed
        old_config = self.config

        # Store config
        self.config = config

        # Save config
        try:
            save_gui_config(config)
        except Exception as error:
            self.log(f"Configuration save error: {error}")

        # Ensure libraries are created and registered as soon as config is valid
        self.prepare_project_libraries(show_log=show_log)

        # Apply startup preference
        self.apply_startup_setting(show_log=show_log)

        # Update tabs
        self.config_tab.update_config(config)
        self.symbol_style_tab.update_config(config)
        self.import_tab.update_config(config)
        self.search_tab.update_config(config)
        if not self.status_timer.isActive() or old_config.library_name != config.library_name:
            self.show_library_name()

        # Restart watcher only when relevant settings changed
        if self.watcher_settings_changed(old_config, config):
            user_turned_auto_import_off = (
                old_config.auto_import_enabled
                and not config.auto_import_enabled
            )
            self.restart_watcher(
                show_disabled_log=user_turned_auto_import_off,
            )

    # Apply the startup-on-login setting
    def apply_startup_setting(self, show_log: bool = False) -> None:
        try:
            set_startup_enabled(self.config.start_with_windows)
        except Exception as error:
            if show_log:
                self.log(f"Startup setting error: {error}")

    # Check whether a config change affects the ZIP watcher
    def watcher_settings_changed(self, old_config, new_config) -> bool:
        return (
            old_config.downloads_folder != new_config.downloads_folder
            or old_config.auto_import_enabled != new_config.auto_import_enabled
        )

    # Create/register configured project libraries early
    def prepare_project_libraries(self, show_log: bool = False) -> bool:
        # Only initialize when the config is valid enough to touch the project
        errors = validate_gui_config(self.config)

        if errors:
            return False

        try:
            result = initialize_project_libraries(
                project_root=self.config.project_root,
                library_name=self.config.library_name,
                symbol_library_name=self.config.library_name,
                footprint_library_name=self.config.library_name,
            )

            global_result = None

            if self.config.import_to_global_library:
                global_result = initialize_global_libraries(
                    global_library_root=self.config.global_library_root,
                    kicad_config_dir=self.config.resolved_kicad_config_dir,
                    library_name=self.config.global_library_name,
                )
        except Exception as error:
            if show_log:
                self.log(f"Library setup error: {error}")

            return False

        if show_log:
            table_update = result.get("table_update", {})
            footprint_updated = table_update.get("footprint_table_updated", False)
            symbol_updated = bool(table_update.get("symbol_tables_updated", []))

            if footprint_updated or symbol_updated:
                self.log("Project libraries registered.")
            else:
                self.log("Project libraries ready.")

            if global_result is not None:
                global_table_update = global_result.get("table_update", {})
                global_changed = (
                    global_table_update.get("footprint_table_updated", False)
                    or bool(global_table_update.get("symbol_tables_updated", []))
                )
                self.log(
                    "Global libraries registered."
                    if global_changed
                    else "Global libraries ready."
                )

        return True

    # Save current configuration fields without logging
    def save_current_config_silently(self) -> None:
        # Use the normal config path so field edits update libraries,
        # watchers, and startup settings before the app goes to tray or exits.
        self.sync_pending_config_from_fields(show_log=False)
        self.sync_pending_symbol_style_from_fields(show_log=False)

    # Commit pending config field edits and apply side effects if anything changed
    def sync_pending_config_from_fields(
        self, show_log: bool = False, *, refresh_automatic_kicad: bool = False
    ) -> None:
        if not hasattr(self, "config_tab"):
            return

        # Stop any pending autosave and use the latest text field values now
        if hasattr(self.config_tab, "auto_save_timer"):
            self.config_tab.auto_save_timer.stop()

        config = self.config_tab.build_config_from_fields()

        if config == self.config:
            if (
                refresh_automatic_kicad
                and config.import_to_global_library
                and not config.kicad_config_dir
            ):
                # The fresh config resolves the folder once for validation and import.
                self.config = config
            self.config_tab.update_config(self.config)
            return

        # Reuse the normal save handler so libraries/watchers/startup all update
        self.on_config_saved(config, show_log=show_log)

    # Commit pending symbol style edits and apply side effects if anything changed
    def sync_pending_symbol_style_from_fields(self, show_log: bool = False) -> None:
        if not hasattr(self, "symbol_style_tab"):
            return

        if hasattr(self.symbol_style_tab, "auto_save_timer"):
            self.symbol_style_tab.auto_save_timer.stop()

        config = self.symbol_style_tab.build_config_from_fields()

        self.symbol_style_tab.config = config
        self.symbol_style_tab.load_config_to_fields()

        if config == self.config:
            return

        self.on_config_saved(config, show_log=show_log)

    # Handle detected ZIP
    def on_zip_detected(self, zip_path: str) -> None:
        # Infer part name
        part_name = infer_part_name_from_zip(zip_path)

        # Log detection
        self.log(f"Auto import detected: {part_name}")

        # Start import
        self.start_import(zip_path, part_name, auto_import=True)

    # Import a component ZIP downloaded from the Search tab straight away
    def import_search_download(self, zip_path: str) -> None:
        # The folder watcher must not hand the same ZIP to the importer twice
        self.watcher.mark_known(zip_path)
        part_name = infer_part_name_from_zip(zip_path)
        self.log(f"Importing {part_name} from Search")
        self.start_import(zip_path, part_name, auto_import=False)

    # Validate config before operations
    def check_config_before_operation(self) -> bool:
        # Make field edits active even if the autosave timer has not fired yet
        self.sync_pending_config_from_fields(
            show_log=False, refresh_automatic_kicad=True
        )

        # Validate config
        errors = validate_gui_config(self.config)

        # Log errors
        for error in errors:
            self.log(f"Config error: {error}")

        # Return True if no errors
        return not errors

    # Start component import
    def start_import(self, zip_path: str, part_name: str, auto_import: bool = False) -> bool:
        if self.import_busy:
            self.import_queue.append((zip_path, part_name, auto_import))
            self.log(f"Import busy. Queued: {part_name}")
            return True

        # Check config
        if not self.check_config_before_operation():
            return False

        # Make sure libraries are present before importing files into them
        if not self.prepare_project_libraries(show_log=True):
            return False

        # Mark busy
        self.import_busy = True

        # Log
        self.log(f"Import started: {part_name}")

        # Create thread and worker. The thread is intentionally parentless: a
        # QThread parented to this window is destroyed with it, which aborts the
        # process if the thread is still running (see exit_app / on_thread_finished).
        thread = QThread()
        worker = ImportComponentWorker(zip_path, part_name, self.config)

        # Move worker to thread
        worker.moveToThread(thread)

        # Connect thread start
        thread.started.connect(worker.run)

        # Connect worker signals
        worker.finished.connect(self.on_import_finished)
        worker.failed.connect(self.on_worker_failed)

        # Cleanup
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self.on_import_thread_finished)

        # Store references
        self.current_thread = thread
        self.current_worker = worker
        library_label, library_word = self.get_import_library_label()
        self.current_import_context = {
            "auto_import": auto_import,
            "part_name": part_name,
            "zip_path": zip_path,
            "library_label": library_label,
            "library_word": library_word,
        }

        # Start thread
        thread.start()
        return True

    # Handle the import thread actually finishing its event loop
    def on_import_thread_finished(self) -> None:
        self.current_thread = None
        self.current_worker = None

        # Quit was requested while an import was running: leave once it is done
        if self.exit_pending:
            self.finish_exit()

    # Handle import finished
    def on_import_finished(self, result, validation, output: str) -> None:
        # Log output
        self.log(output)

        # Store and clear context for this completed import
        import_context = self.current_import_context or {}
        self.current_import_context = None

        # Mark not busy
        self.import_busy = False

        global_result = result.get("global_import", {})
        imported_anywhere = (
            not result.get("skipped_existing", False)
            or (
                bool(global_result)
                and not global_result.get("skipped_existing", False)
            )
        )

        # Show a success popup when either destination received the component.
        if validation.get("passed", False) and imported_anywhere:
            component_name = self.get_imported_component_name(
                result=result,
                fallback=import_context.get("part_name", "Component"),
            )
            self.show_import_success_popup(
                component_name=component_name,
                library_label=import_context.get("library_label", "configured"),
                library_word=import_context.get("library_word", "library"),
            )

        # Process queue if any
        self.process_next_import_queue_item()

    # Process next queued import
    def process_next_import_queue_item(self) -> None:
        # Return if no queued imports
        if not self.import_queue:
            return

        # Do not start new work when the user asked to exit
        if self.exit_pending:
            return

        # Delay slightly so thread cleanup completes
        QTimer.singleShot(300, self.run_next_queued_import)

    # Start the next queued import without dropping it when it cannot start
    def run_next_queued_import(self) -> None:
        if not self.import_queue or self.import_busy or self.exit_pending:
            return

        zip_path, part_name, auto_import = self.import_queue[0]

        # Keep the item at the head of the queue until it actually starts, so a
        # failed config check does not silently discard it
        started = self.start_import(zip_path, part_name, auto_import)

        if started:
            self.import_queue.pop(0)

    # Handle worker failure
    def on_worker_failed(self, error_text: str) -> None:
        # Log a concise user-facing error
        self.log(f"Error: {error_text}")

        # Let the watcher re-detect this file once it changes on disk
        import_context = self.current_import_context or {}

        if import_context.get("auto_import") and import_context.get("zip_path"):
            self.watcher.mark_failed(import_context.get("zip_path"))

        # Clear context for failed import
        self.current_import_context = None

        # Mark not busy
        self.import_busy = False

        # Process queued import if needed
        self.process_next_import_queue_item()

    # Get a readable library label for import messages
    def get_import_library_label(self) -> tuple[str, str]:
        # The GUI uses one shared library name for symbols and footprints
        library_name = self.config.library_name.strip()

        # Fallback for incomplete configuration
        if not library_name:
            return "configured", "library"

        if self.config.import_to_global_library:
            global_name = self.config.global_library_name.strip()
            return (
                f"{library_name} project and {global_name} global",
                "libraries",
            )

        return library_name, "library"

    # Get the most accurate imported component name from the import result
    def get_imported_component_name(self, result: dict, fallback: str) -> str:
        # Prefer the symbol name that was linked to a footprint
        for link_result in result.get("symbol_footprint_link", []):
            symbol_name = link_result.get("symbol_name")
            if symbol_name:
                return symbol_name

        # Fall back to merged symbol names
        for merge_result in result.get("merged_symbols", []):
            merged_symbol_names = merge_result.get("merged_symbol_names", [])
            if merged_symbol_names:
                return merged_symbol_names[0]

        # Last fallback is the inferred part name
        return fallback

    # Show non-blocking popup after successful import
    def show_import_success_popup(
        self,
        component_name: str,
        library_label: str,
        library_word: str,
    ) -> None:
        # Build message requested for import completion
        message = (
            f"{component_name} has been successfully imported "
            f"to {library_label} {library_word}."
        )

        # Use a standalone popup if the main window is hidden to tray
        app_is_hidden_to_tray = not self.isVisible()
        parent = None if app_is_hidden_to_tray else self
        popup = QMessageBox(parent)
        popup.setWindowTitle("Component imported")
        popup.setWindowIcon(self.app_icon)
        popup.setIcon(QMessageBox.Icon.Information)
        popup.setText(message)
        popup.setStandardButtons(QMessageBox.StandardButton.Ok)
        popup.setModal(False)
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        # When the app is hidden to tray, show only the popup and bring it forward
        if app_is_hidden_to_tray:
            popup.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        # Keep popup alive until the user closes it
        self.active_popups.append(popup)

        def remove_popup(_result=None) -> None:
            if popup in self.active_popups:
                self.active_popups.remove(popup)

        popup.finished.connect(remove_popup)
        popup.show()
        popup.raise_()
        popup.activateWindow()
        QApplication.alert(popup, 0)

    # Log message
    def log(self, message: str) -> None:
        # Build timestamp
        timestamp = datetime.now().strftime("%H:%M:%S")

        # Append each line with timestamp
        for line in str(message).splitlines():
            self.log_output.appendPlainText(f"[{timestamp}] {line}")
        self.status_message.set_value(" ".join(str(message).splitlines()))
        self.status_timer.start(7000)
        if any(word in str(message).lower() for word in ("error:", "failed", "does not exist", "config warning:")):
            self.log_button.setChecked(True)

    # Handle minimize event
    def changeEvent(self, event) -> None:
        # Call parent implementation
        super().changeEvent(event)

        # Hide to tray when minimized
        if event.type().name == "WindowStateChange":
            if self.isMinimized():
                QTimer.singleShot(0, self.hide_to_tray)

    # Return True when the current platform can keep the app in the tray
    def can_hide_to_tray(self) -> bool:
        tray_icon = getattr(self, "tray_icon", None)
        return tray_icon is not None and tray_icon.isVisible()

    # Hide window to tray
    def hide_to_tray(self, show_message: bool = True) -> None:
        if not self.can_hide_to_tray():
            return

        # Hide window
        self.hide()

        if show_message:
            # Show tray message
            self.tray_icon.showMessage(
                APP_NAME,
                "The app is still running in the background. "
                "Right-click the tray icon and choose Exit to close it.",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )

    # Show window from tray
    def show_from_tray(self) -> None:
        # Show normal window
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.updates.show_pending()

    # Handle tray activation
    def on_tray_activated(self, reason) -> None:
        # Show on double click
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_from_tray()

    # Exit app
    def exit_app(self) -> None:
        # Allow the close event to finish when exit is requested from the tray
        self.closing_from_tray = True

        # Never destroy a running import thread: wait for it to finish first
        if self.current_thread is not None and self.current_thread.isRunning():
            if not self.exit_pending:
                self.exit_pending = True
                self.log("Finishing the current import before exiting...")
                self.hide_to_tray(show_message=False)
            return

        self.finish_exit()

    # Complete the quit sequence once no import is running
    def finish_exit(self) -> None:
        # Persist latest config values before quitting
        self.save_current_config_silently()

        # Stop watcher
        self.watcher.stop()

        # Hide tray icon
        tray_icon = getattr(self, "tray_icon", None)

        if tray_icon is not None:
            tray_icon.hide()

        # Quit app
        instance = QApplication.instance()

        if instance is not None:
            instance.quit()

    # Close event
    def closeEvent(self, event) -> None:
        # Tray menu exit is the explicit way to close the app
        if self.closing_from_tray:
            event.accept()
            return

        # If the platform has no tray, close normally so the app is not trapped
        if not self.can_hide_to_tray():
            self.exit_app()
            event.accept()
            return

        # X button hides to tray so automatic import can keep running
        self.save_current_config_silently()
        self.hide_to_tray()

        # Keep the application running
        event.ignore()
