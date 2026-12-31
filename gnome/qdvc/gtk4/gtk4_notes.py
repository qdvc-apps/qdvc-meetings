"""A meeting's notes, edited in place as in Reminders and GNOME's to-do
apps: Return starts the next note, Return on an empty note ends the run,
Shift+Return adds a line break, and Backspace on an empty note deletes it.
Each note has a kind (note, action item, decision), set from its icon, its
context menu or Ctrl+0 / Ctrl+1 / Ctrl+2. Drag a note by its handle to move
it (a line shows where it will go), or use Alt+↑ / Alt+↓.

Rows are kept by note id and updated in place, so the note being typed in
is never rebuilt under the cursor.
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

from ..models import NoteKind  # noqa: E402
from ..people import key  # noqa: E402
from ..ui_prefs import NOTE_ICONS, NOTE_PLACEHOLDERS  # noqa: E402
from .gtk4_people_entry import PeopleEntry  # noqa: E402
from .gtk4_widgets import hbox, icon, label, popup_menu, string_content, vbox  # noqa: E402

PREFIX = "qdvc-note:"


def _kind_menu(nid):
    menu = Gio.Menu()
    for kind, accel in ((NoteKind.NOTE, "Ctrl+0"), (NoteKind.ACTION, "Ctrl+1"),
                        (NoteKind.DECISION, "Ctrl+2")):
        item = Gio.MenuItem.new(kind.title, Gio.Action.print_detailed_name(
            "win.note-op", GLib.Variant("s", f"{kind.value}|{nid}")))
        item.set_attribute_value("accel", GLib.Variant("s", {"Ctrl+0": "<Control>0",
                                                             "Ctrl+1": "<Control>1",
                                                             "Ctrl+2": "<Control>2"}[accel]))
        item.set_icon(Gio.ThemedIcon.new(NOTE_ICONS[kind]))
        menu.append_item(item)
    return menu


def note_menu(nid):
    menu = Gio.Menu()
    menu.append_section(None, _kind_menu(nid))
    move = Gio.Menu()
    for op, title in (("up", "Move Up"), ("down", "Move Down")):
        move.append(title, Gio.Action.print_detailed_name("win.note-op",
                                                          GLib.Variant("s", f"{op}|{nid}")))
    menu.append_section(None, move)
    delete = Gio.Menu()
    delete.append("Delete Note", Gio.Action.print_detailed_name("win.note-op",
                                                               GLib.Variant("s", f"delete|{nid}")))
    menu.append_section(None, delete)
    return menu


def _resize(widget):
    widget.queue_resize()
    return False


class NoteRow(Gtk.ListBoxRow):
    def __init__(self, notes, note):
        super().__init__(activatable=False, selectable=False, focusable=False)
        self.notes = notes
        self.note_id = note.id
        self.kind = None
        self.add_css_class("note-row")
        h = hbox(4, margin_start=4, margin_end=8, margin_top=4, margin_bottom=4)
        self.handle = icon("meetings-drag-handle-symbolic", "drag-handle", size=14)
        self.handle.set_valign(Gtk.Align.START)
        self.handle.set_margin_top(10)
        self.handle.set_tooltip_text("Drag to move this note")
        self.handle.set_cursor(Gdk.Cursor.new_from_name("grab", None))
        h.append(self.handle)
        self.kind_button = Gtk.MenuButton(valign=Gtk.Align.START, margin_top=2)
        self.kind_button.add_css_class("flat")
        self.kind_button.add_css_class("circular")
        self.kind_button.add_css_class("kind-button")
        self.kind_button.set_menu_model(_kind_menu(note.id))
        h.append(self.kind_button)
        v = vbox(2, hexpand=True)
        overlay = Gtk.Overlay()
        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, hexpand=True,
                                 accepts_tab=False, top_margin=8, bottom_margin=8)
        self.view.add_css_class("note-text")
        # A TextView reports no height until its layout is validated, which
        # collapses one-line notes; one line is the least a note takes.
        self.view.set_size_request(-1, 36)
        # It also lays out lazily and does not ask for a new size when it was
        # built in a page that was hidden at the time, so ask once it is shown.
        self.view.connect("map", lambda v: GLib.idle_add(_resize, v))
        self.buffer = self.view.get_buffer()
        self.buffer.set_text(note.text)
        overlay.set_child(self.view)
        self.placeholder = label("", "dim-label", can_target=False, valign=Gtk.Align.START,
                                 margin_top=8)
        overlay.add_overlay(self.placeholder)
        v.append(overlay)
        self.assign_box = hbox(6, margin_bottom=6)
        self.assign_box.append(label("Assigned to", "caption", "dim-label", valign=Gtk.Align.CENTER))
        self.assignees = PeopleEntry(self._suggest, placeholder="Add people", framed=False,
                                     is_outsider=self._is_outsider)
        self.assignees.connect("changed", self._on_assignees)
        self.assign_box.append(self.assignees)
        v.append(self.assign_box)
        h.append(v)
        self.set_child(h)

        self._updating = False
        self.buffer.connect("changed", self._on_text)
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.view.add_controller(keys)
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda *_: notes.note_focused(self.note_id, True))
        focus.connect("leave", lambda *_: notes.note_focused(self.note_id, False))
        self.view.add_controller(focus)
        click = Gtk.GestureClick(button=3)
        click.connect("pressed", self._on_right_click)
        self.add_controller(click)

        drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        drag.connect("prepare", lambda *_: string_content(PREFIX + self.note_id))
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-end", lambda *_: self.remove_css_class("dragging"))
        self.handle.add_controller(drag)
        drop = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
        drop.set_preload(True)
        drop.connect("motion", self._on_motion)
        drop.connect("leave", lambda *_: self._mark(None))
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)
        self.update(note)

    # ------------------------------------------------------------ state

    @property
    def meeting(self):
        return self.notes.session.meeting(self.notes.meeting_id)

    def update(self, note) -> None:
        self._updating = True
        try:
            text = self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), False)
            if text != note.text and not self.view.has_focus():
                self.buffer.set_text(note.text)
            if note.kind is not self.kind:
                if self.kind is not None:
                    self.kind_button.remove_css_class(f"kind-{self.kind.value}")
                self.kind = note.kind
                self.kind_button.add_css_class(f"kind-{note.kind.value}")
                self.kind_button.set_icon_name(NOTE_ICONS[note.kind])
                self.kind_button.set_tooltip_text(
                    f"{note.kind.title} \u2014 click to change (Note Ctrl+0, Action Item Ctrl+1, "
                    "Decision Ctrl+2)")
                self.placeholder.set_label(NOTE_PLACEHOLDERS[note.kind])
            self.assign_box.set_visible(note.kind is NoteKind.ACTION)
            if note.kind is NoteKind.ACTION:
                m = self.meeting
                if m is not None and m.people:
                    shown = ", ".join(m.people[:2]) + (", \u2026" if len(m.people) > 2 else "")
                    self.assignees._placeholder = f"Add people ({shown})"
                if not self.assignees.is_editing:
                    if self.assignees.get_names() != note.assignees:
                        self.assignees.set_names(note.assignees)
                    else:
                        self.assignees.refresh_styles()
            self._update_placeholder()
        finally:
            self._updating = False

    def _update_placeholder(self):
        self.placeholder.set_visible(self.buffer.get_char_count() == 0)

    def focus_text(self, at_end=True) -> None:
        self.view.grab_focus()
        it = self.buffer.get_end_iter() if at_end else self.buffer.get_start_iter()
        self.buffer.place_cursor(it)

    def _suggest(self, query, current):
        m = self.meeting
        return self.notes.session.assignee_suggestions(query, m, current) if m else []

    def _is_outsider(self, name):
        m = self.meeting
        return m is not None and all(key(p) != key(name) for p in m.people)

    # ------------------------------------------------------------ editing

    def _on_text(self, *_):
        self._update_placeholder()
        if self._updating:
            return
        text = self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), False)
        self.notes.session.set_note_text(self.notes.meeting_id, self.note_id, text)

    def _on_assignees(self, entry):
        if not self._updating:
            self.notes.session.set_assignees(self.notes.meeting_id, self.note_id, entry.get_names())

    def _on_key(self, _ctrl, keyval, _code, state):
        s = self.notes.session
        mods = state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.ALT_MASK |
                        Gdk.ModifierType.CONTROL_MASK)
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            if mods & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.ALT_MASK):
                self.buffer.insert_at_cursor("\n")
                return True
            if not mods:
                s.note_submitted(self.notes.meeting_id, self.note_id)
                return True
            return False
        if keyval == Gdk.KEY_BackSpace and not mods and self.buffer.get_char_count() == 0:
            prev = self.notes.neighbour(self.note_id, -1)
            s.delete_note(self.notes.meeting_id, self.note_id)
            if prev is not None:
                self.notes.request_focus(prev)
            return True
        cursor = self.buffer.get_iter_at_mark(self.buffer.get_insert())
        if keyval == Gdk.KEY_Up and not mods and cursor.get_line() == 0:
            prev = self.notes.neighbour(self.note_id, -1)
            if prev is not None:
                self.notes.focus_row(prev, at_end=True)
                return True
        if keyval == Gdk.KEY_Down and not mods and \
                cursor.get_line() == self.buffer.get_line_count() - 1:
            nxt = self.notes.neighbour(self.note_id, 1)
            if nxt is not None:
                self.notes.focus_row(nxt, at_end=False)
                return True
        return False

    def _on_right_click(self, gesture, _n, x, y):
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        popup_menu(self, note_menu(self.note_id), x, y)

    # ------------------------------------------------------------ drag and drop

    def _on_drag_begin(self, source, _drag):
        self.notes.session.flush_saves()
        source.set_icon(Gtk.WidgetPaintable.new(self), 20, 16)
        self.add_css_class("dragging")

    def _payload(self, target):
        v = target.get_value()
        return v[len(PREFIX):] if isinstance(v, str) and v.startswith(PREFIX) else None

    def _on_motion(self, target, x, y):
        nid = self._payload(target)
        if nid is None or nid == self.note_id:
            self._mark(None)
            return Gdk.DragAction.MOVE if nid == self.note_id else 0
        self._mark("above" if y < self.get_height() / 2 else "below")
        return Gdk.DragAction.MOVE

    def _mark(self, where):
        for side in ("above", "below"):
            if side == where:
                self.add_css_class(f"drop-{side}")
            else:
                self.remove_css_class(f"drop-{side}")

    def _on_drop(self, target, value, x, y):
        self._mark(None)
        if not isinstance(value, str) or not value.startswith(PREFIX):
            return False
        nid = value[len(PREFIX):]
        if nid == self.note_id:
            return True
        self.notes.drop_note(nid, self.note_id, after=y >= self.get_height() / 2)
        return True


class NotesList(Gtk.ListBox):
    def __init__(self, session):
        super().__init__(selection_mode=Gtk.SelectionMode.NONE)
        self.add_css_class("boxed-list")
        self.add_css_class("notes-list")
        self.session = session
        self.meeting_id = None
        self._rows: dict[str, NoteRow] = {}
        self._pending_focus = None
        self.add_row = Gtk.ListBoxRow(activatable=True, selectable=False)
        self.add_row.add_css_class("add-note-row")
        b = hbox(10, margin_start=14, margin_top=12, margin_bottom=12)
        b.append(icon("list-add-symbolic"))
        b.append(label("New Note"))
        self.add_row.set_child(b)
        self.add_row.set_tooltip_text("Add a note (Ctrl+Shift+N)")
        self.append(self.add_row)
        self.connect("row-activated", self._on_activated)
        drop = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
        drop.set_preload(True)
        drop.connect("motion", lambda t, x, y: self._mark_end(t, True))
        drop.connect("leave", lambda *_: self.add_row.remove_css_class("drop-above"))
        drop.connect("drop", self._on_drop_end)
        self.add_row.add_controller(drop)

    def _on_activated(self, _l, row):
        if row is self.add_row:
            self.session.add_note(self.meeting_id)

    def _mark_end(self, target, on):
        v = target.get_value()
        if isinstance(v, str) and v.startswith(PREFIX):
            self.add_row.add_css_class("drop-above")
            return Gdk.DragAction.MOVE
        return 0

    def _on_drop_end(self, target, value, x, y):
        self.add_row.remove_css_class("drop-above")
        if not isinstance(value, str) or not value.startswith(PREFIX):
            return False
        m = self.session.meeting(self.meeting_id)
        if m is not None:
            self.session.move_note_to(self.meeting_id, value[len(PREFIX):], len(m.notes))
        return True

    def update(self, m) -> None:
        if m is None:
            return
        if m.id != self.meeting_id:
            for row in self._rows.values():
                self.remove(row)
            self._rows = {}
            self.meeting_id = m.id
        wanted = [n.id for n in m.notes]
        for nid in list(self._rows):
            if nid not in wanted:
                self.remove(self._rows.pop(nid))
        current = []
        child = self.get_first_child()
        while child is not None:
            if isinstance(child, NoteRow):
                current.append(child.note_id)
            child = child.get_next_sibling()
        focused = next((nid for nid, r in self._rows.items() if r.view.has_focus()), None)
        for n in m.notes:
            row = self._rows.get(n.id)
            if row is None:
                row = NoteRow(self, n)
                self._rows[n.id] = row
            else:
                row.update(n)
        if current != wanted:
            for nid in current:
                if nid in self._rows:
                    self.remove(self._rows[nid])
            for i, nid in enumerate(wanted):
                self.insert(self._rows[nid], i)
            if focused in self._rows:
                self._rows[focused].focus_text()
        for row in self._rows.values():
            GLib.idle_add(_resize, row.view)
        if self._pending_focus is not None:
            nid, self._pending_focus = self._pending_focus, None
            GLib.idle_add(self._focus_later, nid)

    def request_focus(self, nid) -> None:
        """Focuses a note once its row exists (the next update)."""
        if nid is None:
            self.add_row.grab_focus()
            return
        if nid in self._rows:
            GLib.idle_add(self._focus_later, nid)
        else:
            self._pending_focus = nid

    def _focus_later(self, nid):
        row = self._rows.get(nid)
        if row is not None:
            row.focus_text()
        return False

    def focus_row(self, nid, at_end=True) -> None:
        row = self._rows.get(nid)
        if row is not None:
            row.focus_text(at_end)

    def neighbour(self, nid, by):
        m = self.session.meeting(self.meeting_id)
        if m is None:
            return None
        ids = [n.id for n in m.notes]
        if nid not in ids:
            return None
        i = ids.index(nid) + by
        return ids[i] if 0 <= i < len(ids) else None

    def note_focused(self, nid, focused: bool) -> None:
        s = self.session
        if focused:
            s.focused_note_id = nid
        elif s.focused_note_id == nid:
            s.focused_note_id = None
        self.get_root() and hasattr(self.get_root(), "update_actions") and \
            self.get_root().update_actions()

    def drop_note(self, nid, target_id, after: bool) -> None:
        m = self.session.meeting(self.meeting_id)
        if m is None:
            return
        ids = [n.id for n in m.notes]
        if nid not in ids or target_id not in ids:
            return
        others = [i for i in ids if i != nid]
        index = others.index(target_id) + (1 if after else 0)
        self.session.move_note_to(self.meeting_id, nid, index)
