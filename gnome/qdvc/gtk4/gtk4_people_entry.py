"""A token entry for people's names, as in Geary's and Evolution's address
fields (GNOME has no stock token field).

Names are shown as chips with a remove button; typing shows suggestions in a
popover under the field (↑ / ↓ to choose, Return or Tab to take one). A
comma, a semicolon or Return turns the text typed into a name, as does
leaving the field; Backspace in an empty field removes the last name. Chips
for which ``is_outsider`` says so are drawn outlined (assignees who are not
among the meeting's people).
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, GObject, Gtk  # noqa: E402

from ..people import key, merge, normalize  # noqa: E402


class PeopleEntry(Gtk.Box):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, suggest, placeholder="Add people", is_outsider=None, framed=True):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, hexpand=True)
        self.add_css_class("people-entry")
        if framed:
            self.add_css_class("framed")
        self._suggest = suggest
        self._is_outsider = is_outsider or (lambda _n: False)
        self._names: list[str] = []
        self._popover = None
        self._list = None
        self._placeholder = placeholder

        self.flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, hexpand=True,
                                column_spacing=4, row_spacing=4, homogeneous=False,
                                max_children_per_line=40, valign=Gtk.Align.CENTER)
        self.append(self.flow)
        self.text = Gtk.Text(placeholder_text=placeholder, hexpand=True, width_chars=10,
                             valign=Gtk.Align.CENTER)
        self.text.add_css_class("people-text")
        self._text_child = Gtk.FlowBoxChild(child=self.text, focusable=False)
        self.flow.append(self._text_child)

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.text.add_controller(keys)
        self.text.connect("changed", self._on_text_changed)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", self._on_focus_leave)
        self.text.add_controller(focus)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: self.text.grab_focus())
        self.add_controller(click)
        self.connect("unrealize", lambda *_: self._drop_popover())

    # ------------------------------------------------------------ names

    def get_names(self) -> list[str]:
        return list(self._names)

    def set_names(self, names) -> None:
        names = merge(names)
        if names == self._names:
            return
        self._names = names
        self._rebuild()

    def refresh_styles(self) -> None:
        self._rebuild()

    @property
    def is_editing(self) -> bool:
        return self.text.has_focus() or bool(self.text.get_text())

    def _rebuild(self) -> None:
        child = self.flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            if child is not self._text_child:
                self.flow.remove(child)
            child = nxt
        for i, name in enumerate(self._names):
            self.flow.insert(self._chip(name), i)
        self.text.set_placeholder_text("" if self._names else self._placeholder)

    def _chip(self, name: str):
        chip = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        chip.add_css_class("token")
        if self._is_outsider(name):
            chip.add_css_class("outsider")
            chip.set_tooltip_text(f"{name} is not among this meeting\u2019s people")
        chip.append(Gtk.Label(label=name))
        remove = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=f"Remove {name}",
                            valign=Gtk.Align.CENTER)
        remove.add_css_class("flat")
        remove.add_css_class("circular")
        remove.add_css_class("token-remove")
        remove.connect("clicked", lambda *_: self._remove(name))
        chip.append(remove)
        return Gtk.FlowBoxChild(child=chip, focusable=False)

    def _add(self, name: str) -> None:
        n = normalize(name)
        if not n:
            return
        if key(n) in {key(x) for x in self._names}:
            return
        self._names.append(n)
        self._rebuild()
        self.emit("changed")

    def _remove(self, name: str) -> None:
        self._names = [n for n in self._names if key(n) != key(name)]
        self._rebuild()
        self.emit("changed")
        self.text.grab_focus()

    def commit(self) -> None:
        """Turns anything typed into a name."""
        typed = self.text.get_text()
        if typed.strip(" ,;"):
            for part in typed.replace(";", ",").split(","):
                self._add(part)
        self.text.set_text("")
        self._hide()

    # ------------------------------------------------------------ typing

    def _on_text_changed(self, *_):
        t = self.text.get_text()
        if "," in t or ";" in t:
            GLib.idle_add(self._commit_idle)
            return
        self._show_suggestions(t)

    def _commit_idle(self):
        self.commit()
        return False

    def _on_focus_leave(self, *_):
        GLib.timeout_add(150, self._leave_later)

    def _leave_later(self):
        if not self.text.has_focus():
            self.commit()
        return False

    def _on_key(self, _ctrl, keyval, _code, state):
        visible = self._popover is not None and self._popover.get_visible()
        if keyval in (Gdk.KEY_Down, Gdk.KEY_Up) and visible:
            self._move(1 if keyval == Gdk.KEY_Down else -1)
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            if visible and self._list.get_selected_row() is not None:
                self._take(self._list.get_selected_row())
                return True
            if self.text.get_text().strip():
                self.commit()
                return True
            return False
        if keyval == Gdk.KEY_Tab and not state & Gdk.ModifierType.SHIFT_MASK:
            if visible and self._list.get_selected_row() is not None:
                self._take(self._list.get_selected_row())
                return True
            if self.text.get_text().strip():
                self.commit()
                return True
            return False
        if keyval == Gdk.KEY_Escape and visible:
            self._hide()
            return True
        if keyval == Gdk.KEY_BackSpace and not self.text.get_text() and self._names:
            self._remove(self._names[-1])
            return True
        return False

    # ------------------------------------------------------------ suggestions

    def _ensure_popover(self):
        if self._popover is None:
            self._popover = Gtk.Popover(autohide=False, has_arrow=False,
                                        position=Gtk.PositionType.BOTTOM, can_focus=False)
            self._popover.add_css_class("menu")
            self._popover.add_css_class("people-suggestions")
            self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, can_focus=False)
            self._list.connect("row-activated", lambda _l, row: self._take(row))
            sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    propagate_natural_height=True, max_content_height=260,
                                    min_content_width=220)
            sw.set_child(self._list)
            self._popover.set_child(sw)
            self._popover.set_parent(self)
        return self._popover

    def _drop_popover(self):
        if self._popover is not None:
            self._popover.popdown()
            self._popover.unparent()
            self._popover = None
            self._list = None

    def _show_suggestions(self, query: str) -> None:
        if not self.text.has_focus() or not query.strip():
            self._hide()
            return
        names = self._suggest(query, self._names)
        if not names:
            self._hide()
            return
        pop = self._ensure_popover()
        child = self._list.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._list.remove(child)
            child = nxt
        for name in names:
            row = Gtk.ListBoxRow(can_focus=False)
            row.name = name
            lab = Gtk.Label(label=name, xalign=0, margin_start=6, margin_end=6, margin_top=4,
                            margin_bottom=4)
            if self._is_outsider(name):
                lab.add_css_class("dim-label")
            row.set_child(lab)
            self._list.append(row)
        self._list.select_row(self._list.get_row_at_index(0))
        rect = Gdk.Rectangle()
        ok, bounds = self.text.compute_bounds(self)
        rect.x = int(bounds.get_x()) if ok else 0
        rect.y = int(bounds.get_y()) if ok else 0
        rect.width = 1
        rect.height = int(bounds.get_height()) if ok else self.get_height()
        pop.set_pointing_to(rect)
        if not pop.get_visible():
            pop.popup()

    def _move(self, by: int) -> None:
        row = self._list.get_selected_row()
        i = (row.get_index() if row else -1) + by
        nxt = self._list.get_row_at_index(max(0, i))
        if nxt is not None:
            self._list.select_row(nxt)

    def _take(self, row) -> None:
        self._add(row.name)
        self.text.set_text("")
        self._hide()
        self.text.grab_focus()

    def _hide(self) -> None:
        if self._popover is not None and self._popover.get_visible():
            self._popover.popdown()
