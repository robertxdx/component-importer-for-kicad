"""Text file helpers that preserve existing bytes and never truncate in place."""

import os
import tempfile
from pathlib import Path

# KiCad libraries may legitimately contain bytes that are not valid UTF-8
# (older editors, non-UTF-8 property text). surrogateescape keeps those bytes
# round-trippable instead of silently deleting them, and newline="" keeps the
# file's original CRLF/LF line endings intact.
TEXT_ENCODING = "utf-8"
TEXT_ERRORS = "surrogateescape"


# Read a text file without losing undecodable bytes or changing line endings
def read_text_preserve(path: str | Path) -> str:
    with open(path, "r", encoding=TEXT_ENCODING, errors=TEXT_ERRORS, newline="") as handle:
        return handle.read()


# Decode bytes (for example a ZIP member) without losing undecodable bytes
def decode_text_preserve(data: bytes) -> str:
    return data.decode(TEXT_ENCODING, errors=TEXT_ERRORS)


# Write a text file atomically so an interrupted write cannot truncate the target
def write_text_atomic(
    path: str | Path,
    content: str,
    encoding: str = TEXT_ENCODING,
    errors: str = TEXT_ERRORS,
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None

    try:
        fd, temp_name = tempfile.mkstemp(
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
        )
        with os.fdopen(fd, "w", encoding=encoding, errors=errors, newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
        temp_name = None
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
