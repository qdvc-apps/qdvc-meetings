"""The meetings as a list under date headings (Today, Tomorrow, the
weekdays, Next Week, …), with Geary-like three-line rows: title and time;
the location; the people and the notes badge.

A single click selects (the meeting pane shows it); a double click or Enter
edits the meeting; right-click opens the meeting menu; Delete deletes it.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gdk, GObject, Gtk  # noqa: E402

from ..models import LocationKind  # noqa: E402
from ..ui_prefs import LOCATION_ICONS, plural  # noqa: E402
from .gtk4_widgets import clear, hbox, icon, label, notes_badge, vbox  # noqa: E402


class MeetingRow(Gtk.ListBoxRow):
    def __init__(self):
        super().__init__()
        self.meeting_id = None
        self.bucket = None
        self.add_css_class("meeting-row")
        v = vbox(3, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        top = hbox(6)
        self.title = label("", "heading", hexpand=True, ellipsize=3)
        top.append(self.title)
        self.clip = icon("mail-attachment-symbolic", "dim-label", size=12)
        top.append(self.clip)
        self.when = label("", "dim-label", "numeric", xalign=1)
        top.append(self.when)
        v.append(top)
        self.place = hbox(6)
        self.place_icon = icon("mark-location-symbolic", "dim-label", size=12)
        self.place.append(self.place_icon)
        self.place_text = label("", "dim-label", ellipsize=3, hexpand=True)
        self.place.append(self.place_text)
        v.append(self.place)
        bottom = hbox(6)
        self.people = label("", "dim-label", ellipsize=3, hexpand=True)
        bottom.append(self.people)
        self.badge_holder = hbox()
        bottom.append(self.badge_holder)
        v.append(bottom)
        self.set_child(v)
        self._sig = None

    def update(self, session, m, bucket) -> None:
        self.meeting_id, self.bucket = m.id, bucket
        n_files = len(session.attachments.get(m.id, []))
        sig = (m.title, m.date, m.time, m.location, tuple(m.people), m.note_count,
               m.action_item_count, m.decision_count, n_files, bucket.id, session.today,
               session.fmt.clock24, tuple(p.name for p in session.people.all))
        if sig == self._sig:
            return
        self._sig = sig
        fmt = session.fmt
        self.title.set_label(m.title)
        self.clip.set_visible(n_files > 0)
        self.clip.set_tooltip_text(plural(n_files, "attachment"))
        when = fmt.time(m.time)
        self.when.set_label(when if bucket.is_single_day else f"{fmt.short_date(m.date)}, {when}")
        kind = m.location_kind
        self.place.set_visible(kind is not LocationKind.NONE)
        self.place_icon.set_from_icon_name(LOCATION_ICONS[kind])
        self.place_text.set_label(kind.service_name or m.location)
        self.people.set_label(session.short_people(m) or "No people")
        if m.people:
            self.people.remove_css_class("faint")
        else:
            self.people.add_css_class("faint")
        clear(self.badge_holder)
        badge = notes_badge(m, session.is_past(m))
        if badge is not None:
            self.badge_holder.append(badge)
        tip = f"{m.title}\n{fmt.long_date(m.date)} \u00b7 {fmt.time_range(m)}"
        self.set_tooltip_text(tip)


class MeetingList(Gtk.ListBox):
    __gsignals__ = {
        "meeting-selected": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "meeting-activated": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "context-menu": (GObject.SignalFlags.RUN_FIRST, None, (str, float, float)),
    }

    def __init__(self):
        super().__init__(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False)
        self.add_css_class("navigation-sidebar")
        self.add_css_class("meeting-list")
        self.set_header_func(self._header)
        self._rows: dict[str, MeetingRow] = {}
        self._order: list[tuple[str, str]] = []
        self._updating = False
        self.connect("row-selected", self._on_selected)
        self.connect("row-activated", lambda _l, row: self.emit("meeting-activated", row.meeting_id))
        click = Gtk.GestureClick(button=3)
        click.connect("pressed", self._on_right_click)
        self.add_controller(click)
        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("Delete|KP_Delete"),
                                           Gtk.NamedAction.new("win.delete-meeting")))
        keys.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("<Shift>F10|Menu"),
                                           Gtk.CallbackAction.new(self._keyboard_menu)))
        self.add_controller(keys)

    @staticmethod
    def _header(row, before):
        if before is None or before.bucket.id != row.bucket.id:
            row.set_header(label(row.bucket.title, "heading", "list-heading",
                                 margin_top=6 if before is None else 14))
        else:
            row.set_header(None)

    @property
    def is_empty(self) -> bool:
        return not self._order

    def update(self, session, ids=None) -> None:
        sections = session.list_sections()
        order = [(m.id, b.id) for b, items in sections for m in items]
        self._updating = True
        try:
            if order != self._order:
                focused = self.get_focus_child() is not None
                clear(self)
                self._rows = {}
                for b, items in sections:
                    for m in items:
                        row = MeetingRow()
                        row.update(session, m, b)
                        self._rows[m.id] = row
                        self.append(row)
                self._order = order
                self.invalidate_headers()
                if focused and self._rows.get(session.selected_id):
                    self._rows[session.selected_id].grab_focus()
            else:
                for b, items in sections:
                    for m in items:
                        if ids is None or m.id in ids:
                            self._rows[m.id].update(session, m, b)
            row = self._rows.get(session.selected_id)
            if row is None:
                self.unselect_all()
            elif self.get_selected_row() is not row:
                self.select_row(row)
        finally:
            self._updating = False

    def scroll_to(self, mid) -> None:
        row = self._rows.get(mid)
        if row is not None:
            row.grab_focus()

    def _on_selected(self, _l, row):
        if not self._updating and row is not None:
            self.emit("meeting-selected", row.meeting_id)

    def _on_right_click(self, gesture, _n, x, y):
        row = self.get_row_at_y(int(y))
        if row is None:
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self.emit("context-menu", row.meeting_id, x, y)

    def _keyboard_menu(self, *_):
        row = self.get_selected_row()
        if row is not None:
            ok, b = row.compute_bounds(self)
            self.emit("context-menu", row.meeting_id, b.get_x() + 40 if ok else 40,
                      b.get_y() + b.get_height() / 2 if ok else 0)
        return True
