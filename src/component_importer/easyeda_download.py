"""Download one EasyEDA part and publish a complete KiCad ZIP to the watch folder."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from zipfile import ZIP_DEFLATED, ZipFile

from component_importer.symbol_footprint_linker import (
    find_list_blocks_at_depth, find_symbol_blocks, remove_blocks_from_text,
)
from component_importer.zip_scanner import safe_member_filename, scan_cad_zip

# Pauses before retrying when EasyEDA throttles this IP (its HTTP 403 clears in a minute or two)
RATE_LIMIT_RETRY_DELAYS = (20, 45)


def converter_command() -> list[str]:
    if getattr(sys, "frozen", False):
        name = "easyeda2kicad.exe" if os.name == "nt" else "easyeda2kicad"
        return [str(Path(sys.executable).parent / "easyeda2kicad" / name)]
    return [sys.executable, "-m", "easyeda2kicad"]


def _is_rate_limited(output: bytes) -> bool:
    lowered = output.lower()
    return any(marker in lowered for marker in
               (b"http error 403", b"http error 429", b"403: forbidden", b"too many requests"))


def _convert(code: str, work: Path) -> None:
    # Use a relative output path so the ZIP never embeds a machine-specific path.
    command = [*converter_command(), "--full", f"--lcsc_id={code}", f"--output={code}.kicad_sym"]
    environment = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1", "PYTHONIOENCODING": "utf-8"}
    detail = b""
    for attempt, delay in enumerate((0, *RATE_LIMIT_RETRY_DELAYS)):
        if delay:
            time.sleep(delay)
        try:
            process = subprocess.run(
                command, cwd=work, timeout=120, capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=environment,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("The EasyEDA download timed out. Please retry.") from exc
        except FileNotFoundError as exc:
            raise RuntimeError("EasyEDA downloader missing. Reinstall the app or its dependencies.") from exc
        detail = (process.stderr or b"") + (process.stdout or b"")
        if process.returncode == 0:
            return
        if b"No module named easyeda2kicad" in detail:
            raise RuntimeError("Install the project's easyeda2kicad dependency and retry.")
        if _is_rate_limited(detail) and attempt < len(RATE_LIMIT_RETRY_DELAYS):
            # EasyEDA blocks an IP for a short while after a burst of API calls
            continue
        break
    if _is_rate_limited(detail):
        raise RuntimeError(
            f"EasyEDA is limiting requests from this computer (HTTP 403). "
            f"Wait a minute or two, then import {code} again."
        )
    raise RuntimeError(f"EasyEDA could not supply KiCad files for {code}. Check the connection or try another part.")


def _publish(archive: Path, folder: Path, stem: str) -> Path:
    # Don't expose a partial ZIP or overwrite another download with the same name.
    for index in range(1000):
        suffix = f" ({index})" if index else ""
        target = folder / f"{stem}{suffix}.zip"
        try:
            if os.name == "nt":
                archive.rename(target)  # On Windows rename fails if the destination exists.
            else:
                try:
                    os.link(archive, target)
                except FileExistsError:
                    continue
                except OSError:
                    # Filesystems without hard links (exFAT, SMB, overlay) still work
                    shutil.copy2(archive, target)
                    archive.unlink()
            return target
        except FileExistsError:
            continue
    raise FileExistsError(f"Too many downloads named {stem} in {folder}.")


def download_kicad_zip(code: str, folder: str) -> tuple[Path, bool]:
    """Return the completed archive and whether it includes a 3D model."""
    if not re.fullmatch(r"C[0-9]{1,12}", code):
        raise ValueError("Invalid LCSC part number.")
    destination = Path(folder).resolve()
    if not folder.strip() or not destination.is_dir():
        raise ValueError("Choose an existing Downloads/watch folder in Configuration.")

    with TemporaryDirectory(prefix=".easyeda-", dir=destination) as temp:
        work = Path(temp)
        _convert(code, work)
        symbol = work / f"{code}.kicad_sym"
        footprints = list((work / f"{code}.pretty").glob("*.kicad_mod"))
        models = [path for path in (work / f"{code}.3dshapes").glob("*")
                  if path.suffix.lower() in {".step", ".stp", ".wrl"} and path.stat().st_size]
        if not symbol.is_file() or not footprints:
            raise ValueError(f"EasyEDA did not provide both a symbol and a footprint for {code}.")
        symbols = find_symbol_blocks(symbol.read_text(encoding="utf-8"))
        if not symbols:
            raise ValueError(f"No KiCad symbol was found for {code}.")
        name = safe_member_filename(symbols[0]["name"][:80], fallback=code)

        archive = work / "download.part"
        with ZipFile(archive, "x", ZIP_DEFLATED) as zf:
            zf.write(symbol, symbol.name)
            for path in footprints:
                text = path.read_text(encoding="utf-8")
                if not text.lstrip().startswith(("(module ", "(footprint ")):
                    raise ValueError(f"Invalid KiCad footprint for {code}.")
                if not models:
                    # EasyEDA can return a model reference even when no file exists.
                    text = remove_blocks_from_text(text, find_list_blocks_at_depth(text, "model", 1))
                zf.writestr(path.relative_to(work).as_posix(), text)
            for path in models:
                zf.write(path, path.relative_to(work).as_posix())

        scan_cad_zip(archive)
        return _publish(archive, destination, f"{name}_{code}"), bool(models)
