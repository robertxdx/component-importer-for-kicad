"""Application-wide Qt styling for the standalone importer."""

from string import Template

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

from component_importer.app_paths import resource_path


# Shared roles for Qt style sheets, native controls, and custom drawing.
_COLORS = {
    "canvas": ("#f3f6fb", "#0e1725"),
    "surface": ("#ffffff", "#172335"),
    "input": ("#ffffff", "#111c2c"),
    "button": ("#ffffff", "#1c2b41"),
    "text": ("#233750", "#dfebfc"),
    "title": ("#112744", "#f2f6ff"),
    "muted": ("#576b84", "#a6bad2"),
    "disabled": ("#8393a8", "#8498b2"),
    "disabled_bg": ("#f4f7fb", "#1b293b"),
    "line": ("#d9e2ef", "#2d4058"),
    "outline": ("#c5d1e1", "#405673"),
    "hover_line": ("#8ba3c4", "#7193ba"),
    "focus": ("#2265d6", "#73afff"),
    "accent": ("#2257aa", "#97c3ff"),
    "emphasis": ("#174e74", "#94d5ff"),
    "button_text": ("#254568", "#dfebfc"),
    "hover": ("#edf5ff", "#243a56"),
    "tint": ("#e3edfc", "#203b60"),
    "selected": ("#d8eaff", "#254c7a"),
    "selected_text": ("#10448c", "#ffffff"),
    "alternate": ("#f6f9fd", "#1c2a3e"),
    "header": ("#e6edf7", "#23344d"),
    "header_text": ("#304866", "#c6d9f3"),
    "scroll": ("#bfccde", "#445e80"),
    "scroll_hover": ("#95aac6", "#6788af"),
    "success": ("#087967", "#5cddbb"),
    "cost_bg": ("#e0f6ee", "#103630"),
    "cost_border": ("#96d9c6", "#24685b"),
    "warning": ("#a45910", "#ffba78"),
}


def colors(dark: bool) -> dict[str, str]:
    return {role: pair[int(dark)] for role, pair in _COLORS.items()}


def apply_theme(dark: bool) -> None:
    app = QApplication.instance()
    palette = app.style().standardPalette()
    theme = colors(dark)
    role = QPalette.ColorRole
    for target, key in (
        (role.Window, "canvas"), (role.WindowText, "text"),
        (role.Base, "input"), (role.AlternateBase, "alternate"),
        (role.Button, "button"), (role.ButtonText, "button_text"),
        (role.Text, "text"), (role.PlaceholderText, "disabled"),
        (role.Highlight, "selected"), (role.HighlightedText, "selected_text"),
        (role.Link, "accent"), (role.Mid, "line"),
    ):
        palette.setColor(target, QColor(theme[key]))
    app.setPalette(palette)
    app.setStyleSheet(build_app_stylesheet(dark))


def build_app_stylesheet(dark: bool = False) -> str:
    assets = resource_path("gui_assets").as_posix()
    return Template("""
    QWidget {
        color: $text; font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 10pt;
        selection-background-color: #235fc6; selection-color: white;
    }
    QMainWindow, QWidget#workspace, QDialog { background: $canvas; }
    QLabel { background: transparent; border: none; }
    QLabel#pageTitle { font-size: 18pt; font-weight: 600; color: $title; }
    QLabel#sectionTitle { font-size: 12pt; font-weight: 600; color: $title; }
    QLabel#field, QCheckBox { font-weight: 600; }
    QLabel#muted { color: $muted; }
    QLabel#setupWarning { color: $warning; padding: 4px 0; }
    QLabel:disabled, QCheckBox:disabled { color: $disabled; }
    QLabel#partTitle { font-size: 15pt; font-weight: 600; color: $title; }
    QLabel#emphasis { font-weight: 600; color: $emphasis; }
    QFrame#bomCost { background: $cost_bg; border: 1px solid $cost_border; border-radius: 8px; }
    QLabel#bomCaption { font-size: 11pt; font-weight: 600; color: $title; }
    QLabel#bomTotal { font-size: 18pt; font-weight: 700; color: $success; }
    QLabel#bomUnpriced { font-size: 9pt; font-weight: 600; color: $warning; }
    QPushButton#theme {
        background: #1c3656; border: 1px solid #405977; border-radius: 8px; padding: 0;
    }
    QPushButton#theme:hover { background: #294969; }
    QPushButton#theme:focus { border-color: #58dacd; }
    QFrame#masthead { background: #10243e; }
    QLabel#brand { color: white; font-size: 13pt; font-weight: 600; }
    QTabBar { background: transparent; }
    QTabBar::tab {
        background: transparent; color: #d3dfed; font-weight: 600;
        padding: 18px 11px 15px; border-bottom: 3px solid transparent;
    }
    QTabBar::tab:hover { color: white; background: #1b3555; }
    QTabBar::tab:selected { background: #203d60; color: white; border-bottom-color: #58dacd; }
    QFrame#footer { background: $surface; border-top: 1px solid $line; }
    QFrame#card, QScrollArea#panel, QTextBrowser {
        background: $surface; border: 1px solid $line; border-radius: 11px;
    }
    QScrollArea#panel { padding: 2px; }
    QWidget#details { background: $surface; }
    QScrollArea#plain, QWidget#plain { border: none; background: transparent; }
    QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {
        background: $input; border: 1px solid $outline; border-radius: 6px;
        padding: 6px 10px; min-height: 21px;
    }
    QLineEdit:hover, QComboBox:hover, QDoubleSpinBox:hover { border-color: $hover_line; }
    QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus { border-color: $focus; }
    QLineEdit:disabled, QComboBox:disabled, QDoubleSpinBox:disabled, QPushButton:disabled {
        color: $disabled; background: $disabled_bg; border-color: $line;
    }
    QComboBox { padding-right: 26px; }
    QComboBox::drop-down { border: none; width: 25px; }
    QComboBox::down-arrow, QDoubleSpinBox::down-arrow, QSpinBox::down-arrow {
        image: url("${assets}/${variant}chevron_down.svg"); width: 13px; height: 13px;
    }
    QDoubleSpinBox::up-arrow, QSpinBox::up-arrow { image: url("${assets}/${variant}chevron_up.svg"); width: 13px; height: 13px; }
    QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button { width: 24px; border: none; }
    QMenu, QComboBox QAbstractItemView {
        background: $surface; border: 1px solid $outline; padding: 4px; outline: none;
    }
    QMenu::item, QComboBox QAbstractItemView::item { padding: 6px 12px; }
    QMenu::item:selected, QComboBox QAbstractItemView::item:selected {
        background: $tint; color: $selected_text;
    }
    QPushButton {
        background: $button; color: $button_text; padding: 6px 13px; min-height: 21px;
        border: 1px solid $outline; border-radius: 6px; font-weight: 600;
    }
    QPushButton:hover { background: $hover; border-color: $hover_line; }
    QPushButton:pressed, QPushButton:checked { background: $tint; color: $selected_text; }
    QPushButton#primary:enabled { color: white; background: #205ecc; border-color: #205ecc; }
    QPushButton#primary:enabled:hover { background: #194ead; }
    QPushButton#primary:enabled:pressed { background: #113d91; }
    QPushButton#link, QPushButton#topic {
        color: $accent; border: 1px solid transparent; background: transparent; padding: 4px 8px;
    }
    QPushButton#link:disabled { color: $disabled; background: transparent; }
    QPushButton#topic { text-align: left; color: $button_text; padding: 8px 10px; }
    QPushButton#link:hover, QPushButton#link:checked, QPushButton#topic:hover { background: $hover; }
    QPushButton#primary[queryButton="true"] { min-height: 26px; }
    QLineEdit#partQuery { min-height: 26px; padding: 6px 13px; font-size: 11pt; }
    QFrame#catalogIntro, QFrame#viewSwitcher, QFrame#listToolbar, QPushButton#exampleCard {
        background: $surface; border: 1px solid $line; border-radius: 10px;
    }
    QPushButton#exampleCard { min-height: 114px; padding: 0; }
    QPushButton#exampleCard:hover, QPushButton#exampleCard:focus {
        background: $hover; border-color: $focus;
    }
    QPushButton#exampleCard:pressed { background: $tint; }
    QPushButton#copyPart { padding: 0; border: 1px solid transparent; background: transparent; }
    QPushButton#copyPart:hover, QPushButton#copyPart:focus { background: $tint; }
    QPushButton#savePart:checked { color: $accent; background: $tint; border-color: $focus; }
    QPushButton#assembly { padding: 6px 23px 6px 9px; }
    QPushButton#assembly::menu-indicator { subcontrol-position: center right; right: 6px; }
    QSpinBox { padding: 5px 6px; }
    QTableWidget::indicator {
        background: $input; width: 15px; height: 15px;
        border: 1px solid $hover_line; border-radius: 4px;
    }
    QTableWidget::indicator:checked {
        image: url("${assets}/check_green.svg"); background: #e3f8f2; border-color: #50ac97;
    }
    QTableWidget QSpinBox { padding: 2px 3px; margin: 3px; }
    QPushButton#example { color: $accent; border: none; background: $tint; border-radius: 14px; padding: 4px 12px; }
    QPushButton#example:hover { background: $selected; }
    QPushButton#viewTab {
        background: transparent; border: 1px solid transparent; color: $muted; padding: 5px 12px;
    }
    QPushButton#viewTab:hover { background: $hover; color: $button_text; }
    QPushButton#viewTab:checked { color: $accent; background: $tint; }
    QPushButton#viewTab:focus { border-color: $focus; }
    QPushButton#sortDirection { padding: 0; font-size: 13pt; }
    QFrame#divider { background: $line; border: none; }
    QPushButton:focus, QPushButton#link:focus, QPushButton#topic:focus,
    QPushButton#example:focus { border: 1px solid $focus; }
    QPushButton#primary:focus { border-color: $focus; }
    QCheckBox { spacing: 8px; padding: 3px 0; }
    QCheckBox::indicator, QMenu#assemblyOptions::indicator {
        background: $surface; width: 16px; height: 16px; border: 1px solid $hover_line; border-radius: 4px;
    }
    QCheckBox::indicator:checked, QMenu#assemblyOptions::indicator:checked {
        image: url("${assets}/check_green.svg"); background: #e3f8f2; border-color: #50ac97;
    }
    QCheckBox::indicator:hover, QCheckBox::indicator:focus { border-color: $focus; }
    QCheckBox::indicator:disabled { background: $disabled_bg; border-color: $line; }
    QTableWidget, QListWidget {
        background: $surface; alternate-background-color: $alternate;
        border: 1px solid $line; border-radius: 7px; outline: none;
    }
    QListWidget { border: none; }
    QListWidget::item { padding: 10px; border-bottom: 1px solid $line; }
    QHeaderView { background: $header; }
    QHeaderView::section {
        background: $header; color: $header_text; border: none; font-weight: 600; padding: 9px 5px;
    }
    QTableWidget::item { padding: 0 5px; }
    QListWidget::item:hover, QTableWidget::item:hover { background: $hover; }
    QTableWidget::item:selected, QListWidget::item:selected { background: $selected; color: $selected_text; }
    QPlainTextEdit#log { background: #152840; color: #d7e5f6; font-family: Consolas, monospace; border: none; padding: 8px 20px; }
    QSplitter::handle { background: $line; height: 4px; }
    QScrollBar:vertical { width: 12px; background: transparent; }
    QScrollBar::handle:vertical { background: $scroll; min-height: 30px; border-radius: 5px; margin: 1px; }
    QScrollBar::handle:vertical:hover { background: $scroll_hover; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
    QToolTip { color: white; background: #183152; padding: 5px; border: none; }
    """).substitute(colors(dark), assets=assets, variant="dark_" if dark else "")
