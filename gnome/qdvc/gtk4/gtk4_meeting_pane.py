"""The selected meeting, laid out like GNOME Calendar's event details and
Contacts' detail page: title and time, then boxed lists for where it is
(with Join, Open Map or Show in Maps), the platform's instructions as a
callout, the people (click one to see their meetings) and the description,
then the attachments and the notes.

Files dropped anywhere on the pane are attached to the meeting.
"""

from __future__ import annotations

import os
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk  # noqa: E402

from ..models import LocationKind  # noqa: E402
from ..ui_prefs import LOCATION_ACTIONS, LOCATION_ICONS, plural  # noqa: E402
from .gtk4_notes import NotesList  # noqa: E402
from .gtk4_widgets import (clear, file_icon, hbox, human_size, icon, label,  # noqa: E402
                           notes_badge, popup_menu, thumbnail_path, vbox)

THUMB = 72


class AttachmentTile(Gtk.Box):
    def __init__(self, pane, a, path):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4, width_request=108)
        self.pane, self.attachment, self.path = pane, a, path
        self.add_css_class("attachment-tile")
        self.set_tooltip_text(f"{a.name}\nClick to preview; right-click to open it or show it in Files")
        holder = Gtk.Box(halign=Gtk.Align.CENTER, height_request=THUMB, width_request=THUMB)
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True,
                                   width_request=THUMB, height_request=THUMB, visible=False)
        self.picture.add_css_class("thumbnail")
        holder.append(self.picture)
        self.image = Gtk.Image.new_from_gicon(file_icon(path))
        self.image.set_pixel_size(56)
        self.image.set_hexpand(True)
        holder.append(self.image)
        self.append(holder)
        name = label(a.name, "caption", xalign=0.5, ellipsize=2, lines=2, wrap=True,
                     wrap_mode=2, max_width_chars=14, justify=Gtk.Justification.CENTER)
        self.append(name)
        self.append(label("Folder" if a.is_folder else human_size(a.size), "caption", "dim-label",
                          xalign=0.5))
        click = Gtk.GestureClick(button=0)
        click.connect("released", self._on_click)
        self.add_controller(click)
        drag = Gtk.DragSource(actions=Gdk.DragAction.COPY)
        drag.connect("prepare", self._prepare)
        self.add_controller(drag)
        self._load_thumbnail()

    def _prepare(self, *_):
        gfile = Gio.File.new_for_path(self.path)
        try:
            return Gdk.ContentProvider.new_for_value(Gdk.FileList.new_from_array([gfile]))
        except (AttributeError, TypeError):
            return Gdk.ContentProvider.new_for_value(gfile)

    def _on_click(self, gesture, n, x, y):
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        if gesture.get_current_button() == Gdk.BUTTON_SECONDARY:
            menu = Gio.Menu()
            rel = self.attachment.relative_path
            for title, op in (("Preview", "preview"), ("Open", "open"),
                              ("Open With\u2026", "open-with"), ("Show in Files", "show")):
                menu.append(title, Gio.Action.print_detailed_name(
                    "win.attachment-op", GLib.Variant("s", f"{op}|{rel}")))
            trash = Gio.Menu()
            trash.append("Move to Trash", Gio.Action.print_detailed_name(
                "win.attachment-op", GLib.Variant("s", f"trash|{rel}")))
            full = Gio.Menu()
            full.append_section(None, menu)
            full.append_section(None, trash)
            popup_menu(self, full, x, y)
        elif n == 1:
            self.get_root().attachment_op("preview", self.attachment.relative_path)

    def _load_thumbnail(self):
        path = self.path
        if os.path.isdir(path):
            return
        try:
            info = Gio.File.new_for_path(path).query_info("standard::content-type",
                                                          Gio.FileQueryInfoFlags.NONE, None)
            ctype = info.get_content_type() or ""
        except GLib.Error:
            ctype = ""
        source = path if Gio.content_type_is_mime_type(ctype, "image/*") else thumbnail_path(path)
        if not source:
            return

        def work():
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(source, THUMB * 2, THUMB * 2, True)
            except GLib.Error:
                return
            GLib.idle_add(self._set_pixbuf, pix)
        threading.Thread(target=work, daemon=True).start()

    def _set_pixbuf(self, pix):
        self.picture.set_paintable(Gdk.Texture.new_for_pixbuf(pix))
        self.picture.set_visible(True)
        self.image.set_visible(False)
        return False


class MeetingPane(Gtk.Stack):
    def __init__(self, window):
        super().__init__(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.window = window
        self.session = window.session
        self.add_css_class("meeting-pane")
        empty = Adw.StatusPage(icon_name="x-office-calendar-symbolic", title="No Meeting Selected",
                               description="Choose a meeting to see its details and notes.")
        empty.add_css_class("compact")
        self.add_named(empty, "empty")

        overlay = Gtk.Overlay()
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        clamp = Adw.Clamp(maximum_size=760, tightening_threshold=560)
        self.column = vbox(18, margin_top=24, margin_bottom=36, margin_start=18, margin_end=18)
        clamp.set_child(self.column)
        self.scroller.set_child(clamp)
        overlay.set_child(self.scroller)
        self.drop_hint = label("Drop to attach to this meeting", "drop-hint", visible=False,
                               halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=14,
                               can_target=False)
        overlay.add_overlay(self.drop_hint)
        self.add_named(overlay, "meeting")

        # Header: title and when.
        head = vbox(4)
        self.title = label("", "title-1", wrap=True, selectable=True)
        head.append(self.title)
        self.when = label("", "dim-label", wrap=True)
        head.append(self.when)
        self.column.append(head)
        self.details_holder = vbox(12)
        self.column.append(self.details_holder)
        self.attachments_holder = vbox(8)
        self.column.append(self.attachments_holder)

        notes_head = hbox(8)
        notes_head.append(label("Notes", "heading", hexpand=True))
        self.notes_badge_holder = hbox()
        notes_head.append(self.notes_badge_holder)
        self.column.append(notes_head)
        self.notes = NotesList(self.session)
        self.column.append(self.notes)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("enter", self._on_drop_enter)
        drop.connect("leave", lambda *_: self._hint(False))
        drop.connect("drop", self._on_drop)
        overlay.add_controller(drop)
        self._sig = None
        self._shown_id = None

    # ------------------------------------------------------------ update

    def update(self, session) -> None:
        m = session.selected
        if m is None:
            self.set_visible_child_name("empty")
            self._shown_id = None
            self._sig = None
            return
        self.set_visible_child_name("meeting")
        if m.id != self._shown_id:
            self._shown_id = m.id
            self.scroller.get_vadjustment().set_value(0)
        fmt = session.fmt
        callout = session.instructions_for(m)
        files = session.attachments.get(m.id, [])
        sig = (m.id, m.title, m.date, m.time, m.end_time, m.location, tuple(m.people), m.details,
               callout, tuple(files), fmt.clock24)
        if sig != self._sig:
            self._sig = sig
            self.title.set_label(m.title)
            self.when.set_label(f"{fmt.long_date(m.date)} \u00b7 {fmt.time_range(m)}")
            self._build_details(m, callout)
            self._build_attachments(m, files)
        clear(self.notes_badge_holder)
        badge = notes_badge(m, False) if m.has_notes else None
        if badge is not None:
            self.notes_badge_holder.append(badge)
        self.notes.update(m)

    def _build_details(self, m, callout):
        clear(self.details_holder)
        kind = m.location_kind
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        rows.add_css_class("boxed-list")
        text = m.location.strip()
        if kind is not LocationKind.NONE:
            if kind.service_name:
                title = kind.service_name if kind is LocationKind.GOOGLE_MAPS else \
                    f"{kind.service_name} meeting"
                row = Adw.ActionRow(title=GLib.markup_escape_text(title),
                                    subtitle=GLib.markup_escape_text(text), subtitle_lines=1)
            else:
                row = Adw.ActionRow(title=GLib.markup_escape_text(text), title_lines=3)
            row.set_title_selectable(True)
            row.add_prefix(icon(LOCATION_ICONS[kind]))
            action = LOCATION_ACTIONS.get(kind)
            if action:
                b = Gtk.Button(label=action, valign=Gtk.Align.CENTER, action_name="win.open-location")
                if kind.conference_platform is not None:
                    b.add_css_class("suggested-action")
                    b.set_tooltip_text("Open the meeting link (Ctrl+J)")
                elif kind is LocationKind.TEXT:
                    b.set_tooltip_text("Search for this place in Maps (Ctrl+J)")
                else:
                    b.set_tooltip_text("Open the link (Ctrl+J)")
                b.add_css_class("pill")
                b.add_css_class("small-pill")
                row.add_suffix(b)
            copy = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER,
                              action_name="win.copy-location",
                              tooltip_text="Copy Link" if kind.is_link else "Copy Location")
            copy.add_css_class("flat")
            row.add_suffix(copy)
            rows.append(row)
        if m.people:
            row = Gtk.ListBoxRow(activatable=False, selectable=False)
            row.add_css_class("people-row")
            h = hbox(12, margin_start=12, margin_end=12, margin_top=10, margin_bottom=10)
            h.append(icon("system-users-symbolic"))
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=6,
                               row_spacing=6, max_children_per_line=30, hexpand=True,
                               valign=Gtk.Align.CENTER)
            for name in m.people:
                b = Gtk.Button(label=name, tooltip_text=f"Show meetings with {name}",
                               action_name="win.select-person", action_target=GLib.Variant("s", name))
                b.add_css_class("person-pill")
                flow.append(Gtk.FlowBoxChild(child=b, focusable=False))
            h.append(flow)
            row.set_child(h)
            rows.append(row)
        if rows.get_first_child() is not None:
            self.details_holder.append(rows)
        if callout is not None:
            platform, text = callout
            c = hbox(10, "callout")
            c.append(icon("dialog-information-symbolic", "accent", ))
            lab = label("", wrap=True, hexpand=True, selectable=True)
            lab.set_markup(f"<b>{GLib.markup_escape_text(platform.title)}:</b> "
                           f"{GLib.markup_escape_text(text)}")
            c.append(lab)
            self.details_holder.append(c)
        details = m.details.strip()
        if details:
            self.details_holder.append(label(details, "description", wrap=True, selectable=True))

    def _build_attachments(self, m, files):
        clear(self.attachments_holder)
        if not files:
            return
        head = hbox(8)
        head.append(icon("mail-attachment-symbolic", "dim-label"))
        head.append(label("Attachments", "heading", hexpand=True))
        add = Gtk.Button(label="Add\u2026", action_name="win.add-attachments",
                         tooltip_text="Attach more files (Ctrl+Shift+A), or drop them here")
        add.add_css_class("flat")
        head.append(add)
        self.attachments_holder.append(head)
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                           column_spacing=8, row_spacing=8, max_children_per_line=8,
                           min_children_per_line=2)
        for a in files:
            path = self.session.attachment_path(a)
            flow.append(Gtk.FlowBoxChild(child=AttachmentTile(self, a, path), focusable=False))
        self.attachments_holder.append(flow)

    # ------------------------------------------------------------ file drops

    def _hint(self, on):
        self.drop_hint.set_visible(on)
        if on:
            self.add_css_class("drop-active")
        else:
            self.remove_css_class("drop-active")

    def _on_drop_enter(self, *_):
        if self.session.selected is None:
            return 0
        self._hint(True)
        return Gdk.DragAction.COPY

    def _on_drop(self, _target, value, x, y):
        self._hint(False)
        m = self.session.selected
        if m is None:
            return False
        paths = [f.get_path() for f in value.get_files() if f.get_path()]
        if not paths:
            return False
        self.session.add_attachments(m.id, paths)
        return True
