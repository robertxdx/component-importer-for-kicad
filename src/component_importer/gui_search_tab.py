"""Standalone component search with asynchronous supplier lookups."""

from decimal import Decimal, InvalidOperation
from html import escape
import json
from pathlib import Path

from component_importer import gui_design as ui
from PyQt6.QtCore import QObject, QSize, QStringListModel, QThreadPool, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QPainter, QPen, QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QCompleter, QFileDialog, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea,
    QSizePolicy, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from component_importer.bom_io import export_bom_csv, read_bom_csv

from component_importer.online_component_search import LcscProvider, Part, PartDetails
from component_importer.component_query import Query, parse_query, specifications
from component_importer.easyeda_download import download_kicad_zip
from component_importer.gui_cad_preview import PreviewStrip
from component_importer.search_store import BomItem, FavoritePart, SearchStore


def label(text="", role=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    widget.setObjectName(role)
    return widget


TIER_COLUMN, SPEC_COLUMN, STOCK_COLUMN, PRICE_COLUMN = 3, 4, 5, 6
SORT_COLUMNS = ("mpn", None, "package", "tier_rank", None, "index_stock", "index_price")
SORT_OPTIONS = (
    ("Name", "mpn"), ("Price", "index_price"), ("Package", "package"),
    ("Stock", "index_stock"),
)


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


class CircuitMark(QWidget):
    """Small circuit-board illustration for the empty catalog view."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(222, 90)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = self.palette().window().color().lightness() < 128
        blue = QColor("#78aeff" if dark else "#2969cc")
        teal = QColor("#49cdbd" if dark else "#08887f")
        painter.translate(111, 45)
        for side in (-1, 1):
            painter.save()
            painter.scale(side, side)
            for i, (length, rise) in enumerate(((77, -18), (100, -12), (88, 14), (66, 20))):
                y = i * 12 - 18
                color = blue if i in (0, 2) else teal
                painter.setPen(QPen(color, 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawLine(24, y, 42, y)
                painter.drawLine(42, y, 42 + abs(rise), y + rise)
                painter.drawLine(42 + abs(rise), y + rise, length - 3, y + rise)
                painter.drawEllipse(length - 3, y + rise - 3, 6, 6)
            painter.restore()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#245cca"))
        painter.drawRoundedRect(-27, -27, 54, 54, 10, 10)
        painter.setPen(QPen(QColor("white"), 2.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(-13, -13, 20, 20)
        painter.drawLine(4, 4, 14, 14)
        painter.end()


class ResultsTable(QTableWidget):
    """Leave room for price and stock when the details pane takes more space."""

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_columns()

    def update_columns(self):
        width = self.viewport().width()
        compact = width < 690
        # The description is also in the detail panel. Keep price and quantity visible.
        self.setColumnHidden(SPEC_COLUMN, compact and not self.isColumnHidden(PRICE_COLUMN))
        if compact == getattr(self, "_compact", None):
            return
        self._compact = compact
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch if compact
                                    else QHeaderView.ResizeMode.Interactive)
        widths = (None, 80, 72, 90, None, 86, 82) if compact else (144, 88, 84, 92, None, 92, 88)
        for column, size in enumerate(widths):
            if size:
                self.setColumnWidth(column, size)


class SearchTab(QWidget):
    # Emitted with the downloaded ZIP so the window imports it right away
    importRequested = pyqtSignal(str)
    # Emitted with user-facing messages so the window shows them in the activity log
    logMessage = pyqtSignal(str)

    def __init__(self, provider=None, config=None, store=None):
        super().__init__()
        self.provider = provider or LcscProvider()
        self.store = store or SearchStore()
        self.favorites: dict[str, FavoritePart] = self.store.load_favorites()
        self.bom: dict[str, BomItem] = self.store.load_bom()
        self.history: list[str] = self.store.load_history()
        self.download = None
        self.downloads_folder = ""
        self.import_queue: list[str] = []
        self.import_batch = None
        self.network = QNetworkAccessManager(self)
        self.pending = None
        self.details_timer = QTimer(self)
        self.details_timer.setSingleShot(True)
        self.details_timer.timeout.connect(self.load_details)
        self.details: dict[str, PartDetails] = {}
        self.query = Query("")
        self.all_parts = []
        self.parts = []
        self.selected = None
        self.view = "search"
        self.indexed = True
        self.refresh_queue: list[str] = []
        self.build_ui()
        self.update_config(config)

    def search_headers(self):
        return ("Part number", self.provider.name, "Package", "JLC tier",
                "Specifications", "JLC stock", "JLC price")

    def favorite_headers(self):
        return ("Part number", self.provider.name, "Package", "BOM",
                "Description", "LCSC stock", "From price")

    def bom_headers(self):
        return ("Part number", self.provider.name, "Package", "Qty",
                "Description", "LCSC stock", "Unit price")

    def build_ui(self):
        name = self.provider.name
        switcher = QFrame()
        switcher.setObjectName("viewSwitcher")
        view_bar = QHBoxLayout(switcher)
        view_bar.setContentsMargins(4, 4, 4, 4)
        view_bar.setSpacing(3)
        self.search_view_button = ui.button("Catalog", "search", "viewTab")
        self.favorites_button = ui.button("Favorites (0)", "star", "viewTab")
        self.bom_button = ui.button("BOM (0)", "list", "viewTab")
        self.bom_button.setToolTip("Bill of materials")
        for button, callback in (
            (self.search_view_button, self.show_search_view),
            (self.favorites_button, self.show_favorites),
            (self.bom_button, self.show_bom),
        ):
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.clicked.connect(lambda checked, action=callback: action())
            view_bar.addWidget(button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 14, 22, 14)
        layout.setSpacing(12)
        top = QHBoxLayout()
        self.page_title = ui.label(f"{name} component search", "pageTitle")
        top.addWidget(self.page_title, 1)
        top.addWidget(switcher)
        layout.addLayout(top)

        self.query_bar = QWidget()
        row = QHBoxLayout(self.query_bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.query_edit = QLineEdit()
        self.query_edit.setObjectName("partQuery")
        self.query_edit.setAccessibleName(f"Search {name} parts")
        self.query_edit.setMaxLength(160)
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.setPlaceholderText(
            f"Part number, {name} code or specifications"
        )
        self.completer_model = QStringListModel(list(self.history), self)
        completer = QCompleter(self.completer_model, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.query_edit.setCompleter(completer)
        self.query_edit.returnPressed.connect(self.search)
        self.search_button = ui.button("Search", "search", "primary")
        self.search_button.setProperty("queryButton", True)
        self.search_button.setMinimumWidth(118)
        self.search_button.clicked.connect(self.search)
        self.catalog_button = ui.button(f"{name} website", "external", "link")
        self.catalog_button.clicked.connect(
            lambda: self.open_url(self.provider.catalog_url(self.query_edit.text()))
        )
        self.catalog_button.setToolTip(f"Search the {name} website for this query")
        self.catalog_button.setEnabled(False)
        self.query_edit.textChanged.connect(self.on_query_text_changed)
        row.addWidget(self.query_edit, 1)
        row.addWidget(self.search_button)
        row.addWidget(self.catalog_button)
        layout.addWidget(self.query_bar)

        self.refresh_button = ui.button("Refresh prices", "refresh", "link")
        self.refresh_button.setAccessibleName("Refresh prices")
        self.refresh_button.setToolTip("Reload LCSC stock and prices for this list")
        self.refresh_button.clicked.connect(self.start_refresh)
        self.bom_bar = QFrame()
        self.bom_bar.setObjectName("listToolbar")
        bom_top = QHBoxLayout(self.bom_bar)
        bom_top.setContentsMargins(12, 6, 10, 6)
        bom_top.setSpacing(8)
        self.bom_select_all = QCheckBox("Select all")
        self.bom_select_all.toggled.connect(self.bom_select_all_toggled)
        bom_top.addWidget(self.bom_select_all)
        self.bom_summary = ui.label("", "muted")
        self.bom_summary.setWordWrap(False)
        self.bom_summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bom_top.addWidget(self.bom_summary, 1)
        self.bom_export_button = ui.button("Export CSV", "save", "link")
        self.bom_export_button.setToolTip("Save the BOM, with prices, to a CSV file")
        self.bom_export_button.clicked.connect(self.export_bom)
        bom_top.addWidget(self.bom_export_button)
        self.bom_csv_import_button = ui.button("Import CSV", "folder", "link")
        self.bom_csv_import_button.setToolTip(
            "Add or update BOM lines from a CSV file with LCSC numbers and quantities"
        )
        self.bom_csv_import_button.clicked.connect(self.import_bom)
        bom_top.addWidget(self.bom_csv_import_button)
        self.bom_delete_button = ui.button("Delete selected", "trash", "link")
        self.bom_delete_button.setToolTip("Remove the ticked parts from the BOM")
        self.bom_delete_button.clicked.connect(self.delete_selected_bom)
        bom_top.addWidget(self.bom_delete_button)
        self.bom_bar.hide()
        layout.addWidget(self.bom_bar)

        # Favorites toolbar
        self.favorites_bar = QFrame()
        self.favorites_bar.setObjectName("listToolbar")
        favorites_row = QHBoxLayout(self.favorites_bar)
        favorites_row.setContentsMargins(12, 6, 10, 6)
        favorites_row.setSpacing(10)
        self.favorites_select_all = QCheckBox("Select all")
        self.favorites_select_all.toggled.connect(self.favorites_select_all_toggled)
        favorites_row.addWidget(self.favorites_select_all)
        self.favorites_summary = ui.label("", "muted")
        self.favorites_summary.setWordWrap(False)
        self.favorites_summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        favorites_row.addWidget(self.favorites_summary, 1)
        self.favorites_remove_button = ui.button("Remove selected", "trash", "link")
        self.favorites_remove_button.setToolTip("Remove the checked parts from Favorites only")
        self.favorites_remove_button.clicked.connect(self.remove_selected_favorites)
        favorites_row.addWidget(self.favorites_remove_button)
        self.favorites_bar.hide()
        layout.addWidget(self.favorites_bar)

        self.empty = QWidget()
        center = QVBoxLayout(self.empty)
        center.setContentsMargins(0, 4, 0, 0)
        center.setSpacing(16)
        self.intro = QFrame()
        self.intro.setObjectName("catalogIntro")
        intro = QHBoxLayout(self.intro)
        intro.setContentsMargins(22, 15, 20, 15)
        copy = QVBoxLayout()
        copy.setSpacing(6)
        copy.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.message = label("", "partTitle")
        self.empty_hint = label("", "muted")
        copy.addWidget(self.message)
        copy.addWidget(self.empty_hint)
        intro.addLayout(copy, 1)
        self.circuit = CircuitMark()
        intro.addWidget(self.circuit)
        self.empty_action = ui.button("Search catalog", "search", "primary")
        self.empty_action.clicked.connect(lambda: self.show_search_view())
        intro.addWidget(self.empty_action)
        center.addWidget(self.intro)
        self.suggestions = QWidget()
        suggestions = QVBoxLayout(self.suggestions)
        suggestions.setContentsMargins(0, 0, 0, 0)
        suggestions.setSpacing(10)
        suggestions.addWidget(ui.label("Example searches", "sectionTitle"))
        examples = QHBoxLayout()
        examples.setSpacing(10)
        for query in self.provider.examples:
            examples.addWidget(self.example_button(query), 1)
        suggestions.addLayout(examples)
        center.addWidget(self.suggestions)
        self.recent = QWidget()
        self.recent_row = QHBoxLayout(self.recent)
        self.recent_row.setContentsMargins(0, 0, 0, 0)
        self.recent_row.setSpacing(8)
        center.addWidget(self.recent)
        center.addStretch()
        layout.addWidget(self.empty, 1)

        self.results = QWidget()
        columns = QHBoxLayout(self.results)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)
        left = QVBoxLayout()
        tools = QHBoxLayout()
        tools.setSpacing(10)
        self.count = label("", "emphasis")
        tools.addWidget(self.count, 1)
        self.count.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.bom_cost = QFrame()
        self.bom_cost.setObjectName("bomCost")
        cost_row = QHBoxLayout(self.bom_cost)
        cost_row.setContentsMargins(14, 6, 14, 6)
        cost_caption = QVBoxLayout()
        cost_caption.setSpacing(0)
        cost_caption.addWidget(label("Total BOM cost", "bomCaption"))
        self.bom_unpriced = ui.label("", "bomUnpriced")
        cost_caption.addWidget(self.bom_unpriced)
        cost_row.addLayout(cost_caption)
        self.bom_total_label = ui.label("", "bomTotal")
        self.bom_total_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        cost_row.addWidget(self.bom_total_label, 1)
        tools.addWidget(self.bom_cost, 1)
        tools.addWidget(self.refresh_button)
        self.assembly = ui.button("JLC assembly", "settings", "assembly")
        menu = QMenu(self.assembly)
        menu.setObjectName("assemblyOptions")
        self.basic_filter = menu.addAction("Basic / Preferred")
        self.stock_filter = menu.addAction("In JLC stock")
        for option in (self.basic_filter, self.stock_filter):
            option.setCheckable(True)
            option.toggled.connect(self.apply_filters)
        self.assembly.setMenu(menu)
        tools.addWidget(self.assembly)
        self.sort_label = ui.label("Sort by", "muted")
        tools.addWidget(self.sort_label)
        self.order = QComboBox()
        for title, field in SORT_OPTIONS:
            self.order.addItem(title, field)
        # Sorting by the JLC tier header selects index -1, outside the four common choices.
        self.order.setPlaceholderText("JLC tier")
        self.order.setAccessibleName("Sort results by")
        self.order.setToolTip("Sort results by")
        self.order.currentIndexChanged.connect(self.change_order)
        self.order.setMinimumWidth(110)
        tools.addWidget(self.order)
        self.direction = QPushButton("↑")
        self.direction.setObjectName("sortDirection")
        self.direction.setFixedSize(35, 35)
        self.direction.setToolTip("Sort ascending")
        self.direction.setCheckable(True)
        self.direction.clicked.connect(self.sort_parts)
        tools.addWidget(self.direction)
        left.addLayout(tools)

        self.table = ResultsTable(0, len(SORT_COLUMNS))
        self.table.setHorizontalHeaderLabels(self.search_headers())
        for col in (STOCK_COLUMN, PRICE_COLUMN):
            self.table.horizontalHeaderItem(col).setToolTip(
                "JLCSearch estimate. Select a row for LCSC stock and quantity pricing."
            )
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(39)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(SPEC_COLUMN, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(60)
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
        self.table.itemChanged.connect(self.checked_row_changed)
        left.addWidget(self.table, 2)
        self.previews = PreviewStrip()
        left.addWidget(self.previews, 1)
        columns.addLayout(left, 2)
        right = QVBoxLayout()
        details = QFrame()
        details.setObjectName("card")
        details_layout = QVBoxLayout(details)
        details_layout.setContentsMargins(12, 9, 12, 12)
        details_layout.setSpacing(6)
        self.panel = self.build_details(details_layout)
        right.addWidget(details, 1)
        self.download_button = ui.button("Import to KiCad", "download", "primary")
        self.download_button.setEnabled(False)
        self.download_button.clicked.connect(self.start_download)
        right.addWidget(self.download_button)
        columns.addLayout(right, 1)
        layout.addWidget(self.results, 1)
        self.download_status = label("", "emphasis")
        self.download_status.hide()
        layout.addWidget(self.download_status)
        self.source_note = ""
        self.status = label(self.source_note, "muted")
        layout.addWidget(self.status)
        self.status_timer = QTimer(self)
        self.status_timer.setSingleShot(True)
        self.status_timer.timeout.connect(lambda: self.status.setText(self.source_note))
        self.update_favorites_button()
        self.update_bom_button()
        self.sync_view_buttons()
        self.reset_search()

    def example_button(self, query):
        examples = {
            "buck 3.3v": ("Buck converters", "Step-down converter", "#2260c9", "#e7f0ff"),
            "10k ohm 0603": ("Resistors", "Resistance and size", "#08786f", "#dcf6ef"),
            "100nF 0402": ("Capacitors", "Capacitance and size", "#694ac2", "#eeeafd"),
        }
        glyph, caption, ink, tint = examples.get(
            query, ("Microcontrollers", f"{self.provider.name} part number", "#ac5811", "#fff1dc")
        )
        button = QPushButton()
        button.setObjectName("exampleCard")
        button.setAccessibleName(f"Search for {query}")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.clicked.connect(lambda: self.try_example(query))
        contents = QVBoxLayout(button)
        contents.setContentsMargins(15, 13, 15, 13)
        contents.setSpacing(3)
        mark = QLabel()
        mark.setPixmap(ui.icon(glyph, ink, tint).pixmap(32, 32))
        for child in (mark, ui.label(query, "sectionTitle"), ui.label(caption, "muted")):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            contents.addWidget(child)
        return button

    def show_recent_queries(self):
        while self.recent_row.count():
            widget = self.recent_row.takeAt(0).widget()
            if widget:
                widget.hide()
                widget.deleteLater()
        self.recent.setVisible(bool(self.history))
        if not self.history:
            return
        self.recent_row.addWidget(ui.label("Recent searches", "muted"))
        for query in self.history[:4]:
            button = QPushButton()
            text = button.fontMetrics().elidedText(query, Qt.TextElideMode.ElideRight, 130)
            button.setText(text.replace("&", "&&"))
            button.setToolTip(query)
            button.setObjectName("example")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked, q=query: self.try_example(q))
            self.recent_row.addWidget(button)
        self.recent_row.addStretch()

    def build_details(self, container):
        name = self.provider.name
        scroll = QScrollArea()
        scroll.setObjectName("plain")
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(294)
        container.addWidget(scroll, 1)
        content = QWidget()
        content.setObjectName("details")
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(3, 3, 3, 2)
        layout.setSpacing(6)
        self.title = label("", "partTitle")
        self.maker = label("", "muted")
        self.copy_mpn = ui.button("", "copy", "copyPart")
        self.copy_code = ui.button("", "copy", "copyPart")
        self.copy_code.clicked.connect(lambda: self.copy_value(self.selected.code))
        self.copy_mpn.clicked.connect(lambda: self.copy_value(self.selected.mpn))
        for field, copy_button, tip in (
            (self.title, self.copy_mpn, "Copy manufacturer part number"),
            (self.maker, self.copy_code, f"Copy {name} number"),
        ):
            row = QHBoxLayout()
            copy_button.setFixedSize(26, 26)
            copy_button.setAccessibleName(tip)
            copy_button.setToolTip(tip)
            row.addWidget(field, 1)
            row.addWidget(copy_button)
            layout.addLayout(row)
        self.photo = QLabel()
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.description = label()
        info = QHBoxLayout()
        info.setSpacing(10)
        info.addWidget(self.photo)
        info.addWidget(self.description, 1)
        layout.addLayout(info)
        self.stock = label("", "emphasis")
        self.prices = label()
        self.prices.setTextFormat(Qt.TextFormat.RichText)
        self.prices.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.stock)
        layout.addWidget(self.prices)
        self.datasheet = ui.button("Datasheet", "file", "link")
        self.datasheet.clicked.connect(
            lambda: self.open_url(self.details[self.selected.code].datasheet)
        )
        self.product = ui.button(f"Open on {name}", "external", "link")
        self.product.clicked.connect(self.open_product)
        links = QHBoxLayout()
        links.setSpacing(4)
        links.addWidget(self.datasheet)
        links.addWidget(self.product)
        layout.addLayout(links)
        layout.addStretch()
        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        container.addWidget(divider)

        # BOM row: quantity and the button that adds or updates this part
        self.quantity_spin = QSpinBox()
        self.quantity_spin.setRange(1, 99999)
        self.quantity_spin.setValue(1)
        self.quantity_spin.setFixedWidth(84)
        self.quantity_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.quantity_spin.setAccessibleName("BOM quantity")
        self.quantity_spin.setToolTip("Quantity for this part in the BOM")
        self.bom_add_button = QPushButton("Add to BOM")
        self.bom_add_button.clicked.connect(self.add_to_bom)
        bom_row = QHBoxLayout()
        bom_row.setSpacing(6)
        bom_row.addWidget(ui.label("Qty", "muted"))
        bom_row.addWidget(self.quantity_spin)
        bom_row.addWidget(self.bom_add_button, 1)
        container.addLayout(bom_row)

        self.favorite_button = QPushButton("☆ Add to favorites")
        self.favorite_button.setObjectName("savePart")
        self.favorite_button.setCheckable(True)
        self.favorite_button.clicked.connect(self.toggle_favorite)
        container.addWidget(self.favorite_button)
        self.remove_bom_button = ui.button("Remove from BOM", "trash", "link")
        self.remove_bom_button.clicked.connect(self.remove_from_bom)
        self.remove_bom_button.hide()
        container.addWidget(self.remove_bom_button)
        return scroll

    def update_config(self, config):
        self.downloads_folder = config.downloads_folder if config else ""
        self.update_primary_action()

    def on_query_text_changed(self, text):
        # Typing only updates the controls: searches start on Enter or the Search button
        self.catalog_button.setEnabled(bool(text.strip()))
        if not text and self.view == "search":
            self.reset_search()

    def set_query_text(self, text):
        self.query_edit.blockSignals(True)
        self.query_edit.setText(text)
        self.query_edit.blockSignals(False)
        self.catalog_button.setEnabled(bool(text.strip()))

    def remember_query(self, query):
        if not query:
            return
        self.history = self.store.remember(query)
        self.completer_model.setStringList(list(self.history))

    def search(self):
        self.run_search(record=True)

    def run_search(self, record):
        query = self.query_edit.text().strip()
        self.cancel_request()
        self.leave_views()
        self.all_parts = []
        self.parts = []
        self.table.setRowCount(0)
        self.details.clear()
        if not query:
            self.reset_search()
            return
        if record:
            self.remember_query(query)
        code = self.provider.exact_code(query)
        if code:
            self.indexed = False
            self.query = Query(code)
            self.show_message(f"Looking up {code} on {self.provider.name}…")
            self.request(self.provider.details_url(code),
                         lambda data: self.receive_details(code, data, direct=True))
        else:
            self.indexed = True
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
        self.sync_view_buttons()
        self.all_parts = list(parts)
        if self.view in ("favorites", "bom"):
            self.indexed = True
            hidden = False
        else:
            self.indexed = not self.provider.exact_code(self.query.keywords)
            hidden = not self.indexed
        for column in (STOCK_COLUMN, PRICE_COLUMN):
            self.table.setColumnHidden(column, hidden)
        self.table.update_columns()
        self.assembly.setVisible(self.view == "search" and self.indexed)
        self.set_source_note()
        self.apply_filters()

    def apply_filters(self, *_):
        if self.view in ("favorites", "bom"):
            self.parts = list(self.all_parts)
        else:
            parts = list(self.all_parts)
            if self.indexed and self.basic_filter.isChecked():
                parts = [part for part in parts if part.is_basic or part.is_preferred]
            if self.indexed and self.stock_filter.isChecked():
                parts = [part for part in parts
                         if (part.index_stock or 0) > 0 or part.in_stock is True]
            self.parts = parts
        active = sum(option.isChecked() for option in (self.basic_filter, self.stock_filter))
        self.assembly.setText(f"JLC assembly ({active})" if active else "JLC assembly")
        self.update_count()
        self.order.setEnabled(len(self.parts) > 1)
        self.direction.setEnabled(len(self.parts) > 1)
        self.sort_parts()

    def update_count(self):
        shown = len(self.parts)
        if self.view == "favorites":
            self.count.setText("1 favorite" if shown == 1 else f"Favorites  ·  {shown}")
            return
        if self.view == "bom":
            total = sum(record.quantity for record in self.bom.values())
            self.count.setText(f"BOM  ·  {shown} parts  ·  {total:,} pcs")
            return
        count = "1 match" if shown == 1 else f"{shown} matches"
        if shown != len(self.all_parts):
            count = f"{shown} shown of {len(self.all_parts)}"
        category = self.query.category
        summary = f"{category}  ·  {count}" if category else count
        self.count.setText(count if shown != len(self.all_parts) else summary)
        self.count.setToolTip(summary)

    def sort_field(self):
        return self.order.currentData() or "tier_rank"

    def sort_column(self, column):
        field = SORT_COLUMNS[column]
        if field is None or (column == TIER_COLUMN and self.view != "search"):
            return
        if self.sort_field() == field:
            self.direction.click()
        else:
            self.order.setCurrentIndex(self.order.findData(field))

    def change_order(self):
        self.direction.setChecked(self.order.currentData() == "index_stock")
        self.sort_parts()

    def row_values(self, part):
        if self.view == "favorites":
            summary = part.description
        else:
            summary = part.specs.summary() or part.description
        stock = f"{part.index_stock:,}" if part.index_stock is not None else ""
        price = f"${part.index_price:.6f}".rstrip("0").rstrip(".") if part.index_price else ""
        mpn = part.mpn
        if part.code in self.favorites:
            mpn = f"★ {mpn}" if mpn else "★"
        if self.view == "favorites":
            record = self.bom.get(part.code)
            tier = f"×{record.quantity:,}" if record else ""
        else:
            tier = part.tier if self.view == "search" else ""
        return (mpn or "—", part.code, part.package or "—", tier or "—",
                summary or "—", stock or "—", price or "—")

    def fill_row(self, row, part):
        for column, value in enumerate(self.row_values(part)):
            item = QTableWidgetItem(value)
            if column in (STOCK_COLUMN, PRICE_COLUMN):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            tip = part.description if column == SPEC_COLUMN else value
            item.setToolTip(f"<p>{escape(tip)}</p>")
            if column == 0:
                record = self.favorites.get(part.code) if self.view == "favorites" else None
                if record is not None:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked if record.selected
                                       else Qt.CheckState.Unchecked)
                item.setData(Qt.ItemDataRole.UserRole, part)
            self.table.setItem(row, column, item)

    def fill_bom_row(self, row, part):
        record = self.bom.get(part.code)
        if record is None:
            self.fill_row(row, part)
            return
        name = part.mpn or part.code
        if part.code in self.favorites:
            name = f"★ {name}"
        stock = f"{record.stock:,}" if record.stock is not None else "—"
        price = self.format_unit_price(self.bom_unit_price(record))
        values = (name, part.code, part.package or "—", "", part.description or "—", stock, price)
        for column, value in enumerate(values):
            if column == 3:
                continue
            item = QTableWidgetItem(value)
            if column in (STOCK_COLUMN, PRICE_COLUMN):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            tip = part.description if column == SPEC_COLUMN else value
            item.setToolTip(f"<p>{escape(tip)}</p>")
            if column == 0:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if record.selected else Qt.CheckState.Unchecked)
                item.setData(Qt.ItemDataRole.UserRole, part)
            self.table.setItem(row, column, item)
        spin = QSpinBox()
        spin.setRange(1, 99999)
        spin.setValue(record.quantity)
        spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        spin.setAccessibleName(f"Quantity for {part.code}")
        spin.valueChanged.connect(lambda value, code=part.code: self.set_bom_quantity(code, value))
        self.table.setCellWidget(row, 3, spin)

    def sort_parts(self):
        field = self.sort_field()
        descending = self.direction.isChecked()
        self.direction.setText("↓" if descending else "↑")
        self.direction.setToolTip("Sort ascending" if descending else "Sort descending")
        header = self.table.horizontalHeader()
        header.setSortIndicatorShown(bool(field) and field in SORT_COLUMNS)
        if field and field in SORT_COLUMNS:
            header.setSortIndicator(SORT_COLUMNS.index(field), Qt.SortOrder.DescendingOrder
                                    if descending else Qt.SortOrder.AscendingOrder)
        parts = sorted_parts(self.parts, field, descending)
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(0)
            self.table.setRowCount(len(parts))
            for row, part in enumerate(parts):
                if self.view == "bom":
                    self.fill_bom_row(row, part)
                else:
                    self.fill_row(row, part)
        finally:
            self.table.blockSignals(False)
        if parts:
            self.table.setCurrentCell(0, 0)
        else:
            self.cancel_request()
            self.selected = None
            self.previews.select("")
            self.render_details(None)
            self.description.setText("Open JLC assembly and clear an option to see more parts.")

    def select_part(self, row, column, previous, previous_column):
        if row == previous:
            return
        if not self.refresh_queue:
            self.cancel_request()
        self.panel.verticalScrollBar().setValue(0)
        self.selected = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) if row >= 0 else None
        record = self.bom.get(self.selected.code) if self.selected else None
        self.quantity_spin.setValue(record.quantity if record else 1)
        self.previews.select(self.selected.code if self.selected else "")
        cached = self.details.get(self.selected.code) if self.selected else None
        self.render_details(cached)
        if self.selected and not cached and not self.refresh_queue:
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
        self.update_primary_action()
        self.copy_code.setEnabled(bool(part))
        self.copy_mpn.setEnabled(bool(part and part.mpn))
        self.datasheet.setEnabled(bool(details and details.datasheet))
        is_favorite = bool(part and part.code in self.favorites)
        self.favorite_button.setText("★ Remove from favorites" if is_favorite else "☆ Add to favorites")
        self.favorite_button.setChecked(is_favorite)
        self.favorite_button.setEnabled(bool(part))
        record = self.bom.get(part.code) if part else None
        self.bom_add_button.setText(f"Update BOM (×{record.quantity})" if record else "Add to BOM")
        self.bom_add_button.setEnabled(bool(part))
        self.remove_bom_button.setVisible(record is not None)
        self.quantity_spin.setEnabled(bool(part))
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
            self.remember_favorite_details(details)
            self.remember_bom_details(details)
            if details.image:
                self.request(details.image, self.display_photo, image=True)

    def display_photo(self, raw):
        photo = QPixmap()
        if photo.loadFromData(raw, "JPEG"):
            self.photo.setPixmap(photo.scaled(78, 78, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
            self.photo.show()

    def update_primary_action(self):
        # The blue button: imports one part normally, or the ticked lines in the
        # Favorites and BOM views
        if self.view in ("favorites", "bom"):
            records = self.bom if self.view == "bom" else self.favorites
            ticked = any(record.selected for record in records.values())
            busy = self.download is not None or self.import_batch is not None
            self.download_button.setText(
                "Import selected to KiCad" if ticked else "Import to KiCad"
            )
            self.download_button.setToolTip(
                "Download and import the ticked parts into your library" if ticked
                else "Tick rows below to choose what to import"
            )
            self.download_button.setEnabled(ticked and not busy)
            return
        self.download_button.setText("Import to KiCad")
        self.download_button.setToolTip(
            f"Download the KiCad ZIP from EasyEDA into {self.downloads_folder or 'the watch folder'} "
            "and import it into your library."
        )
        self.download_button.setEnabled(bool(self.selected) and self.download is None)

    def begin_download(self, code):
        # Shared by the details button and the BOM batch; one transfer at a time
        self.download = PartDownload(code, self.downloads_folder)
        self.download.finished.connect(self.download_finished)
        self.download_button.setEnabled(False)
        self.download_button.setText(f"Downloading {code}…")
        QThreadPool.globalInstance().start(self.download.run)

    def start_download(self):
        if self.view == "bom":
            # The BOM button imports every ticked line, not just the highlighted row
            self.import_selected_bom()
            return
        if self.view == "favorites":
            self.import_selected_favorites()
            return
        if self.download or not self.selected:
            return
        # Snapshot the part and destination. Browsing can continue during the transfer.
        message = f"Downloading {self.selected.code} from EasyEDA…"
        self.download_status.setText(message)
        self.download_status.show()
        self.logMessage.emit(message)
        self.begin_download(self.selected.code)

    def download_finished(self, path, has_model, error):
        job = self.download
        self.download = None
        self.update_primary_action()
        batch = self.import_batch
        if error:
            message = f"Download failed for {job.code}. {error}"
            self.download_status.setText(message)
            self.logMessage.emit(message)
            if batch is not None:
                batch["failed"].append(job.code)
                self.continue_import()
            return
        message = f"Saved {Path(path).name} to {job.folder}."
        if not has_model:
            message += " No 3D model was available."
        self.download_status.setText(message + " Importing into your library…")
        self.logMessage.emit(message)
        # Importing is the point of the button, so always request it from the window
        self.importRequested.emit(str(path))
        if batch is not None:
            batch["done"].append(job.code)
            self.continue_import()

    def try_example(self, query):
        self.set_query_text(query)
        self.search()

    def reset_search(self, message="Find a component"):
        self.set_query_text("")
        self.leave_views()
        self.cancel_request()
        self.all_parts, self.parts = [], []
        self.table.setRowCount(0)
        self.selected = None
        self.previews.select("")
        self.render_details(None)
        self.show_message(message)
        self.update_primary_action()
        self.query_edit.setFocus()

    def show_message(self, message):
        self.previews.select("")
        self.results.hide()
        catalog = self.view == "search"
        self.message.setText(message)
        self.empty_action.setVisible(not catalog)
        self.circuit.setVisible(catalog)
        self.suggestions.setVisible(catalog)
        if catalog:
            self.empty_hint.setText("Type a part number or combine a value, package and rating. Try an example below.")
            self.show_recent_queries()
        else:
            self.recent.hide()
            self.empty_hint.setText(
                "Use the star in a part’s details to save it here." if self.view == "favorites" else
                "Add a part from the catalog or choose Import CSV above."
            )
        self.empty.show()
        self.set_source_note()

    def cancel_request(self):
        self.details_timer.stop()
        if self.pending is not None:
            reply, self.pending = self.pending, None
            reply.abort()

    # -- saved lists: favourites and BOM ---------------------------------

    def update_favorites_button(self):
        self.favorites_button.setText(f"Favorites ({len(self.favorites)})")
        self.update_favorites_actions()

    def update_favorites_actions(self):
        selected = [record for record in self.favorites.values() if record.selected]
        self.favorites_select_all.blockSignals(True)
        self.favorites_select_all.setChecked(
            bool(self.favorites) and len(selected) == len(self.favorites)
        )
        self.favorites_select_all.blockSignals(False)
        self.favorites_remove_button.setEnabled(bool(selected) and self.import_batch is None)
        noun = "favorite" if len(self.favorites) == 1 else "favorites"
        self.favorites_summary.setText(
            f"{len(self.favorites)} {noun}  ·  {len(selected)} selected"
        )
        self.update_primary_action()

    def favorites_select_all_toggled(self, checked):
        for record in self.favorites.values():
            record.selected = bool(checked)
        self.store.save_favorites(self.favorites)
        self.update_favorites_actions()
        if self.view == "favorites":
            self.apply_filters()

    def remove_selected_favorites(self):
        if self.view != "favorites" or self.import_batch is not None:
            return
        codes = [code for code, record in self.favorites.items() if record.selected]
        if not codes:
            return
        noun = "part" if len(codes) == 1 else "parts"
        answer = QMessageBox.question(
            self, "Remove from Favorites",
            f"Remove {len(codes)} selected {noun} from Favorites?\n\n"
            "Your BOM and KiCad libraries will stay unchanged.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        for code in codes:
            del self.favorites[code]
        self.store.save_favorites(self.favorites)
        self.update_favorites_button()
        self.show_favorites()

    def update_bom_button(self):
        self.bom_button.setText(f"BOM ({len(self.bom)})")

    def set_source_note(self):
        self.status_timer.stop()
        if self.results.isHidden():
            self.source_note = ""
        elif self.view == "favorites":
            self.source_note = "Check parts to import or remove from Favorites. Prices show the lowest listed LCSC unit price."
        elif self.view == "bom":
            self.source_note = "Edit quantities in the table. The total includes all priced lines. Check the parts to import."
        elif not self.indexed:
            self.source_note = ""
        else:
            self.source_note = "JLC stock and prices are estimates. Select a part for LCSC stock and quantity pricing."
        self.status.setText(self.source_note)
        self.status.setVisible(bool(self.source_note) or not self.results.isHidden())

    def sync_view_buttons(self):
        catalog = self.view == "search"
        self.page_title.setText({
            "search": f"{self.provider.name} component search",
            "favorites": "Favorites",
            "bom": "Bill of materials",
        }[self.view])
        self.query_bar.setVisible(catalog)
        self.count.setVisible(self.view != "bom")
        self.bom_cost.setVisible(self.view == "bom")
        self.refresh_button.setText("" if self.view == "bom" else "Refresh prices")
        self.refresh_button.setVisible(not catalog)
        if not catalog and self.sort_field() == "tier_rank":
            self.order.blockSignals(True)
            self.order.setCurrentIndex(0)
            self.order.blockSignals(False)
            self.direction.setChecked(False)
        self.search_view_button.setChecked(self.view == "search")
        self.favorites_button.setChecked(self.view == "favorites")
        self.bom_button.setChecked(self.view == "bom")

    def show_search_view(self):
        # Switching back re-runs the last query so the results are there again
        if self.query_edit.text().strip():
            self.run_search(record=False)
        else:
            self.reset_search()

    def update_bom_actions(self):
        selected = [record for record in self.bom.values() if record.selected]
        busy = self.download is not None or self.import_batch is not None
        self.bom_delete_button.setEnabled(bool(selected) and self.import_batch is None)
        self.bom_export_button.setEnabled(bool(self.bom))
        self.bom_csv_import_button.setEnabled(self.import_batch is None)
        self.bom_select_all.blockSignals(True)
        self.bom_select_all.setChecked(bool(self.bom) and len(selected) == len(self.bom))
        self.bom_select_all.blockSignals(False)
        total = sum(record.quantity for record in self.bom.values())
        self.bom_summary.setText(
            f"{len(self.bom)} lines  ·  {total:,} pcs  ·  {len(selected)} selected"
        )
        self.update_bom_total()
        self.update_primary_action()

    @staticmethod
    def bom_unit_price(record):
        # Use the LCSC price break that applies to the needed quantity
        if record.prices:
            ordered = sorted(record.prices)
            unit = ordered[0][1]
            for step, price in ordered:
                if step <= record.quantity:
                    unit = price
                else:
                    break
            return Decimal(str(unit))
        if record.price:
            try:
                return Decimal(record.price)
            except InvalidOperation:
                return None
        return None

    def bom_total(self):
        total = Decimal(0)
        for record in self.bom.values():
            unit = self.bom_unit_price(record)
            if unit is not None:
                total += unit * record.quantity
        return total

    @staticmethod
    def format_unit_price(price):
        if price is None:
            return "—"
        return f"${price:.6f}".rstrip("0").rstrip(".")

    @staticmethod
    def format_money(amount):
        if 0 < amount < Decimal("0.01"):
            return f"${amount:.4f}"
        return f"${amount:,.2f}"

    def update_bom_total(self):
        total = self.bom_total()
        unpriced = sum(1 for record in self.bom.values() if self.bom_unit_price(record) is None)
        amount = "—" if unpriced and unpriced == len(self.bom) else f"≈ {self.format_money(total)}"
        self.bom_total_label.setText(amount)
        self.bom_unpriced.setText(f"{unpriced} unpriced")
        self.bom_unpriced.setVisible(bool(unpriced))
        self.bom_cost.setToolTip(
            "Estimated total from LCSC price breaks for the listed quantities. "
            "Excludes shipping, taxes and assembly."
            + (" Some lines have no LCSC price yet. Refresh to update."
               if unpriced else "")
        )

    def enter_favorites_view(self):
        self.leave_views()
        self.view = "favorites"
        self.bom_bar.hide()
        self.favorites_bar.show()
        self.refresh_button.show()
        self.table.setHorizontalHeaderLabels(self.favorite_headers())
        for column in (STOCK_COLUMN, PRICE_COLUMN):
            self.table.setColumnHidden(column, False)
        self.sync_view_buttons()
        self.update_favorites_actions()

    def enter_bom_view(self):
        self.leave_views()
        self.view = "bom"
        self.refresh_button.show()
        self.bom_bar.show()
        self.table.setHorizontalHeaderLabels(self.bom_headers())
        for column in (STOCK_COLUMN, PRICE_COLUMN):
            self.table.setColumnHidden(column, False)
        self.sync_view_buttons()
        self.update_bom_actions()

    def leave_views(self):
        if self.view == "search":
            return
        self.view = "search"
        self.refresh_queue.clear()
        self.refresh_button.hide()
        self.refresh_button.setEnabled(True)
        self.bom_bar.hide()
        self.favorites_bar.hide()
        self.table.setHorizontalHeaderLabels(self.search_headers())
        self.sync_view_buttons()
        self.update_primary_action()

    def show_favorites(self):
        self.cancel_request()
        self.enter_favorites_view()
        parts = [self.favorite_part(record) for record in self.favorites.values()]
        if not parts:
            self.refresh_queue.clear()
            self.all_parts, self.parts = [], []
            self.table.setRowCount(0)
            self.selected = None
            self.render_details(None)
            self.favorites_bar.hide()
            self.show_message("No favorites yet")
            return
        self.query = Query("")
        self.refresh_queue = [part.code for part in parts]
        self.show_parts(parts)
        self.start_refresh()

    def show_bom(self, refresh=True):
        self.cancel_request()
        self.enter_bom_view()
        parts = [self.favorite_part(record) for record in self.bom.values()]
        self.query = Query("")
        if not parts:
            # Stay in the BOM view so Import CSV stays reachable from an empty list
            self.refresh_queue = []
            self.all_parts, self.parts = [], []
            self.table.setRowCount(0)
            self.selected = None
            self.previews.select("")
            self.render_details(None)
            self.show_message("Your BOM is empty")
            self.update_count()
            self.update_bom_actions()
            return
        self.refresh_queue = [part.code for part in parts] if refresh else []
        self.show_parts(parts)
        self.update_bom_actions()
        if refresh:
            self.start_refresh()

    @staticmethod
    def lowest_price(details):
        if details is None or not details.prices:
            return ""
        return str(min(price for _, price in details.prices))

    @staticmethod
    def favorite_part(record):
        price = None
        if record.price:
            try:
                price = Decimal(record.price)
            except InvalidOperation:
                price = None
        return Part(record.code, record.mpn, record.package, record.description,
                    specifications(record.description), record.stock, price)

    def toggle_favorite(self):
        part = self.selected
        if not part:
            return
        if part.code in self.favorites:
            del self.favorites[part.code]
        else:
            details = self.details.get(part.code)
            self.favorites[part.code] = FavoritePart(
                code=part.code, mpn=part.mpn, package=part.package,
                description=part.description,
                stock=details.stock if details else None,
                price=self.lowest_price(details),
            )
        self.store.save_favorites(self.favorites)
        self.update_favorites_button()
        if self.view == "favorites":
            self.show_favorites()
        else:
            self.refresh_star(part.code)
            self.render_details(self.details.get(part.code))

    def refresh_star(self, code):
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            part = item.data(Qt.ItemDataRole.UserRole) if item else None
            if part is not None and part.code == code:
                item.setText(self.row_values(part)[0])
                return

    def remember_favorite_details(self, details):
        code = details.part.code
        record = self.favorites.get(code)
        if record is None:
            return
        stock = details.stock
        price = self.lowest_price(details)
        changed = record.stock != stock or record.price != price
        record.stock = stock
        record.price = price
        for name in ("mpn", "package", "description"):
            value = getattr(details.part, name)
            if value:
                setattr(record, name, value)
        if changed:
            self.store.save_favorites(self.favorites)
        self.refresh_favorite_row(code)

    def refresh_favorite_row(self, code):
        if self.view != "favorites":
            return
        record = self.favorites.get(code)
        if record is None:
            return
        part = self.favorite_part(record)
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            current = item.data(Qt.ItemDataRole.UserRole) if item else None
            if current is None or current.code != code:
                continue
            self.fill_row(row, part)
            self.all_parts = [part if entry.code == code else entry for entry in self.all_parts]
            self.parts = [part if entry.code == code else entry for entry in self.parts]
            if self.selected is not None and self.selected.code == code:
                self.selected = part
            return

    def start_refresh(self):
        if self.view not in ("favorites", "bom"):
            return
        if not self.refresh_queue:
            records = self.favorites if self.view == "favorites" else self.bom
            self.refresh_queue = [record.code for record in records.values()]
        if not self.refresh_queue:
            return
        self.refresh_button.setEnabled(False)
        self.refresh_next()

    def refresh_next(self):
        if self.view not in ("favorites", "bom"):
            self.refresh_queue.clear()
            return
        if not self.refresh_queue:
            self.refresh_button.setEnabled(True)
            self.status.setText(self.source_note)
            return
        code = self.refresh_queue[0]
        self.status.setText(f"Refreshing {self.view} from {self.provider.name}: {code}…")
        self.request(self.provider.details_url(code),
                     lambda data, current=code: self.receive_favorite_details(current, data))

    def receive_favorite_details(self, code, data):
        if self.refresh_queue and self.refresh_queue[0] == code:
            self.refresh_queue.pop(0)
        try:
            details = self.provider.parse_details(data or {}, code)
        except ValueError:
            details = None
        if details is not None:
            self.details[code] = details
            self.remember_favorite_details(details)
            self.remember_bom_details(details)
            if self.selected is not None and self.selected.code == code:
                self.render_details(details)
        self.refresh_next()

    # -- BOM lines -------------------------------------------------------

    def add_to_bom(self):
        part = self.selected
        if not part:
            return
        quantity = self.quantity_spin.value()
        details = self.details.get(part.code)
        prices = [(int(step), float(unit)) for step, unit in details.prices] if details else []
        record = self.bom.get(part.code)
        if record is None:
            self.bom[part.code] = BomItem(
                code=part.code, mpn=part.mpn, package=part.package,
                description=part.description, quantity=quantity,
                stock=details.stock if details else None,
                price=self.lowest_price(details),
                selected=True,
                prices=prices,
            )
        else:
            record.quantity = quantity
            record.mpn = part.mpn or record.mpn
            record.package = part.package or record.package
            record.description = part.description or record.description
            if details:
                record.stock = details.stock
                record.price = self.lowest_price(details) or record.price
                record.prices = prices
        self.store.save_bom(self.bom)
        self.update_bom_button()
        if self.view == "bom":
            self.show_bom(refresh=False)
        else:
            self.render_details(self.details.get(part.code))

    def remove_from_bom(self):
        part = self.selected
        if not part or part.code not in self.bom:
            return
        del self.bom[part.code]
        self.store.save_bom(self.bom)
        self.update_bom_button()
        if self.view == "bom":
            self.show_bom(refresh=False)
            return
        self.render_details(self.details.get(part.code))
        self.refresh_favorite_row(part.code)

    def set_bom_quantity(self, code, value):
        record = self.bom.get(code)
        if record is None or record.quantity == value:
            return
        record.quantity = value
        self.store.save_bom(self.bom)
        self.update_count()
        self.update_bom_actions()
        self.update_bom_price_cell(code)
        if self.selected is not None and self.selected.code == code:
            self.quantity_spin.setValue(value)

    def update_bom_price_cell(self, code):
        # Changing the quantity changes the LCSC price break, so refresh that cell too
        if self.view != "bom":
            return
        record = self.bom.get(code)
        if record is None:
            return
        text = self.format_unit_price(self.bom_unit_price(record))
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            part = item.data(Qt.ItemDataRole.UserRole) if item else None
            if part is not None and part.code == code:
                cell = self.table.item(row, PRICE_COLUMN)
                if cell is not None:
                    self.table.blockSignals(True)
                    try:
                        cell.setText(text)
                    finally:
                        self.table.blockSignals(False)
                return

    def checked_row_changed(self, item):
        if item.column() != 0 or self.view not in ("bom", "favorites"):
            return
        part = item.data(Qt.ItemDataRole.UserRole)
        if self.view == "favorites":
            record = self.favorites.get(part.code) if part else None
            if record is None:
                return
            record.selected = item.checkState() == Qt.CheckState.Checked
            self.store.save_favorites(self.favorites)
            self.update_favorites_actions()
            return
        record = self.bom.get(part.code) if part else None
        if record is None:
            return
        record.selected = item.checkState() == Qt.CheckState.Checked
        self.store.save_bom(self.bom)
        self.update_bom_actions()

    def bom_select_all_toggled(self, checked):
        for record in self.bom.values():
            record.selected = bool(checked)
        self.store.save_bom(self.bom)
        self.update_bom_actions()
        if self.view == "bom":
            self.apply_filters()

    def delete_selected_bom(self):
        if self.import_batch is not None:
            return
        for code in [code for code, record in self.bom.items() if record.selected]:
            self.bom.pop(code, None)
        self.store.save_bom(self.bom)
        self.update_bom_button()
        if self.view == "bom":
            self.show_bom(refresh=False)

    def show_feedback(self, message):
        self.download_status.setText(message)
        self.download_status.show()
        self.logMessage.emit(message)

    def export_bom(self):
        if not self.bom:
            return
        folder = self.downloads_folder or ""
        suggested = str(Path(folder) / "bom.csv") if folder else "bom.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export BOM", suggested, "CSV files (*.csv);;All files (*)"
        )
        if not path:
            return
        if not Path(path).suffix:
            path += ".csv"
        try:
            lines = export_bom_csv(self.bom, path, self.bom_unit_price)
        except OSError as error:
            self.show_feedback(f"Could not export the BOM: {error}")
            return
        self.show_feedback(
            f"Exported {lines} BOM {'line' if lines == 1 else 'lines'} to {path}"
        )

    def import_bom(self):
        if self.import_batch is not None:
            return
        folder = self.downloads_folder or ""
        path, _ = QFileDialog.getOpenFileName(
            self, "Import BOM", folder, "CSV files (*.csv);;All files (*)"
        )
        if not path:
            return
        try:
            rows, skipped = read_bom_csv(path)
        except (OSError, ValueError) as error:
            self.show_feedback(f"Could not read the BOM file: {error}")
            return
        if not rows:
            self.show_feedback("No LCSC part numbers were found in that file.")
            return
        added = updated = 0
        for row in rows:
            record = self.bom.get(row.code)
            if record is None:
                self.bom[row.code] = BomItem(
                    code=row.code, mpn=row.mpn, package=row.package,
                    description=row.description, quantity=row.quantity, selected=True,
                )
                added += 1
            else:
                record.quantity = row.quantity
                record.mpn = row.mpn or record.mpn
                record.package = row.package or record.package
                record.description = row.description or record.description
                updated += 1
        self.store.save_bom(self.bom)
        self.update_bom_button()
        message = f"Imported {len(rows)} BOM lines ({added} added, {updated} updated)"
        if skipped:
            message += f", {skipped} skipped"
        self.show_feedback(message + ".")
        self.show_bom()

    def import_selected_bom(self):
        codes = [code for code, record in self.bom.items() if record.selected]
        self.start_batch_import(codes, "BOM parts")

    def import_selected_favorites(self):
        codes = [code for code, record in self.favorites.items() if record.selected]
        self.start_batch_import(codes, "favorite parts")

    def start_batch_import(self, codes, noun):
        if self.download is not None or self.import_batch is not None or not codes:
            return
        self.download_status.show()
        self.logMessage.emit(f"Importing {len(codes)} selected {noun} into KiCad")
        self.import_batch = {"total": len(codes), "done": [], "failed": [], "noun": noun}
        self.import_queue = list(codes)
        self.update_bom_actions()
        self.update_favorites_actions()
        self.continue_import()

    def continue_import(self):
        batch = self.import_batch
        if batch is None:
            return
        if self.import_queue:
            code = self.import_queue.pop(0)
            position = len(batch["done"]) + len(batch["failed"]) + 1
            self.download_status.setText(
                f"Downloading part {position} of {batch['total']}: {code}…"
            )
            self.begin_download(code)
            return
        total = batch["total"]
        failed = batch["failed"]
        noun = batch["noun"]
        self.import_batch = None
        self.update_bom_actions()
        self.update_favorites_actions()
        if failed:
            message = (
                f"Imported {total - len(failed)} of {total} {noun}. Failed: {', '.join(failed)}."
            )
        else:
            message = f"Imported all {total} {noun} into your library."
        self.download_status.setText(message)
        self.logMessage.emit(message)

    def remember_bom_details(self, details):
        code = details.part.code
        record = self.bom.get(code)
        if record is None:
            return
        stock = details.stock
        price = self.lowest_price(details) or record.price
        prices = [(int(step), float(unit)) for step, unit in details.prices]
        changed = record.stock != stock or record.price != price or record.prices != prices
        record.stock = stock
        record.price = price
        record.prices = prices
        for name in ("mpn", "package", "description"):
            value = getattr(details.part, name)
            if value:
                setattr(record, name, value)
        if changed:
            self.store.save_bom(self.bom)
        self.refresh_bom_row(code)

    def refresh_bom_row(self, code):
        if self.view != "bom":
            return
        record = self.bom.get(code)
        if record is None:
            return
        part = self.favorite_part(record)
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            current = item.data(Qt.ItemDataRole.UserRole) if item else None
            if current is None or current.code != code:
                continue
            self.table.blockSignals(True)
            try:
                self.fill_bom_row(row, part)
            finally:
                self.table.blockSignals(False)
            self.all_parts = [part if entry.code == code else entry for entry in self.all_parts]
            self.parts = [part if entry.code == code else entry for entry in self.parts]
            if self.selected is not None and self.selected.code == code:
                self.selected = part
            self.update_count()
            self.update_bom_total()
            return

    # -- network ---------------------------------------------------------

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
