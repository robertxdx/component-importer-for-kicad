"""Standalone component search with asynchronous supplier lookups."""

from html import escape
import json
from pathlib import Path

from component_importer import gui_design as ui
from PyQt6.QtCore import QObject, QThreadPool, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from component_importer.online_component_search import LcscProvider, Part, PartDetails
from component_importer.component_query import Query, parse_query
from component_importer.easyeda_download import download_kicad_zip
from component_importer.gui_cad_preview import PreviewStrip


def label(text="", role=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    widget.setObjectName(role)
    return widget


CATEGORY_GROUPS = (
    ("Passives", ("Resistors", "Capacitors", "Inductors", "Crystals")),
    ("Power management", ("Buck converters", "Boost converters", "LDO regulators")),
    ("Discrete devices", ("MOSFETs", "Diodes", "LEDs")),
    ("Digital & connectors", ("Microcontrollers", "Connectors")),
)
SORT_COLUMNS = ("mpn", None, "package", None, "index_stock", "index_price")
SORT_OPTIONS = (("Name", "mpn"), ("Price", "index_price"), ("Package", "package"), ("Stock", "index_stock"))


def sorted_parts(parts, field, descending):
    def key(part):
        value = getattr(part, field)
        return value.casefold() if isinstance(value, str) else value

    # Missing prices or specs always belong at the bottom, even in descending order.
    known, missing = [], []
    for part in parts:
        target = missing if getattr(part, field) in (None, "") else known
        target.append(part)
    return sorted(known, key=key, reverse=descending) + missing


class PartDownload(QObject):
    finished = pyqtSignal(str, bool, str)

    def __init__(self, code, folder):
        super().__init__()
        self.code = code
        self.folder = folder

    def run(self):
        try:
            path, has_model = download_kicad_zip(self.code, self.folder)
        except Exception as error:
            self.finished.emit("", False, str(error))
        else:
            self.finished.emit(str(path), has_model, "")


class ResultsTable(QTableWidget):
    """Leave room for price and stock when the details pane takes more space."""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.viewport().width() < 690
        if compact == getattr(self, "_compact", None):
            return
        self._compact = compact
        widths = (124, 80, 76, None, 84, 82) if compact else (144, 98, 96, None, 103, 95)
        for column, width in enumerate(widths):
            if width:
                self.setColumnWidth(column, width)


class SearchTab(QWidget):
    def __init__(self, provider=None, config=None):
        super().__init__()
        self.provider = provider or LcscProvider()
        self.download = None
        self.network = QNetworkAccessManager(self)
        self.pending = None
        self.details_timer = QTimer(self)
        self.details_timer.setSingleShot(True)
        self.details_timer.timeout.connect(self.load_details)
        self.details: dict[str, PartDetails] = {}
        self.query = Query("")
        self.parts = []
        self.selected = None
        self.build_ui()
        self.update_config(config)

    def build_ui(self):
        name = self.provider.name
        self.browse = ui.button("Browse categories", "library", "link")
        self.browse.clicked.connect(self.reset_search)
        layout = ui.page(self, f"{name} component search", action=self.browse)
        layout.setSpacing(12)
        row = QHBoxLayout()
        self.query_edit = QLineEdit()
        self.query_edit.setMaxLength(160)
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.setPlaceholderText(f"Try buck 3.3V, 10k ohm 0603, an MPN or a {name} number")
        self.query_edit.returnPressed.connect(self.search)
        self.search_button = ui.button("Search", "search", "primary")
        self.search_button.setMinimumWidth(110)
        self.search_button.clicked.connect(self.search)
        self.catalog_button = ui.button(f"Search {name} website", "external")
        self.catalog_button.clicked.connect(
            lambda: self.open_url(self.provider.catalog_url(self.query_edit.text()))
        )
        self.catalog_button.setEnabled(False)
        self.query_edit.textChanged.connect(
            lambda text: self.catalog_button.setEnabled(bool(text.strip()))
        )
        row.addWidget(self.query_edit, 1)
        row.addWidget(self.search_button)
        row.addWidget(self.catalog_button)
        layout.addLayout(row)

        self.empty = QWidget()
        center = QVBoxLayout(self.empty)
        center.setContentsMargins(0, 0, 0, 0)
        center.setSpacing(12)
        examples = QHBoxLayout()
        examples.addWidget(ui.label("Try a search", "muted"))
        for query in self.provider.examples:
            button = QPushButton(query)
            button.setObjectName("example")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked, q=query: self.try_example(q))
            examples.addWidget(button)
        examples.addStretch()
        center.addLayout(examples)
        center.addSpacing(8)
        self.message = ui.label("", "sectionTitle")
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        center.addWidget(self.message)
        families_panel = QWidget()
        families = QGridLayout(families_panel)
        families.setContentsMargins(0, 0, 0, 0)
        families.setSpacing(10)
        for index, (family, categories) in enumerate(CATEGORY_GROUPS):
            box, links = ui.card(family, categories[0])
            for category in categories:
                shortcut = ui.button(category, category, "topic")
                shortcut.clicked.connect(lambda checked, name=category: self.browse_category(name))
                links.addWidget(shortcut)
            links.addStretch()
            # Two columns keep the minimum window width usable on 1366 px screens
            families.addWidget(box, index // 2, index % 2)
        families.setColumnStretch(0, 1)
        families.setColumnStretch(1, 1)

        # Scroll the category grid so it never forces the window taller than the screen
        families_scroll = QScrollArea()
        families_scroll.setObjectName("plain")
        families_scroll.setWidgetResizable(True)
        families_scroll.setWidget(families_panel)
        center.addWidget(families_scroll, 1)
        center.addStretch()
        layout.addWidget(self.empty, 1)

        self.results = QWidget()
        columns = QHBoxLayout(self.results)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)
        left = QVBoxLayout()
        tools = QHBoxLayout()
        self.count = label("", "emphasis")
        self.count.setWordWrap(False)
        tools.addWidget(self.count, 1)
        self.order = QComboBox()
        for title, field in SORT_OPTIONS:
            self.order.addItem(title, field)
        self.order.setAccessibleName("Sort results by")
        self.order.currentIndexChanged.connect(self.change_order)
        self.order.setMinimumWidth(140)
        tools.addWidget(label("Sort by", "muted"))
        tools.addWidget(self.order)
        self.direction = QPushButton("↑")
        self.direction.setFixedWidth(36)
        self.direction.setStyleSheet("padding: 4px; font-size: 13pt;")
        self.direction.setCheckable(True)
        self.direction.clicked.connect(self.sort_parts)
        tools.addWidget(self.direction)
        left.addLayout(tools)
        self.table = ResultsTable(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Part number", name, "Package", "Specifications", "JLC stock", "JLC price"]
        )
        for col in (4, 5):
            self.table.horizontalHeaderItem(col).setToolTip(
                "JLCSearch estimate. Select a row for LCSC stock and quantity pricing."
            )
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(72)
        header.setSectionsClickable(True)
        header.sectionClicked.connect(self.sort_column)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.currentCellChanged.connect(self.select_part)
        self.table.itemDoubleClicked.connect(self.open_product)
        left.addWidget(self.table, 2)
        self.previews = PreviewStrip()
        left.addWidget(self.previews, 1)
        columns.addLayout(left, 2)
        self.panel = self.build_details()
        right = QVBoxLayout()
        right.addWidget(self.panel, 1)
        self.download_button = ui.button("Import to KiCad", "download", "primary")
        self.download_button.setEnabled(False)
        self.download_button.clicked.connect(self.start_download)
        right.addWidget(self.download_button)
        columns.addLayout(right, 1)
        layout.addWidget(self.results, 1)
        self.download_status = label("", "emphasis")
        self.download_status.hide()
        layout.addWidget(self.download_status)
        self.source_note = (
            f"{self.provider.index_name} covers part of the catalog. Table stock and prices are "
            f"index estimates. Select a part for {name} stock and quantity prices."
        )
        self.status = label(self.source_note, "muted")
        layout.addWidget(self.status)
        self.status_timer = QTimer(self)
        self.status_timer.setSingleShot(True)
        self.status_timer.timeout.connect(lambda: self.status.setText(self.source_note))
        self.reset_search()

    def build_details(self):
        name = self.provider.name
        scroll = QScrollArea()
        scroll.setObjectName("panel")
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(320)
        content = QWidget()
        content.setObjectName("details")
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        self.title = label("", "partTitle")
        self.maker = label("", "muted")
        self.photo = QLabel()
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.description = label()
        self.stock = label("", "emphasis")
        self.prices = label()
        self.prices.setTextFormat(Qt.TextFormat.RichText)
        for widget in (self.title, self.maker, self.photo, self.description,
                       self.stock, self.prices):
            layout.addWidget(widget)
        layout.addStretch()
        self.copy_code = QPushButton(f"Copy {name} number")
        self.copy_mpn = QPushButton("Copy MPN")
        self.copy_code.clicked.connect(lambda: self.copy_value(self.selected.code))
        self.copy_mpn.clicked.connect(lambda: self.copy_value(self.selected.mpn))
        self.datasheet = QPushButton("Datasheet")
        self.datasheet.clicked.connect(
            lambda: self.open_url(self.details[self.selected.code].datasheet)
        )
        self.product = QPushButton(f"Open on {name}")
        self.product.clicked.connect(self.open_product)
        for buttons in ((self.copy_code, self.copy_mpn), (self.datasheet, self.product)):
            row = QHBoxLayout()
            for button in buttons:
                row.addWidget(button)
            layout.addLayout(row)
        return scroll

    def update_config(self, config):
        self.downloads_folder = config.downloads_folder if config else ""
        self.auto_import = bool(config and config.auto_import_enabled)
        self.download_button.setToolTip(
            f"Download a KiCad ZIP from EasyEDA to {self.downloads_folder}. "
            + ("Auto-import is on." if self.auto_import else "Use Manual Import after downloading.")
        )

    def start_download(self):
        if self.download or not self.selected:
            return
        # Snapshot the part and destination. Browsing can continue during the transfer.
        self.download = PartDownload(self.selected.code, self.downloads_folder)
        self.download.finished.connect(self.download_finished)
        self.download_button.setEnabled(False)
        self.download_button.setText(f"Downloading {self.download.code}…")
        self.download_status.setText(f"Downloading {self.download.code} from EasyEDA…")
        self.download_status.show()
        QThreadPool.globalInstance().start(self.download.run)

    def download_finished(self, path, has_model, error):
        job = self.download
        self.download = None
        self.download_button.setText("Import to KiCad")
        self.download_button.setEnabled(bool(self.selected))
        if error:
            self.download_status.setText(f"Download failed for {job.code}. {error}")
            return
        message = f"Saved {Path(path).name} to {job.folder}."
        if not has_model:
            message += " No 3D model was available."
        if self.auto_import and self.downloads_folder == job.folder:
            message += " Auto-import is on."
        else:
            message += " Use Manual Import to import it."
        self.download_status.setText(message)

    def try_example(self, query):
        self.query_edit.setText(query)
        self.search()

    def browse_category(self, name):
        self.query_edit.setText(name)
        self.search()
        self.query_edit.setFocus()

    def reset_search(self):
        self.cancel_request()
        self.query_edit.clear()
        self.show_message("Browse categories")
        self.browse.hide()
        self.query_edit.setFocus()

    def show_message(self, message):
        self.previews.select("")
        self.browse.show()
        self.results.hide()
        self.message.setText(message)
        self.empty.show()

    def cancel_request(self):
        self.details_timer.stop()
        if self.pending is not None:
            reply, self.pending = self.pending, None
            reply.abort()

    def request(self, url, callback, *, image=False):
        # Only one request is relevant at a time, including on rapid row changes.
        self.cancel_request()
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", b"KiCadComponentImporter/0.1")
        request.setTransferTimeout(10000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
        reply = self.network.get(request)
        self.pending = reply
        limit = 3_000_000 if image else 1_000_000
        reply.downloadProgress.connect(lambda received, _: reply.abort() if received > limit else None)

        def finished():
            reply.deleteLater()
            if self.pending is not reply:
                return
            self.pending = None
            if reply.error() != QNetworkReply.NetworkError.NoError or reply.bytesAvailable() > limit:
                if not image:
                    callback(None)
                return
            raw = bytes(reply.readAll())
            if image:
                callback(raw)
                return
            try:
                data = json.loads(raw)
            except (ValueError, RecursionError):
                data = None
            callback(data if isinstance(data, dict) else None)

        reply.finished.connect(finished)

    def search(self):
        query = self.query_edit.text().strip()
        self.cancel_request()
        self.parts = []
        self.table.setRowCount(0)
        self.details.clear()
        if not query:
            self.reset_search()
            return
        code = self.provider.exact_code(query)
        if code:
            self.query = Query(code)
            self.show_message(f"Looking up {code} on {self.provider.name}…")
            self.request(self.provider.details_url(code),
                         lambda data: self.receive_details(code, data, direct=True))
        else:
            self.query = parse_query(query)
            self.show_message(f"Searching {self.provider.index_name}…")
            url = self.provider.lookup_url(self.query)
            general = self.provider.search_url(self.query.keywords)
            fallback = general if general != url else None
            self.request(url, lambda data: self.receive_results(data, fallback))

    def receive_results(self, data, fallback=None):
        try:
            parts = self.provider.parse_results(data or {})
        except ValueError:
            if fallback:
                self.request(fallback, self.receive_results)
                return
            self.show_message(f"{self.provider.index_name} unavailable. Retry or search the "
                              f"{self.provider.name} website.")
            return
        parts = [part for part in parts if self.query.matches(part)]
        if not parts:
            if fallback:
                self.request(fallback, self.receive_results)
                return
            self.show_message("No indexed matches. Try fewer specifications or a different category.")
            return
        self.show_parts(parts)

    def show_parts(self, parts: list[Part]):
        self.empty.hide()
        self.results.show()
        self.parts = parts
        indexed = not self.provider.exact_code(self.query.keywords)
        for col in (4, 5):
            self.table.setColumnHidden(col, not indexed)
        total = len(parts)
        count = "1 match" if total == 1 else f"{total} matches"
        self.count.setText(f"{self.query.category}  ·  {count}" if self.query.category else count)
        self.order.setEnabled(total > 1)
        self.direction.setEnabled(total > 1)
        self.sort_parts()

    def sort_column(self, column):
        field = SORT_COLUMNS[column]
        if field is None:
            return
        if self.order.currentData() == field:
            self.direction.click()
        else:
            self.order.setCurrentIndex(self.order.findData(field))

    def change_order(self):
        self.direction.setChecked(self.order.currentData() == "index_stock")
        self.sort_parts()

    def sort_parts(self):
        field = self.order.currentData()
        descending = self.direction.isChecked()
        self.direction.setText("↓" if descending else "↑")
        self.direction.setToolTip("Sort ascending" if descending else "Sort descending")
        header = self.table.horizontalHeader()
        header.setSortIndicatorShown(bool(field) and field in SORT_COLUMNS)
        if field and field in SORT_COLUMNS:
            header.setSortIndicator(SORT_COLUMNS.index(field), Qt.SortOrder.DescendingOrder
                                    if descending else Qt.SortOrder.AscendingOrder)
        parts = sorted_parts(self.parts, field, descending)
        self.table.setRowCount(0)
        self.table.setRowCount(len(parts))
        for row, part in enumerate(parts):
            summary = part.specs.summary() or part.description
            stock = f"{part.index_stock:,}" if part.index_stock is not None else ""
            price = f"${part.index_price:.6f}".rstrip("0").rstrip(".") if part.index_price else ""
            for col, value in enumerate((part.mpn, part.code, part.package, summary, stock, price)):
                item = QTableWidgetItem(value or "—")
                if col in (4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                item.setToolTip(f"<p>{escape(part.description if col == 3 else value)}</p>")
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, part)
                self.table.setItem(row, col, item)
        if parts:
            self.table.setCurrentCell(0, 0)

    def select_part(self, row, column, previous, previous_column):
        if row == previous:
            return
        self.cancel_request()
        self.panel.verticalScrollBar().setValue(0)
        self.selected = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) if row >= 0 else None
        self.previews.select(self.selected.code if self.selected else "")
        cached = self.details.get(self.selected.code) if self.selected else None
        self.render_details(cached)
        if self.selected and not cached:
            self.details_timer.start(200)

    def load_details(self):
        code = self.selected.code
        self.request(self.provider.details_url(code), lambda data: self.receive_details(code, data))

    def receive_details(self, code, data, direct=False):
        try:
            details = self.provider.parse_details(data or {}, code)
        except ValueError:
            details = None
            error = f"{self.provider.name} details unavailable. Retry or use the website."
        else:
            error = f"{code} was not found on {self.provider.name}."
        if not details:
            if direct:
                self.show_message(error)
            else:
                self.stock.setText(error)
            return
        self.details[code] = details
        if direct:
            self.show_parts([details.part])
        else:
            self.render_details(details)

    def render_details(self, details=None):
        if details:
            self.selected = details.part
        part = self.selected
        self.title.setText((part.mpn or part.code) if part else "No matching parts")
        self.maker.setText("  ·  ".join(filter(None, (
            details.manufacturer if details else "", part.code, part.package
        ))) if part else "")
        self.description.setText(part.description if part else "")
        self.photo.hide()
        self.stock.setText(f"Checking {self.provider.name}…" if part else "")
        self.prices.clear()
        self.product.setEnabled(bool(part))
        self.download_button.setEnabled(bool(part) and self.download is None)
        self.copy_code.setEnabled(bool(part))
        self.copy_mpn.setEnabled(bool(part and part.mpn))
        self.datasheet.setEnabled(bool(details and details.datasheet))
        if details:
            stock = "Stock unavailable"
            if details.stock is not None:
                stock = f"{details.stock:,} in stock" if details.stock else "Out of stock"
            self.stock.setText(f"{self.provider.name}  ·  {stock}")
            rows = "".join(
                f'<tr><td>{qty:,}+</td><td align="right">{price:.4f}</td></tr>'
                for qty, price in details.prices
            )
            self.prices.setText(
                '<table width="100%" cellspacing="0"><tr><td><b>Quantity</b></td>'
                '<td align="right"><b>Unit price (USD)</b></td></tr>'
                f'{rows}</table>' if rows else "Pricing unavailable"
            )
            if details.image:
                self.request(details.image, self.display_photo, image=True)

    def display_photo(self, raw):
        photo = QPixmap()
        if photo.loadFromData(raw, "JPEG"):
            self.photo.setPixmap(photo.scaled(140, 108, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
            self.photo.show()

    def open_product(self):
        if self.selected:
            self.open_url(self.provider.product_url(self.selected.code))

    def open_url(self, url):
        if not QDesktopServices.openUrl(QUrl(url)):
            self.status.setText("Could not open the link in your browser.")
            self.status_timer.start(5000)

    def copy_value(self, value):
        QApplication.clipboard().setText(value)
        self.status.setText(f"Copied {value}")
        self.status_timer.start(2000)
