"""The sidebar (a ``.navigation-sidebar`` list, as in Files and Settings):
Today, Upcoming, Past and All Meetings with counts, then everyone who has
been in a meeting. In Calendar view the date filters are dimmed — the
calendar is itself the date filter — and choosing one shows the list."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, GObject, Gtk  # noqa: E402

from ..ui_prefs import DateFilter  # noqa: E402
from .gtk4_widgets import hbox, icon, label, popup_menu  # noqa: E402


class _Row(Gtk.ListBoxRow):
    def __init__(self, item, icon_name, title, section):
        super().__init__()
        self.item, self.section = item, section
        b = hbox(12, margin_top=1, margin_bottom=1)
        b.append(icon(icon_name))
        self.title = label(title, hexpand=True, ellipsize=3)
        b.append(self.title)
        self.count = label("", "dim-label", "numeric", xalign=1)
        b.append(self.count)
        self.set_child(b)


class Sidebar(Gtk.ListBox):
    __gsignals__ = {"item-chosen": (GObject.SignalFlags.RUN_FIRST, None, (object,))}

    def __init__(self):
        super().__init__(selection_mode=Gtk.SelectionMode.SINGLE)
        self.add_css_class("navigation-sidebar")
        self.set_header_func(self._header)
        self._updating = False
        self._date_rows = {}
        for f in DateFilter:
            row = _Row(("dates", f), f.icon, f.title, "Meetings")
            self._date_rows[f] = row
            self.append(row)
        self._person_rows = {}
        self.connect("row-selected", self._on_selected)
        click = Gtk.GestureClick(button=3)
        click.connect("pressed", self._on_right_click)
        self.add_controller(click)

    @staticmethod
    def _header(row, before):
        if before is None or before.section != row.section:
            h = label(row.section, "heading", "dim-label", margin_start=12, margin_top=12 if before else 6,
                      margin_bottom=6)
            row.set_header(h)
        else:
            row.set_header(None)

    def update(self, session) -> None:
        self._updating = True
        try:
            calendar = session.view_mode == "calendar"
            for f, row in self._date_rows.items():
                row.count.set_label(str(session.count(f)) if session.workspace else "")
                if calendar:
                    row.title.add_css_class("dim-label")
                    row.set_tooltip_text(f"Show {f.title.lower()} in the list")
                else:
                    row.title.remove_css_class("dim-label")
                    row.set_tooltip_text(None)
            wanted = [p for p in session.people.all]
            if [p.id for p in wanted] != list(self._person_rows):
                for row in self._person_rows.values():
                    self.remove(row)
                self._person_rows = {}
                for p in wanted:
                    row = _Row(("person", p.id), "avatar-default-symbolic", p.name, "People")
                    row.set_tooltip_text(f"Meetings with {p.name}")
                    self._person_rows[p.id] = row
                    self.append(row)
            for p in wanted:
                row = self._person_rows[p.id]
                row.title.set_label(p.name)
                row.count.set_label(str(p.meeting_count))
            target = None
            if session.sidebar and session.sidebar[0] == "dates":
                target = self._date_rows.get(session.sidebar[1])
            elif session.sidebar and session.sidebar[0] == "person":
                target = self._person_rows.get(session.sidebar[1])
            if target is None:
                self.unselect_all()
            elif self.get_selected_row() is not target:
                self.select_row(target)
        finally:
            self._updating = False

    def _on_selected(self, _box, row):
        if not self._updating and row is not None:
            self.emit("item-chosen", row.item)

    def _on_right_click(self, gesture, _n, x, y):
        row = self.get_row_at_y(int(y))
        if row is None or row.item[0] != "person":
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        menu = Gio.Menu()
        menu.append("Show Meetings", Gio.Action.print_detailed_name("win.select-person",
                                                                     GLib.Variant("s", row.item[1])))
        menu.append("Rename Person\u2026",
                    Gio.Action.print_detailed_name("win.rename-person", GLib.Variant("s", row.item[1])))
        popup_menu(self, menu, x, y)
