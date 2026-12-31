"""Every command is a ``win.*`` Gio.SimpleAction (spec §9), so one action
drives its header button, menu items, context menus and shortcut, and
``update`` greys them all out together. Menus are built here too."""

from __future__ import annotations

import os

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib  # noqa: E402

from ..models import LocationKind, NoteKind  # noqa: E402
from ..platform_utils import tilde  # noqa: E402
from ..ui_prefs import LOCATION_ACTIONS  # noqa: E402

SIMPLE = [
    "new-meeting", "edit-meeting", "duplicate-meeting", "delete-meeting", "open-location",
    "copy-location", "add-attachments", "export-word", "export-markdown", "copy-notes",
    "show-meeting-file", "new-note", "move-note-up", "move-note-down", "previous-month",
    "next-month", "today", "search", "toggle-sidebar", "refresh", "open-workspace",
    "clear-recent", "show-workspace", "close-workspace", "preferences", "about", "undo", "redo",
]
WITH_STRING = ["open-recent", "select-person", "rename-person", "note-op", "attachment-op",
               "note-kind"]


def install(win) -> None:
    for name in SIMPLE:
        a = Gio.SimpleAction.new(name, None)
        a.connect("activate", lambda _a, _p, n=name: win.on_action(n, None))
        win.add_action(a)
    for name in WITH_STRING:
        a = Gio.SimpleAction.new(name, GLib.VariantType.new("s"))
        a.connect("activate", lambda _a, p, n=name: win.on_action(n, p.get_string()))
        win.add_action(a)
    mode = Gio.SimpleAction.new_stateful("view-mode", GLib.VariantType.new("s"),
                                         GLib.Variant("s", win.session.view_mode))
    mode.connect("activate", lambda _a, p: win.on_action("view-mode", p.get_string()))
    win.add_action(mode)


def _enable(win, name, on) -> None:
    a = win.lookup_action(name)
    if a is not None:
        a.set_enabled(bool(on))


def update(win) -> None:
    s = win.session
    ws = s.workspace is not None
    m = s.selected
    has = m is not None
    focused = s.focused_note
    calendar = s.view_mode == "calendar"
    for name in ("new-meeting", "search", "refresh", "show-workspace", "close-workspace",
                 "toggle-sidebar"):
        _enable(win, name, ws)
    for name in ("edit-meeting", "duplicate-meeting", "delete-meeting", "add-attachments",
                 "export-word", "export-markdown", "copy-notes", "new-note", "note-op"):
        _enable(win, name, has)
    _enable(win, "show-meeting-file", has and m.relative_path)
    _enable(win, "open-location", has and m.location_kind in LOCATION_ACTIONS)
    _enable(win, "copy-location", has and m.location_kind is not LocationKind.NONE)
    _enable(win, "note-kind", focused is not None)
    _enable(win, "move-note-up", focused and s.can_move_note(focused[0].id, focused[1].id, -1))
    _enable(win, "move-note-down", focused and s.can_move_note(focused[0].id, focused[1].id, 1))
    for name in ("previous-month", "next-month", "today"):
        _enable(win, name, ws and calendar)
    _enable(win, "undo", s.can_undo)
    _enable(win, "redo", s.can_redo)
    _enable(win, "view-mode", ws)
    _enable(win, "clear-recent", bool(s.config.recent_workspaces))
    mode = win.lookup_action("view-mode")
    if mode.get_state().get_string() != s.view_mode:
        mode.set_state(GLib.Variant("s", s.view_mode))


def _detailed(action, target):
    return Gio.Action.print_detailed_name(action, GLib.Variant("s", target))


def primary_menu(recent) -> Gio.Menu:
    menu = Gio.Menu()
    ws = Gio.Menu()
    ws.append("Open Workspace\u2026", "win.open-workspace")
    rec = Gio.Menu()
    items = Gio.Menu()
    for path in recent[:8]:
        items.append(tilde(path), _detailed("win.open-recent", path))
    rec.append_section(None, items)
    clear = Gio.Menu()
    clear.append("Clear List", "win.clear-recent")
    rec.append_section(None, clear)
    ws.append_submenu("Open Recent", rec)
    ws.append("Show Workspace in Files", "win.show-workspace")
    ws.append("Close Workspace", "win.close-workspace")
    menu.append_section(None, ws)
    misc = Gio.Menu()
    misc.append("Refresh", "win.refresh")
    menu.append_section(None, misc)
    app = Gio.Menu()
    app.append("Preferences", "win.preferences")
    app.append("Keyboard Shortcuts", "win.show-help-overlay")
    app.append("About QDVC Meetings", "win.about")
    menu.append_section(None, app)
    return menu


def export_menu() -> Gio.Menu:
    menu = Gio.Menu()
    files = Gio.Menu()
    files.append("Export as Word Document\u2026", "win.export-word")
    files.append("Export as Markdown\u2026", "win.export-markdown")
    menu.append_section(None, files)
    copy = Gio.Menu()
    copy.append("Copy Notes as Plain Text", "win.copy-notes")
    menu.append_section(None, copy)
    return menu


def meeting_menu(session, with_export=True) -> Gio.Menu:
    """The meeting's commands, for context menus and the pane's More menu."""
    m = session.selected
    menu = Gio.Menu()
    main = Gio.Menu()
    main.append("Edit Meeting\u2026", "win.edit-meeting")
    main.append("Duplicate a Week Later", "win.duplicate-meeting")
    main.append("Add Attachments\u2026", "win.add-attachments")
    main.append("New Note", "win.new-note")
    menu.append_section(None, main)
    if m is not None and m.location_kind is not LocationKind.NONE:
        loc = Gio.Menu()
        title = LOCATION_ACTIONS.get(m.location_kind)
        if title:
            loc.append(title, "win.open-location")
        loc.append("Copy Link" if m.location_kind.is_link else "Copy Location", "win.copy-location")
        menu.append_section(None, loc)
    if with_export:
        menu.append_submenu("Export Notes", export_menu())
    files = Gio.Menu()
    files.append("Show in Files", "win.show-meeting-file")
    menu.append_section(None, files)
    delete = Gio.Menu()
    delete.append("Move to Trash", "win.delete-meeting")
    menu.append_section(None, delete)
    return menu


def more_menu(session) -> Gio.Menu:
    menu = Gio.Menu()
    main = Gio.Menu()
    main.append("Duplicate a Week Later", "win.duplicate-meeting")
    main.append("New Note", "win.new-note")
    menu.append_section(None, main)
    files = Gio.Menu()
    files.append("Show in Files", "win.show-meeting-file")
    menu.append_section(None, files)
    delete = Gio.Menu()
    delete.append("Move to Trash", "win.delete-meeting")
    menu.append_section(None, delete)
    return menu


def note_kind_from(target: str) -> NoteKind:
    return NoteKind(target) if target in ("note", "action", "decision") else NoteKind.NOTE


def recent_label(path: str) -> str:
    return os.path.basename(path) or path
