"""Alerts, confirmations and Rename Person (Adw.AlertDialog, libadwaita 1.5)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..people import key, normalize  # noqa: E402
from ..ui_prefs import plural  # noqa: E402


def alert(parent, heading: str, body: str) -> None:
    d = Adw.AlertDialog(heading=heading, body=body)
    d.add_response("ok", "OK")
    d.set_default_response("ok")
    d.present(parent)


def confirm(parent, heading: str, body: str, label: str, on_yes, destructive=False) -> None:
    d = Adw.AlertDialog(heading=heading, body=body)
    d.add_response("cancel", "Cancel")
    d.add_response("yes", label)
    d.set_response_appearance("yes", Adw.ResponseAppearance.DESTRUCTIVE if destructive
                              else Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("yes")
    d.set_close_response("cancel")
    d.connect("response", lambda _d, r: on_yes() if r == "yes" else None)
    d.present(parent)


def rename_person(parent, session, person) -> None:
    """Fixes a misspelt name in every meeting."""
    d = Adw.AlertDialog(heading=f"Rename \u201c{person.name}\u201d",
                        body=f"The new name replaces the old one in "
                             f"{'the' if person.meeting_count == 1 else 'all'} "
                             f"{plural(person.meeting_count, 'meeting')}, including action item "
                             "assignees.")
    entry = Gtk.Entry(text=person.name, activates_default=True)
    note = Gtk.Label(wrap=True, xalign=0, visible=False)
    note.add_css_class("warning")
    note.add_css_class("caption")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.append(entry)
    box.append(note)
    d.set_extra_child(box)
    d.add_response("cancel", "Cancel")
    d.add_response("rename", "Rename")
    d.set_response_appearance("rename", Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("rename")
    d.set_close_response("cancel")

    def changed(*_):
        name = normalize(entry.get_text())
        other = session.people.person(key(name))
        merging = other is not None and other.id != person.id
        note.set_label(f"{name} is already in the list; the two will be merged.")
        note.set_visible(merging)
        d.set_response_enabled("rename", bool(name) and name != person.name)
    entry.connect("changed", changed)
    changed()

    def response(_d, r):
        name = normalize(entry.get_text())
        if r == "rename" and name and name != person.name:
            session.rename_person(person.id, name)
    d.connect("response", response)
    d.present(parent)
    entry.grab_focus()
