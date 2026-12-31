"""New Meeting (Ctrl+N) and Edit Meeting (Ctrl+E), as GNOME Calendar's event
editor: a dialog of boxed lists with Cancel and Add / Save in its header bar.
Dates are chosen on a calendar and times with hour and minute spin buttons,
as in GNOME Calendar (spec §8.2). Notes are edited in the meeting pane."""

from __future__ import annotations

from datetime import date, time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, GObject, Gtk  # noqa: E402

from .. import dates as D  # noqa: E402
from ..models import LocationKind  # noqa: E402
from ..ui_prefs import LOCATION_DETECTED, LOCATION_ICONS  # noqa: E402
from .gtk4_people_entry import PeopleEntry  # noqa: E402


class DateButton(Gtk.MenuButton):
    """A button showing a date, with a Gtk.Calendar in its popover."""

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, fmt, value: date):
        super().__init__(valign=Gtk.Align.CENTER, always_show_arrow=True)
        self.fmt = fmt
        self.calendar = Gtk.Calendar()
        pop = Gtk.Popover(child=self.calendar)
        self.set_popover(pop)
        self._value = value
        self._updating = False
        self.calendar.connect("day-selected", self._on_day)
        self.set_date(value)

    def get_date(self) -> date:
        return self._value

    def set_date(self, value: date) -> None:
        self._value = value
        self.set_label(self.fmt.medium_date(value))
        self._updating = True
        self.calendar.select_day(GLib.DateTime.new_local(value.year, value.month, value.day, 0, 0, 0))
        self._updating = False

    def _on_day(self, cal):
        if self._updating:
            return
        dt = cal.get_date()
        self._value = date(dt.get_year(), dt.get_month(), dt.get_day_of_month())
        self.set_label(self.fmt.medium_date(self._value))
        self.popdown()
        self.emit("changed")


class TimeButton(Gtk.MenuButton):
    """A button showing a time, with hour and minute spin buttons in its popover."""

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, fmt, value: time):
        super().__init__(valign=Gtk.Align.CENTER, always_show_arrow=True)
        self.fmt = fmt
        self.hours = self._spin(23, 1)
        self.minutes = self._spin(59, 5)
        box = Gtk.Box(spacing=6, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        box.append(self.hours)
        box.append(Gtk.Label(label=":"))
        box.append(self.minutes)
        self.set_popover(Gtk.Popover(child=box))
        self._updating = False
        self.set_time(value)
        self.hours.connect("value-changed", self._on_spin)
        self.minutes.connect("value-changed", self._on_spin)

    @staticmethod
    def _spin(upper, step):
        s = Gtk.SpinButton.new_with_range(0, upper, step)
        s.set_orientation(Gtk.Orientation.VERTICAL)
        s.set_wrap(True)
        s.set_numeric(True)
        s.connect("output", lambda sp: (sp.set_text("%02d" % int(sp.get_value())), True)[1])
        return s

    def get_time(self) -> time:
        return time(int(self.hours.get_value()), int(self.minutes.get_value()))

    def set_time(self, value: time) -> None:
        self._updating = True
        self.hours.set_value(value.hour)
        self.minutes.set_value(value.minute)
        self._updating = False
        self.set_label(self.fmt.time(value))

    def _on_spin(self, *_):
        if self._updating:
            return
        self.set_label(self.fmt.time(self.get_time()))
        self.emit("changed")


class MeetingEditor(Adw.Dialog):
    def __init__(self, session, draft, meeting_id=None, on_done=None):
        super().__init__(title="Edit Meeting" if meeting_id else "New Meeting",
                         content_width=500, content_height=680)
        self.session, self.draft, self.meeting_id, self.on_done = session, draft, meeting_id, on_done
        fmt = session.fmt

        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self.close())
        hb.pack_start(cancel)
        self.save = Gtk.Button(label="Save" if meeting_id else "Add")
        self.save.add_css_class("suggested-action")
        self.save.connect("clicked", lambda *_: self._commit())
        hb.pack_end(self.save)
        tv.add_top_bar(hb)
        page = Adw.PreferencesPage()
        tv.set_content(page)
        self.set_child(tv)

        g = Adw.PreferencesGroup()
        self.title_row = Adw.EntryRow(title="Title", text=draft.title, activates_default=False)
        self.title_row.connect("changed", self._validate)
        self.title_row.connect("entry-activated", lambda *_: self._commit())
        g.add(self.title_row)
        page.add(g)

        g = Adw.PreferencesGroup(title="When")
        self.date_button = DateButton(fmt, draft.date)
        row = Adw.ActionRow(title="Date")
        row.add_suffix(self.date_button)
        row.set_activatable_widget(self.date_button)
        g.add(row)
        self.start_button = TimeButton(fmt, draft.start)
        self.start_button.connect("changed", self._on_start_changed)
        self._last_start = draft.start
        row = Adw.ActionRow(title="Starts")
        row.add_suffix(self.start_button)
        row.set_activatable_widget(self.start_button)
        g.add(row)
        self.end_switch = Gtk.Switch(active=draft.has_end, valign=Gtk.Align.CENTER,
                                     tooltip_text="Give the meeting an end time")
        self.end_button = TimeButton(fmt, draft.end)
        self.end_button.set_sensitive(draft.has_end)
        self.end_switch.connect("notify::active", self._on_end_toggled)
        self.end_button.connect("changed", self._validate)
        self.end_row = Adw.ActionRow(title="Ends")
        self.end_row.add_suffix(self.end_button)
        self.end_row.add_suffix(self.end_switch)
        g.add(self.end_row)
        page.add(g)

        g = Adw.PreferencesGroup(title="Where")
        self.location_row = Adw.EntryRow(title="A place, or a Teams, Zoom or Google Maps link",
                                         text=draft.location)
        self.kind_icon = Gtk.Image()
        self.kind_label = Gtk.Label(valign=Gtk.Align.CENTER)
        self.kind_label.add_css_class("dim-label")
        self.kind_label.add_css_class("caption")
        self.location_row.add_prefix(self.kind_icon)
        self.location_row.add_suffix(self.kind_label)
        self.location_row.connect("changed", lambda *_: self._update_kind())
        g.add(self.location_row)
        page.add(g)

        g = Adw.PreferencesGroup(title="People",
                                 description="Type names, separated by commas; earlier meetings "
                                             "suggest them as you type.")
        self.people = PeopleEntry(lambda q, cur: session.people_suggestions(q, cur),
                                  placeholder="Add people")
        self.people.set_names(draft.people)
        g.add(self.people)
        page.add(g)

        g = Adw.PreferencesGroup(title="Description")
        self.details = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=10,
                                    bottom_margin=10, left_margin=12, right_margin=12,
                                    accepts_tab=False)
        self.details.get_buffer().set_text(draft.details)
        frame = Gtk.ScrolledWindow(min_content_height=96, max_content_height=200,
                                   propagate_natural_height=True,
                                   hscrollbar_policy=Gtk.PolicyType.NEVER)
        frame.set_child(self.details)
        frame.add_css_class("card")
        frame.add_css_class("text-card")
        g.add(frame)
        page.add(g)

        keys = Gtk.ShortcutController()
        keys.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string("<Control>Return"),
                                           Gtk.CallbackAction.new(lambda *_: self._commit() or True)))
        self.add_controller(keys)
        self._update_kind()
        self._validate()
        self.set_focus(self.title_row)

    def _update_kind(self):
        kind = LocationKind.of(self.location_row.get_text())
        self.kind_icon.set_from_icon_name(LOCATION_ICONS[kind])
        self.kind_label.set_label(LOCATION_DETECTED[kind] if kind is not LocationKind.NONE else "")

    def _on_start_changed(self, *_):
        # Moving the start keeps the meeting's length, as in GNOME Calendar.
        new = self.start_button.get_time()
        if self.end_switch.get_active():
            shift = D.minutes(new) - D.minutes(self._last_start)
            self.end_button.set_time(D.add_minutes(self.end_button.get_time(), shift))
        self._last_start = new
        self._validate()

    def _on_end_toggled(self, *_):
        self.end_button.set_sensitive(self.end_switch.get_active())
        self._validate()

    def _collect(self):
        d = self.draft
        d.title = self.title_row.get_text()
        d.date = self.date_button.get_date()
        d.start = self.start_button.get_time()
        d.has_end = self.end_switch.get_active()
        d.end = self.end_button.get_time()
        d.location = self.location_row.get_text()
        self.people.commit()
        d.people = self.people.get_names()
        buf = self.details.get_buffer()
        d.details = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        return d

    def _validate(self, *_):
        d = self.draft
        d.title = self.title_row.get_text()
        d.start = self.start_button.get_time()
        d.has_end = self.end_switch.get_active()
        d.end = self.end_button.get_time()
        bad_end = d.ends_before_start
        self.end_row.set_subtitle("Ends before it starts" if bad_end else "")
        if bad_end:
            self.end_row.add_css_class("error")
        else:
            self.end_row.remove_css_class("error")
        self.save.set_sensitive(d.is_valid)

    def _commit(self):
        d = self._collect()
        if not d.is_valid:
            if not d.title.strip():
                self.title_row.grab_focus()
            return
        mid = self.session.commit_editor(self.meeting_id, d)
        self.close()
        if self.on_done:
            self.on_done(mid)
