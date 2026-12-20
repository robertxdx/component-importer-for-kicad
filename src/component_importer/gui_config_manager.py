# Import dataclass for simple config storage
from dataclasses import dataclass

# Import asdict to convert dataclass to dictionary
from dataclasses import asdict

# Import fields to ignore stale keys from older config files
from dataclasses import fields

# Import field for dynamic default values
from dataclasses import field

from functools import cached_property

# Import Path for filesystem paths
from pathlib import Path

# Import ZipFile to inspect downloaded ZIP symbol names when available
from zipfile import BadZipFile
from zipfile import ZipFile

# Import json for reading and writing config files
import json

# Import re for extracting part names from ZIP filenames
import re

# Import app path helper
from component_importer.app_paths import default_downloads_dir
from component_importer.app_paths import default_global_library_root
from component_importer.app_paths import default_kicad_config_dir
from component_importer.app_paths import gui_config_file_path
from component_importer.library_table_updater import make_library_nickname
from component_importer.library_table_updater import find_library_uri_in_table
from component_importer.models import AssetType
from component_importer.symbol_footprint_linker import find_symbol_blocks
from component_importer.symbol_style import KICAD_DEFAULT_BODY_LINE_WIDTH_MM
from component_importer.symbol_style import KICAD_DEFAULT_BODY_COLOR
from component_importer.symbol_style import KICAD_DEFAULT_FILL_MODE
from component_importer.symbol_style import KICAD_DEFAULT_FILL_COLOR
from component_importer.symbol_style import KICAD_DEFAULT_SYMBOL_STYLE_PRESET
from component_importer.symbol_style import SymbolStyle
from component_importer.symbol_style import normalize_fill_mode
from component_importer.symbol_style import normalize_float
from component_importer.symbol_style import normalize_hex_color
from component_importer.symbol_style import normalize_symbol_style_preset
from component_importer.zip_scanner import scan_cad_zip


# Default config file
CONFIG_FILE = gui_config_file_path()

# Built-in ZIP stability delay used by the auto importer
RECOMMENDED_STABLE_ZIP_DELAY_SECONDS = 4

# Cap for reading a symbol library just to infer a part name (8 MiB)
MAX_PART_NAME_BYTES = 8 * 1024 * 1024

KICAD_CONFIG_NOT_DETECTED = (
    "No KiCad global library tables were found. Open KiCad's Symbol and "
    "Footprint Editors to set up the global tables, then retry the import. "
    "You can also browse for the KiCad config folder in Configuration."
)
KICAD_CONFIG_CONFIRMATION_REQUIRED = (
    "Choose Keep Folder or Auto-detect in Configuration before importing "
    "into a global library."
)


# Normalize user-entered text values from config files and fields
def clean_config_text(value: object) -> str:
    if value is None:
        return ""

    return str(value).strip()


# Store GUI configuration
@dataclass
class GuiConfig:
    # KiCad project root folder, this must contain the .kicad_pro file
    project_root: str = ""

    # Shared library name used for generated symbol and footprint libraries
    library_name: str = "Project_Components"

    # Backward-compatible config field, always normalized to library_name
    symbol_library_name: str = "Project_Components"

    # Backward-compatible config field, always normalized to library_name
    footprint_library_name: str = "Project_Components"

    # Folder watched for newly downloaded ZIP files
    downloads_folder: str = field(
        default_factory=lambda: str(default_downloads_dir())
    )

    # Also copy each successful import into a persistent user-global library
    import_to_global_library: bool = False

    # Persistent storage used for the global symbol, footprint, and model files
    global_library_root: str = field(
        default_factory=lambda: str(default_global_library_root())
    )

    # Symbol/footprint library name used only for the global destination
    global_library_name: str = ""

    # Saved folder for the KiCad global tables. Blank uses automatic detection.
    kicad_config_dir: str = ""

    # Create backups before overwriting files
    create_backups: bool = True

    # Automatically import new ZIP files detected in downloads folder
    auto_import_enabled: bool = False

    # Start the app automatically when the user signs in, where supported
    start_with_windows: bool = False

    # Apply formatting to imported KiCad symbols
    symbol_style_enabled: bool = True

    # Symbol formatting preset: kicad_default or custom
    symbol_style_preset: str = KICAD_DEFAULT_SYMBOL_STYLE_PRESET

    # Imported symbol graphic line width in millimeters
    symbol_line_width_mm: float = KICAD_DEFAULT_BODY_LINE_WIDTH_MM

    # Imported symbol graphic stroke color
    symbol_line_color: str = KICAD_DEFAULT_BODY_COLOR

    # Imported symbol fill mode written by the selected preset
    symbol_fill_mode: str = KICAD_DEFAULT_FILL_MODE

    # Imported symbol fill color, used when the preset is custom
    symbol_fill_color: str = KICAD_DEFAULT_FILL_COLOR

    # Imported symbol text height/width in millimeters
    symbol_font_size_mm: float = 1.27

    # Emit theme-adaptive (unset) stroke and background fill instead of colors
    symbol_use_default_colors: bool = True

    # Older releases saved paths without recording whether they were selected manually.
    kicad_config_dir_needs_confirmation: bool = False

    # Standalone UI preference, independent of KiCad symbol colors.
    dark_mode: bool = False

    # Keep one user-facing library name for both symbol and footprint libraries
    def __post_init__(self) -> None:
        shared_library_name = (
            clean_config_text(self.library_name)
            or clean_config_text(self.symbol_library_name)
            or clean_config_text(self.footprint_library_name)
        )

        if shared_library_name:
            shared_library_name = make_library_nickname(shared_library_name)

        self.dark_mode = self.dark_mode is True
        self.library_name = shared_library_name
        self.symbol_library_name = shared_library_name
        self.footprint_library_name = shared_library_name
        self.import_to_global_library = bool(self.import_to_global_library)
        self.global_library_root = clean_config_text(self.global_library_root)
        self.kicad_config_dir = clean_config_text(self.kicad_config_dir)
        self.kicad_config_dir_needs_confirmation = bool(
            self.kicad_config_dir and self.kicad_config_dir_needs_confirmation
        )
        self.global_library_name = make_library_nickname(
            clean_config_text(self.global_library_name) or shared_library_name
        )
        self.symbol_style_enabled = bool(self.symbol_style_enabled)
        self.symbol_style_preset = normalize_symbol_style_preset(
            self.symbol_style_preset,
            fallback=KICAD_DEFAULT_SYMBOL_STYLE_PRESET,
        )
        self.symbol_line_width_mm = normalize_float(
            self.symbol_line_width_mm,
            fallback=KICAD_DEFAULT_BODY_LINE_WIDTH_MM,
            minimum=0.0,
            maximum=5.0,
        )
        self.symbol_line_color = normalize_hex_color(
            self.symbol_line_color,
            fallback=KICAD_DEFAULT_BODY_COLOR,
        )
        self.symbol_fill_mode = normalize_fill_mode(
            self.symbol_fill_mode,
            fallback=KICAD_DEFAULT_FILL_MODE,
        )
        self.symbol_fill_color = normalize_hex_color(
            self.symbol_fill_color,
            fallback=KICAD_DEFAULT_FILL_COLOR,
        )
        self.symbol_font_size_mm = normalize_float(
            self.symbol_font_size_mm,
            fallback=1.27,
            minimum=0.1,
            maximum=20.0,
        )
        # Theme-adaptive colors are independent of the preset, so this flag is
        # normalized here and deliberately left untouched by the preset override.
        self.symbol_use_default_colors = bool(self.symbol_use_default_colors)

        if self.symbol_style_preset == "kicad_default":
            self.symbol_line_color = KICAD_DEFAULT_BODY_COLOR
            self.symbol_fill_mode = KICAD_DEFAULT_FILL_MODE
            self.symbol_fill_color = KICAD_DEFAULT_FILL_COLOR
        else:
            self.symbol_fill_mode = "color"

    @cached_property
    def resolved_kicad_config_dir(self) -> str:
        return self.kicad_config_dir or str(default_kicad_config_dir() or "")


# Convert a dictionary to GuiConfig with safe defaults
def config_from_dict(data: dict) -> GuiConfig:
    # Create default config
    default_config = GuiConfig()

    # Convert default config to dictionary
    default_data = asdict(default_config)

    # Keep a pristine copy of the defaults for type coercion below
    defaults = dict(default_data)

    # Update defaults with loaded data
    default_data.update(data)

    # Hand-edited or partially synced JSON can hold the wrong type for a field
    # (for example downloads_folder: 123). Fall back to the default value there
    # instead of crashing later in validate_gui_config.
    for key, default_value in defaults.items():
        value = default_data.get(key)

        if isinstance(default_value, bool):
            if not isinstance(value, bool):
                default_data[key] = default_value
        elif isinstance(default_value, str):
            if not isinstance(value, str):
                default_data[key] = default_value
        elif isinstance(default_value, (int, float)):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                default_data[key] = default_value

    if "kicad_config_dir_needs_confirmation" not in data:
        default_data["kicad_config_dir_needs_confirmation"] = bool(
            clean_config_text(data.get("kicad_config_dir"))
        )

    # Use the platform default when older or hand-edited configs leave this blank
    if not str(default_data.get("downloads_folder", "")).strip():
        default_data["downloads_folder"] = str(default_downloads_dir())

    # Migrate older split-name configs to one shared library name
    shared_library_name = (
        clean_config_text(data.get("library_name"))
        or clean_config_text(data.get("symbol_library_name"))
        or clean_config_text(data.get("footprint_library_name"))
        or clean_config_text(default_data.get("library_name"))
    )

    if shared_library_name:
        shared_library_name = make_library_nickname(shared_library_name)

    default_data["library_name"] = shared_library_name
    default_data["symbol_library_name"] = shared_library_name
    default_data["footprint_library_name"] = shared_library_name

    if not clean_config_text(data.get("global_library_name")):
        default_data["global_library_name"] = shared_library_name

    # Backups are intentionally always enabled, even for older config files
    default_data["create_backups"] = True

    if "symbol_style_preset" not in data:
        default_data["symbol_style_preset"] = infer_symbol_style_preset(default_data)

    # Ignore keys from older versions of the GUI config
    allowed_keys = {field.name for field in fields(GuiConfig)}
    default_data = {
        key: value
        for key, value in default_data.items()
        if key in allowed_keys
    }

    # Return config object
    config = GuiConfig(**default_data)
    recover_registered_global_folder(config)
    return config


def recover_registered_global_folder(config: GuiConfig) -> None:
    """Recover a legacy relative folder only when both KiCad tables identify it."""
    relative = Path(config.global_library_root).expanduser()
    if (not config.global_library_root or relative.is_absolute() or relative.anchor
            or not relative.parts or ".." in relative.parts or config.kicad_config_dir_needs_confirmation):
        return
    directory = config.resolved_kicad_config_dir
    if not directory or not Path(directory).is_absolute():
        return
    name = config.global_library_name
    try:
        tables = Path(directory)
        fp = Path(find_library_uri_in_table(tables / "fp-lib-table", name) or "")
        sym = Path(find_library_uri_in_table(tables / "sym-lib-table", name) or "")
        root = fp.parent.parent
        if (not fp.is_absolute() or not sym.is_absolute()
                or fp != root / "Footprints" / f"{name}.pretty"
                or Path(*root.parts[-len(relative.parts):]) != relative
                or not sym.is_relative_to(root / "Symbols")
                or sym.name != f"{name}.kicad_sym" or not fp.is_dir() or not sym.is_file()):
            return
        config.global_library_root = str(root)
    except (OSError, ValueError):
        return


# Infer the new preset from older line/fill style fields
def infer_symbol_style_preset(data: dict) -> str:
    line_color = normalize_hex_color(
        data.get("symbol_line_color"),
        fallback=KICAD_DEFAULT_BODY_COLOR,
    )
    fill_mode = normalize_fill_mode(
        data.get("symbol_fill_mode"),
        fallback=KICAD_DEFAULT_FILL_MODE,
    )
    fill_color = normalize_hex_color(
        data.get("symbol_fill_color"),
        fallback=KICAD_DEFAULT_FILL_COLOR,
    )

    if (
        line_color == KICAD_DEFAULT_BODY_COLOR
        and fill_mode == KICAD_DEFAULT_FILL_MODE
        and fill_color == KICAD_DEFAULT_FILL_COLOR
    ):
        return KICAD_DEFAULT_SYMBOL_STYLE_PRESET

    return "custom"


# Raised when the config file exists but cannot be read (locked, permissions)
class ConfigReadError(Exception):
    pass


# Load GUI config from disk
def load_gui_config(config_path: str | Path = CONFIG_FILE) -> GuiConfig:
    # Convert config path to Path object
    config_path = Path(config_path)

    # Return defaults if config file does not exist
    if not config_path.exists():
        return GuiConfig()

    # A read failure is NOT corruption: raise so callers never overwrite the
    # user's real config with defaults after a transient lock or permission error.
    try:
        config_text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigReadError(f"Could not read configuration file: {config_path} ({exc})") from exc

    # Fall back to defaults for a damaged file, but keep a copy of the damaged text
    try:
        data = json.loads(config_text)
    except json.JSONDecodeError:
        damaged_copy = config_path.with_name(f"{config_path.name}.damaged")

        try:
            if not damaged_copy.exists():
                damaged_copy.write_text(config_text, encoding="utf-8")
        except OSError:
            pass

        return GuiConfig()

    # Ignore invalid top-level config shapes
    if not isinstance(data, dict):
        return GuiConfig()

    # Convert dictionary to config object
    return config_from_dict(data)


# Save GUI config to disk
def save_gui_config(config: GuiConfig, config_path: str | Path = CONFIG_FILE) -> None:
    # Convert config path to Path object
    config_path = Path(config_path)

    # Create parent folder if needed
    config_path.parent.mkdir(parents=True, exist_ok=True)

    # Normalize legacy split library fields before writing
    config = GuiConfig(**asdict(config))

    # Backups are intentionally always enabled
    data = asdict(config)
    data["create_backups"] = True

    # Prefer an atomic replacement. Some cloud-backed Windows folders perform
    # the replacement successfully and then still report WinError 5, so verify
    # the target and fall back to a direct write when replacement is unavailable.
    config_text = json.dumps(data, indent=2)
    temp_path = config_path.with_name(f"{config_path.name}.tmp")
    temp_path.write_text(
        config_text,
        encoding="utf-8",
    )

    try:
        temp_path.replace(config_path)
    except OSError:
        try:
            target_matches = (
                config_path.exists()
                and config_path.read_text(encoding="utf-8") == config_text
            )
        except OSError:
            target_matches = False

        if not target_matches:
            config_path.write_text(config_text, encoding="utf-8")

            # Do not silently accept a partial/filtered cloud-provider write.
            if config_path.read_text(encoding="utf-8") != config_text:
                raise OSError(f"Configuration write verification failed: {config_path}")

        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            # A locked sidecar is harmless and will be reused on the next save.
            pass


# Convert GUI style settings to the backend symbol style object
def build_symbol_style_from_config(config: GuiConfig) -> SymbolStyle | None:
    if not config.symbol_style_enabled:
        return None

    return SymbolStyle(
        line_width_mm=config.symbol_line_width_mm,
        line_color=config.symbol_line_color,
        fill_mode=config.symbol_fill_mode,
        fill_color=config.symbol_fill_color,
        font_size_mm=config.symbol_font_size_mm,
        use_default_colors=config.symbol_use_default_colors,
    )


# Make a string safe for filenames and simple part names
def safe_name(value: str) -> str:
    # Replace invalid characters with underscore
    value = re.sub(r'[<>:"/\\|?*]+', "_", value)

    # Remove leading and trailing whitespace and underscores
    value = value.strip().strip("_")

    # Return fallback if empty
    if not value:
        return "UnknownPart"

    # Return cleaned name
    return value


# Try to infer the part name from the KiCad symbol name inside a ZIP
def infer_part_name_from_zip_symbols(zip_path: str | Path) -> str:
    zip_path = Path(zip_path)

    try:
        assets = scan_cad_zip(zip_path)

        with ZipFile(zip_path, "r") as zf:
            for asset in assets:
                if asset.asset_type != AssetType.SYMBOL_LIB:
                    continue

                with zf.open(asset.original_path.as_posix()) as src:
                    # Bound the read so a crafted ZIP cannot exhaust memory here
                    raw_content = src.read(MAX_PART_NAME_BYTES + 1)

                if len(raw_content) > MAX_PART_NAME_BYTES:
                    continue

                content = raw_content.decode("utf-8", errors="ignore")

                for block in find_symbol_blocks(content):
                    symbol_name = clean_config_text(block.get("name", ""))

                    if symbol_name:
                        return safe_name(symbol_name)

    except (BadZipFile, KeyError, OSError, ValueError):
        return ""

    return ""


# Infer a useful part name from a ZIP filename without splitting on part dots
def infer_part_name_from_zip_filename(zip_path: str | Path) -> str:
    zip_path = Path(zip_path)
    stem = zip_path.stem.strip()

    # Drop browser duplicate suffixes like " (1)" before cleanup
    stem = re.sub(r"\s+\(\d+\)$", "", stem).strip()

    generic_word = (
        r"lib|ul|kicad|ki[-_\s]*cad|cad|model|models|symbol|symbols|"
        r"footprint|footprints|download|export"
    )

    # Strip common provider prefixes while preserving dots and dashes in parts
    while True:
        cleaned = re.sub(
            rf"(?i)^(?:{generic_word})[\s_.-]+",
            "",
            stem,
        ).strip()

        if cleaned == stem:
            break

        stem = cleaned

    # Strip common provider suffixes if a vendor adds them after the part name
    while True:
        cleaned = re.sub(
            rf"(?i)[\s_.-]+(?:{generic_word})$",
            "",
            stem,
        ).strip()

        if cleaned == stem:
            break

        stem = cleaned

    return safe_name(stem)


# Infer part name from a downloaded ZIP
def infer_part_name_from_zip(zip_path: str | Path) -> str:
    symbol_name = infer_part_name_from_zip_symbols(zip_path)

    if symbol_name:
        return symbol_name

    return infer_part_name_from_zip_filename(zip_path)


def validate_kicad_config_dir(config: GuiConfig) -> str | None:
    if config.kicad_config_dir_needs_confirmation:
        return KICAD_CONFIG_CONFIRMATION_REQUIRED

    path = config.resolved_kicad_config_dir
    if not path:
        return KICAD_CONFIG_NOT_DETECTED
    if not Path(path).is_dir():
        return f"KiCad global configuration folder does not exist: {path}"

    return None


# Validate basic config values
def validate_gui_config(config: GuiConfig) -> list[str]:
    # Store validation messages
    errors = []

    # Check project root
    if not config.project_root:
        errors.append("Project root is empty.")
    elif not Path(config.project_root).exists():
        errors.append(f"Project root does not exist: {config.project_root}")
    elif not Path(config.project_root).is_dir():
        errors.append(f"Project root is not a folder: {config.project_root}")
    else:
        project_files = list(Path(config.project_root).glob("*.kicad_pro"))

        if not project_files:
            errors.append("Project root does not contain a .kicad_pro file.")

    # Check downloads folder
    if not config.downloads_folder:
        errors.append("Downloads folder is empty.")
    elif not Path(config.downloads_folder).exists():
        errors.append(f"Downloads folder does not exist: {config.downloads_folder}")
    elif not Path(config.downloads_folder).is_dir():
        errors.append(f"Downloads folder is not a folder: {config.downloads_folder}")

    # Check shared library name
    if not config.library_name.strip():
        errors.append("Library name is empty.")

    # Global import needs persistent storage and a versioned KiCad config folder.
    if config.import_to_global_library:
        if not config.global_library_root:
            errors.append("Global library folder is empty.")
        elif not Path(config.global_library_root).expanduser().is_absolute():
            errors.append("Choose the global library folder with Browse so its location is independent of how the app starts.")
        elif (
            Path(config.global_library_root).exists()
            and not Path(config.global_library_root).is_dir()
        ):
            errors.append(
                f"Global library path is not a folder: {config.global_library_root}"
            )
        elif config.project_root:
            project_root = Path(config.project_root).expanduser().resolve()
            global_root = Path(config.global_library_root).expanduser().resolve()

            if (
                project_root == global_root
                or global_root.is_relative_to(project_root)
                or project_root.is_relative_to(global_root)
            ):
                errors.append(
                    "Global library folder must be separate from the project root."
                )

        if not config.global_library_name:
            errors.append("Global library name is empty.")

        kicad_config_error = validate_kicad_config_dir(config)
        if kicad_config_error:
            errors.append(kicad_config_error)

    # Return validation errors
    return errors
