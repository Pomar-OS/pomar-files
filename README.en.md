[🇧🇷 Português](README.md) · 🇺🇸 English

# Pomar Files

The file manager: sidebar, icon, list and column views, Quick Look with the space bar, Trash with Put Back and network servers.

Part of **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, which brings the Mac way of working to any computer running Ubuntu 24.04, especially old Macs. Development happens in `pomar-os`; this repository is a copy synced on every release, for anyone who wants to study or reuse just this program. The interface is in Brazilian Portuguese (in Pomar OS this app is called **Arquivos**).

![Files](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/arquivos-colunas.webp)

## What it does

- Icon, list and column views (⌘1, ⌘2, ⌘3), with photo and video thumbnails
- Quick Look with the space bar (images, PDF, text, audio and video); the arrow keys move to the next file
- New Folder (⌘⇧N) opens straight into renaming; Duplicate (⌘D); Go to Folder (⌘⇧G); Undo (⌘Z)
- Compress makes "name.zip" (or "Archive.zip") next to the items, ready to rename; opening a zip, tar.gz, tar.xz, 7z or rar expands it in place, without opening another app
- Long jobs show their progress in the status bar, with a stop button; password-protected zips ask in a sheet; Quick Look on an archive lists its contents
- Copy and paste; ⌘⌥V moves; the status bar shows the item count and free space
- Right-click menus just like macOS: file, folder, multiple items, empty area, Trash, sidebar, disks and servers
- Network in the sidebar and Connect to Server (⌘K); ⏏ ejects disks and disconnects servers
- Deleting always moves to the Trash; copies and moves go through KDE's KIO
- Handles the browsers' "Show in folder" (D-Bus org.freedesktop.FileManager1)

## Shortcuts

| Shortcut | What it does |
|---|---|
| Space | Quick Look |
| Enter | rename |
| ⌘↓ / ⌘↑ | open / enclosing folder |
| ⌘⌫ | move to Trash |
| ⌘I | get info |
| ⌘⇧. | hidden files |
| ⌘F | search |

## Use

The easiest way is to install the whole of Pomar OS: see the [install guide](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALL.en.md).

To study or run just this program on Ubuntu 24.04 with KDE Plasma 5, the code is in `src/` (with `src/comum/`, the library shared by the apps). Dependencies for each app are listed in step `75-macos.sh` of pomar-os.

The names shown on screen come from the brand package (`src/comum/marca.py`).

## Tests

The `teste_*.py` files run headless (`QT_QPA_PLATFORM=offscreen`) with fake data and services.

## License and authors

GPL-3.0. Created by **Alan Grossi** and **Claude** (Anthropic), 2026.

