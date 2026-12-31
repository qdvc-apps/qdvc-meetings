# QDVC Meetings for GNOME — Design

Status: **first implementation written.** Screenshots of the real app are in
`docs/screenshots/`.

This edition is a port of [QDVC Meetings for macOS](../../macos/docs/DESIGN.md):
the same workspace, the same commands and the same rules, with a window
designed for GNOME rather than translated from macOS. It follows the
[QDVC Python GTK app specification](https://github.com/qdvc-apps/qdvc-python-gtk-app-specification)
except where [MAINTENANCE.md](MAINTENANCE.md) §4 says otherwise, and the
[GNOME HIG](https://developer.gnome.org/hig/).

## 1. Principles

Inherited unchanged from the macOS edition: the workspace is a plain folder
and the contract ([../../docs/FILE_FORMAT.md](../../docs/FILE_FORMAT.md));
writes happen immediately and atomically; there is no network access. Where
the macOS edition borrowed from Calendar, Reminders and Mail, this edition
borrows from **GNOME Calendar** (month view, event editor, ‹ Today ›), **Files**
(sidebar, Show in Files, previews, Move to Trash with Undo), **Geary** (the list
beside the reading pane, folding into one column) and **Contacts** (the detail
page), and uses stock libadwaita patterns: split views, boxed lists, banners,
toasts, status pages and dialogs.

## 2. Language and toolkit

**Python 3 + PyGObject + GTK 4 + libadwaita**, as in the family's other GNOME
ports (QDVC Progress, QDVC GTD EML). There is no build step, so
`scripts/build-app.sh --install` takes a couple of seconds; the core is plain
Python, testable without a display. Rust (gtk4-rs) would have meant slow
rebuilds for no gain at this size; Swift on Linux has no mature GTK 4
bindings, so sharing `MeetingsCore` was not an option. The core is a
line-by-line port, and a parity test holds the two to the same bytes.

## 3. Window layout

One `Adw.ApplicationWindow`:

- an `Adw.OverlaySplitView`: **sidebar** | **content** (F9 shows or hides
  the sidebar, as in Files);
- the content is an `Adw.ViewStack` of two views of the same meetings:
  - **List** — an `Adw.NavigationSplitView`: the meeting list | the meeting
    pane, as in Geary;
  - **Calendar** — the month grid alone, using the full width, as GNOME
    Calendar's month view.

Each pane has its own `Adw.HeaderBar` inside an `Adw.ToolbarView` (GNOME's
split header bars), so actions sit above what they act on:

| Pane | Header bar |
| --- | --- |
| Sidebar | New Meeting (+, as in GNOME Calendar), app name and workspace, main menu |
| Meeting list | sidebar toggle; the list's title and count; List / Calendar toggle; search |
| Meeting pane | Edit, Add Attachments, Export (Word, Markdown, Copy as Plain Text), More (Duplicate, New Note, Show in Files, Move to Trash) |
| Calendar | sidebar toggle, ‹ Today ›; the month and any filter; List / Calendar toggle; search |

The window is adaptive (`Adw.Breakpoint`): below about 860 px the sidebar
overlays (and the list's header gains the + button), and below about 560 px
the list and the meeting pane become a navigation stack with a back button
(`docs/screenshots/narrow.png`).

### 3.1 Sidebar

A `.navigation-sidebar` list with section headings, as in Files and Settings:
**Meetings** (Today, Upcoming, Past, All Meetings, with dim counts) and
**People** (everyone in a meeting, with their number of meetings).
Right-click a person for Show Meetings and Rename Person…. In Calendar view
the date filters are dimmed — the calendar is itself the date filter — and
choosing one shows the list, as on macOS.

### 3.2 List

Geary-like three-line rows under date headings (Today, Tomorrow, the rest of
this week by weekday, Next Week, Later This Month, then months; and the
mirror image for the past): title and time (with the date under multi-day
headings) and a paperclip for attachments; the location's symbol and label;
the people (first names where unambiguous) and the **notes badge** — or
"No notes" for a meeting that has happened. Upcoming reads soonest first,
Past and All latest first. Single click selects, double-click or Enter edits,
right-click (or Menu, Shift+F10) opens the meeting menu, Delete moves the
meeting to the Trash. As in Geary and Files, the date headings do not fold;
search and the sidebar cover the need. Empty lists show a status page ("No
Meetings" with a New Meeting button, or "No Results").

### 3.3 Calendar

A month grid with weekday headings, today's date in an accent circle, the
other months' days dimmed and weekends lightly shaded. Each day shows as many
meeting chips as fit its height — time, title, a camera for Teams and Zoom, a
paperclip, and a notes symbol in the accent colour — then "N more", which
lists the day in a popover. **Click a chip to show the meeting in the list**
(under Upcoming or Past, selected): you asked for this on macOS, and it keeps
one place, the meeting pane, for a meeting's details. Right-click for the
meeting menu; double-click an empty part of a day for a new meeting there;
drag a chip to another day to move it, with Undo in a toast. A person or a
search filters the grid; the header's subtitle says so.

### 3.4 Meeting pane

A clamped column, like GNOME Calendar's event details and Contacts' detail
page:

1. the **title** (`title-1`) and the date and time;
2. a boxed list: the **location** row with its symbol, the service and the
   link, a **Join** button (suggested style) for Teams and Zoom, **Open Map**
   for Google Maps, **Show in Maps** for a place (GNOME Maps, through `maps:`
   URIs; Google Maps in the browser if Maps is not installed) and a copy
   button; and the **people** as pills that select the person in the sidebar;
3. the platform's instructions as an accent-tinted **callout**;
4. the **description**;
5. **Attachments**, as tiles with thumbnails (images, and any thumbnail Files
   has already made) or the file type's icon. Click previews with GNOME's
   previewer (Sushi, which is what the space bar uses in Files), falling back
   to the default app; right-click for Preview, Open, Open With…, Show in Files
   and Move to Trash; drag a tile out to copy the file. Drop files anywhere on
   the pane to attach them (it is outlined, and says so, while you drag);
6. **Notes** (§4).

### 3.5 Editor

New Meeting and Edit Meeting open an `Adw.Dialog` laid out like GNOME
Calendar's event editor: Cancel and Add / Save in its header bar, then boxed
lists for the title; the date (a button opening a `Gtk.Calendar`), the start
and the end (buttons opening hour and minute spin buttons, as in GNOME
Calendar; a switch turns the end time off); the location, whose kind (Teams,
Zoom, Google Maps link, place) is shown beside it as you type; the people;
and the description. Moving the start keeps the meeting's length. Save is
disabled, and the Ends row says why, while the meeting ends before it starts.
Ctrl+Return saves.

### 3.6 People entry

GNOME has no stock token field, so the people and assignee fields are a small
token entry in the manner of Geary's and Evolution's address fields: names are
chips with a remove button; typing shows suggestions in a popover (the
meeting's people first for assignees), chosen with ↑ / ↓ and Return or Tab; a
comma, Return or leaving the field turns what was typed into a name; Backspace
in an empty field removes the last one. An assignee who is not among the
meeting's people is drawn outlined rather than filled (on macOS: a square
token).

## 4. Notes

A boxed list, edited in place as in Reminders and GNOME's to-do apps. Each
row has a drag handle, the kind's icon (a menu: Note, Action Item, Decision;
in the accent colour for action items and purple for decisions, as on macOS)
and the text. Return starts the next note and Return on an empty note ends
the run; Shift+Return (or Alt+Return) adds a line break; Backspace on an
empty note deletes it; ↑ on the first line and ↓ on the last move between
notes. Action items show an "Assigned to" field. Right-click a note for its
kind, Move Up / Move Down and Delete Note (with Undo in a toast). Drag a note
by its handle: a line shows where it will go, and dropping on New Note sends it
to the end; the move is one Undo step. (The macOS edition moves the other
notes aside live; a drop indicator is GTK's idiom, and avoids rebuilding rows
under the pointer.)

## 5. Commands and shortcuts

Every command is a `win.*` `Gio.SimpleAction`, so its header button, menus and
shortcut are enabled together. The shortcuts follow GNOME and the family
where they differ from macOS:

| Command | macOS | GNOME | Why |
| --- | --- | --- | --- |
| List / Calendar | ⌘1 / ⌘2 | Alt+1 / Alt+2 | the spec's view switching |
| New / Edit / Duplicate meeting | ⌘N / ⌘E / ⌘D | Ctrl+N / Ctrl+E / Ctrl+D | |
| Delete meeting | ⌘⌫ | Delete (list, calendar) | Files; Delete stays a text key elsewhere |
| Join / Open Map / Show in Maps | ⌘J | Ctrl+J | |
| Add attachments | ⇧⌘A | Ctrl+Shift+A | |
| New note | ⇧⌘N | Ctrl+Shift+N | |
| Note kind | ⌥⌘0 / A / D | Ctrl+0 / Ctrl+1 / Ctrl+2 | LibreOffice's paragraph styles (Ctrl+0 body, Ctrl+1 …); Ctrl+Alt+D shows the desktop on Ubuntu |
| Move note | ⌥⌘↑ / ↓ | Alt+↑ / Alt+↓ | Text Editor's Move Line |
| Export as Word | ⌥⌘E | Ctrl+Shift+S | GNOME's Save As family; IBus can take Ctrl+Shift+E |
| Copy notes as plain text | ⇧⌘C | Ctrl+Shift+C | |
| Previous / next month, this month | ⌘[ / ⌘] / ⌘T | Alt+← / Alt+→ (or Ctrl+[ / ]), Ctrl+T | GNOME Calendar |
| Search / refresh | ⌘F / ⌘R | Ctrl+F (or type in the list) / Ctrl+R, F5 | |
| Open / close workspace | ⌘O / ⇧⌘W | Ctrl+O / Ctrl+Shift+W | Ctrl+W closes the window |
| Undo / redo | ⌘Z / ⇧⌘Z | Ctrl+Z / Ctrl+Shift+Z | given to a focused text field first |
| Preferences, shortcuts, sidebar | ⌘, / — / ⌃⌘S | Ctrl+, / Ctrl+? / F9 | |

## 6. Feedback

- **Toasts** for completed actions, with **Undo** where it applies: moving a
  meeting or attachment to the Trash, moving a meeting in the calendar,
  deleting a note; also "Duplicated to …", "Notes copied", "Exported …".
- **Deleting does not ask first.** As the HIG recommends, a meeting (or
  attachment) disappears at once and the toast offers Undo; its file goes to
  the Trash only when the toast goes away (or the workspace or window
  closes), so Undo needs nothing from the Trash and a crash loses nothing.
  The macOS edition confirms, then moves the file to the Trash.
- **Banners** under the header bars: meeting files that could not be read
  [Show in Files]; a `platforms.yml` that could not be read [Refresh].
- **Status pages** for the welcome screen (Open Workspace… and recent
  workspaces), empty lists and no selection; **alert dialogs** for errors and
  for starting a workspace in a folder without `meetings/`.

## 7. Primary menu, Preferences, About

The main menu (in the sidebar's header bar) holds Open Workspace…, Open Recent
▸, Show Workspace in Files, Close Workspace; Refresh; and, per the HIG,
Preferences, Keyboard Shortcuts and About QDVC Meetings.

**Preferences** (`Adw.PreferencesDialog`, changes apply at once):

- **General:** reopen the last workspace; the default length of a new meeting
  (no end time, 15 minutes … 2 hours); the first day of the week (automatic,
  from your region's formats, as GNOME Calendar does; or Monday, Sunday,
  Saturday).
- **Platforms:** the open workspace's instructions for Microsoft Teams and
  Zoom, with a character count (about 200 fit; the count turns amber beyond)
  and a live preview of the callout. Saved in `platforms.yml` when you leave a
  field or close the dialog.

Times follow GNOME's 24-hour / 12-hour clock setting (and change with it);
names of days and months, and day-month order, follow the region's formats.
Light and dark follow the system. **About** is an `Adw.AboutDialog` with the
icon, name and a one-line description (no version or licence, spec §8.1).

## 8. Desktop integration

Application id `qdvc.Meetings` (spec §7.1); program name and command
`qdvc-meetings`. The launcher is installed as `qdvc.Meetings.desktop`, as GNOME
Shell on Wayland matches windows to launchers by application id;
`StartupWMClass=qdvc-meetings` covers X11. The icon is the macOS icon's
design — a calendar card sealed with a blue two-person badge, in its "Lagoon"
blues — redrawn in the Adwaita style with a symbolic version
(`tools/make_icon.py`).

## 9. Not planned

As for macOS: no syncing with calendar services or `.ics`, no recurrence
rules (Duplicate covers the common case), no reminders, no contacts
integration, no network access.
