import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PyQt6.QtWidgets import QApplication, QPushButton, QTextBrowser

from component_importer.gui_config_manager import GuiConfig, load_gui_config, save_gui_config
from component_importer.gui_main_window import MainWindow
from component_importer.gui_style import build_app_stylesheet


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        config = GuiConfig(downloads_folder=temp.name, auto_import_enabled=False)
        for context in (
            patch("component_importer.gui_main_window.load_gui_config", return_value=config),
            patch("component_importer.gui_main_window.save_gui_config"),
            patch.object(MainWindow, "prepare_project_libraries"),
            patch.object(MainWindow, "apply_startup_setting"),
            patch.object(MainWindow, "build_tray_icon"),
        ):
            context.start()
            self.addCleanup(context.stop)
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.hide)
        self.window.show()
        self.app.processEvents()

    def test_theme_persists_without_restarting_watcher_or_overwriting_edits(self):
        config_file = self.folder / "settings.json"
        window = self.window
        self.assertFalse(window.theme_button.isChecked())
        window.config_tab.library_name_edit.setText("BoardParts")
        with (
            patch("component_importer.gui_main_window.save_gui_config",
                  side_effect=lambda config: save_gui_config(config, config_file)),
            patch.object(window, "restart_watcher") as restart,
        ):
            window.theme_button.click()
            self.assertEqual(self.app.styleSheet(), build_app_stylesheet(True))
            self.assertEqual(window.config_tab.library_name_edit.text(), "BoardParts")
            window.tabs.setCurrentWidget(window.symbol_style_tab)
            self.assertTrue(window.symbol_style_tab.build_config_from_fields().dark_mode)
            restored = load_gui_config(config_file)
            self.assertTrue(restored.dark_mode)
            self.assertEqual(restored.library_name, "BoardParts")
            restart.assert_not_called()
            with patch("component_importer.gui_main_window.load_gui_config", return_value=restored):
                reopened = MainWindow()
                self.addCleanup(reopened.deleteLater)
                self.assertTrue(reopened.theme_button.isChecked())
                reopened.theme_button.click()
                self.assertFalse(load_gui_config(config_file).dark_mode)
                self.assertEqual(self.app.styleSheet(), build_app_stylesheet(False))

    def test_tabs_run_configuration_search_then_the_rest(self):
        window = self.window
        titles = [window.navigation.tabText(index) for index in range(window.navigation.count())]
        self.assertEqual(titles, ["Configuration", "Search", "Symbol Style",
                                  "Manual Import", "How to use"])
        widgets = [window.tabs.widget(index) for index in range(window.tabs.count())]
        self.assertEqual(widgets, [window.config_tab, window.search_tab,
                                   window.symbol_style_tab, window.import_tab,
                                   window.how_to_use_tab])

    def test_navigation_and_log_stay_in_sync(self):
        window = self.window
        self.assertFalse(window.log_output.isVisible())
        window.config_tab.library_name_edit.setText("BoardParts")
        window.navigation.setCurrentIndex(window.tabs.indexOf(window.search_tab))
        self.assertIs(window.tabs.currentWidget(), window.search_tab)
        self.assertEqual(window.config.library_name, "BoardParts")
        window.log_button.click()
        window.tabs.setCurrentWidget(window.import_tab)
        self.assertEqual(window.navigation.currentIndex(), window.tabs.currentIndex())
        self.assertTrue(window.log_output.isVisible())
        window.log_button.click()
        window.log("Config warning: <missing project>")
        self.assertTrue(window.log_output.isVisible())
        self.assertIn("<missing project>", window.log_output.toPlainText())

    def test_download_list_shows_filename_and_selects_full_path(self):
        tab = self.window.import_tab
        self.window.tabs.setCurrentWidget(tab)
        self.assertTrue(tab.empty_state.isVisible())
        archive = self.folder / "example.zip"
        archive.touch()
        tab.refresh_downloads()
        self.assertFalse(tab.empty_state.isVisible())
        self.assertEqual(tab.downloads_list.item(0).text(), archive.name)
        tab.downloads_list.setCurrentRow(0)
        self.assertEqual(tab.zip_path_edit.text(), str(archive))

    def test_help_topic_scrolls_to_section(self):
        help_tab = self.window.how_to_use_tab
        self.window.tabs.setCurrentWidget(help_tab)
        self.app.processEvents()
        browser = help_tab.findChild(QTextBrowser)
        link = next(b for b in help_tab.findChildren(QPushButton) if b.text() == "Global libraries")
        link.click()
        self.assertGreater(browser.verticalScrollBar().value(), 0)
