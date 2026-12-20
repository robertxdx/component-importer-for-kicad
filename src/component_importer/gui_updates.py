"""Non-blocking GitHub release check for the desktop app."""

from dataclasses import dataclass
import json
import platform
import re
import sys

from PyQt6.QtCore import QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QMessageBox, QPushButton

from component_importer.app_version import current_version


REPOSITORY = "robertxdx/component-importer-for-kicad"
LATEST = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES = f"https://github.com/{REPOSITORY}/releases"
MAX_RESPONSE = 512 * 1024


@dataclass(frozen=True)
class Release:
    tag: str
    download: str | None

    @property
    def page(self):
        return f"{RELEASES}/tag/{self.tag}"


def version_number(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v?[0-9]{1,9}([.][0-9]{1,9}){2}", tag):
        raise ValueError("Invalid version")
    return tuple(map(int, tag.removeprefix("v").split(".")))


def newer_release(data, installed, system, machine):
    if not isinstance(data, dict):
        raise ValueError("Invalid release data")
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name")
    latest = version_number(tag)
    base, _, suffix = installed.partition("-")
    current = version_number(base)
    if latest < current or (latest == current and not suffix):
        return None

    filename = None
    if system == "win32":
        filename = "KiCadComponentImporter_Setup.exe"
    elif system == "linux" and machine.lower() in ("amd64", "x86_64"):
        filename = "KiCadComponentImporter-linux-x86_64.tar.gz"

    # Only open URLs on this project's GitHub release, even for malformed API data.
    assets = data.get("assets")
    if filename and isinstance(assets, list):
        for asset in assets:
            if (isinstance(asset, dict) and asset.get("name") == filename
                    and asset.get("state") == "uploaded"):
                return Release(tag, f"{RELEASES}/download/{tag}/{filename}")
    return Release(tag, None)


class UpdateButton(QPushButton):
    """Show the current version and allow an explicit retry from the footer."""

    def __init__(self):
        super().__init__()
        self.version = current_version()
        self.setObjectName("link")
        self.setAccessibleName("Check for updates")
        self.setText(f"v{self.version} · Check for updates")
        self.setToolTip("Check for updates on GitHub")
        self.network = QNetworkAccessManager(self)
        self.reply = None
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.cancel)
        self.release = None
        self.pending_prompt = False
        self.dialog = None
        self.clicked.connect(self.manual_check)

    def manual_check(self):
        if self.release:
            self.pending_prompt = True
            self.show_pending()
        else:
            self.check(manual=True)

    def check(self, manual=False):
        if self.reply is not None:
            return
        self.manual = manual
        self.setEnabled(False)
        if manual:
            self.setText("Checking…")
        request = QNetworkRequest(QUrl(LATEST))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setRawHeader(b"User-Agent", b"KiCadComponentImporter")
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
        self.reply = self.network.get(request)
        self.reply.setReadBufferSize(MAX_RESPONSE + 1)
        self.reply.finished.connect(self.finished)
        self.timeout.start(5000)

    def cancel(self):
        if self.reply is not None:
            self.reply.abort()

    def finished(self):
        self.timeout.stop()
        reply, self.reply = self.reply, None
        self.setEnabled(True)
        reply.deleteLater()
        try:
            if (reply.error() != QNetworkReply.NetworkError.NoError
                    or reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) != 200
                    or reply.bytesAvailable() > MAX_RESPONSE):
                raise ValueError("Release unavailable")
            data = json.loads(bytes(reply.readAll()))
            self.release = newer_release(data, self.version, sys.platform, platform.machine())
        except (ValueError, RecursionError):
            if self.manual:
                self.setText("Retry update check")
            self.setToolTip("Could not check GitHub for updates. Click to retry.")
            return

        if self.release:
            self.setText(f"Update to {self.release.tag}")
            self.setToolTip("View available update")
            self.pending_prompt = True
            self.show_pending()
        else:
            self.setText(f"v{self.version} · Up to date" if self.manual else f"v{self.version} · Check for updates")
            self.setToolTip("Up to date. Click to check again.")

    def show_pending(self):
        window = self.window()
        if not self.pending_prompt or not window.isVisible() or window.isMinimized():
            return
        self.pending_prompt = False
        if self.dialog is not None:
            self.dialog.raise_()
            return
        release = self.release
        box = QMessageBox(window)
        self.dialog = box
        box.setWindowTitle("Update available")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(f"KiCad Component Importer {release.tag} is available.")
        if release.download:
            question = "Download the new version from GitHub in your browser?"
        else:
            question = "Open the GitHub release page to see available downloads?"
        box.setInformativeText(f"You have v{self.version}. {question}")
        later = box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        if release.download:
            box.addButton("Release notes", QMessageBox.ButtonRole.ActionRole)
        accept = QPushButton("Download" if release.download else "View release")
        accept.setObjectName("primary")
        box.addButton(accept, QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(later)
        box.setEscapeButton(later)

        def handle_choice():
            self.dialog = None
            clicked = box.clickedButton()
            if clicked is not None and clicked != later:
                url = release.download if clicked == accept and release.download else release.page
                if not QDesktopServices.openUrl(QUrl(url)):
                    QMessageBox.warning(window, "Could not open browser", f"Open this link manually:\n{url}")
            box.deleteLater()

        box.finished.connect(handle_choice)
        box.open()
