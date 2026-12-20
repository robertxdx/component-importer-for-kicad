import json
import os
import unittest
from unittest.mock import Mock, patch

from PyQt6.QtNetwork import QNetworkReply
from PyQt6.QtWidgets import QApplication

from component_importer.app_version import build_version
from component_importer.gui_updates import RELEASES, UpdateButton, newer_release


WINDOWS = "KiCadComponentImporter_Setup.exe"
LINUX = "KiCadComponentImporter-linux-x86_64.tar.gz"
RELEASE = {
    "tag_name": "v0.1.10",
    "assets": [
        {"state": "uploaded", "name": name, "browser_download_url": "https://example.org"}
        for name in (WINDOWS, LINUX)
    ],
}


class ReleaseTests(unittest.TestCase):
    def test_numeric_comparison_and_stable_versions(self):
        for local in ("0.1.10", "0.2.0", "1.0.0"):
            self.assertIsNone(newer_release(RELEASE, local, "win32", "AMD64"))
        for flag in ("prerelease", "draft"):
            self.assertIsNone(newer_release({**RELEASE, flag: True}, "0.1.9", "win32", "AMD64"))
        for bad in (None, {}, {"tag_name": "v1.0.0/../../other"}):
            with self.assertRaises(ValueError):
                newer_release(bad, "0.1.9", "win32", "AMD64")

    def test_release_build_uses_published_version(self):
        with patch.dict(os.environ, GITHUB_EVENT_NAME="release", GITHUB_REF_NAME="v2.0.5"):
            self.assertEqual(build_version(), "2.0.5")

    def test_uses_only_project_assets_for_platform(self):
        for system, filename in (("win32", WINDOWS), ("linux", LINUX)):
            release = newer_release(RELEASE, "0.1.9", system, "x86_64")
            self.assertEqual(release.download, f"{RELEASES}/download/v0.1.10/{filename}")
        for system in ("darwin", "linux"):
            self.assertIsNone(newer_release(RELEASE, "0.1.9", system, "arm64").download)
        pending = {**RELEASE, "assets": [{"name": WINDOWS, "state": "open"}]}
        self.assertIsNone(newer_release(pending, "0.1.9", "win32", "AMD64").download)


class UpdateButtonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.button = UpdateButton()
        self.button.version = "0.1.9"
        self.addCleanup(self.button.deleteLater)
        self.addCleanup(self.button.hide)
        self.reply = Mock()
        self.reply.error.return_value = QNetworkReply.NetworkError.NoError
        self.reply.attribute.return_value = 200
        self.reply.bytesAvailable.return_value = 512
        self.reply.readAll.return_value = json.dumps(RELEASE).encode()
        self.button.network = Mock()
        self.button.network.get.return_value = self.reply

    def test_timeout_is_quiet_and_allows_retry(self):
        self.button.show()
        self.button.check()
        self.assertEqual(self.button.timeout.interval(), 5000)
        self.button.timeout.timeout.emit()
        self.reply.abort.assert_called_once()
        self.reply.error.return_value = QNetworkReply.NetworkError.OperationCanceledError
        self.button.finished()
        self.assertIsNone(self.button.dialog)
        self.assertTrue(self.button.isEnabled())
        self.button.click()
        self.assertEqual(self.button.network.get.call_count, 2)
        self.button.finished()
        self.assertIn("Retry", self.button.text())

    @patch("component_importer.gui_updates.QDesktopServices.openUrl", return_value=True)
    def test_tray_startup_waits_for_window_and_consent(self, open_url):
        self.button.check()
        with patch("component_importer.gui_updates.sys.platform", "win32"):
            self.button.finished()
        self.assertIsNone(self.button.dialog)
        self.button.show()
        self.button.show_pending()
        self.button.dialog.defaultButton().click()
        open_url.assert_not_called()
        self.button.click()
        self.assertIsNotNone(self.button.dialog)
        self.button.network.get.assert_called_once()
        next(b for b in self.button.dialog.buttons() if b.text() == "Download").click()
        open_url.assert_called_once()
        self.assertEqual(open_url.call_args.args[0].toString(), f"{RELEASES}/download/v0.1.10/{WINDOWS}")
