# FreeSpace

A simple Linux desktop app that shows what is eating your disk. It scans a folder (or the whole drive) and lists the **biggest files and folders first**, so you can check them and delete what you don't need.

## Screenshots

Screenshots use made-up demo data, not a real drive.

![Biggest files](screenshots/02-biggest-files.png)

![Biggest folders](screenshots/03-biggest-folders.png)

![Filter by file type](screenshots/04-filter-by-type.png)

![Zoomed in](screenshots/05-zoomed.png)

## Features

- Disk usage bar with used and free space
- Biggest files and biggest folders, largest first, with a size bar on each row
- Filter by name, or click a file-type chip (for example `.mp4`) to see only those files
- Quick scan buttons: Home, Downloads, `.cache`, Whole drive
- **Show** opens the item's folder; **Trash** moves it to the Trash, so you can restore it
- Zoom in and out: `Ctrl +`, `Ctrl -`, `Ctrl 0`, or `Ctrl` + mouse wheel
- Follows your light or dark system theme

## Safety

- Scanning only reads file names and sizes. It never opens file contents.
- Nothing goes online.
- Trash asks for confirmation first and uses the system Trash (`gio trash`).
- System folders, your home folder and anything outside the scanned folder cannot be trashed.

## Requirements

- Linux with Python 3
- PySide6 (`pip install PySide6`)
- `gio` (part of GLib; installed on most desktops) for the Trash button

## Run

```
python3 freespace_desktop.py
```

## Notes

- Sizes are real disk usage, so they can differ slightly from what a file manager shows.
- On filesystems with separate areas (such as btrfs with a separate `/home`), untick "Stay on this drive only" or use the **Whole drive (/)** button so every area is scanned.
