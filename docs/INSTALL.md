# Installation Guide

Component Importer for KiCad currently supports Windows, Ubuntu-based Linux distributions and Arch Linux.

## Windows

1. Download the latest Windows installer from the GitHub release assets:

```text
KiCadComponentImporter_Setup.exe
```

2. Run the installer.
3. Launch **KiCad Component Importer** from the Start menu.
4. In the Configuration tab, select your KiCad project folder and library name, and set the downloads / watch folder in the Automation card. Changes are saved automatically — there is no Save button. On later launches the saved configuration is active automatically. The login startup option opens the app minimized to the tray when a system tray is available.

## Linux Bundle

The Linux bundle targets Ubuntu, Zorin OS, Pop!_OS, and close Ubuntu-based distributions.

1. Download the Linux archive from the release assets, when provided:

```text
KiCadComponentImporter-linux-x86_64.tar.gz
```

2. Extract it:

```bash
tar -xzf KiCadComponentImporter-linux-x86_64.tar.gz
cd KiCadComponentImporter
```

3. Run the app:

```bash
./run.sh
```

4. Optionally install a user-level desktop launcher:

```bash
./install_desktop_entry.sh
```

After that, search for **KiCad Component Importer** in your app launcher. The login startup option opens the app minimized to the tray when a system tray is available.

## Arch Linux (AUR)

The application is packaged for Arch Linux as
[`kicad-component-importer-git`](https://aur.archlinux.org/packages/kicad-component-importer-git),
which builds the latest state of the main branch.

Install it with an AUR helper such as [paru](https://github.com/Morganamilo/paru):

```bash
paru -S kicad-component-importer-git
```

Or build it manually with makepkg:

```bash
git clone https://aur.archlinux.org/kicad-component-importer-git.git
cd kicad-component-importer-git
makepkg -si
```

Since it is a VCS package, `paru -Syu --devel` rebuilds it when new commits land on the main branch.

## Linux Source Install

Use this path when testing from the repository.

1. Install basic tools:

```bash
# Ubuntu-based (includes the Qt/XCB runtime libraries PyQt6 needs)
sudo apt update
sudo apt install git python3 python3-venv python3-pip libxcb-cursor0 libxcb-xinerama0 libxkbcommon-x11-0 libegl1 libgl1

# Arch
sudo pacman -S --needed git python python-pip libxcb xcb-util-cursor libxkbcommon-x11 mesa
```

2. Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

3. Install the app:

```bash
python -m pip install -U pip
python -m pip install -e ".[build]"
```

4. Run it:

```bash
python -m component_importer.gui_main
```

## Build The Linux Bundle

From the repository root on Linux:

```bash
bash packaging/build_linux_bundle.sh
```

The archive is written to:

```text
release_builds/<timestamp>/KiCadComponentImporter-linux-<arch>.tar.gz
```

## Update

Windows: install the newer `.exe` release over the old one.

Linux bundle: remove or replace the old extracted `KiCadComponentImporter` folder, then extract the newer archive. If you installed the desktop launcher, run `./install_desktop_entry.sh` again from the new folder.

## Uninstall

Windows: uninstall from Windows Apps & Features.

Linux bundle: delete the extracted `KiCadComponentImporter` folder. If you installed the desktop launcher, remove:

```bash
rm -f ~/.local/share/applications/kicad-component-importer.desktop
rm -f ~/.local/share/icons/hicolor/256x256/apps/kicad-component-importer.png
rm -f ~/.config/autostart/kicad-component-importer.desktop
```
