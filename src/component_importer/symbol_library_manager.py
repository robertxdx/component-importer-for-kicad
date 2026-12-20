# Import Path for filesystem operations
from pathlib import Path

# Import parser helpers from the existing symbol footprint linker
from component_importer.symbol_footprint_linker import find_symbol_blocks, remove_blocks_from_text

# Import byte-preserving read and atomic write helpers
from component_importer.file_io import read_text_preserve, write_text_atomic


EMPTY_SYMBOL_LIBRARY_CONTENT = (
    "(kicad_symbol_lib\n"
    "  (version 20231120)\n"
    '  (generator "component_importer")\n'
    '  (generator_version "0.1")\n'
    ")\n"
)


# Create an empty KiCad symbol library if needed
def create_empty_symbol_library(symbol_library_path: str | Path) -> None:
    # Convert input to Path object
    symbol_library_path = Path(symbol_library_path)

    # Do nothing if file already exists
    if symbol_library_path.exists():
        return

    # Create parent folder if needed
    symbol_library_path.parent.mkdir(parents=True, exist_ok=True)

    # Write minimal KiCad symbol library
    write_text_atomic(symbol_library_path, EMPTY_SYMBOL_LIBRARY_CONTENT)


# Find the closing parenthesis of the root (kicad_symbol_lib ...) block
def find_symbol_library_insert_position(content: str) -> int:
    # Locate the root block opening
    start = content.find("(")

    if start == -1:
        raise ValueError("Invalid KiCad symbol library. No opening parenthesis found.")

    # Walk the root block, ignoring parentheses inside quoted strings
    depth = 0
    in_quote = False
    index = start

    while index < len(content):
        char = content[index]

        if in_quote:
            if char == "\\":
                index += 2
                continue

            if char == '"':
                in_quote = False
        elif char == '"':
            in_quote = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1

            if depth == 0:
                # The root block must be the last thing in the file
                if content[index + 1:].strip():
                    raise ValueError(
                        "Invalid KiCad symbol library. Unexpected content after the root block."
                    )

                return index

        index += 1

    raise ValueError("Invalid KiCad symbol library. Unbalanced parentheses.")


# Remove existing symbols from target content if their names match imported symbols
def remove_existing_symbols_by_name(
    target_content: str,
    symbol_names_to_replace: list[str],
) -> str:
    # Find existing symbol blocks in target library
    existing_symbol_blocks = find_symbol_blocks(target_content)

    # Store blocks to remove
    blocks_to_remove = []

    # Loop through existing symbols
    for block in existing_symbol_blocks:
        # If symbol name matches one of the imported symbols, mark it for removal
        if block.get("name") in symbol_names_to_replace:
            blocks_to_remove.append(block)

    # Remove matching blocks
    cleaned_content = remove_blocks_from_text(
        text=target_content,
        blocks=blocks_to_remove,
    )

    # Return cleaned content
    return cleaned_content


# Merge symbol blocks from source content into one target KiCad symbol library
def merge_symbol_library_content_into_target(
    target_symbol_library_path: str | Path,
    source_symbol_library_content: str,
    replace_existing_symbols: bool = True,
) -> dict:
    # Convert target path to Path object
    target_symbol_library_path = Path(target_symbol_library_path)

    # Create target symbol library if missing
    create_empty_symbol_library(target_symbol_library_path)

    # Read current target symbol library without losing existing bytes
    target_content = read_text_preserve(target_symbol_library_path)

    # Treat an empty or whitespace-only file as a fresh library
    if not target_content.strip():
        target_content = EMPTY_SYMBOL_LIBRARY_CONTENT

    # Find symbol blocks inside source symbol library
    source_symbol_blocks = find_symbol_blocks(source_symbol_library_content)

    # Stop if no symbols were found
    if not source_symbol_blocks:
        return {
            "target_symbol_library": str(target_symbol_library_path),
            "merged_symbol_names": [],
            "replaced_existing_symbols": [],
            "skipped_existing_symbols": [],
            "updated": False,
            "message": "No symbol blocks found in source symbol library.",
        }

    # Keep one block per symbol name so a library never gets duplicate definitions
    unique_source_blocks = {}
    for block in source_symbol_blocks:
        block_name = block.get("name", "")
        if block_name:
            unique_source_blocks[block_name] = block

    source_symbol_blocks = list(unique_source_blocks.values())

    # Get imported symbol names
    imported_symbol_names = [
        block.get("name", "Unknown")
        for block in source_symbol_blocks
    ]

    # Find existing top-level symbol names in the target library
    existing_symbol_names = [
        block.get("name", "Unknown")
        for block in find_symbol_blocks(target_content)
    ]

    # Store replaced and skipped symbol names
    replaced_existing_symbols = []
    skipped_existing_symbols = []

    # Blocks that were not replaced must not be appended again as duplicates
    if replace_existing_symbols:
        replaced_existing_symbols = [
            symbol_name
            for symbol_name in imported_symbol_names
            if symbol_name in existing_symbol_names
        ]

        target_content = remove_existing_symbols_by_name(
            target_content=target_content,
            symbol_names_to_replace=imported_symbol_names,
        )
    else:
        skipped_existing_symbols = [
            symbol_name
            for symbol_name in imported_symbol_names
            if symbol_name in existing_symbol_names
        ]

        if len(skipped_existing_symbols) == len(imported_symbol_names):
            return {
                "target_symbol_library": str(target_symbol_library_path),
                "merged_symbol_names": [],
                "replaced_existing_symbols": [],
                "skipped_existing_symbols": skipped_existing_symbols,
                "updated": False,
                "message": "All source symbols already exist in the target library.",
            }

    # Build text to insert
    symbols_to_insert = ""

    for block in source_symbol_blocks:
        if block.get("name") in skipped_existing_symbols:
            continue

        symbols_to_insert += "\n"
        symbols_to_insert += block["text"]
        symbols_to_insert += "\n"

    # Find insert position before the root block's closing parenthesis
    insert_position = find_symbol_library_insert_position(target_content)

    # Insert symbols into target library
    updated_content = (
        target_content[:insert_position]
        + symbols_to_insert
        + target_content[insert_position:]
    )

    merged_symbol_names = [
        symbol_name
        for symbol_name in imported_symbol_names
        if symbol_name not in skipped_existing_symbols
    ]

    # Check if target file changed
    updated = updated_content != target_content

    # Write updated target library atomically
    if updated:
        write_text_atomic(target_symbol_library_path, updated_content)

    # Return merge summary
    return {
        "target_symbol_library": str(target_symbol_library_path),
        "merged_symbol_names": merged_symbol_names,
        "replaced_existing_symbols": replaced_existing_symbols,
        "skipped_existing_symbols": skipped_existing_symbols,
        "updated": updated,
        "message": f"Merged {len(merged_symbol_names)} symbol(s).",
    }


# Merge a symbol library file into a target KiCad symbol library
def merge_symbol_library_file_into_target(
    target_symbol_library_path: str | Path,
    source_symbol_library_path: str | Path,
    replace_existing_symbols: bool = True,
) -> dict:
    # Convert source path to Path object
    source_symbol_library_path = Path(source_symbol_library_path)

    # Stop if source file does not exist
    if not source_symbol_library_path.exists():
        raise FileNotFoundError(
            f"Source symbol library not found: {source_symbol_library_path.resolve()}"
        )

    # Read source symbol library content without losing existing bytes
    source_content = read_text_preserve(source_symbol_library_path)

    # Merge source content into target library
    return merge_symbol_library_content_into_target(
        target_symbol_library_path=target_symbol_library_path,
        source_symbol_library_content=source_content,
        replace_existing_symbols=replace_existing_symbols,
    )