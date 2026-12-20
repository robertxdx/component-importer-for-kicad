# Changelog

## Unreleased

## 0.1.11 - 2026-12-20

- Switch between **Catalog**, **Favorites** and **BOM** at the top of Search. Clear the search box to revisit recent queries or try a clickable example.
- Sort by name, price, package or stock. Click the **JLC tier** heading to sort by tier, or open **JLC assembly** for stock and tier filters.
- On narrower screens, stock, price and editable BOM quantities stay visible. You can scroll through part details while keeping the import button in view.
- **Total BOM cost** now highlights the estimated cost of all priced lines and flags missing prices. A dash means no prices are available yet.
- In **Favorites**, check multiple parts and click **Remove selected**. Confirm the count to unpin them without changing your BOM or KiCad libraries.

## Earlier changes through 0.1.10

- Added optional simultaneous import into persistent KiCad global symbol and
  footprint libraries, including global table registration and absolute 3D
  model links.
- Added Linux compatibility support for Ubuntu, Zorin OS, Pop!_OS, and close Ubuntu-based distributions.
- Added platform-aware config and downloads folders.
- Added Linux PyInstaller bundle script and Linux testing notes.
- Added safer system tray fallback for Linux desktops without tray support.
- Added case-insensitive ZIP discovery for Linux filesystems.
- Added login startup wording and minimized-to-tray startup behavior.
- Search tab: **JLC tier** column marking JLCPCB Basic / Preferred parts,
  plus **Basic / Preferred** and **In JLC stock** filters above the table.
- Search tab: value ranges (`100nF 16V+`, `cap <=10V`, `10k..100kΩ`),
  metric package codes (`1608` = `0603`) and a
  recent-search history in the search box.
- Search tab: favourite parts (starred in results) with a **Favorites**
  view that refreshes their LCSC stock and starting price.
- Search tab: **BOM** — add parts with a quantity, tick lines to import or
  delete selected lines, edit quantities in the table; saved between sessions
  and refreshed from LCSC like Favorites. Shows a large **Total BOM cost** line
  under the search box using the LCSC price break for each line's quantity, and can export or
  import the BOM as a CSV file. The blue button reads **Import selected to
  KiCad** and imports the ticked BOM lines (disabled while nothing is ticked).
- Search tab: removed the category browsing page and **Browse categories**
  button; type a category name or specifications instead.
- Search tab layout reworked: **Search / Favorites / BOM** view tabs under the
  search box, a tidier toolbar and details card, and a **BOM** column with
  **Remove from BOM** in the Favorites view.
- Favorites view: tick boxes and **Select all** like the BOM, and the blue
  button imports the ticked favorites (**Import selected to KiCad**, disabled
  while nothing is ticked); ticks are saved between sessions.
- Search tab moved right after Configuration in the tab bar.
- **Import to KiCad** now imports the downloaded ZIP straight away,
  whether or not auto-import is enabled; the folder watcher ignores the
  app's own download. Manual Import is only for manually downloaded ZIPs.
- Search downloads, CSV import/export and batch import results are written to
  the **Activity log**, and a failed download opens the log with the reason.
- EasyEDA rate limiting (HTTP 403 after a burst of API calls) is retried twice
  with a pause before reporting; previews are cached, spaced out and fetch the
  3D model only after a short dwell so skimming results makes fewer requests.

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
