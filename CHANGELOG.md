# Changelog

## Unreleased

- Added optional simultaneous import into persistent KiCad global symbol and
  footprint libraries, including global table registration and absolute 3D
  model links.
- Added Linux compatibility support for Ubuntu, Zorin OS, Pop!_OS, and close Ubuntu-based distributions.
- Added platform-aware config and downloads folders.
- Added Linux PyInstaller bundle script and Linux testing notes.
- Added safer system tray fallback for Linux desktops without tray support.
- Added case-insensitive ZIP discovery for Linux filesystems.
- Added login startup wording and minimized-to-tray startup behavior.

### Fixed

- Backups no longer overwrite an earlier backup taken in the same second, so the
  pre-import copy of a library or table is preserved as a real restore point.
- Existing symbol libraries are read and written without dropping non-UTF-8
  bytes, and library writes are atomic (no truncation on crash or full disk).
- 3D model path rewriting in footprints now handles quoted paths with spaces,
  Windows-style backslash prefixes, and multiple model blocks (paired by format,
  duplicates removed).
- Unrelated 3D models are no longer attached to a footprint when several
  candidates exist and none match.
- macOS `__MACOSX` resource forks and hidden files inside ZIPs are ignored.
- Same-name ZIP entries (for example `A.kicad_mod` and `.A.kicad_mod`) no longer
  overwrite each other during extraction.
- `replace_existing_symbols=False` skips existing symbols instead of creating
  duplicate definitions; truncated symbol libraries are rejected instead of
  being spliced inside the last symbol.
- Wildcard footprint filter mode no longer fails validation on a correct import.
- Quitting the app during an import waits for the worker instead of destroying
  the running thread and aborting.
- A failed configuration save no longer terminates the GUI; an unreadable config
  file now raises an error dialog instead of silently resetting to defaults.
- The watcher no longer re-arms itself after auto-import is switched off, and
  incomplete/stalled ZIP downloads are not handed to the importer.
- Queued auto-imports are no longer dropped when an import cannot start.
- CLI: an explicit ZIP path that does not exist is reported as not found instead
  of importing (and with `--delete` deleting) a same-named file elsewhere;
  `%` in library names or paths no longer crashes; `init` in a nested KiCad
  project configures the inner project; empty `--downloads` is rejected;
  malformed config files report an error instead of a traceback.
- Window minimum width was reduced so the UI fits a 1366 px screen, and the
  Symbol Style preview now matches "Use default colors" output.
- Project library tables are backed up before entries are appended.
- Empty downloads/watch folders no longer resolve to the process working
  directory.
- ZIP inspection is bounded in entry count and sanitizes printed names.
- Removed the redundant "Save Configuration" button: the Configuration tab
  autosaves every edit, and the page caption now says so.
- Moved **Downloads / watch folder** from the Project library card to the
  Automation card, with a description of what it is used for.

## 0.1.0 - 2026-05-18

Initial public release.

- Added Windows GUI for importing component ZIP files into KiCad project libraries.
- Added project-local symbol, footprint, 3D model, metadata, source ZIP, and backup folders.
- Added automatic symbol-to-footprint linking.
- Added KiCad project library table updates.
- Added downloads folder watcher for automatic imports.
- Added provider search links.
- Added Windows installer build using PyInstaller and Inno Setup.
