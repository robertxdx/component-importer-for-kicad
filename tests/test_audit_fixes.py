"""Regression tests for the audited bugs (backups, library writes, 3D paths,
ZIP scanning, CLI config handling, watcher and config robustness)."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
import unittest
from zipfile import ZipFile

from component_importer.backup_helper import backup_file_if_exists
from component_importer.cad_zip_importer import import_cad_zip
from component_importer.easyeda_download import _publish
from component_importer.file_io import read_text_preserve, write_text_atomic
from component_importer.footprint_3d_fixer import (
    find_3d_models_in_footprint,
    find_best_matching_model,
    replace_3d_model_paths,
)
from component_importer.import_validator import validate_imported_part
from component_importer.symbol_library_manager import merge_symbol_library_content_into_target
from component_importer.zip_scanner import scan_cad_zip


SYMBOL_TEMPLATE = """(kicad_symbol_lib
  (version 20231120)
  (generator "test")
  (symbol "{name}"
    (property "Reference" "U" (at 0 2.54 0) (effects (font (size 1.27 1.27))))
    (property "Value" "{name}" (at 0 0 0) (effects (font (size 1.27 1.27)))))
)
"""

FOOTPRINT_TEMPLATE = """(footprint "{name}"
  (version 20240108)
  (generator "test")
  (model "old.step"
    (offset (xyz 0 0 0))
    (scale (xyz 1 1 1))
    (rotate (xyz 0 0 0)))
)
"""


class TempFolderTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()


class BackupTests(TempFolderTest):
    def test_same_timestamp_backups_never_overwrite_the_original(self):
        target = self.root / "libraries" / "Lib.kicad_sym"
        target.parent.mkdir(parents=True)
        target.write_text("original", encoding="utf-8")

        first = backup_file_if_exists(self.root, target, "2026-01-01_00-00-00")
        target.write_text("modified", encoding="utf-8")
        second = backup_file_if_exists(self.root, target, "2026-01-01_00-00-00")

        self.assertNotEqual(first, second)
        self.assertEqual(Path(first).read_text(encoding="utf-8"), "original")
        self.assertEqual(Path(second).read_text(encoding="utf-8"), "modified")


class SymbolLibraryMergeTests(TempFolderTest):
    def test_non_utf8_bytes_in_existing_library_survive_a_merge(self):
        library = self.root / "Lib.kicad_sym"
        library.write_bytes(
            '(kicad_symbol_lib\n  (symbol "USER"\n    (property "Value" "CAF\u00e9" (at 0 0 0))))\n'.encode("latin-1")
        )

        merge_symbol_library_content_into_target(library, SYMBOL_TEMPLATE.format(name="NEW"))

        self.assertIn("CAF\u00e9".encode("latin-1"), library.read_bytes())

    def test_replace_disabled_does_not_duplicate_an_existing_symbol(self):
        library = self.root / "Lib.kicad_sym"
        library.write_text(SYMBOL_TEMPLATE.format(name="TEST_PART"), encoding="utf-8")

        result = merge_symbol_library_content_into_target(
            library,
            SYMBOL_TEMPLATE.format(name="TEST_PART"),
            replace_existing_symbols=False,
        )

        content = library.read_text(encoding="utf-8")
        self.assertEqual(content.count('(symbol "TEST_PART"'), 1)
        self.assertEqual(result["merged_symbol_names"], [])

    def test_truncated_library_is_rejected_instead_of_corrupted(self):
        library = self.root / "Lib.kicad_sym"
        library.write_text(
            '(kicad_symbol_lib\n  (symbol "USER"\n    (property "Value" "X" (at 0 0 0)))\n',
            encoding="utf-8",
        )

        with self.assertRaises(ValueError):
            merge_symbol_library_content_into_target(library, SYMBOL_TEMPLATE.format(name="NEW"))

    def test_file_io_round_trips_bytes_and_replaces_atomically(self):
        path = self.root / "lib.kicad_sym"
        path.write_bytes(b"(kicad_symbol_lib\n  (symbol \"A\" (property \"V\" \"CAF\xe9\")))\n")

        content = read_text_preserve(path)
        write_text_atomic(path, content + "\n")

        self.assertIn(b"CAF\xe9", path.read_bytes())
        self.assertEqual([p.name for p in self.root.iterdir()], ["lib.kicad_sym"])


class ModelPathTests(TempFolderTest):
    def test_quoted_model_path_with_spaces_is_rewritten_cleanly(self):
        footprint = self.root / "FP.kicad_mod"
        footprint.write_text(
            '(footprint "FP"\n  (model "C:/Program Files/models/old.step")\n)\n', encoding="utf-8"
        )

        replace_3d_model_paths(footprint, "new.step")

        content = footprint.read_text(encoding="utf-8")
        self.assertIn('(model "${KIPRJMOD}/libraries/3dmodels/new.step")', content)
        self.assertNotIn("Files/models/old.step", content)
        self.assertEqual(find_3d_models_in_footprint(footprint), ["${KIPRJMOD}/libraries/3dmodels/new.step"])

    def test_windows_backslash_prefix_does_not_raise(self):
        footprint = self.root / "FP.kicad_mod"
        footprint.write_text('(footprint "FP"\n  (model "old.step")\n)\n', encoding="utf-8")

        replace_3d_model_paths(footprint, "new.step", model_path_prefix=r"C:\Users\me\3dmodels")

        content = footprint.read_text(encoding="utf-8")
        self.assertIn('(model "C:/Users/me/3dmodels/new.step")', content)

    def test_multiple_model_blocks_are_paired_by_format_without_duplicates(self):
        footprint = self.root / "FP.kicad_mod"
        footprint.write_text(
            '(footprint "FP"\n  (model "a.wrl")\n  (model "a.step")\n  (model "b.step")\n)\n',
            encoding="utf-8",
        )

        replace_3d_model_paths(
            footprint,
            "new.step",
            available_models=["new.wrl", "new.step"],
        )

        content = footprint.read_text(encoding="utf-8")
        self.assertEqual(content.count("(model "), 2)
        self.assertIn("new.wrl", content)
        self.assertIn("new.step", content)

    def test_unrelated_model_is_not_attached_when_candidates_are_ambiguous(self):
        footprint = self.root / "ABC.kicad_mod"
        footprint.write_text('(footprint "ABC"\n  (model "old.step")\n)\n', encoding="utf-8")
        unrelated = self.root / "ZZZ.step"
        unrelated.write_text("step", encoding="utf-8")

        self.assertIsNone(
            find_best_matching_model(footprint, [unrelated], minimum_score=20)
        )


class ZipScannerTests(TempFolderTest):
    def write_zip(self, name, entries):
        path = self.root / name
        with ZipFile(path, "w") as archive:
            for entry_name, content in entries.items():
                archive.writestr(entry_name, content)
        return path

    def test_macos_resource_forks_and_hidden_files_are_ignored(self):
        zip_path = self.write_zip(
            "mac.zip",
            {
                "TEST_PART.kicad_sym": SYMBOL_TEMPLATE.format(name="TEST_PART"),
                "TEST_FP.kicad_mod": FOOTPRINT_TEMPLATE.format(name="TEST_FP"),
                "__MACOSX/._TEST_FP.kicad_mod": "\x00\x05binary",
                "__MACOSX/._TEST_PART.kicad_sym": "\x00\x05binary",
                ".DS_Store": "junk",
            },
        )

        assets = scan_cad_zip(zip_path)

        self.assertEqual(sorted(asset.original_path.name for asset in assets), ["TEST_FP.kicad_mod", "TEST_PART.kicad_sym"])

    def test_parent_traversal_entries_are_still_rejected(self):
        zip_path = self.write_zip("evil.zip", {"../BROKEN.kicad_sym": SYMBOL_TEMPLATE.format(name="X")})

        with self.assertRaises(ValueError):
            scan_cad_zip(zip_path)


class WildcardValidationTests(TempFolderTest):
    def test_wildcard_filter_mode_validates_a_correct_import(self):
        zip_path = self.root / "part.zip"
        with ZipFile(zip_path, "w") as archive:
            archive.writestr("TEST_PART.kicad_sym", SYMBOL_TEMPLATE.format(name="TEST_PART"))
            archive.writestr("TEST_FP.kicad_mod", FOOTPRINT_TEMPLATE.format(name="TEST_FP"))
            archive.writestr("TEST_FP.step", "STEP")
        project = self.root / "project"
        project.mkdir()

        result = import_cad_zip(
            zip_path=zip_path,
            project_root=project,
            library_name="Lib",
            part_name="TEST_PART",
            footprint_filter_mode="wildcard",
        )
        validation = validate_imported_part(project, result, "Lib")

        self.assertTrue(validation.get("passed"), validation.get("checks"))


class ConfigRobustnessTests(TempFolderTest):
    def test_read_failure_raises_instead_of_returning_defaults(self):
        from component_importer.gui_config_manager import ConfigReadError, load_gui_config, save_gui_config

        config_path = self.root / "gui_config.json"
        save_gui_config(__import__("component_importer.gui_config_manager", fromlist=["GuiConfig"]).GuiConfig(), config_path)

        with patch.object(Path, "read_text", side_effect=PermissionError("locked")):
            with self.assertRaises(ConfigReadError):
                load_gui_config(config_path)

    def test_wrong_json_types_fall_back_to_defaults(self):
        from component_importer.gui_config_manager import config_from_dict

        config = config_from_dict({"downloads_folder": 123, "project_root": {"a": 1}, "dark_mode": "yes"})

        self.assertIsInstance(config.downloads_folder, str)
        self.assertIsInstance(config.project_root, str)
        self.assertIsInstance(config.dark_mode, bool)

    def test_damaged_config_keeps_a_copy_before_defaulting(self):
        from component_importer.gui_config_manager import load_gui_config, save_gui_config

        config_path = self.root / "gui_config.json"
        config_path.write_text("{not json", encoding="utf-8")

        load_gui_config(config_path)

        self.assertEqual((self.root / "gui_config.json.damaged").read_text(encoding="utf-8"), "{not json")


class CliRobustnessTests(TempFolderTest):
    def test_percent_in_library_name_round_trips(self):
        from component_importer import cli

        config_path = self.root / ".kicad-importer"
        cli.write_config(config_path, "100%SMD", "/data/50%off")

        config = cli.read_config(config_path)
        self.assertEqual(config["library"], "100%SMD")
        self.assertEqual(config["downloads"], "/data/50%off")

    def test_malformed_config_raises_config_error(self):
        from component_importer import cli

        config_path = self.root / ".kicad-importer"
        config_path.write_text("library=MyLib\n", encoding="utf-8")

        with self.assertRaises(cli.ConfigError):
            cli.read_config(config_path)

    def test_missing_explicit_path_is_not_replaced_by_another_file(self):
        from component_importer import cli

        (self.root / "part.zip").write_bytes(b"PK")

        self.assertIsNone(cli.resolve_explicit_file("nope/part.zip", self.root, [self.root]))
        self.assertIsNone(cli.resolve_explicit_file(str(self.root / "nope" / "part.zip"), self.root, [self.root]))
        self.assertEqual(cli.resolve_explicit_file("part.zip", self.root, [self.root]), self.root / "part.zip")

    def test_init_in_nested_project_configures_the_inner_project(self):
        from component_importer import cli

        outer = self.root / "repo"
        inner = outer / "sub"
        inner.mkdir(parents=True)
        (outer / "repo.kicad_pro").write_text("{}", encoding="utf-8")
        (inner / "sub.kicad_pro").write_text("{}", encoding="utf-8")
        (outer / cli.CONFIG_FILENAME).write_text(
            f"[{cli.CONFIG_SECTION}]\nlibrary = OuterLib\n", encoding="utf-8"
        )

        old_cwd = os.getcwd()
        os.chdir(inner)
        try:
            code = cli.main(["init", "--library", "InnerLib"])
        finally:
            os.chdir(old_cwd)

        self.assertEqual(code, 0)
        self.assertTrue((inner / cli.CONFIG_FILENAME).is_file())
        self.assertEqual(cli.read_config(outer / cli.CONFIG_FILENAME)["library"], "OuterLib")


class WatcherTests(TempFolderTest):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_queued_directory_event_does_not_rearm_a_stopped_watcher(self):
        from component_importer.gui_scan_watcher import ZipFolderWatcher

        watcher = ZipFolderWatcher()
        watcher.start(str(self.root))
        watcher.stop()

        watcher.on_directory_changed(str(self.root))

        self.assertFalse(watcher.is_active())
        self.assertEqual(watcher.file_watcher.directories(), [])

    def test_incomplete_archive_is_not_emitted(self):
        from component_importer.gui_scan_watcher import ZipFolderWatcher
        import time

        (self.root / "partial.zip").write_bytes(b"PK\x03\x04truncated")
        watcher = ZipFolderWatcher()
        detected = []
        watcher.zipDetected.connect(detected.append)
        watcher.start(str(self.root), stable_delay_seconds=0)
        # Start marks existing files as known: clear so the partial file is probed
        watcher.known_files.clear()
        watcher.scan_for_new_zip_candidates()

        for candidate in watcher.candidates.values():
            candidate["first_seen"] = time.time()

        watcher.check_candidates()

        self.assertEqual(detected, [])

    def test_complete_archive_is_emitted_once(self):
        from component_importer.gui_scan_watcher import ZipFolderWatcher

        zip_path = self.root / "good.zip"
        with ZipFile(zip_path, "w") as archive:
            archive.writestr("A.kicad_sym", SYMBOL_TEMPLATE.format(name="A"))
        watcher = ZipFolderWatcher()
        detected = []
        watcher.zipDetected.connect(detected.append)
        watcher.start(str(self.root), stable_delay_seconds=0)
        watcher.known_files.clear()
        watcher.candidates = {str(zip_path.resolve()): {"size": zip_path.stat().st_size, "first_seen": 0, "last_seen": 0, "path": zip_path}}
        watcher.check_candidates()

        self.assertEqual(detected, [str(zip_path)])

    def test_mark_known_keeps_the_app_own_import_out_of_auto_detect(self):
        from component_importer.gui_scan_watcher import ZipFolderWatcher

        watcher = ZipFolderWatcher()
        detected = []
        watcher.zipDetected.connect(detected.append)
        watcher.start(str(self.root), stable_delay_seconds=0)

        zip_path = self.root / "imported.zip"
        with ZipFile(zip_path, "w") as archive:
            archive.writestr("A.kicad_sym", SYMBOL_TEMPLATE.format(name="A"))
        watcher.mark_known(zip_path)
        watcher.scan_for_new_zip_candidates()
        watcher.check_candidates()

        self.assertEqual(detected, [])
        self.assertEqual(watcher.candidates, {})


class EasyEdaPublishTests(TempFolderTest):
    def test_publish_falls_back_when_hardlinks_are_unavailable(self):
        archive = self.root / "download.part"
        archive.write_bytes(b"PK")

        with patch("component_importer.easyeda_download.os.link", side_effect=OSError("no hardlinks")):
            published = _publish(archive, self.root, "PART_C1")

        self.assertTrue(published.is_file())
        self.assertEqual(published.read_bytes(), b"PK")


class MainWindowExitTests(TempFolderTest):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_exit_during_import_waits_for_the_thread_instead_of_aborting(self):
        from PyQt6.QtCore import QThread
        from component_importer.gui_config_manager import GuiConfig
        from component_importer.gui_main_window import MainWindow
        import time

        config = GuiConfig(downloads_folder=str(self.root), auto_import_enabled=False)
        with patch("component_importer.gui_main_window.load_gui_config", return_value=config), \
                patch("component_importer.gui_main_window.save_gui_config"), \
                patch.object(MainWindow, "prepare_project_libraries"), \
                patch.object(MainWindow, "apply_startup_setting"), \
                patch.object(MainWindow, "build_tray_icon"):
            window = MainWindow()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.hide)

        class SlowThread(QThread):
            def run(self):
                time.sleep(0.3)

        thread = SlowThread()
        thread.start()
        self.addCleanup(thread.wait)
        window.current_thread = thread
        finished = []
        window.finish_exit = lambda: finished.append(True)

        window.exit_app()

        self.assertTrue(window.exit_pending)
        self.assertEqual(finished, [])
        self.assertTrue(thread.isRunning())

        thread.wait(3000)
        window.on_import_thread_finished()

        self.assertTrue(finished)

    def test_config_save_failure_does_not_escape_the_config_tab(self):
        from component_importer.gui_config_manager import GuiConfig
        from component_importer.gui_main_window import MainWindow

        config = GuiConfig(downloads_folder=str(self.root), auto_import_enabled=False)
        with patch("component_importer.gui_main_window.load_gui_config", return_value=config), \
                patch("component_importer.gui_main_window.save_gui_config"), \
                patch.object(MainWindow, "prepare_project_libraries"), \
                patch.object(MainWindow, "apply_startup_setting"), \
                patch.object(MainWindow, "build_tray_icon"):
            window = MainWindow()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.hide)

        with patch("component_importer.gui_config_tab.save_gui_config", side_effect=PermissionError("locked")):
            # Must not raise: PyQt6 terminates the process on an unhandled slot exception
            window.config_tab.commit_config_from_fields(show_log=True)

    def test_search_download_is_imported_and_ignored_by_the_watcher(self):
        from component_importer.gui_config_manager import GuiConfig
        from component_importer.gui_main_window import MainWindow

        config = GuiConfig(downloads_folder=str(self.root), auto_import_enabled=True)
        with patch("component_importer.gui_main_window.load_gui_config", return_value=config), \
                patch("component_importer.gui_main_window.save_gui_config"), \
                patch.object(MainWindow, "prepare_project_libraries"), \
                patch.object(MainWindow, "apply_startup_setting"), \
                patch.object(MainWindow, "build_tray_icon"):
            window = MainWindow()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.hide)
        window.watcher = Mock()
        window.start_import = Mock(return_value=True)

        with patch("component_importer.gui_main_window.infer_part_name_from_zip", return_value="PART"):
            window.import_search_download("C:/watch/PART_C1.zip")

        window.watcher.mark_known.assert_called_once_with("C:/watch/PART_C1.zip")
        window.start_import.assert_called_once_with("C:/watch/PART_C1.zip", "PART", auto_import=False)

    def test_search_messages_reach_the_activity_log_and_open_it_on_failure(self):
        from component_importer.gui_config_manager import GuiConfig
        from component_importer.gui_main_window import MainWindow

        config = GuiConfig(downloads_folder=str(self.root), auto_import_enabled=True)
        with patch("component_importer.gui_main_window.load_gui_config", return_value=config), \
                patch("component_importer.gui_main_window.save_gui_config"), \
                patch.object(MainWindow, "prepare_project_libraries"), \
                patch.object(MainWindow, "apply_startup_setting"), \
                patch.object(MainWindow, "build_tray_icon"):
            window = MainWindow()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.hide)
        window.show()
        self.assertFalse(window.log_output.isVisible())

        message = ("Download failed for C2838500. EasyEDA is limiting requests "
                   "from this computer (HTTP 403).")
        window.search_tab.logMessage.emit(message)

        self.assertIn("Download failed for C2838500", window.log_output.toPlainText())
        self.assertTrue(window.log_button.isChecked())
        self.assertTrue(window.log_output.isVisible())
        self.assertIn("Download failed for C2838500", window.status_message.toolTip())


class ConfigurationAutosaveTests(TempFolderTest):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def make_tab(self):
        from component_importer.gui_config_manager import GuiConfig
        from component_importer.gui_config_tab import ConfigTab

        config = GuiConfig(
            project_root=str(self.root),
            downloads_folder=str(self.root),
            library_name="MyLib",
            auto_import_enabled=False,
        )
        # Never let a UI test write the developer's real gui_config.json
        patcher = patch("component_importer.gui_config_tab.save_gui_config")
        save_mock = patcher.start()
        self.addCleanup(patcher.stop)

        tab = ConfigTab(config)
        self.addCleanup(tab.deleteLater)
        return tab, save_mock

    def test_configuration_has_no_save_button(self):
        from PyQt6.QtWidgets import QLabel, QPushButton

        tab, _save_mock = self.make_tab()
        labels = [button.text() for button in tab.findChildren(QPushButton)]
        captions = [label.text().lower() for label in tab.findChildren(QLabel)]

        self.assertNotIn("Save Configuration", labels)
        self.assertFalse(hasattr(tab, "save_button"))
        self.assertTrue(any("saved automatically" in text for text in captions))

    def test_downloads_folder_field_lives_in_the_automation_card(self):
        from PyQt6.QtWidgets import QLabel

        tab, _save_mock = self.make_tab()

        def card_for(title):
            label = next(label for label in tab.findChildren(QLabel) if label.text() == title)
            widget = label
            while widget is not None and widget.objectName() != "card":
                widget = widget.parentWidget()
            return widget

        automation_card = card_for("Automation")
        project_card = card_for("Project library")

        self.assertIsNotNone(automation_card)
        self.assertTrue(automation_card.isAncestorOf(tab.downloads_folder_edit))
        self.assertTrue(automation_card.isAncestorOf(tab.auto_import_checkbox))
        self.assertFalse(project_card.isAncestorOf(tab.downloads_folder_edit))

    def test_editing_a_field_autosaves_without_a_button(self):
        from PyQt6.QtTest import QTest

        tab, save_mock = self.make_tab()
        saved = []
        tab.configSaved.connect(lambda config, show_log: saved.append(config))
        tab.library_name_edit.setText("AutoSavedLib")
        tab.library_name_edit.editingFinished.emit()

        QTest.qWait(500)

        self.assertEqual([config.library_name for config in saved], ["AutoSavedLib"])
        self.assertEqual(tab.config.library_name, "AutoSavedLib")
        self.assertEqual(save_mock.call_args[0][0].library_name, "AutoSavedLib")


if __name__ == "__main__":
    unittest.main()
