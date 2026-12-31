# QDVC Meetings for GNOME — Maintenance Guide

The shared conventions of the QDVC GTK apps are in the
**QDVC Python desktop applications specification**,
<https://github.com/qdvc-apps/qdvc-python-gtk-app-specification/>. This guide
covers only what is specific to this app, and every place it departs from
the specification (§4).

The one rule that matters most: **the workspace is the contract.** The files
the app writes are documented in [../../docs/FILE_FORMAT.md](../../docs/FILE_FORMAT.md),
shared with the macOS edition in [../../macos](../../macos/README.md), and
checked by the tests. Any change to a file name or to the bytes of a file is
a format change: update FILE_FORMAT.md, both editions and both test suites
together.

## 1. Layout

```
qdvc_meetings.py          entry point (checks Python, GTK 4, libadwaita ≥ 1.5, PyYAML)
qdvc/                     pure core: no GTK (or gi) imports
qdvc/gtk4/                the GTK 4 / libadwaita front-end (every module gtk4_*), style.css
tests/test_core.py        the macOS CoreTests, ported; parity; the session
tests/test_gtk4_smoke.py  stub-gi imports; the window built on the sample (with a display)
tests/stubs/gi/           the permissive fake gi used by the smoke test
data/                     qdvc.Meetings.desktop.in, icons (generated)
tools/make_icon.py        regenerates data/icons/
tools/snapshot.py         renders the UI to PNGs without a desktop (xvfb-run)
scripts/build-app.sh      checks, tests, stages build/, installs to ~/.local
docs/                     DESIGN, this guide, screenshots
```

The repository's `sample-workspace/` and `docs/FILE_FORMAT.md`, one level up,
are shared with the macOS edition. This edition shares no code with it.

## 2. Modules

Pure core (`qdvc/`), with the macOS file each was ported from:

| Module | Responsibility | macOS origin |
| --- | --- | --- |
| `dates.py` | days (`datetime.date`) and times, parsing and printing, weeks and months | `Dates.swift` |
| `models.py` | `Meeting`, `Note`, `NoteKind`, `LocationKind` (link detection), `ConferencePlatform`, `PlatformInstructions`, search | `Models.swift` |
| `naming.py` | the slug, file stems, collision suffixes, export names | `Naming.swift` |
| `people.py` | name normalisation, `PeopleIndex`, suggestions, short names, renaming | `People.swift` |
| `meeting_file.py` | reading and writing meeting files and `platforms.yml` | `MeetingFile.swift` |
| `workspace.py` | scanning, loading (cached by mtime and size), saving with renames that carry the attachments folder, attachments, atomic writes | `Workspace.swift` |
| `formatting.py` | `DateBucketer` (list headings), `MeetingFormatter` | `Formatting.swift` |
| `export.py` | plain text, Markdown, Word (stored ZIP via `zipfile`) | `Export.swift`, `DOCX.swift`, `Zip.swift` |
| `session.py` | all window state and actions: filters, selection, editing, notes, attachments, deletion with Undo, undo/redo, debounced saves | `AppModel.swift` |
| `config.py`, `ui_prefs.py`, `platform_utils.py` | preferences; shortcuts table, filters, icons and labels; Trash, locale week start, Maps URIs | `Prefs.swift`, `Platform.swift` |

Front-end (`qdvc/gtk4/`):

| Module | Responsibility |
| --- | --- |
| `gtk4_app.py` | `Adw.Application`: accelerators from `ui_prefs.SHORTCUTS`, CSS, bundled icons, `app.quit` |
| `gtk4_window.py` | the window: split views, header bars, search, banners, status pages, toasts, dialogs, breakpoints, and the action handlers (`on_action`) |
| `gtk4_actions.py` | every `win.*` action, its enabled state (`update`), and the menus |
| `gtk4_sidebar.py` | the sidebar |
| `gtk4_meeting_list.py` | the list and its rows |
| `gtk4_calendar.py` | the month grid: `MonthView`, `DayCell` (a custom widget that shows as many chips as fit), `MeetingChip` |
| `gtk4_meeting_pane.py` | the meeting pane, attachment tiles and thumbnails, file drops |
| `gtk4_notes.py` | the notes list and rows: in-place editing, kinds, assignees, drag and drop |
| `gtk4_people_entry.py` | the token entry for people and assignees |
| `gtk4_editor.py` | New / Edit Meeting, `DateButton`, `TimeButton` |
| `gtk4_preferences.py`, `gtk4_shortcuts.py`, `gtk4_dialogs.py`, `gtk4_widgets.py` | Preferences; Keyboard Shortcuts; alerts and Rename Person; helpers and launchers (links, files, Files, Maps, the previewer) |

### 2.1 How the window stays in sync

The front-end never changes the model directly: it calls `Session` methods.
After a change the session emits `"changed"` with the ids of the meetings
whose contents changed (typing in a note), or `None` when anything may have
changed (selection, filters, loads). The window coalesces these into one idle
refresh (`_refresh_now`). Each view updates in place: list rows are reused
when the order is unchanged and redrawn only when their own signature
changes; the meeting pane rebuilds its details only when what they show
changes; notes rows are kept by note id, so the note being typed in is never
rebuilt. Other events: `"alert"`, `"toast"` (a `session.Toast`, with
`on_button` for Undo and `on_dismissed`), `"scroll-to"` and `"focus-note"`.

### 2.2 How changes reach the disk

As in the macOS edition: every change goes through `Session._update`, which
registers an undo snapshot when the change is named, and writes the file
through `Workspace.save`, which renames it when the date, time or title
changed. Typing in a note is written after 0.7 s (`Session.scheduler`, GLib
timeouts in the window, inert in the tests) and at once when the selection
changes, the window loses the focus or closes, a dialog opens, or the
workspace is refreshed (`flush_saves`). Blank notes are never written. The
window refreshes from disk when it becomes active (at most every 2 s), with
Ctrl+R, and keeps a meeting with unsaved typing in its in-memory version.

Deleting a meeting or attachment hides it at once and keeps a pending entry;
the toast's `on_dismissed` calls `commit_trash`, which moves the files to the
Trash with `gio trash`; Undo calls `undo_trash`. Pending entries are committed
when the workspace changes or closes and when the window closes, and a
refresh keeps pending items hidden.

## 3. Behaviour to preserve

- Rendering the macOS edition's files gives the same bytes (`ParityTests`):
  `meeting_file` builds the node tree with explicit styles, and tags plain
  scalars as a reader would resolve them so PyYAML's emitter (a port of
  libyaml's, like Yams') writes them plain.
- Everything in FILE_FORMAT.md: slugs, collisions, key order, unknown keys,
  quoting, unreadable files never rewritten, attachments folders that move
  with their meeting, `.yml` attachments never read as meetings.
- Writes are atomic and keep the file's permissions.
- A `Gtk.TextView` reports no height until it has laid out its text, and does
  not ask again when it was built in a hidden page: note rows give it a
  one-line minimum and queue a resize when mapped (`gtk4_notes`).
- `clear()` uses `ListBox.remove_all()`: a list box's children include its
  row headers.
- The view stack is not homogeneous, so the hidden view's header never sets
  the window's minimum width (which must stay under 360 px).
- Keys that are also text-editing keys (Ctrl+Z, Ctrl+Shift+Z, Delete, Return,
  Backspace) are handled by widgets or a bubble-phase window controller, never
  as application accelerators, so a focused text field gets them first.

## 4. Deviations from the specification

| Spec | This app | Why |
| --- | --- | --- |
| §1, §2, §3, §8: GTK 3 primary front-end, GTK 4 parallel, `--gtk3`/`--gtk4` dispatcher, `ui_backend` | **GTK 4 / libadwaita only.** No `qdvc/gtk3/`, no dispatcher, no backend selector; `--gtk4` is accepted and ignored. | Requested for this app (a GNOME-native port). The layout keeps `qdvc/` pure and `qdvc/gtk4/` separate, so a GTK 3 front-end could be added without touching the core. |
| §2: the repository root is the app | The app lives in `gnome/` of a monorepo, beside the macOS edition, and reads the shared `sample-workspace/` and `docs/FILE_FORMAT.md` from the root. | One repository for both editions of one format. |
| §7.3: a stock themed icon by default, no bundled image | A bundled icon, `qdvc.Meetings` (data/icons), installed into the user's hicolor theme; `x-office-calendar` when it is not installed. No custom-icon preference. | Recognisable in the Dock and Activities; GTK 4 windows take only themed icon names. |
| §7.4: launcher `qdvc-<app>.desktop` | `qdvc.Meetings.desktop`, installed by `scripts/build-app.sh`, with `StartupWMClass=qdvc-meetings`. | GNOME Shell on Wayland matches a window to its launcher by application id. |
| §9: `Adw.PreferencesWindow`, `Adw.MessageDialog`, `Adw.AboutWindow` | `Adw.PreferencesDialog`, `Adw.AlertDialog`, `Adw.AboutDialog` (libadwaita 1.5). | The window forms are deprecated from 1.6; the dialog forms adapt to narrow windows. |
| §9: `Adw.ViewSwitcher` for multiple views | An `Adw.ViewStack` switched by a linked pair of toggle buttons (List, Calendar) in each header bar, bound to the stateful `win.view-mode` action. | Two views of the same meetings, not separate pages; the toggle must sit among each view's own header controls, as Files' and GNOME Calendar's view controls do. |
| §9: lists in `Gtk.ListView` / `Gtk.ColumnView` | `Gtk.ListBox` (with header functions and in-place row updates); the month grid is a `Gtk.Grid` of custom `DayCell` widgets. | Rich rows, section headings, drag and drop and per-row editing; workspaces hold hundreds of meetings, not tens of thousands. |
| §8.2: dates through a `Gtk.Calendar` picker | Kept; times use hour and minute spin buttons, as in GNOME Calendar. | — |
| §6: disposable index, `validate()` | None; unreadable files are reported in a banner and never rewritten. | Loading is cached per file by mtime and size; there are no cross-file references to check. |
| §10: Ctrl+W closes the workspace in some apps | Ctrl+W closes the window (GNOME's standard); Close Workspace is Ctrl+Shift+W. | Single-window app. |

## 5. Tasks

**Add a command.** Add its name to `gtk4_actions.SIMPLE` (or `WITH_STRING`),
its enabled state in `gtk4_actions.update`, its handler in
`MainWindow.on_action`, the menu item or header button, and, with a shortcut,
an entry in `ui_prefs.SHORTCUTS` (which registers the accelerator and lists it
in the Keyboard Shortcuts window; `local=True` for text-editing keys).

**Change the model.** Put the logic in `session.py` (or a pure module) with a
test in `tests/test_core.py`; the front-end only calls it.

**Change the file format.** Don't, without the macOS edition: update
FILE_FORMAT.md, `meeting_file.py`/`workspace.py`, the tests, and the Swift
`MeetingFile`/`Workspace` and their tests together.

**Change the icon.** Edit `tools/make_icon.py` and run it; `--preview` writes
`build/icon-preview.png`.

**Check the UI without a desktop.**
`xvfb-run -a python3 tools/snapshot.py /tmp/shots` (add `--dark`, `--steps
calendar,narrow`) renders the welcome page, list, meeting pane, calendar,
editor, preferences, search, notes and the narrow layout to PNGs, with "today"
set to 7 October 2026. It needs the SVG loader for gdk-pixbuf
(`librsvg2-common`), which every GNOME desktop has.

## 6. Tests

```sh
python3 -m unittest discover -s tests       # also run by scripts/build-app.sh
```

`test_core.py` ports the macOS `CoreTests` (dates, location kinds, slugs and
paths, people and suggestions, meeting files and platforms, the workspace and
attachments, list headings, exports including the DOCX parts, search), adds
the parity test against the shared `sample-workspace/`, a file-mode test, and
tests the session on a copy of the sample: lists and counts, debounced notes,
blank notes, kinds and assignees with undo and redo, moving notes, editing
with renames that carry attachments, moving meetings, new and duplicate,
deletion with Undo and with a refresh in between, attachments, Rename Person,
view modes and Show in List, platform instructions and exports, and external
edits. `test_gtk4_smoke.py` imports every `qdvc.gtk4` module against a stub
`gi` and, with a display, builds and drives the window on the sample.

## 7. Roadmap

As for macOS: a week view, `.ics` import and export, e-mail addresses for
people, and a done state for action items. Here also: keyboard focus cycling
between panes with F6, as in Files.
