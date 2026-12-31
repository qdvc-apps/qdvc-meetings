"""The main window (the macOS edition's ContentView and the GTK half of its
AppModel).

Layout: an Adw.OverlaySplitView with the sidebar on the left (as in Files
and GNOME Calendar); on the right, an Adw.ViewStack of the two views of the
meetings:

* **List** — an Adw.NavigationSplitView: the meeting list | the meeting
  pane, as Geary places its conversation list and conversation;
* **Calendar** — the month grid alone, using the full width, as GNOME
  Calendar's Month view does.

Each pane has its own header bar (GNOME's split header bars), so actions sit
above what they act on. Below about 860 px the sidebar overlays; below about
560 px the list and the meeting pane become a navigation stack.

The window never changes the model: it calls Session methods and refreshes
itself (once per idle) when the session says something changed.
"""

from __future__ import annotations

import os
import time as _time
from datetime import date

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, GObject, Gtk  # noqa: E402

from .. import APP_NAME  # noqa: E402
from ..formatting import MeetingFormatter  # noqa: E402
from ..models import NoteKind  # noqa: E402
from ..platform_utils import first_weekday, tilde  # noqa: E402
from ..session import Session  # noqa: E402
from ..ui_prefs import plural  # noqa: E402
from ..workspace import Workspace  # noqa: E402
from . import gtk4_actions as actions  # noqa: E402
from .gtk4_calendar import MonthView  # noqa: E402
from .gtk4_dialogs import alert, confirm, rename_person  # noqa: E402
from .gtk4_editor import MeetingEditor  # noqa: E402
from .gtk4_meeting_list import MeetingList  # noqa: E402
from .gtk4_meeting_pane import MeetingPane  # noqa: E402
from .gtk4_preferences import Preferences  # noqa: E402
from .gtk4_shortcuts import shortcuts_window  # noqa: E402
from .gtk4_sidebar import Sidebar  # noqa: E402
from .gtk4_widgets import (hbox, label, open_file, open_place, open_uri, popup_menu,  # noqa: E402
                           preview_file, set_clipboard, show_in_files, vbox)
from ..ui_prefs import accelerators  # noqa: E402

ACTIVE_REFRESH_GAP = 2.0   # seconds between refreshes when the window is activated


class GLibScheduler:
    """The session's debounce timer, on the GLib main loop."""

    def __call__(self, delay_ms, fn):
        def fire():
            fn()
            return False
        return GLib.timeout_add(delay_ms, fire)

    def cancel(self, handle):
        if handle:
            GLib.source_remove(handle)


def clock24_setting():
    """GNOME's 24-hour / 12-hour clock choice, or None when not on GNOME."""
    source = Gio.SettingsSchemaSource.get_default()
    schema = source.lookup("org.gnome.desktop.interface", True) if source else None
    if schema is None or not schema.has_key("clock-format"):
        return None, None
    settings = Gio.Settings.new("org.gnome.desktop.interface")
    return settings.get_string("clock-format") != "12h", settings


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, config, icon_name):
        super().__init__(application=app, title=APP_NAME)
        self.config = config
        self.icon_name = icon_name
        self.set_icon_name(icon_name)
        clock24, self._clock_settings = clock24_setting()
        self.session = Session(config, scheduler=GLibScheduler(),
                               formatter=MeetingFormatter.from_locale(clock24),
                               first_weekday=first_weekday(config.week_start))
        if self._clock_settings is not None:
            self._clock_settings.connect("changed::clock-format", self._on_clock_format)
        self.session.connect(self._on_session_event)
        self._pending_ids = set()
        self._refresh_source = None
        self._after_refresh = []
        self._last_active_refresh = 0.0
        self._search_sync = False
        self._menu_buttons = []
        self._banners = []

        self.set_size_request(360, 400)
        self.set_default_size(int(config.get("window_width")), int(config.get("window_height")))
        if config.flag("window_maximized"):
            self.maximize()
        actions.install(self)
        self.set_help_overlay(shortcuts_window())
        local = Gtk.ShortcutController()
        for action, accels in accelerators(local=True).items():
            for a in accels:
                local.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string(a),
                                                    Gtk.NamedAction.new(action)))
        self.add_controller(local)

        self.toasts = Adw.ToastOverlay()
        self.main = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.toasts.set_child(self.main)
        self.set_content(self.toasts)
        self._build_welcome()
        self._build_workspace()
        self._install_breakpoints()
        self.connect("close-request", self._on_close_request)
        self.connect("notify::is-active", self._on_active_changed)
        GLib.timeout_add_seconds(60, self._tick)
        self.main.set_visible_child_name("welcome")
        self._refresh_now()

    # ================================================================ building

    def _menu_button(self):
        b = Gtk.MenuButton(icon_name="open-menu-symbolic", primary=True, tooltip_text="Main Menu")
        b.set_menu_model(actions.primary_menu(self.config.recent_workspaces))
        self._menu_buttons.append(b)
        return b

    def _refresh_menus(self):
        model = actions.primary_menu(self.config.recent_workspaces)
        for b in self._menu_buttons:
            b.set_menu_model(model)

    def _build_welcome(self):
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.pack_end(self._menu_button())
        tv.add_top_bar(hb)
        page = Adw.StatusPage(icon_name=self.icon_name, title=APP_NAME,
                              description="Keep a record of your meetings: where and when they "
                                          "are, who is in them, and the notes, decisions and action "
                                          "items that come out of them. Open a meetings workspace, "
                                          "or choose an empty folder to start one.")
        page.add_css_class("icon-dropshadow")
        box = vbox(24, halign=Gtk.Align.CENTER)
        b = Gtk.Button(label="Open Workspace\u2026", action_name="win.open-workspace",
                       halign=Gtk.Align.CENTER)
        b.add_css_class("pill")
        b.add_css_class("suggested-action")
        box.append(b)
        self.recent_group = Adw.PreferencesGroup(title="Recent")
        box.append(Adw.Clamp(maximum_size=460, child=self.recent_group))
        page.set_child(box)
        tv.set_content(page)
        self._recent_rows = []
        self.main.add_named(tv, "welcome")

    def _update_welcome(self):
        for row in self._recent_rows:
            self.recent_group.remove(row)
        self._recent_rows = []
        for path in self.config.recent_workspaces[:5]:
            row = Adw.ActionRow(title=GLib.markup_escape_text(os.path.basename(path) or path),
                                subtitle=GLib.markup_escape_text(tilde(os.path.dirname(path))),
                                activatable=True)
            row.add_prefix(Gtk.Image.new_from_icon_name("folder-symbolic"))
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            row.connect("activated", lambda _r, p=path: self.open_path(p))
            self.recent_group.add(row)
            self._recent_rows.append(row)
        self.recent_group.set_visible(bool(self._recent_rows))

    def _sidebar_toggle(self):
        b = Gtk.ToggleButton(icon_name="sidebar-show-symbolic", tooltip_text="Show Sidebar (F9)")
        self.split.bind_property("show-sidebar", b, "active",
                                 GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        return b

    def _view_toggle(self):
        box = hbox(0, "linked")
        for mode, icon_name, tip in (("list", "view-list-symbolic", "List (Alt+1)"),
                                     ("calendar", "x-office-calendar-symbolic", "Calendar (Alt+2)")):
            b = Gtk.ToggleButton(icon_name=icon_name, tooltip_text=tip, action_name="win.view-mode",
                                 action_target=GLib.Variant("s", mode))
            box.append(b)
        return box

    def _search(self, toolbar, capture=None):
        button = Gtk.ToggleButton(icon_name="edit-find-symbolic",
                                  tooltip_text="Search Meetings (Ctrl+F)")
        bar = Gtk.SearchBar()
        entry = Gtk.SearchEntry(placeholder_text="Search titles, people, places and notes",
                                hexpand=True)
        bar.set_child(Adw.Clamp(maximum_size=520, child=entry))
        bar.connect_entry(entry)
        bar.bind_property("search-mode-enabled", button, "active",
                          GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        bar.connect("notify::search-mode-enabled", self._on_search_mode)
        entry.connect("search-changed", self._on_search_changed)
        if capture is not None:
            bar.set_key_capture_widget(capture)
        self._search_bars.append((bar, entry))
        button.bar = bar
        return button

    def _banners_for(self, toolbar):
        failures = Adw.Banner(revealed=False, button_label="Show in Files")
        failures.connect("button-clicked", lambda *_: self._show_failure())
        platforms = Adw.Banner(revealed=False, button_label="Refresh")
        platforms.connect("button-clicked", lambda *_: self.session.refresh())
        toolbar.add_top_bar(failures)
        toolbar.add_top_bar(platforms)
        self._banners.append((failures, platforms))

    def _build_workspace(self):
        self._search_bars = []
        self.split = Adw.OverlaySplitView(min_sidebar_width=210, max_sidebar_width=290,
                                          sidebar_width_fraction=0.2)
        # Sidebar
        stv = Adw.ToolbarView()
        shb = Adw.HeaderBar()
        self.sidebar_title = Adw.WindowTitle(title=APP_NAME)
        shb.set_title_widget(self.sidebar_title)
        shb.pack_start(Gtk.Button(icon_name="list-add-symbolic", action_name="win.new-meeting",
                                  tooltip_text="New Meeting (Ctrl+N)"))
        shb.pack_end(self._menu_button())
        stv.add_top_bar(shb)
        self.sidebar = Sidebar()
        self.sidebar.connect("item-chosen", lambda _s, item: self._on_sidebar(item))
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.set_child(self.sidebar)
        stv.set_content(sw)
        self.split.set_sidebar(stv)

        # List: meeting list | meeting pane
        self.inner = Adw.NavigationSplitView(min_sidebar_width=300, max_sidebar_width=420,
                                             sidebar_width_fraction=0.38)
        ltv = Adw.ToolbarView()
        lhb = Adw.HeaderBar()
        self.list_title = Adw.WindowTitle(title="Upcoming")
        lhb.set_title_widget(self.list_title)
        lhb.pack_start(self._sidebar_toggle())
        self.list_new = Gtk.Button(icon_name="list-add-symbolic", action_name="win.new-meeting",
                                   tooltip_text="New Meeting (Ctrl+N)", visible=False)
        lhb.pack_start(self.list_new)
        self.meeting_list = MeetingList()
        search = self._search(ltv, self.meeting_list)
        lhb.pack_end(search)
        lhb.pack_end(self._view_toggle())
        ltv.add_top_bar(lhb)
        ltv.add_top_bar(search.bar)
        self._banners_for(ltv)
        self.meeting_list.connect("meeting-selected", lambda _l, mid: self._on_list_selected(mid))
        self.meeting_list.connect("meeting-activated", lambda _l, mid: self.edit_meeting(mid))
        self.meeting_list.connect("context-menu", lambda _l, mid, x, y:
                                  self._context_menu(self.meeting_list, mid, x, y))
        self.list_stack = Gtk.Stack()
        lsw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        lsw.set_child(self.meeting_list)
        self.list_stack.add_named(lsw, "list")
        self.list_empty = Adw.StatusPage(icon_name="x-office-calendar-symbolic")
        self.list_empty.add_css_class("compact")
        self.empty_button = Gtk.Button(label="New Meeting", action_name="win.new-meeting",
                                       halign=Gtk.Align.CENTER)
        self.empty_button.add_css_class("pill")
        self.list_empty.set_child(self.empty_button)
        self.list_stack.add_named(self.list_empty, "empty")
        ltv.set_content(self.list_stack)
        self.inner.set_sidebar(Adw.NavigationPage(title="Meetings", child=ltv, tag="list"))

        ptv = Adw.ToolbarView()
        phb = Adw.HeaderBar(show_title=False)
        self.more_button = Gtk.MenuButton(icon_name="view-more-symbolic", tooltip_text="More")
        phb.pack_end(self.more_button)
        export = Gtk.MenuButton(icon_name="send-to-symbolic", tooltip_text="Export Notes",
                                menu_model=actions.export_menu())
        phb.pack_end(export)
        phb.pack_end(Gtk.Button(icon_name="mail-attachment-symbolic",
                                action_name="win.add-attachments",
                                tooltip_text="Add Attachments (Ctrl+Shift+A), or drop files on the "
                                             "meeting"))
        phb.pack_end(Gtk.Button(icon_name="document-edit-symbolic", action_name="win.edit-meeting",
                                tooltip_text="Edit Meeting (Ctrl+E)"))
        ptv.add_top_bar(phb)
        self.pane = MeetingPane(self)
        ptv.set_content(self.pane)
        self.more_button.set_menu_model(actions.more_menu(self.session))
        self.inner.set_content(Adw.NavigationPage(title="Meeting", child=ptv, tag="meeting"))

        # Calendar
        ctv = Adw.ToolbarView()
        chb = Adw.HeaderBar()
        self.month_title = Adw.WindowTitle(title="")
        chb.set_title_widget(self.month_title)
        chb.pack_start(self._sidebar_toggle())
        nav = hbox(0, "linked")
        nav.append(Gtk.Button(icon_name="go-previous-symbolic", action_name="win.previous-month",
                              tooltip_text="Previous Month (Alt+\u2190)"))
        nav.append(Gtk.Button(label="Today", action_name="win.today",
                              tooltip_text="This Month (Ctrl+T)"))
        nav.append(Gtk.Button(icon_name="go-next-symbolic", action_name="win.next-month",
                              tooltip_text="Next Month (Alt+\u2192)"))
        chb.pack_start(nav)
        self.month = MonthView(self.session)
        search = self._search(ctv, self.month)
        chb.pack_end(search)
        chb.pack_end(self._view_toggle())
        ctv.add_top_bar(chb)
        ctv.add_top_bar(search.bar)
        self._banners_for(ctv)
        ctv.set_content(self.month)
        self.month.connect("meeting-clicked", lambda _v, mid: self.session.show_in_list(mid))
        self.month.connect("context-menu", lambda _v, mid, w, x, y: self._context_menu(w, mid, x, y,
                                                                                      select=True))
        self.month.connect("day-activated",
                           lambda _v, o: self.new_meeting(date.fromordinal(o)))
        self.month.connect("meeting-dropped",
                           lambda _v, mid, o: self.session.move_meeting(mid, date.fromordinal(o)))

        # Not homogeneous: the hidden view must not set the window's minimum width.
        self.views = Adw.ViewStack(hhomogeneous=False, vhomogeneous=False)
        self.views.add_named(self.inner, "list")
        self.views.add_named(ctv, "calendar")
        self.split.set_content(self.views)
        self.main.add_named(self.split, "workspace")

    def _install_breakpoints(self):
        medium = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 860sp"))
        medium.add_setter(self.split, "collapsed", True)
        medium.add_setter(self.list_new, "visible", True)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 560sp"))
        narrow.add_setter(self.split, "collapsed", True)
        narrow.add_setter(self.inner, "collapsed", True)
        narrow.add_setter(self.list_new, "visible", True)
        self.add_breakpoint(medium)
        self.add_breakpoint(narrow)

    # ================================================================ session events

    def _on_session_event(self, event, payload):
        if event == "changed":
            if payload is None:
                self._pending_ids = None
            elif self._pending_ids is not None:
                self._pending_ids |= payload
            self._queue_refresh()
        elif event == "alert":
            alert(self, *payload)
        elif event == "toast":
            self._toast(payload)
        elif event == "scroll-to":
            self._after_refresh.append(lambda: self.meeting_list.scroll_to(payload))
            self._queue_refresh()
        elif event == "focus-note":
            mid, nid = payload
            self._after_refresh.append(lambda: self.pane.notes.request_focus(nid)
                                       if self.session.selected_id == mid else None)
            self._queue_refresh()

    def _queue_refresh(self):
        if self._refresh_source is None:
            self._refresh_source = GLib.idle_add(self._refresh_idle)

    def _refresh_idle(self):
        self._refresh_source = None
        self._refresh_now()
        return False

    def _refresh_now(self):
        ids, self._pending_ids = self._pending_ids, set()
        s = self.session
        self.set_title(f"{s.window_title} \u2014 {APP_NAME}" if s.workspace else APP_NAME)
        if s.workspace is None:
            self._update_welcome()
            self.main.set_visible_child_name("welcome")
            self.update_actions()
            return
        self.main.set_visible_child_name("workspace")
        full = ids is None
        if full:
            self.sidebar_title.set_subtitle(s.window_title)
            self.sidebar.update(s)
            self._update_banners()
            self._sync_search()
            if self.views.get_visible_child_name() != s.view_mode:
                self.views.set_visible_child_name(s.view_mode)
        if s.view_mode == "list":
            self.meeting_list.update(s, ids)
            n = sum(len(items) for _b, items in s.list_sections())
            self.list_title.set_title(s.list_title)
            self.list_title.set_subtitle(plural(n, "meeting"))
            if self.meeting_list.is_empty:
                self._update_empty_list()
                self.list_stack.set_visible_child_name("empty")
            else:
                self.list_stack.set_visible_child_name("list")
            if full or ids is None or s.selected_id in (ids or ()):
                self.pane.update(s)
        else:
            self.month.update(s)
            self.month_title.set_title(s.fmt.month_title(s.displayed_month))
            note = ""
            if s.is_searching:
                note = f"Matching \u201c{s.search_text.strip()}\u201d"
            elif s.selected_person_key and s.people.person(s.selected_person_key):
                note = f"Meetings with {s.people.person(s.selected_person_key).name}"
            self.month_title.set_subtitle(note)
        self.update_actions()
        todo, self._after_refresh = self._after_refresh, []
        for fn in todo:
            fn()

    def update_actions(self):
        actions.update(self)

    def _update_empty_list(self):
        s = self.session
        if s.is_searching:
            self.list_empty.set_icon_name("edit-find-symbolic")
            self.list_empty.set_title("No Results")
            self.list_empty.set_description("No meeting matches your search.")
            self.empty_button.set_visible(False)
        else:
            self.list_empty.set_icon_name("x-office-calendar-symbolic")
            self.list_empty.set_title("No Meetings")
            upcoming = s.date_filter in (None,) or s.date_filter.value in ("today", "upcoming")
            self.list_empty.set_description("Nothing is scheduled. Add a meeting to get started."
                                            if upcoming else "There are no meetings here yet.")
            self.empty_button.set_visible(True)

    def _update_banners(self):
        s = self.session
        failure_text = ""
        if s.failures:
            first, n = s.failures[0], len(s.failures)
            failure_text = (f"{first.relative_path} could not be read: {first.message}" if n == 1
                            else f"{n} meeting files could not be read, starting with "
                                 f"{first.relative_path}: {first.message}")
        platform_text = (f"platforms.yml could not be read, so no platform instructions are "
                         f"shown: {s.instructions_error}" if s.instructions_error else "")
        for failures, platforms in self._banners:
            failures.set_title(GLib.markup_escape_text(failure_text))
            failures.set_revealed(bool(failure_text))
            platforms.set_title(GLib.markup_escape_text(platform_text))
            platforms.set_revealed(bool(platform_text))

    def _toast(self, t):
        toast = Adw.Toast(title=GLib.markup_escape_text(t.text), timeout=5)
        state = {"clicked": False}
        if t.button:
            toast.set_button_label(t.button)

            def clicked(*_):
                state["clicked"] = True
                if t.on_button:
                    t.on_button()
            toast.connect("button-clicked", clicked)

        def dismissed(*_):
            if not state["clicked"] and t.on_dismissed:
                t.on_dismissed()
        toast.connect("dismissed", dismissed)
        self.toasts.add_toast(toast)

    def _on_clock_format(self, settings, _key):
        self.session.fmt.clock24 = settings.get_string("clock-format") != "12h"
        self.session.bump()

    def _tick(self):
        self.session.check_day()
        return True

    # ================================================================ search

    def _sync_search(self):
        text = self.session.search_text
        self._search_sync = True
        for bar, entry in self._search_bars:
            if entry.get_text() != text:
                entry.set_text(text)
            if text and not bar.get_search_mode():
                bar.set_search_mode(True)
        self._search_sync = False

    def _on_search_changed(self, entry):
        if not self._search_sync:
            self.session.set_search(entry.get_text())

    def _on_search_mode(self, bar, _p):
        if not bar.get_search_mode() and not self._search_sync and self.session.search_text:
            self.session.set_search("")

    def focus_search(self):
        index = 0 if self.session.view_mode == "list" else 1
        bar, entry = self._search_bars[index]
        bar.set_search_mode(True)
        entry.grab_focus()

    # ================================================================ navigation

    def _on_sidebar(self, item):
        self.session.select_sidebar(item)
        if self.split.get_collapsed():
            self.split.set_show_sidebar(False)

    def _on_list_selected(self, mid):
        self.session.select(mid)
        self.inner.set_show_content(True)

    def _context_menu(self, widget, mid, x, y, select=True):
        if select and mid != self.session.selected_id:
            if self.session.view_mode == "calendar":
                self.session.select(mid)
                self._refresh_now()
            else:
                self.session.select(mid)
        popup_menu(widget, actions.meeting_menu(self.session), x, y)

    # ================================================================ workspace

    def open_last_workspace(self):
        last = self.config.get("last_workspace")
        if self.config.flag("reopen_last") and last and os.path.isdir(last):
            self.open_path(last)

    def choose_workspace(self):
        dialog = Gtk.FileDialog(title="Open Workspace", accept_label="Open", modal=True)
        last = self.config.get("last_workspace")
        if last and os.path.isdir(os.path.dirname(last)):
            dialog.set_initial_folder(Gio.File.new_for_path(os.path.dirname(last)))

        def done(d, result):
            try:
                folder = d.select_folder_finish(result)
            except GLib.Error:
                return
            if folder is not None and folder.get_path():
                self.open_path(folder.get_path())
        dialog.select_folder(self, None, done)

    def open_path(self, path, confirmed=False):
        root = os.path.abspath(path)
        if not os.path.isdir(root):
            self.config.remove_recent(root)
            self._refresh_menus()
            self._update_welcome()
            alert(self, "Folder Not Found", f"{root} no longer exists.")
            return
        if not confirmed and not Workspace.looks_like_workspace(root):
            confirm(self, "Start a Meetings Workspace Here?",
                    f"\u201c{os.path.basename(root)}\u201d has no meetings folder yet. "
                    f"{APP_NAME} will create one, and keep each meeting in it as a small text "
                    "file.", "Create", lambda: self.open_path(root, confirmed=True))
            return
        try:
            self.session.open(root)
        except OSError as e:
            alert(self, "Couldn\u2019t Open Workspace", str(e))
            return
        self._refresh_menus()

    # ================================================================ meetings

    def new_meeting(self, day=None):
        if self.session.workspace is None:
            return
        draft = self.session.new_meeting_draft(day)
        MeetingEditor(self.session, draft, None).present(self)

    def edit_meeting(self, mid=None):
        mid = mid or self.session.selected_id
        draft = self.session.edit_draft(mid)
        if draft is not None:
            MeetingEditor(self.session, draft, mid).present(self)

    def _save_dialog(self, title, name, on_path):
        dialog = Gtk.FileDialog(title=title, initial_name=name, accept_label="Export", modal=True)
        downloads = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS)
        if downloads and os.path.isdir(downloads):
            dialog.set_initial_folder(Gio.File.new_for_path(downloads))

        def done(d, result):
            try:
                f = d.save_finish(result)
            except GLib.Error:
                return
            if f is not None and f.get_path():
                on_path(f.get_path())
        dialog.save(self, None, done)

    def _choose_attachments(self):
        m = self.session.selected
        if m is None:
            return
        dialog = Gtk.FileDialog(title=f"Attach Files to \u201c{m.title}\u201d", accept_label="Attach",
                                modal=True)
        mid = m.id

        def done(d, result):
            try:
                files = d.open_multiple_finish(result)
            except GLib.Error:
                return
            paths = [files.get_item(i).get_path() for i in range(files.get_n_items())]
            self.session.add_attachments(mid, [p for p in paths if p])
        dialog.open_multiple(self, None, done)

    def attachment_op(self, op, rel):
        s = self.session
        m = s.selected
        if m is None:
            return
        a = next((x for x in s.attachments.get(m.id, []) if x.relative_path == rel), None)
        if a is None:
            return
        path = s.attachment_path(a)
        if op == "preview":
            preview_file(self, path)
        elif op == "open":
            open_file(self, path)
        elif op == "open-with":
            open_file(self, path, ask=True)
        elif op == "show":
            show_in_files(self, path)
        elif op == "trash":
            s.remove_attachment(m.id, a)

    def _show_failure(self):
        s = self.session
        if s.failures and s.workspace:
            show_in_files(self, s.workspace.path(s.failures[0].relative_path))

    # ================================================================ actions

    def on_action(self, name, arg):
        s = self.session
        m = s.selected
        if name == "new-meeting":
            self.new_meeting()
        elif name == "edit-meeting":
            self.edit_meeting()
        elif name == "duplicate-meeting":
            s.duplicate_meeting()
        elif name == "delete-meeting":
            s.delete_meeting()
        elif name == "open-location" and m is not None:
            target = s.location_target(m)
            if target and target[0] == "place":
                open_place(self, target[1])
            elif target:
                open_uri(self, target[1])
        elif name == "copy-location" and m is not None and m.location.strip():
            set_clipboard(self, m.location.strip())
            self._toast(_simple_toast("Link copied" if m.location_kind.is_link
                                      else "Location copied"))
        elif name == "add-attachments":
            self._choose_attachments()
        elif name == "export-word" and m is not None:
            mid = m.id
            self._save_dialog("Export Notes as a Word Document", s.export_name(mid, "docx"),
                              lambda p: s.export_docx(mid, p))
        elif name == "export-markdown" and m is not None:
            mid = m.id
            self._save_dialog("Export Notes as Markdown", s.export_name(mid, "md"),
                              lambda p: s.export_markdown(mid, p))
        elif name == "copy-notes" and m is not None:
            set_clipboard(self, s.plain_text(m.id))
            self._toast(_simple_toast("Notes copied as plain text"))
        elif name == "show-meeting-file" and m is not None and m.relative_path:
            s.flush_saves()
            show_in_files(self, s.workspace.path(m.relative_path))
        elif name == "new-note":
            if s.view_mode != "list":
                s.set_view_mode("list")
            self.inner.set_show_content(True)
            s.new_note()
        elif name == "note-kind":
            f = s.focused_note
            if f:
                s.set_note_kind(f[0].id, f[1].id, actions.note_kind_from(arg))
        elif name in ("move-note-up", "move-note-down"):
            f = s.focused_note
            if f:
                s.move_note(f[0].id, f[1].id, -1 if name == "move-note-up" else 1)
        elif name == "note-op" and m is not None:
            op, _, nid = arg.partition("|")
            if op in ("note", "action", "decision"):
                s.set_note_kind(m.id, nid, NoteKind(op))
            elif op in ("up", "down"):
                s.move_note(m.id, nid, -1 if op == "up" else 1)
            elif op == "delete":
                s.delete_note(m.id, nid, offer_undo=True)
        elif name == "attachment-op":
            op, _, rel = arg.partition("|")
            self.attachment_op(op, rel)
        elif name == "view-mode":
            s.set_view_mode(arg)
        elif name == "previous-month":
            s.show_previous_month()
        elif name == "next-month":
            s.show_next_month()
        elif name == "today":
            s.show_today()
        elif name == "search":
            self.focus_search()
        elif name == "toggle-sidebar":
            self.split.set_show_sidebar(not self.split.get_show_sidebar())
        elif name == "refresh":
            s.refresh()
            self._toast(_simple_toast("Refreshed from disk"))
        elif name == "open-workspace":
            self.choose_workspace()
        elif name == "open-recent":
            self.open_path(arg)
        elif name == "clear-recent":
            self.config.clear_recent()
            self._refresh_menus()
            self._update_welcome()
        elif name == "show-workspace" and s.workspace:
            open_file(self, s.workspace.root)
        elif name == "close-workspace":
            s.close_workspace()
        elif name == "preferences":
            Preferences(self).present(self)
        elif name == "about":
            self._about()
        elif name == "undo":
            s.undo()
        elif name == "redo":
            s.redo()
        elif name == "select-person":
            s.select_person(arg)
            if self.split.get_collapsed():
                self.inner.set_show_content(False)
        elif name == "rename-person":
            p = s.people.person(arg)
            if p is not None:
                rename_person(self, s, p)

    def _about(self):
        about = Adw.AboutDialog(application_name=APP_NAME, application_icon=self.icon_name,
                                comments="Keep a record of your meetings, their people and "
                                         "places, and the notes, decisions and action items that "
                                         "come out of them.",
                                website="https://github.com/qdvc-apps/qdvc-meetings")
        about.present(self)

    # ================================================================ window life

    def _on_active_changed(self, *_):
        s = self.session
        if self.is_active():
            now = _time.monotonic()
            if s.workspace and now - self._last_active_refresh > ACTIVE_REFRESH_GAP:
                self._last_active_refresh = now
                s.refresh()
        else:
            s.flush_saves()

    def _on_close_request(self, *_):
        s = self.session
        s.flush_saves()
        s.commit_pending_trash()
        if not self.is_maximized():
            w, h = self.get_default_size()
            self.config.data["window_width"], self.config.data["window_height"] = w, h
        self.config.set("window_maximized", self.is_maximized())
        return False


def _simple_toast(text):
    from ..session import Toast
    return Toast(text)
