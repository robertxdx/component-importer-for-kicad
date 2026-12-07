# Import Qt core helpers
from PyQt6.QtCore import QPointF
from PyQt6.QtCore import QRectF
from PyQt6.QtCore import Qt
from PyQt6.QtCore import QTimer
from PyQt6.QtCore import pyqtSignal

# Import drawing helpers
from PyQt6.QtGui import QColor
from PyQt6.QtGui import QFont
from PyQt6.QtGui import QPainter
from PyQt6.QtGui import QPen

# Import widgets
from PyQt6.QtWidgets import QCheckBox
from PyQt6.QtWidgets import QColorDialog
from PyQt6.QtWidgets import QComboBox
from PyQt6.QtWidgets import QDoubleSpinBox
from PyQt6.QtWidgets import QFormLayout
from PyQt6.QtWidgets import QHBoxLayout
from PyQt6.QtWidgets import QLabel
from PyQt6.QtWidgets import QPushButton
from PyQt6.QtWidgets import QSizePolicy
from PyQt6.QtWidgets import QVBoxLayout
from PyQt6.QtWidgets import QWidget

# Import config helpers
from component_importer.gui_config_manager import GuiConfig
from component_importer.symbol_style import KICAD_DEFAULT_BODY_COLOR
from component_importer.symbol_style import KICAD_DEFAULT_FILL_MODE
from component_importer.symbol_style import KICAD_DEFAULT_FILL_COLOR
from component_importer.symbol_style import KICAD_DEFAULT_PIN_LENGTH_MM
from component_importer.symbol_style import KICAD_DEFAULT_PIN_NUMBER_COLOR
from component_importer.symbol_style import KICAD_DEFAULT_SYMBOL_STYLE_PRESET
from component_importer.symbol_style import KICAD_DEFAULT_TEXT_COLOR
from component_importer.symbol_style import normalize_fill_mode
from component_importer.symbol_style import normalize_hex_color
from component_importer.symbol_style import normalize_symbol_style_preset


# Draw a basic schematic symbol preview from the configured style
class SymbolPreview(QWidget):
    BODY_LEFT_X = -6.6
    BODY_RIGHT_X = 6.6
    BODY_TOP_Y = 5.8
    BODY_BOTTOM_Y = -5.8

    # Create preview
    def __init__(self, config: GuiConfig):
        super().__init__()

        self.config = config
        self.setMinimumSize(460, 340)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

    # Update preview config
    def set_config(self, config: GuiConfig) -> None:
        self.config = config
        self.update()

    # Paint preview
    def paintEvent(self, event) -> None:
        super().paintEvent(event)

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

            canvas = QRectF(self.rect()).adjusted(14, 14, -14, -14)
            painter.fillRect(canvas, QColor("#ffffff"))
            painter.setPen(QPen(QColor("#d0d0d0"), 1))
            painter.drawRoundedRect(canvas, 8, 8)

            content = canvas.adjusted(34, 30, -34, -30)
            center = content.center()
            scale = min(content.width() / 40.0, content.height() / 30.0)

            line_color = QColor(normalize_hex_color(self.config.symbol_line_color))
            line_width = max(1.0, self.config.symbol_line_width_mm * scale)
            line_pen = QPen(line_color, line_width)
            line_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            line_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            painter.setPen(line_pen)

            fill_mode = normalize_fill_mode(self.config.symbol_fill_mode)
            body = QRectF(
                self.point(center, scale, self.BODY_LEFT_X, self.BODY_TOP_Y),
                self.point(center, scale, self.BODY_RIGHT_X, self.BODY_BOTTOM_Y),
            ).normalized()

            if fill_mode == "kicad_default":
                painter.setBrush(QColor(KICAD_DEFAULT_FILL_COLOR))
            elif fill_mode == "color":
                painter.setBrush(QColor(normalize_hex_color(self.config.symbol_fill_color)))
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush)

            painter.drawRect(body)

            self.draw_pins(
                painter=painter,
                center=center,
                scale=scale,
            )
            self.draw_symbol_text(
                painter=painter,
                center=center,
                scale=scale,
                fill_mode=fill_mode,
            )
        finally:
            painter.end()

    # Convert symbol coordinates to preview points
    def point(self, center: QPointF, scale: float, x: float, y: float) -> QPointF:
        return QPointF(center.x() + x * scale, center.y() - y * scale)

    # Draw preview pins and a few internal lines
    def draw_pins(
        self,
        painter: QPainter,
        center: QPointF,
        scale: float,
    ) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pin_line_color = QColor(KICAD_DEFAULT_PIN_NUMBER_COLOR)
        pin_pen = QPen(pin_line_color, max(1.0, 0.127 * scale))
        pin_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pin_pen)

        pin_rows = [
            (4.5, "IN1", "1", "OUT1", "14"),
            (3.0, "IN2", "2", "OUT2", "13"),
            (1.5, "IN3", "3", "OUT3", "12"),
            (0.0, "IN4", "4", "OUT4", "11"),
            (-1.5, "EN", "5", "READY", "10"),
            (-3.0, "VCC", "6", "FAULT", "9"),
            (-4.5, "GND", "7", "GND", "8"),
        ]
        body_left_x = self.BODY_LEFT_X
        body_right_x = self.BODY_RIGHT_X
        pin_length = KICAD_DEFAULT_PIN_LENGTH_MM
        left_pin_outer_x = body_left_x - pin_length
        right_pin_outer_x = body_right_x + pin_length
        left_number_x = body_left_x - (pin_length * 0.52)
        right_number_x = body_right_x + (pin_length * 0.52)
        pin_number_y_offset = 0.56

        pin_name_color = QColor(KICAD_DEFAULT_TEXT_COLOR)
        pin_number_color = QColor(KICAD_DEFAULT_PIN_NUMBER_COLOR)

        for y, left_name, left_number, right_name, right_number in pin_rows:
            painter.drawLine(
                self.point(center, scale, left_pin_outer_x, y),
                self.point(center, scale, body_left_x, y),
            )
            painter.drawLine(
                self.point(center, scale, body_right_x, y),
                self.point(center, scale, right_pin_outer_x, y),
            )

            self.draw_pin_label(
                painter,
                center,
                scale,
                body_left_x + 0.42,
                y,
                left_name,
                pin_name_color,
                Qt.AlignmentFlag.AlignLeft,
                width=62,
            )
            self.draw_pin_label(
                painter,
                center,
                scale,
                left_number_x,
                y + pin_number_y_offset,
                left_number,
                pin_number_color,
                Qt.AlignmentFlag.AlignHCenter,
                width=28,
                height=18,
            )
            self.draw_pin_label(
                painter,
                center,
                scale,
                body_right_x - 0.42,
                y,
                right_name,
                pin_name_color,
                Qt.AlignmentFlag.AlignRight,
                width=62,
            )
            self.draw_pin_label(
                painter,
                center,
                scale,
                right_number_x,
                y + pin_number_y_offset,
                right_number,
                pin_number_color,
                Qt.AlignmentFlag.AlignHCenter,
                width=28,
                height=18,
            )

    # Draw a small pin label
    def draw_pin_label(
        self,
        painter: QPainter,
        center: QPointF,
        scale: float,
        x: float,
        y: float,
        text: str,
        color: QColor,
        alignment: Qt.AlignmentFlag,
        width: int = 54,
        height: int = 22,
    ) -> None:
        painter.save()
        painter.setPen(color)
        font = painter.font()
        font.setPixelSize(max(9, int(self.config.symbol_font_size_mm * scale * 0.78)))
        painter.setFont(font)

        anchor = self.point(center, scale, x, y)

        if alignment == Qt.AlignmentFlag.AlignRight:
            box = QRectF(anchor.x() - width, anchor.y() - (height / 2), width, height)
        elif alignment == Qt.AlignmentFlag.AlignHCenter:
            box = QRectF(anchor.x() - (width / 2), anchor.y() - (height / 2), width, height)
        else:
            box = QRectF(anchor.x(), anchor.y() - (height / 2), width, height)

        painter.drawText(
            box,
            alignment | Qt.AlignmentFlag.AlignVCenter,
            text,
        )
        painter.restore()

    # Draw reference and value text
    def draw_symbol_text(
        self,
        painter: QPainter,
        center: QPointF,
        scale: float,
        fill_mode: str,
    ) -> None:
        painter.save()

        text_color = QColor(KICAD_DEFAULT_TEXT_COLOR)

        font = QFont()
        font.setPixelSize(max(12, int(self.config.symbol_font_size_mm * scale * 0.9)))
        painter.setFont(font)
        painter.setPen(text_color)

        ref_box = QRectF(
            self.point(center, scale, -5.2, 12.8),
            self.point(center, scale, 5.2, 11.0),
        ).normalized()
        value_box = QRectF(
            self.point(center, scale, -12.0, 10.7),
            self.point(center, scale, 12.0, 8.8),
        ).normalized()

        painter.drawText(ref_box, Qt.AlignmentFlag.AlignCenter, "U1")
        painter.drawText(value_box, Qt.AlignmentFlag.AlignCenter, "GENERIC_IC")
        painter.restore()

    # Return True when a color needs light text for contrast
    def color_is_dark(self, color: QColor) -> bool:
        luminance = (
            0.299 * color.red()
            + 0.587 * color.green()
            + 0.114 * color.blue()
        )
        return luminance < 140


# Symbol style tab
class SymbolStyleTab(QWidget):
    # Emitted when config is saved
    configSaved = pyqtSignal(object, bool)

    # Emitted for log messages
    logMessage = pyqtSignal(str)

    # Create tab
    def __init__(self, config: GuiConfig):
        super().__init__()

        self.config = config
        self.loading_config = False
        self.committing_config = False
        self.symbol_line_color = config.symbol_line_color
        self.symbol_fill_color = config.symbol_fill_color

        self.build_ui()
        self.load_config_to_fields()
        self.setup_auto_save()

    # Update tab state from a config object
    def update_config(self, config: GuiConfig) -> None:
        if self.committing_config:
            self.config = config
            self.preview.set_config(config)
            return

        self.config = config
        self.load_config_to_fields()

    # Build UI
    def build_ui(self) -> None:
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(18, 18, 18, 18)
        main_layout.setSpacing(18)

        controls_widget = QWidget()
        controls_widget.setMaximumWidth(520)
        controls_layout = QVBoxLayout(controls_widget)
        controls_layout.setContentsMargins(0, 0, 0, 0)

        form_layout = QFormLayout()
        form_layout.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow
        )

        self.apply_formatting_checkbox = QCheckBox("Apply formatting")

        self.use_default_colors_checkbox = QCheckBox("Use default colors")

        self.symbol_style_preset_combo = QComboBox()
        self.symbol_style_preset_combo.addItem("KiCad default", "kicad_default")
        self.symbol_style_preset_combo.addItem("Custom", "custom")

        self.symbol_line_width_spin = QDoubleSpinBox()
        self.symbol_line_width_spin.setRange(0.0, 5.0)
        self.symbol_line_width_spin.setDecimals(3)
        self.symbol_line_width_spin.setSingleStep(0.025)
        self.symbol_line_width_spin.setSuffix(" mm")

        self.symbol_line_color_button = QPushButton()
        self.symbol_line_color_button.setMinimumWidth(120)

        self.symbol_fill_color_button = QPushButton()
        self.symbol_fill_color_button.setMinimumWidth(120)

        self.symbol_font_size_spin = QDoubleSpinBox()
        self.symbol_font_size_spin.setRange(0.1, 20.0)
        self.symbol_font_size_spin.setDecimals(3)
        self.symbol_font_size_spin.setSingleStep(0.05)
        self.symbol_font_size_spin.setSuffix(" mm")

        self.formatting_controls = [
            self.symbol_style_preset_combo,
            self.symbol_line_width_spin,
            self.symbol_line_color_button,
            self.symbol_fill_color_button,
            self.symbol_font_size_spin,
        ]

        self.symbol_line_color_label = QLabel("Body line color:")
        self.symbol_fill_color_label = QLabel("Body fill color:")

        form_layout.addRow("", self.apply_formatting_checkbox)
        form_layout.addRow("Preset:", self.symbol_style_preset_combo)
        form_layout.addRow("Body line width:", self.symbol_line_width_spin)
        form_layout.addRow("Text size:", self.symbol_font_size_spin)
        form_layout.addRow("", self.use_default_colors_checkbox)
        form_layout.addRow(self.symbol_line_color_label, self.symbol_line_color_button)
        form_layout.addRow(self.symbol_fill_color_label, self.symbol_fill_color_button)

        controls_layout.addLayout(form_layout)
        controls_layout.addStretch()

        preview_column = QVBoxLayout()
        preview_label = QLabel("Preview")
        self.preview = SymbolPreview(self.config)
        preview_column.addWidget(preview_label)
        preview_column.addWidget(self.preview)

        main_layout.addWidget(controls_widget)
        main_layout.addLayout(preview_column, 1)

        self.symbol_line_color_button.clicked.connect(self.choose_symbol_line_color)
        self.symbol_fill_color_button.clicked.connect(self.choose_symbol_fill_color)

    # Connect changes to preview and autosave
    def setup_auto_save(self) -> None:
        self.auto_save_timer = QTimer(self)
        self.auto_save_timer.setSingleShot(True)
        self.auto_save_timer.setInterval(700)
        self.auto_save_timer.timeout.connect(self.auto_save_config_from_fields)

        self.preview_update_timer = QTimer(self)
        self.preview_update_timer.setSingleShot(True)
        self.preview_update_timer.setInterval(35)
        self.preview_update_timer.timeout.connect(self.update_preview_from_fields)

        self.apply_formatting_checkbox.stateChanged.connect(self.on_style_changed)
        self.use_default_colors_checkbox.stateChanged.connect(self.on_style_changed)
        self.symbol_style_preset_combo.currentIndexChanged.connect(
            self.on_preset_changed
        )

        for spin_box in [
            self.symbol_line_width_spin,
            self.symbol_font_size_spin,
        ]:
            spin_box.valueChanged.connect(self.on_style_changed)

    # Load config into controls
    def load_config_to_fields(self) -> None:
        self.loading_config = True

        self.apply_formatting_checkbox.setChecked(self.config.symbol_style_enabled)
        self.use_default_colors_checkbox.setChecked(
            self.config.symbol_use_default_colors
        )
        self.set_symbol_style_preset(self.config.symbol_style_preset)
        self.symbol_line_width_spin.setValue(self.config.symbol_line_width_mm)
        self.set_symbol_line_color(self.config.symbol_line_color)
        self.set_symbol_fill_color(self.config.symbol_fill_color)

        self.symbol_font_size_spin.setValue(self.config.symbol_font_size_mm)

        self.loading_config = False
        self.update_formatting_controls_enabled()
        self.update_preview_from_fields()

    # Return selected symbol style preset
    def current_symbol_style_preset(self) -> str:
        return normalize_symbol_style_preset(
            self.symbol_style_preset_combo.currentData(),
            fallback=KICAD_DEFAULT_SYMBOL_STYLE_PRESET,
        )

    # Set preset combo without triggering change handlers
    def set_symbol_style_preset(self, preset: str) -> None:
        preset = normalize_symbol_style_preset(preset)
        index = self.symbol_style_preset_combo.findData(preset)

        if index < 0:
            index = self.symbol_style_preset_combo.findData(
                KICAD_DEFAULT_SYMBOL_STYLE_PRESET
            )

        signals_were_blocked = self.symbol_style_preset_combo.blockSignals(True)
        self.symbol_style_preset_combo.setCurrentIndex(max(index, 0))
        self.symbol_style_preset_combo.blockSignals(signals_were_blocked)

    # Apply selected preset values
    def on_preset_changed(self, *args) -> None:
        if self.loading_config:
            return

        if self.current_symbol_style_preset() == "kicad_default":
            self.set_symbol_line_color(KICAD_DEFAULT_BODY_COLOR)
            self.set_symbol_fill_color(KICAD_DEFAULT_FILL_COLOR)

        self.on_style_changed()

    # Handle field changes
    def on_style_changed(self, *args) -> None:
        if self.loading_config:
            return

        self.update_formatting_controls_enabled()
        self.preview_update_timer.start()
        self.auto_save_timer.start()

    # Keep style controls editable even when formatting is temporarily disabled
    def update_formatting_controls_enabled(self) -> None:
        for control in self.formatting_controls:
            control.setEnabled(True)

        # Gray out the color pickers when default (theme-adaptive) colors are used
        color_controls_enabled = not self.use_default_colors_checkbox.isChecked()

        for control in [
            self.symbol_line_color_label,
            self.symbol_line_color_button,
            self.symbol_fill_color_label,
            self.symbol_fill_color_button,
        ]:
            control.setEnabled(color_controls_enabled)

    # Set line color button state
    def set_symbol_line_color(self, color: str) -> None:
        self.symbol_line_color = normalize_hex_color(color)
        text_color = "#ffffff" if self.symbol_color_is_dark(self.symbol_line_color) else "#000000"
        self.symbol_line_color_button.setText(self.symbol_line_color)
        self.symbol_line_color_button.setStyleSheet(
            "QPushButton { "
            f"background-color: {self.symbol_line_color}; "
            f"color: {text_color}; "
            "} "
            "QPushButton:disabled { "
            "background-color: #d4d4d4; "
            "color: #8a8a8a; "
            "}"
        )

    # Set fill color button state
    def set_symbol_fill_color(self, color: str) -> None:
        self.symbol_fill_color = normalize_hex_color(
            color,
            fallback=KICAD_DEFAULT_FILL_COLOR,
        )
        text_color = "#ffffff" if self.symbol_color_is_dark(self.symbol_fill_color) else "#000000"
        self.symbol_fill_color_button.setText(self.symbol_fill_color)
        self.symbol_fill_color_button.setStyleSheet(
            "QPushButton { "
            f"background-color: {self.symbol_fill_color}; "
            f"color: {text_color}; "
            "} "
            "QPushButton:disabled { "
            "background-color: #d4d4d4; "
            "color: #8a8a8a; "
            "}"
        )

    # Apply a swatch-like style to a color button
    def apply_color_button_style(self, button: QPushButton, color: str) -> None:
        text_color = "#ffffff" if self.symbol_color_is_dark(color) else "#000000"
        button.setText(color)
        button.setStyleSheet(
            "QPushButton { "
            f"background-color: {color}; "
            f"color: {text_color}; "
            "}"
        )

    # Choose line color
    def choose_symbol_line_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self.symbol_line_color),
            self,
            "Select symbol line color",
            QColorDialog.ColorDialogOption.DontUseNativeDialog,
        )

        if not color.isValid():
            return

        selected_color = normalize_hex_color(color.name())
        if selected_color == self.symbol_line_color:
            return

        self.set_symbol_line_color(selected_color)
        self.set_symbol_style_preset("custom")
        self.on_style_changed()

    # Choose fill color
    def choose_symbol_fill_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self.symbol_fill_color),
            self,
            "Select symbol fill color",
            QColorDialog.ColorDialogOption.DontUseNativeDialog,
        )

        if not color.isValid():
            return

        selected_color = normalize_hex_color(
            color.name(),
            fallback=KICAD_DEFAULT_FILL_COLOR,
        )
        if selected_color == self.symbol_fill_color:
            return

        self.set_symbol_fill_color(selected_color)
        self.set_symbol_style_preset("custom")
        self.on_style_changed()

    # Return True when a color needs light text for contrast
    def symbol_color_is_dark(self, color: str) -> bool:
        color = normalize_hex_color(color)
        red = int(color[1:3], 16)
        green = int(color[3:5], 16)
        blue = int(color[5:7], 16)
        luminance = (0.299 * red) + (0.587 * green) + (0.114 * blue)
        return luminance < 140

    # Build config from current fields
    def build_config_from_fields(self) -> GuiConfig:
        preset = self.current_symbol_style_preset()
        symbol_line_color = self.symbol_line_color
        symbol_fill_mode = "color"
        symbol_fill_color = self.symbol_fill_color

        if preset == "kicad_default":
            symbol_line_color = KICAD_DEFAULT_BODY_COLOR
            symbol_fill_mode = KICAD_DEFAULT_FILL_MODE
            symbol_fill_color = KICAD_DEFAULT_FILL_COLOR

        return GuiConfig(
            project_root=self.config.project_root,
            library_name=self.config.library_name,
            symbol_library_name=self.config.symbol_library_name,
            footprint_library_name=self.config.footprint_library_name,
            downloads_folder=self.config.downloads_folder,
            import_to_global_library=self.config.import_to_global_library,
            global_library_root=self.config.global_library_root,
            global_library_name=self.config.global_library_name,
            kicad_config_dir=self.config.kicad_config_dir,
            kicad_config_dir_needs_confirmation=(
                self.config.kicad_config_dir_needs_confirmation
            ),
            create_backups=True,
            auto_import_enabled=self.config.auto_import_enabled,
            start_with_windows=self.config.start_with_windows,
            symbol_style_enabled=self.apply_formatting_checkbox.isChecked(),
            symbol_style_preset=preset,
            symbol_line_width_mm=self.symbol_line_width_spin.value(),
            symbol_line_color=symbol_line_color,
            symbol_fill_mode=symbol_fill_mode,
            symbol_fill_color=symbol_fill_color,
            symbol_font_size_mm=self.symbol_font_size_spin.value(),
            symbol_use_default_colors=self.use_default_colors_checkbox.isChecked(),
        )

    # Update preview without saving
    def update_preview_from_fields(self) -> None:
        self.preview.set_config(self.build_config_from_fields())

    # Autosave style without noisy log messages
    def auto_save_config_from_fields(self) -> None:
        if hasattr(self, "preview_update_timer"):
            self.preview_update_timer.stop()
            self.update_preview_from_fields()

        self.commit_config_from_fields(show_log=False)

    # Save current fields and notify main window
    def commit_config_from_fields(self, show_log: bool = False) -> None:
        if self.committing_config:
            return

        config = self.build_config_from_fields()

        try:
            self.committing_config = True
            self.config = config
            self.configSaved.emit(config, show_log)
        finally:
            self.committing_config = False

        if show_log:
            self.logMessage.emit("Symbol style saved.")
