from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from component_importer.easyeda_download import _convert, download_kicad_zip
from component_importer.file_discovery import iter_zip_files
from component_importer.gui_config_manager import infer_part_name_from_zip


def write_component(code, work, with_model=True):
    (work / f"{code}.kicad_sym").write_text(
        '(kicad_symbol_lib (symbol "ABC-3.3" (property "Reference" "U")))',
        encoding="utf-8",
    )
    footprints = work / f"{code}.pretty"
    footprints.mkdir()
    (footprints / "SOP-8.kicad_mod").write_text(
        '(module SOP-8 (model "old.wrl" (offset (xyz 0 0 0))))', encoding="utf-8"
    )
    if with_model:
        models = work / f"{code}.3dshapes"
        models.mkdir()
        (models / "SOP-8.step").write_bytes(b"STEP")
        (models / "SOP-8.wrl").write_bytes(b"WRL")
    (work / "extra.txt").write_text("not CAD", encoding="utf-8")


class EasyedaDownloadTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "Selected Downloads"
        self.folder.mkdir()

    def download(self):
        return download_kicad_zip("C123", str(self.folder))

    def test_complete_download_and_repeat(self):
        def convert(code, work):
            self.assertEqual(len(iter_zip_files(self.folder)), 0)
            write_component(code, work)

        with patch("component_importer.easyeda_download._convert", side_effect=convert):
            path, has_model = self.download()
        self.assertTrue(has_model)
        self.assertEqual(path.parent, self.folder.resolve())
        self.assertEqual(infer_part_name_from_zip(path), "ABC-3.3")
        with ZipFile(path) as archive:
            self.assertEqual({Path(n).suffix for n in archive.namelist()},
                             {".kicad_mod", ".kicad_sym", ".step", ".wrl"})
            self.assertIsNone(archive.testzip())
        path.write_bytes(b"keep existing")
        with patch("component_importer.easyeda_download._convert", side_effect=write_component):
            second, _ = self.download()
        self.assertNotEqual(path, second)
        self.assertEqual(path.read_bytes(), b"keep existing")
        self.assertEqual(set(self.folder.iterdir()), {path, second})

    def test_missing_model_has_no_broken_reference(self):
        with patch("component_importer.easyeda_download._convert",
                   side_effect=lambda code, work: write_component(code, work, False)):
            path, has_model = self.download()
        self.assertFalse(has_model)
        with ZipFile(path) as archive:
            self.assertEqual(archive.read("C123.pretty/SOP-8.kicad_mod"), b"(module SOP-8 )")

    def test_no_partial_zip_on_failure(self):
        with patch("component_importer.easyeda_download._convert"):
            with self.assertRaisesRegex(ValueError, "symbol and a footprint"):
                self.download()
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("convert", 120)):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                self.download()
        self.assertFalse(list(self.folder.iterdir()))

    def test_validate_folder_and_code_before_starting(self):
        with patch("subprocess.run") as run:
            for code, folder in (("C123", ""), ("C123", str(self.folder / "missing")),
                                 ("../C123", str(self.folder))):
                with self.assertRaises(ValueError):
                    download_kicad_zip(code, folder)
            run.assert_not_called()

    def test_rate_limit_403_is_retried_before_succeeding(self):
        blocked = subprocess.CompletedProcess(
            "convert", 1, b"", b"[ERROR] API request failed: HTTP Error 403: Forbidden\n"
        )
        ok = subprocess.CompletedProcess("convert", 0, b"", b"")
        with patch("component_importer.easyeda_download.subprocess.run",
                   side_effect=[blocked, ok]) as run, \
             patch("component_importer.easyeda_download.time.sleep") as sleep:
            _convert("C123", self.folder)
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once_with(20)

    def test_persistent_rate_limit_is_reported_after_retries(self):
        blocked = subprocess.CompletedProcess(
            "convert", 1, b"", b"[ERROR] API request failed: HTTP Error 403: Forbidden\n"
        )
        with patch("component_importer.easyeda_download.subprocess.run",
                   return_value=blocked) as run, \
             patch("component_importer.easyeda_download.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "limiting requests"):
                _convert("C123", self.folder)
        self.assertEqual(run.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [20, 45])

    def test_other_converter_errors_are_not_retried(self):
        broken = subprocess.CompletedProcess("convert", 1, b"", b"unexpected server hiccup")
        with patch("component_importer.easyeda_download.subprocess.run",
                   return_value=broken) as run, \
             patch("component_importer.easyeda_download.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "could not supply"):
                _convert("C123", self.folder)
        self.assertEqual(run.call_count, 1)
        sleep.assert_not_called()
