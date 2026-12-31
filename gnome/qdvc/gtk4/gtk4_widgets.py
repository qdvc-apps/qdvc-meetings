"""Small widget helpers and system launchers shared by the front-end."""

from __future__ import annotations

import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

from ..platform_utils import maps_uri, web_maps_url  # noqa: E402
from ..ui_prefs import notes_summary  # noqa: E402


def box(orientation, spacing=0, *classes, **kw):
    b = Gtk.Box(orientation=orientation, spacing=spacing, **kw)
    for c in classes:
        b.add_css_class(c)
    return b


def hbox(spacing=0, *classes, **kw):
    return box(Gtk.Orientation.HORIZONTAL, spacing, *classes, **kw)


def vbox(spacing=0, *classes, **kw):
    return box(Gtk.Orientation.VERTICAL, spacing, *classes, **kw)


def label(text="", *classes, **kw):
    kw.setdefault("xalign", 0)
    lab = Gtk.Label(label=text, **kw)
    for c in classes:
        lab.add_css_class(c)
    return lab


def icon(name, *classes, size=None):
    img = Gtk.Image.new_from_icon_name(name)
    if size:
        img.set_pixel_size(size)
    for c in classes:
        img.add_css_class(c)
    return img


def clear(container):
    if isinstance(container, Gtk.ListBox):
        container.remove_all()
        return
    child = container.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        container.remove(child)
        child = nxt


def notes_badge(m, past: bool):
    """A tinted capsule with the number of notes (and of action items and
    decisions), or a faint "No notes" for a meeting that has happened."""
    if m.has_notes:
        b = hbox(6, "notes-badge", valign=Gtk.Align.CENTER, tooltip_text=notes_summary(m))
        for icon_name, n in (("meetings-notes-symbolic", m.note_count),
                             ("meetings-action-symbolic", m.action_item_count),
                             ("meetings-decision-symbolic", m.decision_count)):
            if n:
                part = hbox(3)
                part.append(icon(icon_name, size=12))
                part.append(label(str(n), "numeric"))
                b.append(part)
        return b
    if past:
        return label("No notes", "caption", "faint", valign=Gtk.Align.CENTER)
    return None


def string_content(text: str) -> Gdk.ContentProvider:
    return Gdk.ContentProvider.new_for_value(GObject.Value(str, text))


def set_clipboard(widget, text: str) -> None:
    widget.get_clipboard().set_content(string_content(text))


def popup_menu(widget, model, x, y):
    """A context menu at (x, y) in ``widget``."""
    pop = Gtk.PopoverMenu.new_from_model(model)
    pop.set_parent(widget)
    pop.set_has_arrow(False)
    pop.set_halign(Gtk.Align.START)
    rect = Gdk.Rectangle()
    rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
    pop.set_pointing_to(rect)
    pop.connect("closed", lambda p: GLib.idle_add(_unparent, p))
    pop.popup()
    return pop


def _unparent(widget):
    if widget.get_parent() is not None:
        widget.unparent()
    return False


# ------------------------------------------------------------------ launchers

def _report(parent, what):
    def done(launcher, result, *_):
        try:
            finish = getattr(launcher, "launch_finish", None)
            if what == "folder":
                launcher.open_containing_folder_finish(result)
            else:
                finish(result)
        except GLib.Error as e:
            if not e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED) \
                    and not e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.CANCELLED):
                from .gtk4_dialogs import alert
                alert(parent, "Couldn\u2019t Open", e.message)
    return done


def open_uri(parent, uri: str) -> None:
    Gtk.UriLauncher.new(uri).launch(parent, None, _report(parent, "uri"))


def open_file(parent, path: str, ask: bool = False) -> None:
    launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(path))
    launcher.set_always_ask(ask)
    launcher.launch(parent, None, _report(parent, "file"))


def show_in_files(parent, path: str) -> None:
    """Opens the folder in Files with the item selected."""
    launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(path))
    launcher.open_containing_folder(parent, None, _report(parent, "folder"))


def open_place(parent, query: str) -> None:
    """GNOME Maps if it is installed (maps: URIs), else Google Maps in the browser."""
    if Gio.AppInfo.get_default_for_uri_scheme("maps") is not None:
        open_uri(parent, maps_uri(query))
    else:
        open_uri(parent, web_maps_url(query))


def preview_file(parent, path: str) -> None:
    """Files' previewer (GNOME Sushi, the space bar in Files) if available,
    else the default app."""
    uri = Gio.File.new_for_path(path).get_uri()
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error:
        open_file(parent, path)
        return

    def done(conn, result):
        try:
            conn.call_finish(result)
        except GLib.Error:
            open_file(parent, path)
    bus.call("org.gnome.NautilusPreviewer", "/org/gnome/NautilusPreviewer",
             "org.gnome.NautilusPreviewer", "ShowFile", GLib.Variant("(sib)", (uri, 0, False)),
             None, Gio.DBusCallFlags.NONE, 5000, None, done)


def file_icon(path: str):
    """The themed icon for a file's type."""
    try:
        info = Gio.File.new_for_path(path).query_info("standard::icon,standard::content-type",
                                                      Gio.FileQueryInfoFlags.NONE, None)
        return info.get_icon()
    except GLib.Error:
        return Gio.ThemedIcon.new("text-x-generic")


def thumbnail_path(path: str):
    """A thumbnail Files has already made for the file, if any."""
    try:
        info = Gio.File.new_for_path(path).query_info("thumbnail::path",
                                                      Gio.FileQueryInfoFlags.NONE, None)
        p = info.get_attribute_byte_string("thumbnail::path")
        return p if p and os.path.isfile(p) else None
    except GLib.Error:
        return None


def human_size(n: int) -> str:
    return GLib.format_size(n)
