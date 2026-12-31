"""The Keyboard Shortcuts window (Ctrl+?), built from ``ui_prefs.SHORTCUTS``."""

from __future__ import annotations

from xml.sax.saxutils import escape

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..ui_prefs import SHORTCUTS  # noqa: E402


def _xml() -> str:
    groups = []
    for title, items in SHORTCUTS:
        shortcuts = "".join(
            '<child><object class="GtkShortcutsShortcut">'
            f'<property name="title">{escape(s.title)}</property>'
            f'<property name="accelerator">{escape(" ".join(s.accels[:1]))}</property>'
            "</object></child>" for s in items)
        groups.append('<child><object class="GtkShortcutsGroup">'
                      f'<property name="title">{escape(title)}</property>{shortcuts}'
                      "</object></child>")
    return ('<interface><object class="GtkShortcutsWindow" id="window">'
            '<property name="modal">1</property>'
            '<child><object class="GtkShortcutsSection">'
            '<property name="section-name">shortcuts</property>'
            '<property name="max-height">12</property>'
            f'{"".join(groups)}</object></child></object></interface>')


def shortcuts_window() -> Gtk.ShortcutsWindow:
    return Gtk.Builder.new_from_string(_xml(), -1).get_object("window")
