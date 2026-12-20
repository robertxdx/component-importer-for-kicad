"""Read and write the Search tab BOM as a CSV file."""

from dataclasses import dataclass
from io import StringIO
from pathlib import Path
import csv
import re

# Refuse to read huge files: a BOM is a small list of parts
MAX_BOM_FILE_BYTES = 2 * 1024 * 1024

EXPORT_HEADERS = (
    "Quantity", "LCSC", "MPN", "Package", "Description",
    "Unit Price (USD)", "Line Total (USD)", "Stock",
)

LCSC_CODE = re.compile(r"C[0-9]{1,12}", re.I)

CODE_HEADERS = {
    "lcsc", "lcsc#", "lcsc code", "lcsc part", "lcsc part #", "lcsc part number",
    "lcsc supplier part", "supplier part", "supplier part #", "supplier part number",
    "part number", "code", "jlcpcb part #", "jlc part #",
}
QUANTITY_HEADERS = {"quantity", "qty", "qnty", "count", "amount"}
MPN_HEADERS = {"mpn", "mfr", "mfr part", "mfr part #", "manufacturer part",
               "manufacturer part number", "comment", "value"}
PACKAGE_HEADERS = {"package", "footprint", "case"}
DESCRIPTION_HEADERS = {"description", "desc", "name", "details"}


@dataclass
class BomRow:
    """One imported BOM line."""

    code: str
    quantity: int = 1
    mpn: str = ""
    package: str = ""
    description: str = ""


def price_text(value) -> str:
    """Plain decimal text for a USD amount, without a currency sign."""
    if value is None:
        return ""
    return f"{value:.6f}".rstrip("0").rstrip(".")


def export_bom_csv(items, path, unit_price) -> int:
    """Write BOM lines with unit price and line total to path; returns line count."""
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(EXPORT_HEADERS)
    lines = 0
    for record in items.values():
        unit = unit_price(record)
        total = unit * record.quantity if unit is not None else None
        writer.writerow((
            record.quantity, record.code, record.mpn, record.package, record.description,
            price_text(unit), price_text(total),
            "" if record.stock is None else record.stock,
        ))
        lines += 1
    # utf-8-sig opens cleanly in Excel
    Path(path).write_text(output.getvalue(), encoding="utf-8-sig")
    return lines


def _normalize(text) -> str:
    return " ".join(str(text).strip().lower().replace("_", " ").split())


def _decode(path) -> str:
    raw = Path(path).read_bytes()
    if len(raw) > MAX_BOM_FILE_BYTES:
        raise ValueError("BOM file is larger than 2 MB")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_rows(text) -> list[list[str]]:
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [row for row in csv.reader(StringIO(text), dialect)
            if any(cell.strip() for cell in row)]


def read_bom_csv(path) -> tuple[list[BomRow], int]:
    """Read LCSC codes and quantities from a CSV file.

    Returns the merged rows (duplicate codes add their quantities) and the
    number of lines skipped because no valid LCSC code was found.
    """
    rows = _read_rows(_decode(path))
    if not rows:
        return [], 0

    header = [_normalize(cell) for cell in rows[0]]
    code_column = next((index for index, cell in enumerate(header) if cell in CODE_HEADERS), None)
    columns = {"quantity": None, "mpn": None, "package": None, "description": None}
    named = {"quantity": QUANTITY_HEADERS, "mpn": MPN_HEADERS,
             "package": PACKAGE_HEADERS, "description": DESCRIPTION_HEADERS}
    for index, cell in enumerate(header):
        if index == code_column:
            continue
        for field, names in named.items():
            if columns[field] is None and cell in names:
                columns[field] = index
                break
    has_header = code_column is not None or any(
        value is not None for value in columns.values()
    )
    data_rows = rows[1:] if has_header else rows

    result: list[BomRow] = []
    merged: dict[str, BomRow] = {}
    skipped = 0
    for row in data_rows:
        if code_column is not None and code_column < len(row):
            candidate = row[code_column].strip()
        else:
            candidate = next((cell.strip() for cell in row if LCSC_CODE.fullmatch(cell.strip())), "")
        code = candidate.upper()
        if not LCSC_CODE.fullmatch(code):
            skipped += 1
            continue

        def cell(name):
            index = columns[name]
            return row[index].strip() if index is not None and index < len(row) else ""

        quantity_text = cell("quantity")
        if not quantity_text:
            quantity_text = next((
                value.strip() for index, value in enumerate(row)
                if index != code_column and value.strip().replace(",", "").isdigit()
            ), "1")
        try:
            quantity = int(float(quantity_text.replace(",", "")))
        except ValueError:
            quantity = 1
        quantity = max(quantity, 1)

        entry = BomRow(code, quantity, cell("mpn"), cell("package"), cell("description"))
        if code in merged:
            merged[code].quantity += entry.quantity
            for name in ("mpn", "package", "description"):
                if not getattr(merged[code], name):
                    setattr(merged[code], name, getattr(entry, name))
        else:
            merged[code] = entry
            result.append(entry)
    return result, skipped
