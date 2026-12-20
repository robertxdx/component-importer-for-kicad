# Component Importer for KiCad

**Download a KiCad component ZIP to your Downloads folder and the importer automatically adds it to your KiCad library.** Enable automatic importing once in [Quick start](#quick-start), then leave the app running to watch for new downloads.

The app registers the library in KiCad, assigns the downloaded footprint to the symbol, and links the 3D model to the footprint when those files are included. In KiCad, search for the part number in **Add Symbol** to place the component.

[![Latest Release](https://img.shields.io/github/v/release/robertxdx/component-importer-for-kicad)](https://github.com/robertxdx/component-importer-for-kicad/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Windows](https://img.shields.io/badge/Windows-supported-0078D6)](docs/INSTALL.md)
[![Linux](https://img.shields.io/badge/Linux-Ubuntu_%26_Arch-FCC624)](docs/LINUX.md)
[![AUR](https://img.shields.io/aur/version/kicad-component-importer-git?label=Archlinux%20%7C%20AUR&logo=archlinux)](https://aur.archlinux.org/packages/kicad-component-importer-git)

<p align="center">
  <img
    src="docs/assets/github_header.png"
    alt="KiCad Component Importer for symbols, footprints and 3D models"
    width="950"
  >
</p>

[Download for Windows](https://github.com/robertxdx/component-importer-for-kicad/releases/latest/download/KiCadComponentImporter_Setup.exe) ·
[Download for Linux](https://github.com/robertxdx/component-importer-for-kicad/releases/latest/download/KiCadComponentImporter-linux-x86_64.tar.gz) ·
[Installation guide](docs/INSTALL.md) ·
[Discord community](https://discord.gg/hnFYPJp6CK)

## Why use a KiCad component importer?

A downloaded component package can contain several separate files:

- A `.kicad_sym` symbol library
- One or more `.kicad_mod` footprints
- STEP, WRL or STL 3D models
- A PDF datasheet
- Additional folders and provider metadata

Importing these files manually means deciding where each file belongs, merging symbols, registering libraries, assigning footprints and correcting 3D-model paths.

When a new component ZIP finishes downloading in the watched folder, the importer will do the following.

1. Inspect the archive and identify supported KiCad assets.
2. Merge symbols into the selected symbol library.
3. Copy footprints and 3D models into organized library folders.
4. Assign the imported footprint to the symbol.
5. Repair the footprint's 3D-model reference.
6. Register the symbol and footprint libraries with KiCad.
7. Validate the completed import.
8. Preserve the source ZIP, metadata and backups.

## Project libraries and global libraries

The importer supports two KiCad library workflows.

### Project library

A project library belongs to one KiCad project. Its symbols, footprints and models are stored inside the project folder and registered in that project's library tables.

Use this mode when:

- The component is specific to one design.
- The project must remain portable and self-contained.
- You do not want the component visible in unrelated projects.

### Global library

A global library is stored outside the project and registered in KiCad's user library tables. Its components are available when working on other projects.

Use this mode when:

- You expect to reuse the component.
- You maintain a personal KiCad component library.
- Multiple projects should access the same symbol and footprint.

You can enable **Also import components into a KiCad global library** to import every component into both destinations.

The external library folder contains the actual component files. The KiCad global configuration folder only contains `sym-lib-table` and `fp-lib-table`, which tell KiCad where the external libraries are located.

## Features

- Watch your Downloads folder and automatically import new KiCad component ZIP files
- Continue running from the system tray
- Start automatically when the user signs in
- Merge symbols into an existing `.kicad_sym` library
- Import one or multiple `.kicad_mod` footprints
- Import STEP, STP, WRL and STL 3D models
- Copy PDF datasheets and source ZIP files
- Create project-local KiCad libraries automatically
- Import into persistent global KiCad libraries
- Register libraries in `sym-lib-table` and `fp-lib-table`
- Link imported symbols to their footprints
- Repair 3D-model paths inside footprints
- Apply optional KiCad-style symbol formatting
- Detect and skip components already in a library
- Look up LCSC parts, stock, price breaks and datasheets without an API key
- Filter by JLCPCB Basic/Preferred parts or in-JLC-stock, and sort by tier
- Search value ranges (`100nF 16V+`, `10k..100kΩ`) and metric package codes (`1608` = `0603`)
- Pin favourite parts and refresh their LCSC stock and starting price
- Download a KiCad ZIP from EasyEDA and import it in one click
- Create backups before modifying library files
- Validate symbols, footprints, models and library registration
- Support Windows, Ubuntu-based Linux distributions and Arch Linux

## Supported files

| Asset | Supported formats | Import destination |
|---|---|---|
| KiCad symbols | `.kicad_sym` | Selected symbol library |
| KiCad footprints | `.kicad_mod` | Selected `.pretty` library |
| 3D models | `.step`, `.stp`, `.wrl`, `.stl` | 3D-model library folder |
| Datasheets | `.pdf` | Metadata folder |
| Source archive | `.zip` | Source ZIP folder |
| Import information | `.json` | Metadata folder |

Unsupported files inside an archive are ignored.

## Automatic KiCad symbol formatting

<p align="center">
  <img
    src="docs/assets/symbol_formatting_comparison.png"
    alt="KiCad symbol before and after automatic formatting"
    width="950"
  >
</p>

Downloaded symbols do not always match the appearance of native KiCad symbols. Optional formatting can normalize imported symbols before they are added to the library.

Formatting can:

- Apply KiCad-style body outlines and fill colors
- Normalize symbol text size
- Normalize pin lengths
- Remove cramped custom pin-name offsets
- Adjust simple rectangular symbol bodies
- Improve pin spacing and symbol proportions

Formatting only affects symbols imported by the application. It can be disabled when the original provider formatting should be preserved.

## Download

### Windows

Download and run:

[**KiCadComponentImporter_Setup.exe**](https://github.com/robertxdx/component-importer-for-kicad/releases/latest/download/KiCadComponentImporter_Setup.exe)

The installer creates an application shortcut and can optionally configure startup on login.

### Arch Linux

Install the [`kicad-component-importer-git`](https://aur.archlinux.org/packages/kicad-component-importer-git) AUR package with an AUR helper:

```bash
paru -S kicad-component-importer-git
```

The package installs the desktop application, the `kicad-importer` command line tool and a desktop launcher. See the [installation guide](docs/INSTALL.md#arch-linux-aur) for building it manually with makepkg.

### Ubuntu Linux 

Download:

[**KiCadComponentImporter-linux-x86_64.tar.gz**](https://github.com/robertxdx/component-importer-for-kicad/releases/latest/download/KiCadComponentImporter-linux-x86_64.tar.gz)

Extract the archive and start the application:

```bash
./run.sh
```

To add it to the desktop application menu:

```bash
./install_desktop_entry.sh
```

Linux testing currently focuses on Ubuntu, Zorin OS, Pop!_OS and closely related Ubuntu-based distributions. See the [Linux support notes](docs/LINUX.md).

All available packages can be found on the [latest release page](https://github.com/robertxdx/component-importer-for-kicad/releases/latest).

## Quick start

### 1. Prepare the KiCad project

Create or open the KiCad project once so its folder and `.kicad_pro` file exist.

Close KiCad before configuring a new library for the first time. KiCad may keep symbol and footprint library tables loaded while its editors are open.

### 2. Enable automatic importing

Open the **Configuration** tab and set these fields.

- **KiCad project root** — the folder containing the `.kicad_pro` file
- **Library name** — the project symbol and footprint library name
- **Downloads / watch folder** (in the **Automation** card) — where your component ZIP files are saved; new ZIPs landing there are imported automatically

Check **Automatically import new ZIP files**. Configuration changes are saved automatically — there is no Save button to press.

To also create or reuse a global library, enable the global-library option and configure:

- **Global library folder** — external storage for the actual library files
- **Global library name** — the name displayed in KiCad

The **KiCad global config folder** defaults to the newest KiCad version with both global library tables. Use **Browse** to choose a different version or **Auto-detect** to return to automatic selection.

### 3. Download a component and place it in KiCad

With the importer running, download a KiCad-format component ZIP from a provider such as SnapMagic/SnapEDA, ComponentSearchEngine/SamacSys, or Ultra Librarian. Save it directly to the watched folder. The app waits for the download to finish, imports the component, and shows a confirmation.

After the first import, open KiCad to load the newly registered library. In the schematic editor, open **Add Symbol** and search for the component by part number. Future imports into the same library normally work without restarting KiCad.

## Command line usage

Prefer the terminal? The same import pipeline is available as a
`kicad-importer` command - no window, no Qt, just a command. Set a project up
once, then import parts as you download them:

```bash
# One-time setup, run anywhere inside the KiCad project
kicad-importer init --library MyParts --downloads ~/Downloads

# Import a specific downloaded ZIP
kicad-importer import ul_TPS631000DRLR.zip

# ... or omit the filename to fuzzy-pick from your downloads (uses fzf if installed)
kicad-importer import

# Grab every component ZIP in the current folder, then clean them up
kicad-importer import --all --delete
```

The CLI works from any subfolder of the project - it finds the project root
by itself. Each import merges the symbol, copies footprints and 3D models,
links everything together and registers the library, exactly like the desktop app.

Read [docs/CLI.md](docs/CLI.md) for the full walkthrough, including how file
searching works and the available CLI flags.

## Automatic Downloads-folder importing

Minimize the app to keep watching in the background when a system tray is available. Enable **Start automatically on login** in **Configuration** to launch the watcher when you sign in.

For ZIPs already in the folder when watching starts, open the **Manual Import** tab, select the archive, and click **Import ZIP**.

## Component search

In **Search**, enter an LCSC number such as `C6186` for a direct lookup. No account or API key is required.

Type a part number, a description or specifications. Try `buck 3.3v` for fixed-output step-down converters, `10k ohm 0603 1%` for resistors, or `0.1 µF 0402` for capacitors. The search recognizes equivalent values such as `4k7` and `4700 ohms`, metric package codes (`1608` = `0603`) and ranges such as `100nF 16V+ 0402`, `cap <=10V` or `10k..100kΩ 0603`. It infers specifications from descriptions, so check the datasheet before choosing a part.

Press Enter or click **Search** to run a query, and earlier searches are offered again in the search box.

Sort by **Name**, **Price**, **Package**, **Stock** or **JLC tier**. Stock starts highest first and price starts lowest first. Click the arrow to reverse the order. Missing values appear last.

The **JLC tier** column marks parts JLCPCB assembles as Basic or Preferred. Tick **Basic / Preferred** or **In JLC stock** above the table to hide the rest; the count shows how many matches were hidden.

Press **Add to favorites** in the details panel to pin a part. Pinned parts show a star in results, and the **Favorites** tab under the search box lists them with their current LCSC stock and starting price, refreshed from LCSC each time the view opens. Every pinned part has a tick box with **Select all** and a summary line; the blue **Import selected to KiCad** button imports the ticked parts and is disabled while nothing is ticked (the ticks are saved between sessions). In the Favorites view the **BOM** column shows the BOM quantity of a pinned part and **Remove from BOM** takes it out of the BOM.

To build a bill of materials, type the quantity next to **Add to BOM** and press the button. The **BOM** tab lists each line with its quantity, LCSC stock and starting price. Every line has a tick box and the quantity can be edited in the table. **Select all** ticks the whole BOM, **Delete selected** removes the ticked lines, and the blue **Import selected to KiCad** button downloads and imports only the ticked parts (it is disabled until at least one line is ticked, and reads **Import to KiCad** otherwise). **Export CSV** saves the BOM with unit prices and line totals (UTF-8 with BOM so Excel opens it cleanly). **Import CSV** reads LCSC numbers and quantities from comma, semicolon or tab separated files: it recognizes headers such as `LCSC`, `LCSC Part #`, `Quantity`/`Qty`, `Comment`/`MPN`, `Footprint`/`Package`, `Description`, and headerless `C6186,10` rows. Existing lines have their quantity updated, duplicate codes in one file add up, and lines without a valid LCSC number are skipped and counted. The BOM is stored in `search_bom.json` beside the app config and refreshes stock and price from LCSC when the view opens. Adding the same part again updates its quantity. A **Total BOM cost** line under the search box shows an estimated total in USD: each line is priced with the LCSC price break that applies to its quantity (shown in the **Unit price** column), and editing a quantity or refreshing LCSC updates both. It excludes shipping, taxes and assembly, and lines without an LCSC price are counted as unpriced.

The **Search**, **Favorites** and **BOM** tabs under the search box switch views on the same page. Returning to **Search** re-runs the last query, and the blue **Import to KiCad** button imports the highlighted part outside the BOM view or the ticked BOM lines inside it.

Manufacturer part numbers, keywords and category searches go to the public [JLCSearch index](https://github.com/tscircuit/docs/blob/main/docs/web-apis/jlcsearch-api.md). Search compares a limited set of candidates from this index. The **JLC stock** and **JLC price** columns use indexed assembly inventory and USD estimates. These can differ from LCSC. For a broader search, use **Search LCSC website**.

Select a row to fetch the part's photo, stock, USD price breaks and datasheet from LCSC when available. This uses LCSC's website service, which may change or become unavailable. Verify availability and pricing on the product page before ordering.

### Preview a part

Selecting a result loads available EasyEDA symbol, footprint and 3D previews below the results. Click a preview to enlarge it. Scroll to zoom, drag a drawing to pan, or drag the model to rotate it. Right-drag pans the model. Multi-unit symbols have a unit selector in the enlarged view.

Previews stay in memory and do not trigger imports. They show EasyEDA source drawings and model geometry. KiCad formatting, layer colors and the model's placement on the footprint can differ after conversion. If a preview is unavailable you can still try the download.

### Download a KiCad component

Select a part and click **Import to KiCad**. The app runs [easyeda2kicad](https://github.com/uPesy/easyeda2kicad.py) to fetch EasyEDA data by LCSC number. It saves a ZIP containing the symbol, footprint and available STEP and WRL models in **Configuration → Downloads/watch folder**. The button uses the folder selected when you clicked it. Existing downloads are preserved.

The import starts straight away, whether or not **Automatically import new ZIP files** is enabled; the folder watcher ignores a ZIP the app imported itself. If the symbol or footprint is missing, no ZIP is published. If only the 3D model is missing, the app saves the other files and displays a notice. Check the symbol pins, footprint and model alignment against the datasheet before using a new component. **Manual Import** is only needed for KiCad ZIPs you downloaded yourself. Progress and failures appear in the **Activity log** (a failed download opens it with the reason).

EasyEDA limits requests from one computer after a burst of API calls and answers with a bare HTTP 403 for a minute or two. The app retries twice and, if it still fails, reports that EasyEDA is limiting requests, so wait a minute and try again. Previews are cached, spaced out and fetch the 3D model only after the row stays selected for a moment to keep request volume low.

## Safety and backups

Downloaded ZIP files are inspected before extraction.

The importer protects against:

- ZIP path traversal
- Absolute or unsafe archive paths
- Encrypted archive entries
- Excessive archive entry counts
- Oversized supported files
- Excessive total uncompressed asset size
- Accidental filename traversal outside library folders

Backups are created before existing symbols, footprints, metadata or library tables are modified.

## Build from source

Requirements:

- Python 3.10 or newer
- PyQt6
- NumPy for 3D previews
- easyeda2kicad 1.0.1 (separate AGPL-3.0 command-line tool, included with the Windows and Linux builds)
- PyInstaller for release builds
- Inno Setup 6 for Windows installer builds

Clone the repository and install it:

```bash
git clone https://github.com/robertxdx/component-importer-for-kicad.git
cd component-importer-for-kicad
python -m pip install -e ".[build]"
```

Run from source:

```bash
python -m component_importer.gui_main
```

Run the automated tests:

```bash
python -m unittest discover -s tests -v
```

Build the Windows installer:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows_installer.ps1
```

Build the Linux bundle on a Linux system:

```bash
bash packaging/build_linux_bundle.sh
```

Release files are written beneath `release_builds/<timestamp>/`.

## Documentation and support

- [Installation guide](docs/INSTALL.md)
- [Linux support notes](docs/LINUX.md)
- [Discord community](https://discord.gg/hnFYPJp6CK)
- [Report an issue](https://github.com/robertxdx/component-importer-for-kicad/issues)

If the application saves time in your KiCad workflow, you can [support the project](https://buymeacoffee.com/rtrtechlabs).

## Project status

Component Importer for KiCad is under active development. Provider ZIP layouts can vary, so issue reports with a description of the archive structure are useful when an import is not recognized.

This application is independent open-source software. It is not affiliated with, endorsed by or maintained by the KiCad project.

KiCad and related names belong to their respective owners.

## License

Released under the [MIT License](LICENSE).
