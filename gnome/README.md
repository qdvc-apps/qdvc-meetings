# QDVC Meetings for GNOME

Keep a record of your meetings: when and where they are (a room, a Google
Maps link, or a Microsoft Teams or Zoom link), who is in them, and the notes,
decisions and action items that come out of them. A GNOME app built with
GTK 4 and libadwaita.

Your meetings are a plain folder of small YAML files, one per meeting, so
they stay portable, greppable, and friendly to Git or Syncthing. The format is
documented in [../docs/FILE_FORMAT.md](../docs/FILE_FORMAT.md) and is shared
with [QDVC Meetings for macOS](../macos/README.md): the two editions can work
on the same workspace.

![The list, with a meeting's notes](docs/screenshots/list-light.png)

## What it does

The window has a sidebar, the meetings — as a **list** beside the selected
meeting, or a **month calendar** (Alt+1 / Alt+2, or the buttons in the header
bar) — and on a narrow window it folds into one column, like Geary. The
layout and its precedents in GNOME Calendar, Files, Geary and Contacts are
explained in [docs/DESIGN.md](docs/DESIGN.md).

- **Sidebar:** Today, Upcoming, Past and All Meetings, with counts, and
  everyone who has been in a meeting. Choosing a person shows their meetings;
  right-click a person to rename them in every meeting at once.
- **List:** meetings under date headings (Today, Tomorrow, the weekdays, Next
  Week, …), each with its time, location, people and a **notes badge** with
  the number of notes, action items and decisions. Meetings that have
  happened without notes say "No notes". Double-click a meeting to edit it.
- **Calendar:** a month grid, as in GNOME Calendar. Meetings with notes carry
  a notes symbol, and those with attachments a paperclip. Click a meeting to
  see it in the list; double-click a day to add a meeting; drag a meeting to
  another day to move it (with Undo). Alt+← / Alt+→ change month, Ctrl+T
  returns to this month.
- **Meeting pane:** the date and time; the location with **Join** (Teams,
  Zoom), **Open Map** (Google Maps) or **Show in Maps** (a place, in GNOME
  Maps); your instructions for the platform as a callout; the people (click
  one to see their meetings); the description, attachments and notes.
- **Attachments:** add screenshots, photos, PDFs or any file with
  Ctrl+Shift+A, the paperclip button, or by dropping them on the meeting.
  They are copied into a folder beside the meeting's file and shown as
  thumbnails; click one to preview it (with GNOME's previewer, as the space
  bar does in Files) and right-click to open it or show it in Files.
- **Notes**, edited in place: Return starts the next note, Return on an empty
  note stops, Shift+Return adds a line break. Each note is a plain note, an
  **action item** or a **decision** (its icon, its context menu, or Ctrl+0 /
  Ctrl+1 / Ctrl+2). Action items have an "Assigned to" field that suggests
  the meeting's people first. **Drag a note by its handle** to move it, or use
  Alt+↑ / Alt+↓.
- **New Meeting** (Ctrl+N) and **Edit Meeting** (Ctrl+E) open a dialog with
  the title, date (on a calendar), start and end, location (its kind is shown
  as you type), people (with suggestions) and description. **Duplicate**
  (Ctrl+D) copies a meeting to a week later without its notes. **Move to
  Trash** (Delete in the list or calendar) removes it at once and offers Undo.
- **Export** a meeting's notes as a **Word document** (Ctrl+Shift+S), as
  **Markdown**, or **Copy Notes as Plain Text** (Ctrl+Shift+C).
- **Undo** (Ctrl+Z) covers every change to a meeting; typing is undone by the
  note itself while you edit it.
- **Preferences** (Ctrl+,): reopen the last workspace, the default length of
  a new meeting, the first day of the week, and short instructions for
  Microsoft Teams and Zoom (saved in the workspace, so they travel with it).

All the shortcuts are listed in the app: main menu › Keyboard Shortcuts
(Ctrl+?).

## Requirements

- A Linux desktop with GTK 4 and **libadwaita 1.5 or later** (GNOME 46:
  Ubuntu 24.04, Debian 13, Fedora 40 or later). It looks most at home in
  GNOME, and runs on any desktop.
- Python 3.10 or later with PyGObject and PyYAML:

```sh
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-yaml   # Debian, Ubuntu
sudo dnf install python3-gobject gtk4 libadwaita python3-pyyaml        # Fedora
sudo pacman -S python-gobject gtk4 libadwaita python-yaml              # Arch
```

There is nothing to compile.

## Install and run

From the repository root (or from `gnome/`, with `scripts/build-app.sh`):

```sh
scripts/build-app.sh --install   # check, test and install for your user
```

That installs the app under `~/.local` (no root needed): it appears in
Activities and can be pinned to the Dock, and `qdvc-meetings` runs it from a
terminal (if `~/.local/bin` is on your `PATH`). After pulling or editing the
code, run the same command again: it takes a couple of seconds, and if the
app is running it is closed (saving first) and started again.

```sh
gnome/scripts/build-app.sh             # check dependencies, run the tests, stage build/
gnome/scripts/build-app.sh --no-tests  # skip the tests
gnome/scripts/build-app.sh --run       # start the staged (or, with --install, installed) app
gnome/scripts/build-app.sh --uninstall # remove it again (your workspaces are untouched)
python3 gnome/qdvc_meetings.py         # run straight from the checkout
cd gnome && python3 -m unittest discover -s tests   # the tests
```

What `--install` puts where:

| Path | What |
| --- | --- |
| `~/.local/share/qdvc-meetings/app/` | the program |
| `~/.local/bin/qdvc-meetings` | the launcher |
| `~/.local/share/applications/qdvc.Meetings.desktop` | the menu entry (named after the application ID, so GNOME on Wayland matches the window to it) |
| `~/.local/share/icons/hicolor/{scalable,symbolic}/apps/qdvc.Meetings*.svg` | the icons |

To write the launcher by hand instead, the `.desktop` file is
`data/qdvc.Meetings.desktop.in` with `@BINDIR@` replaced; check it with
`desktop-file-validate` and refresh the menu with `update-desktop-database
~/.local/share/applications`. `StartupWMClass=qdvc-meetings` matches the
program name the app sets, for X11 sessions.

The repository's `sample-workspace/` is ready to try (main menu › Open
Workspace…; it is safest to open a copy). Its meetings are around October
2026. Opening any other folder, even an empty one, offers to start a
workspace there. A workspace folder can also be passed on the command line:
`qdvc-meetings ~/Documents/meetings`.

## Where things are stored

- Your meetings, their attachments and platform instructions: only in the
  workspace folder, in the format of [../docs/FILE_FORMAT.md](../docs/FILE_FORMAT.md).
  Every change is written straight away (typing in a note, after a short
  pause). Deleted meetings and attachments go to the Trash.
- Preferences (recent workspaces, view, default length, week start, window
  size): `~/.config/qdvc-meetings/config.yml`.
- Exports: wherever you choose.

## Documentation

- **[docs/DESIGN.md](docs/DESIGN.md)** — the window and its GNOME precedents,
  and how it differs from the macOS edition.
- **[docs/MAINTENANCE.md](docs/MAINTENANCE.md)** — modules, how changes reach
  the disk, behaviour to preserve, tests, and where the app departs from the
  QDVC GTK app specification.
