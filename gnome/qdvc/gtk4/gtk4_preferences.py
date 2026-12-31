"""Preferences (Ctrl+,): an Adw.PreferencesDialog that applies changes as
they are made. General holds the reader's own preferences; Platforms holds
the open workspace's instructions for Microsoft Teams and Zoom, saved in its
platforms.yml so they travel with the meetings."""

from __future__ import annotations

import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..models import ConferencePlatform, PlatformInstructions  # noqa: E402
from ..platform_utils import first_weekday, locale_first_weekday  # noqa: E402
from ..ui_prefs import DURATIONS, WEEK_START_TITLES  # noqa: E402
from .gtk4_widgets import hbox, icon, label, vbox  # noqa: E402


class Preferences(Adw.PreferencesDialog):
    def __init__(self, window):
        super().__init__(title="Preferences", search_enabled=False)
        self.window = window
        s = window.session
        cfg = s.config

        page = Adw.PreferencesPage(title="General", icon_name="preferences-system-symbolic")
        g = Adw.PreferencesGroup(title="Workspace")
        reopen = Adw.SwitchRow(title="Reopen the Last Workspace",
                               subtitle="When QDVC Meetings starts", active=cfg.flag("reopen_last"))
        reopen.connect("notify::active", lambda r, _p: cfg.set("reopen_last", r.get_active()))
        g.add(reopen)
        page.add(g)

        g = Adw.PreferencesGroup(title="New Meetings")
        length = Adw.ComboRow(title="Default Length",
                              model=Gtk.StringList.new([t for _v, t in DURATIONS]))
        values = [v for v, _t in DURATIONS]
        if cfg.default_duration in values:
            length.set_selected(values.index(cfg.default_duration))
        length.connect("notify::selected",
                       lambda r, _p: cfg.set("default_duration", values[r.get_selected()]))
        g.add(length)
        page.add(g)

        g = Adw.PreferencesGroup(title="Calendar")
        auto = s.fmt.weekdays[locale_first_weekday()]
        titles = [f"Automatic ({auto})" if v == "auto" else t for v, t in WEEK_START_TITLES]
        week = Adw.ComboRow(title="Week Starts On",
                            subtitle="Automatic follows your region\u2019s formats, as GNOME Calendar does",
                            model=Gtk.StringList.new(titles))
        keys = [v for v, _t in WEEK_START_TITLES]
        week.set_selected(keys.index(cfg.week_start))

        def week_changed(r, _p):
            cfg.set("week_start", keys[r.get_selected()])
            s.first_weekday = first_weekday(cfg.week_start)
            s.bump()
        week.connect("notify::selected", week_changed)
        g.add(week)
        page.add(g)
        self.add(page)

        page = Adw.PreferencesPage(title="Platforms", icon_name="camera-web-symbolic")
        self._fields = {}
        if s.workspace is None:
            g = Adw.PreferencesGroup()
            g.add(Adw.StatusPage(icon_name="camera-web-symbolic", title="No Workspace Open",
                                 description="Open a workspace to edit its platform instructions."))
            page.add(g)
        else:
            name = os.path.basename(s.workspace.root)
            intro = Adw.PreferencesGroup(
                description="Short instructions, shown as a callout on every Microsoft Teams or "
                            f"Zoom meeting. They are saved in platforms.yml in \u201c{name}\u201d, "
                            "so they travel with your meetings. About two sentences fit well.")
            page.add(intro)
            for platform in ConferencePlatform:
                page.add(self._platform_group(platform))
        self.add(page)
        self.connect("closed", lambda *_: self._save_all())

    def _platform_group(self, platform):
        s = self.window.session
        g = Adw.PreferencesGroup(title=platform.title)
        count = label("", "caption", "numeric", "dim-label")
        g.set_header_suffix(count)
        view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=10, bottom_margin=10,
                            left_margin=12, right_margin=12, accepts_tab=False)
        view.get_buffer().set_text(s.instructions.get(platform))
        frame = Gtk.ScrolledWindow(min_content_height=64, propagate_natural_height=True,
                                   hscrollbar_policy=Gtk.PolicyType.NEVER)
        frame.set_child(view)
        frame.add_css_class("card")
        frame.add_css_class("text-card")
        g.add(frame)
        preview = hbox(10, "callout", margin_top=10)
        preview.append(icon("dialog-information-symbolic", "accent"))
        text = label("", wrap=True, hexpand=True)
        preview.append(text)
        g.add(preview)

        def changed(*_):
            buf = view.get_buffer()
            value = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
            limit = PlatformInstructions.SUGGESTED_LENGTH
            count.set_label(f"{len(value)} / {limit}")
            if len(value) > limit:
                count.add_css_class("warning")
                count.remove_css_class("dim-label")
            else:
                count.remove_css_class("warning")
                count.add_css_class("dim-label")
            preview.set_visible(bool(value))
            text.set_markup(f"<b>{GLib.markup_escape_text(platform.title)}:</b> "
                            f"{GLib.markup_escape_text(value)}")
        view.get_buffer().connect("changed", changed)
        changed()
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda *_: self._save(platform))
        view.add_controller(focus)
        self._fields[platform] = view
        return g

    def _save(self, platform):
        view = self._fields.get(platform)
        if view is None or self.window.session.workspace is None:
            return
        buf = view.get_buffer()
        self.window.session.set_instructions(
            platform, buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip())

    def _save_all(self):
        for p in list(self._fields):
            self._save(p)
