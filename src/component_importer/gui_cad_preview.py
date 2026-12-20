"""Selection-scoped CAD previews. No files are created by this module."""

import json
import re
import time
from xml.etree import ElementTree as ET

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QThreadPool, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (
    QAbstractButton, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget,
)

from component_importer.cad_preview import Mesh, drawing, fit_rect, model_id


DEFAULT_VIEW = (-32, -53)


class RenderTask(QObject):
    finished = pyqtSignal(object, object)

    def __init__(self, source, angles=DEFAULT_VIEW, size=384):
        super().__init__()
        self.source = source
        self.angles = angles
        self.size = size

    def run(self):
        try:
            mesh = Mesh.parse(self.source) if isinstance(self.source, bytes) else self.source
            image = mesh.render(*self.angles, self.size)
        except (ValueError, IndexError, ArithmeticError, MemoryError):
            self.finished.emit(None, None)
        else:
            self.finished.emit(mesh, image)


def paint_asset(painter, rect, asset, zoom=1):
    if isinstance(asset, QImage):
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(fit_rect(QRectF(asset.rect()), rect, zoom), asset)
    else:
        asset.render(painter, fit_rect(asset.viewBoxF(), rect, zoom))


class PreviewTile(QAbstractButton):
    def __init__(self, title, background):
        super().__init__()
        self.setText(title)
        self.setAccessibleName(f"Enlarge {title.lower()}")
        self.setToolTip(f"Enlarge {title.lower()}")
        self.background = QColor(background)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(98)
        self.setMaximumHeight(176)
        self.set_asset(None)

    def set_asset(self, asset, message="Unavailable"):
        self.asset = asset
        self.message = message
        self.setEnabled(asset is not None)
        self.setCursor(Qt.CursorShape.PointingHandCursor if asset else Qt.CursorShape.ArrowCursor)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        highlight = self.hasFocus() or (self.underMouse() and self.isEnabled())
        palette = self.palette()
        p.setPen(palette.link().color() if highlight else palette.mid().color())
        p.setBrush(palette.base())
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)
        p.setPen(palette.text().color())
        font = self.font()
        font.setBold(True)
        p.setFont(font)
        p.drawText(11, 20, self.text())
        if self.asset:
            x = self.width() - 13
            p.setPen(palette.link().color())
            p.drawLine(x - 9, 20, x, 11)
            p.drawLine(x - 7, 11, x, 11)
            p.drawLine(x, 11, x, 18)
        rect = QRectF(self.rect()).adjusted(5, 28, -5, -5)
        if self.asset:
            p.fillRect(rect, self.background)
            p.setClipRect(rect)
            paint_asset(p, rect, self.asset)
        else:
            p.setPen(palette.placeholderText().color())
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.message)
        p.end()


class PreviewCanvas(QWidget):
    def __init__(self, tile, mesh):
        super().__init__()
        self.background = tile.background
        self.original = self.asset = tile.asset
        self.mesh = mesh
        self.task = None
        self.drag = None
        self.setMinimumSize(320, 220)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.reset()

    def reset(self):
        self.zoom = 1.0
        self.offset = QPointF()
        self.angles = DEFAULT_VIEW
        self.asset = self.original
        self.update()
        if self.mesh:
            self.render_model()

    def magnify(self, factor):
        self.zoom = max(0.5, min(10, self.zoom * factor))
        self.update()

    def wheelEvent(self, event):
        self.magnify(1.2 if event.angleDelta().y() > 0 else 1 / 1.2)
        event.accept()

    def mousePressEvent(self, event):
        self.drag = event.position()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is None:
            return
        delta = event.position() - self.drag
        self.drag = event.position()
        if self.mesh and event.buttons() & Qt.MouseButton.LeftButton:
            yaw, tilt = self.angles
            self.angles = (yaw + delta.x() * 0.6, tilt + delta.y() * 0.6)
            self.render_model()
        else:
            self.offset += delta
            self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if self.mesh:
            self.render_model()

    def render_model(self):
        # Coalesce pointer events instead of queueing obsolete angles.
        if self.task is None:
            self.task = RenderTask(self.mesh, self.angles, 360 if self.drag else 1100)
            self.task.finished.connect(self.rendered)
            QThreadPool.globalInstance().start(self.task.run)

    def rendered(self, mesh, image):
        task, self.task = self.task, None
        if image is not None:
            self.asset = image
            self.update()
        if self.isVisible() and (self.angles != task.angles or (not self.drag and task.size == 360)):
            self.render_model()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.background)
        painter.translate(self.offset)
        paint_asset(painter, QRectF(self.rect()), self.asset, self.zoom)
        painter.end()


class PreviewStrip(QWidget):
    def __init__(self):
        super().__init__()
        self.network = QNetworkAccessManager(self)
        self.replies = set()
        self.task = None
        self.code = ""
        self.units = []
        self.mesh = None
        self.cache = {}        # code -> {"svgs": bytes, "components": bytes}
        self.model_cache = {}  # code -> (mesh, image)
        self.last_fetch = 0.0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.fetch)
        self.model_timer = QTimer(self)
        self.model_timer.setSingleShot(True)
        self.model_timer.setInterval(900)
        self.model_timer.timeout.connect(self.fetch_model)
        self.symbol = PreviewTile("Symbol", "#ffffff")
        self.footprint = PreviewTile("Footprint", "#172537")
        self.model = PreviewTile("3D model", "#f4f7fb")
        self.tiles = (self.symbol, self.footprint, self.model)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        for tile in self.tiles:
            row.addWidget(tile, 1)
            tile.clicked.connect(lambda checked, t=tile: self.enlarge(t))

    def select(self, code):
        if code == self.code:
            return
        self.timer.stop()
        self.model_timer.stop()
        self.task = None
        self.code, self.units, self.mesh = code, [], None
        for reply in list(self.replies):
            self.replies.discard(reply)
            reply.abort()
        for tile in self.tiles:
            tile.set_asset(None, "Loading…" if code else "No selection")
        if not code:
            return
        cached = self.cache.get(code)
        if cached:
            # Revisited parts cost no EasyEDA requests
            self.set_drawings(cached["svgs"])
            if code in self.model_cache:
                self.mesh, image = self.model_cache[code]
                self.model.set_asset(image)
            elif cached.get("components") is not None:
                self.find_model(cached["components"])
            else:
                self.model_timer.start()
            return
        self.timer.start(350)

    def fetch(self):
        if not re.fullmatch(r"C[0-9]{1,12}", self.code):
            return
        # EasyEDA rate-limits bursts of API calls, so keep request starts apart
        wait = 0.6 - (time.monotonic() - self.last_fetch)
        if wait > 0:
            self.timer.start(int(wait * 1000) + 1)
            return
        self.last_fetch = time.monotonic()
        product = f"https://easyeda.com/api/products/{self.code}"
        self.get(product + "/svgs", self.receive_drawings, 3_000_000)

    def receive_drawings(self, data):
        if data:
            self.cache.setdefault(self.code, {})["svgs"] = data
        self.set_drawings(data)
        # Ask for the 3D model only after the row stays selected for a moment,
        # so skimming through results costs one request per part
        self.model_timer.start()

    def fetch_model(self):
        if not re.fullmatch(r"C[0-9]{1,12}", self.code) or self.code in self.model_cache:
            return
        cached = self.cache.get(self.code, {})
        if cached.get("components") is not None:
            self.find_model(cached["components"])
            return
        product = f"https://easyeda.com/api/products/{self.code}"
        self.get(product + "/components", self.receive_model, 4_000_000)

    def receive_model(self, data):
        if data:
            self.cache.setdefault(self.code, {})["components"] = data
        self.find_model(data)

    def get(self, url, callback, limit):
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", b"KiCadComponentImporter/0.1")
        request.setTransferTimeout(12000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
        reply = self.network.get(request)
        self.replies.add(reply)
        reply.downloadProgress.connect(lambda count, _: reply.abort() if count > limit else None)

        def finished():
            reply.deleteLater()
            if reply not in self.replies:
                return
            self.replies.remove(reply)
            ok = reply.error() == QNetworkReply.NetworkError.NoError and reply.bytesAvailable() <= limit
            callback(bytes(reply.readAll()) if ok else b"")

        reply.finished.connect(finished)

    def set_drawings(self, data):
        self.units = []
        self.symbol.set_asset(None)
        self.footprint.set_asset(None)
        try:
            entries = json.loads(data)["result"]
        except (ValueError, KeyError, TypeError, RecursionError):
            return
        if not isinstance(entries, list):
            return
        for entry in entries[:64]:
            if not isinstance(entry, dict) or not isinstance(entry.get("svg"), str):
                continue
            kind = str(entry.get("docType"))
            try:
                if kind == "2":
                    self.units.append(drawing(entry["svg"], False))
                elif kind == "4":
                    self.footprint.set_asset(drawing(entry["svg"], True))
            except (ValueError, ET.ParseError, RecursionError):
                continue
        if self.units:
            self.symbol.set_asset(self.units[0])

    def find_model(self, data):
        try:
            uuid = model_id(data)
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
            uuid = ""
        if uuid:
            self.get(f"https://modules.easyeda.com/3dmodel/{uuid}", self.set_model, 8_000_000)
        else:
            self.model.set_asset(None)

    def set_model(self, raw):
        if not raw:
            self.model.set_asset(None)
            return
        self.task = RenderTask(raw)
        self.task.finished.connect(self.model_ready)
        QThreadPool.globalInstance().start(self.task.run)

    def model_ready(self, mesh, image):
        if self.task is not None and self.sender() is self.task:
            self.task = None
            self.mesh = mesh
            self.model.set_asset(image)
            self.model_cache[self.code] = (mesh, image)

    def enlarge(self, tile):
        dialog = QDialog(self)
        dialog.setWindowTitle(f"{self.code} — {tile.text()} · EasyEDA")
        dialog.resize(820, 620)
        layout = QVBoxLayout(dialog)
        mesh = self.mesh if tile is self.model else None
        drawings = self.units
        canvas = PreviewCanvas(tile, mesh)
        layout.addWidget(canvas, 1)
        controls = QHBoxLayout()
        if tile is self.symbol and len(drawings) > 1:
            units = QComboBox()
            units.addItems([f"Unit {i+1}" for i in range(len(drawings))])

            def change_unit(i):
                canvas.original = drawings[i]
                canvas.reset()

            units.currentIndexChanged.connect(change_unit)
            controls.addWidget(units)
        tip = "Drag to rotate · Right-drag to pan" if mesh else "Drag to pan"
        controls.addWidget(QLabel(f"{tip} · Scroll to zoom"))
        controls.addStretch()
        for text, action in (("−", lambda: canvas.magnify(1/1.3)), ("+", lambda: canvas.magnify(1.3)),
                             ("Reset", canvas.reset), ("Close", dialog.accept)):
            button = QPushButton(text)
            button.clicked.connect(action)
            controls.addWidget(button)
        layout.addLayout(controls)
        dialog.exec()
        dialog.deleteLater()
