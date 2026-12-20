"""Shared page layout and scalable line icons for the importer."""

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout


_PATHS = {
    "moon": "M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10z",
    "sun": "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4",
    "settings": "M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M7 4h4v4H7zM13 10h4v4h-4zM7 16h4v4H7z",
    "style": "M4 20l5-1L21 7l-4-4L5 15zM14 6l4 4M5 15l4 4M14 20h7",
    "archive": "M3 4h18v5H3zM5 9v11h14V9M10 13h4",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0zM15 15l6 6",
    "book": "M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
    "copy": "M9 9h12v12H9zM5 15H3V3h12v2",
    "file": "M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h6",
    "star": "M12 3l2.7 5.6 6.1.8-4.5 4.3 1.1 6.1L12 17l-5.4 2.8 1.1-6.1L3.2 9.4l6.1-.8z",
    "list": "M4 6h16M4 12h16M4 18h16M2 6h.01M2 12h.01M2 18h.01",
    "trash": "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6",
    "folder": "M2 6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2zM2 10h20",
    "library": "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
    "bolt": "M14 2L4 14h7l-1 8 10-12h-7z",
    "save": "M4 3h13l4 4v14H3V3zM7 3v6h9V3M7 21v-8h10v8",
    "activity": "M2 12h4l4-9 4 18 4-9h4",
    "download": "M12 2v13m-5-5 5 5 5-5M3 15v5h18v-5",
    "refresh": "M21 5v6h-6M21 11a9 9 0 1 0-2 7",
    "external": "M13 3h8v8M21 3L10 14M10 5H4v15h15v-6",
    "preview": "M2 12Q12 -3 22 12 12 27 2 12zM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
    "Resistors": "M1 12h4l2-4 3 8 4-8 3 8 2-4h4",
    "Capacitors": "M2 12h8m0-7v14m4-14v14m0-7h8",
    "Inductors": "M1 13h2a3 4 0 0 1 6 0 3 4 0 0 1 6 0 3 4 0 0 1 6 0h2",
    "LEDs": "M2 15h6V9l9 6-9 6v-6m9-6v12m0-6h5M11 7l4-4m-3 0h3v3M16 8l4-4m-3 0h3v3",
    "Buck converters": "M3 6h8v12h10M17 5v8m-3-3 3 3 3-3",
    "Boost converters": "M3 18h8V6h10M5 19v-8m-3 3 3-3 3 3",
    "LDO regulators": "M1 10h4V5h14v10H5v-5m14 0h4M12 15v5m-4 0h8M8 10h8",
    "MOSFETs": "M2 15h5V6m3-1v3m0 3v2m0 3v3m0-12h7V2m-7 15h7v5m0-5v-5h-6m3-2-3 2 3 2",
    "Diodes": "M2 12h5V5l10 7-10 7v-7m10-7v14m0-7h5",
    "Microcontrollers": "M5 5h14v14H5zM9 9h6v6H9zM8 2v3m4-3v3m4-3v3M8 19v3m4-3v3m4-3v3M2 8h3m-3 4h3m-3 4h3M19 8h3m-3 4h3m-3 4h3",
    "Connectors": "M4 5h16v11H4zM8 16v5m8-5v5M8 9v3m4-3v3m4-3v3",
    "Crystals": "M1 12h5m0-6v12m3-13h6v14H9zM18 6v12m0-6h5",
}


def icon(name, color="#2563ce", background=None, gap=0):
    tile = f'<rect width="36" height="36" rx="9" fill="{background}"/>' if background else ""
    size = 36 if background else 24
    offset = (size - 24) // 2
    width = size + gap
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {size}">{tile}'
           f'<path transform="translate({offset} {offset})" d="{_PATHS[name]}" '
           f'stroke="{color}" stroke-width="1.7" fill="none" stroke-linejoin="round" '
           'stroke-linecap="round"/></svg>')
    pixmap = QPixmap(width * 3, size * 3)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(pixmap)


def button(text, glyph, role=""):
    widget = QPushButton(icon(glyph, "#ffffff" if role == "primary" else "#265da8", gap=3), text)
    if role != "primary":
        widget.setProperty("glyph", glyph)
    widget.setObjectName(role)
    widget.setIconSize(QSize(19, 17))
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def label(text, role):
    widget = QLabel(text)
    widget.setObjectName(role)
    return widget


class PathLabel(QLabel):
    """Keep both ends of a long path visible without widening the window."""

    def __init__(self):
        super().__init__()
        self.setObjectName("muted")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_value(self, value):
        self.setToolTip(value)
        self.setText(self.fontMetrics().elidedText(value, Qt.TextElideMode.ElideMiddle, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.set_value(self.toolTip())


def page(parent, title, caption="", action=None):
    layout = QVBoxLayout(parent)
    layout.setContentsMargins(24, 18, 24, 20)
    layout.setSpacing(16)
    header = QHBoxLayout()
    text = QVBoxLayout()
    text.setSpacing(3)
    text.addWidget(label(title, "pageTitle"))
    if caption:
        caption_label = label(caption, "muted")
        caption_label.setWordWrap(True)
        text.addWidget(caption_label)
    header.addLayout(text, 1)
    if action:
        header.addWidget(action)
    layout.addLayout(header)
    return layout


def card(title, glyph, action=None):
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 17, 20, 20)
    layout.setSpacing(12)
    header = QHBoxLayout()
    mark = QLabel()
    mark.setPixmap(icon(glyph, "#205ec6", "#eaf2ff").pixmap(32, 32))
    header.addWidget(mark)
    header.addWidget(label(title, "sectionTitle"), 1)
    if action:
        header.addWidget(action)
    layout.addLayout(header)
    return frame, layout
