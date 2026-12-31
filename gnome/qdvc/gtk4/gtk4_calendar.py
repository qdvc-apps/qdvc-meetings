"""The meetings in a month grid, as in GNOME Calendar's Month view.

Each day shows as many meetings as fit — start time, title, a camera for
Teams and Zoom, a paperclip for attachments and a notes symbol, in the
accent colour, when the meeting has notes — then "N more", which lists the
day's meetings in a popover. Click a meeting to show it in the list (under
Upcoming or Past, selected); right-click for the meeting menu; drag it to
another day to move it (Undo is offered); double-click an empty part of a
day to add a meeting there.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, GObject, Gtk  # noqa: E402

from .. import dates as D  # noqa: E402
from ..ui_prefs import plural  # noqa: E402
from .gtk4_widgets import clear, hbox, icon, label, string_content, vbox  # noqa: E402

PREFIX = "qdvc-meeting:"
DAY_HEADER = 28   # the day number
CHIP = 22         # one chip, with spacing


class MeetingChip(Gtk.Box):
    def __init__(self, view, m):
        super().__init__(spacing=4)
        self.view, self.meeting_id = view, m.id
        s = view.session
        self.add_css_class("chip")
        if s.selected_id == m.id:
            self.add_css_class("selected")
        self.append(label(s.fmt.time(m.time), "chip-time", "numeric"))
        self.append(label(m.title, "chip-title", hexpand=True, ellipsize=3))
        if m.location_kind.conference_platform is not None:
            self.append(icon("camera-web-symbolic", "chip-icon", size=12))
        n_files = len(s.attachments.get(m.id, []))
        if n_files:
            self.append(icon("mail-attachment-symbolic", "chip-icon", size=12))
        if m.has_notes:
            self.append(icon("meetings-notes-symbolic", "chip-notes", size=12))
        tip = f"{s.fmt.time_range(m)} {m.title}"
        if n_files:
            tip += f" \u2014 {plural(n_files, 'attachment')}"
        if m.has_notes:
            tip += f" \u2014 {plural(m.note_count, 'note')}"
        elif s.is_past(m):
            tip += " \u2014 no notes"
        self.set_tooltip_text(tip + "\nClick to show in the list; drag to another day to move it.")
        click = Gtk.GestureClick(button=0)
        click.connect("released", self._on_click)
        self.add_controller(click)
        drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        drag.connect("prepare", lambda *_: string_content(PREFIX + self.meeting_id))
        drag.connect("drag-begin", self._on_drag_begin)
        self.add_controller(drag)

    def _on_click(self, gesture, n, x, y):
        button = gesture.get_current_button()
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if button == Gdk.BUTTON_SECONDARY:
            self.view.emit("context-menu", self.meeting_id, self, x, y)
        elif button == Gdk.BUTTON_PRIMARY and n == 1:
            self.view.emit("meeting-clicked", self.meeting_id)

    def _on_drag_begin(self, source, _drag):
        source.set_icon(Gtk.WidgetPaintable.new(self), 8, 8)


class DayCell(Gtk.Widget):
    """One day: its number, then as many chips as fit its height."""

    def __init__(self, view, day, meetings, in_month):
        super().__init__()
        self.view, self.day, self.meetings = view, day, meetings
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.add_css_class("day-cell")
        if not in_month:
            self.add_css_class("other-month")
        self.box = vbox(2)
        self.box.set_parent(self)
        top = hbox()
        top.append(Gtk.Box(hexpand=True))
        num = label(str(day.day), "day-number", "numeric", xalign=0.5)
        if day == view.session.today:
            num.add_css_class("today")
        top.append(num)
        self.box.append(top)
        self.chips = [MeetingChip(view, m) for m in meetings]
        for c in self.chips:
            self.box.append(c)
        self.more = Gtk.MenuButton(halign=Gtk.Align.START, visible=False)
        self.more.add_css_class("flat")
        self.more.add_css_class("more-button")
        self.more.set_create_popup_func(self._fill_popover)
        self.more.set_popover(Gtk.Popover())
        self.box.append(self.more)
        self.capacity = None
        if not meetings:
            self.set_tooltip_text("Double-click to add a meeting on this day")
        self.connect("destroy", lambda *_: self.box.unparent())

        click = Gtk.GestureClick()
        click.connect("pressed", self._on_press)
        self.add_controller(click)
        drop = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
        drop.connect("enter", self._on_enter)
        drop.connect("leave", lambda *_: self.remove_css_class("drop-target"))
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)

    def do_measure(self, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            m, n, _, _ = self.box.measure(orientation, -1)
            return 0, n, -1, -1
        return DAY_HEADER + CHIP, DAY_HEADER + CHIP * 3, -1, -1

    def do_size_allocate(self, width, height, baseline):
        need, _, _, _ = self.box.measure(Gtk.Orientation.VERTICAL, width)
        self.box.allocate(width, max(height, need), -1, None)
        cap = max(1, (height - DAY_HEADER) // CHIP)
        if cap != self.capacity:
            self.capacity = cap
            GLib.idle_add(self._apply_capacity)

    def _apply_capacity(self):
        cap = self.capacity or 1
        n = len(self.chips)
        shown = n if n <= cap else max(0, cap - 1)
        for i, c in enumerate(self.chips):
            c.set_visible(i < shown)
        self.more.set_visible(n > shown)
        self.more.set_label(f"{n - shown} more")
        return False

    def _fill_popover(self, button):
        pop = button.get_popover()
        v = vbox(4, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8, width_request=260)
        v.append(label(self.view.session.fmt.long_date(self.day), "heading", margin_bottom=4))
        s = self.view.session
        for m in self.meetings:
            if s.meeting(m.id) is not None:
                v.append(MeetingChip(self.view, s.meeting(m.id)))
        pop.set_child(v)

    def _on_press(self, gesture, n, x, y):
        if n != 2:
            return
        w = self.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and w is not self:
            if isinstance(w, (MeetingChip, Gtk.MenuButton)):
                return
            w = w.get_parent()
        self.view.emit("day-activated", self.day.toordinal())

    def _on_enter(self, target, x, y):
        self.add_css_class("drop-target")
        return Gdk.DragAction.MOVE

    def _on_drop(self, target, value, x, y):
        self.remove_css_class("drop-target")
        if not isinstance(value, str) or not value.startswith(PREFIX):
            return False
        self.view.emit("meeting-dropped", value[len(PREFIX):], self.day.toordinal())
        return True


class MonthView(Gtk.Box):
    __gsignals__ = {
        "meeting-clicked": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "context-menu": (GObject.SignalFlags.RUN_FIRST, None, (str, object, float, float)),
        "day-activated": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "meeting-dropped": (GObject.SignalFlags.RUN_FIRST, None, (str, int)),
    }

    def __init__(self, session):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.session = session
        self.add_css_class("month-view")
        self.weekdays = Gtk.Grid(column_homogeneous=True)
        self.weekdays.add_css_class("weekday-header")
        self.append(self.weekdays)
        self.grid = Gtk.Grid(row_homogeneous=True, column_homogeneous=True, vexpand=True,
                             hexpand=True)
        self.grid.add_css_class("month-grid")
        self.append(self.grid)
        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("Delete|KP_Delete"),
                                           Gtk.NamedAction.new("win.delete-meeting")))
        self.add_controller(keys)
        self._sig = None

    def update(self, session) -> None:
        month = D.first_of_month(session.displayed_month)
        start = D.start_of_week(month, session.first_weekday)
        last = D.add_days(month, D.days_in_month(month) - 1)
        weeks = (last.toordinal() - start.toordinal()) // 7 + 1
        by_day = session.calendar_meetings()
        sig = (month, session.first_weekday, session.today, session.selected_id,
               session.fmt.clock24,
               tuple((d, tuple((m.id, m.title, m.time, m.location, m.has_notes, m.note_count,
                                len(session.attachments.get(m.id, []))) for m in items))
                     for d, items in sorted(by_day.items())
                     if start <= d <= D.add_days(start, weeks * 7)))
        if sig == self._sig:
            return
        self._sig = sig
        clear(self.weekdays)
        for i in range(7):
            wd = (session.first_weekday + i) % 7
            self.weekdays.attach(label(session.fmt.weekdays_abbr[wd], "caption-heading", "dim-label",
                                       xalign=1, margin_end=10, margin_bottom=4), i, 0, 1, 1)
        child = self.grid.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.grid.remove(child)
            child = nxt
        for w in range(weeks):
            for i in range(7):
                day = D.add_days(start, w * 7 + i)
                cell = DayCell(self, day, by_day.get(day, []), D.same_month(day, month))
                if (session.first_weekday + i) % 7 in (5, 6):
                    cell.add_css_class("weekend")
                self.grid.attach(cell, i, w, 1, 1)
