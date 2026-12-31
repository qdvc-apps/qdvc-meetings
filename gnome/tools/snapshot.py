#!/usr/bin/env python3
"""Render the app to PNG files without a desktop, for checking the UI.

    xvfb-run -a python3 tools/snapshot.py OUTDIR [--dark] [--width W --height H] [--steps a,b]

Copies the repository's sample-workspace/ to a temporary folder, opens it
with a throwaway config and "today" set to 7 October 2026 (the sample's
middle), runs a short script of interactions and saves a screenshot after
each step (OUTDIR/NN-name.png). Needs GTK 4 and libadwaita; with no display,
run it under ``xvfb-run``. GSK_RENDERER=cairo is set for software rendering.
"""

import argparse
import os
import shutil
import sys
import tempfile
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("GSK_RENDERER", "cairo")
os.environ.setdefault("GTK_A11Y", "none")

parser = argparse.ArgumentParser()
parser.add_argument("outdir")
parser.add_argument("--dark", action="store_true")
parser.add_argument("--width", type=int, default=1360)
parser.add_argument("--height", type=int, default=840)
parser.add_argument("--steps", default="all")
args = parser.parse_args()

tmp = tempfile.mkdtemp(prefix="qdvc-meetings-snap-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(tmp, "config")
workspace = os.path.join(tmp, "Meetings")
shutil.copytree(os.path.join(os.path.dirname(ROOT), "sample-workspace"), workspace)
os.makedirs(args.outdir, exist_ok=True)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from qdvc.gtk4 import gtk4_app  # noqa: E402
from qdvc.ui_prefs import DateFilter  # noqa: E402

TODAY = date(2026, 10, 7)
app = gtk4_app.Application()
app.config.data.update({"window_width": args.width, "window_height": args.height,
                        "window_maximized": False, "reopen_last": False,
                        "recent_workspaces": [workspace, os.path.expanduser("~/Documents/Team meetings")]})
counter = [0]


PENDING = []


def shoot(name):
    PENDING.append(name)


def really_shoot(name):
    win = app.window
    w, h = win.get_width(), win.get_height()
    paintable = Gtk.WidgetPaintable.new(win)
    snap = Gtk.Snapshot()
    paintable.snapshot(snap, w, h)
    node = snap.to_node()
    if node is None:
        print("nothing to render for", name)
        return
    texture = win.get_native().get_renderer().render_texture(node, None)
    counter[0] += 1
    path = os.path.join(args.outdir, f"{counter[0]:02d}-{name}.png")
    texture.save_to_png(path)
    print("saved", path)


STEPS = []
CLEANUP = []
AFTER = {}


def step(fn):
    STEPS.append(fn)
    return fn


def s():
    return app.window.session


def find(title):
    return next(m for m in s().meetings if m.title == title)


@step
def welcome():
    shoot("welcome")


@step
def upcoming():
    app.window.open_path(workspace)
    sess = s()
    sess._today_fn = lambda: TODAY
    sess.today = TODAY
    sess.displayed_month = TODAY.replace(day=1)
    sess.select(find("Design review").id)
    sess.bump()
    shoot("list-upcoming")


@step
def past_with_notes():
    sess = s()
    sess.select_sidebar(("dates", DateFilter.PAST))
    sess.select(find("Supplier call: Ørsted & Co").id)
    shoot("list-past-notes")


@step
def attachments():
    sess = s()
    sess.select(find("Project kick-off").id)
    shoot("list-attachments")


@step
def person():
    s().select_person("Erin Brown")
    shoot("person")


@step
def calendar():
    sess = s()
    sess.select_sidebar(("dates", DateFilter.ALL))
    sess.set_view_mode("calendar")
    shoot("calendar")


@step
def editor():
    sess = s()
    sess.set_view_mode("list")
    sess.select(find("Supplier call: Ørsted & Co").id)
    app.window._refresh_now()
    app.window.edit_meeting()
    shoot("editor")
    CLEANUP.append(lambda: app.window.get_visible_dialog().force_close())


@step
def preferences():
    app.window.on_action("preferences", None)
    shoot("preferences")
    CLEANUP.append(lambda: app.window.get_visible_dialog().force_close())


@step
def search():
    w = app.window
    w.focus_search()
    s().set_search("budget")
    shoot("search")
    CLEANUP.append(lambda: s().set_search(""))


@step
def notes_editing():
    sess = s()
    m = find("Weekly sync")
    sess.select_sidebar(("dates", DateFilter.ALL))
    sess.select(next(x for x in sess.meetings if x.title == "Weekly sync" and x.notes).id)
    sess.add_note(sess.selected_id, kind=__import__("qdvc.models", fromlist=["x"]).NoteKind.ACTION)
    shoot("notes-editing")


@step
def narrow():
    w = app.window
    w.set_default_size(420, 820)
    s().select(find("Design review").id)
    w.inner.set_show_content(True)
    shoot("narrow-meeting")


def run_steps():
    wanted = None if args.steps == "all" else set(args.steps.split(","))
    todo = [f for f in STEPS if wanted is None or f.__name__ in wanted or f.__name__ in
            ("welcome", "upcoming")]

    def next_step():
        if not todo:
            app.quit()
            return False
        fn = todo.pop(0)
        fn()
        GLib.timeout_add(500, take)
        return False

    def take():
        while PENDING:
            really_shoot(PENDING.pop(0))
        after = AFTER.pop(fn_name[0], None) if False else None
        for cb in list(CLEANUP):
            cb()
        CLEANUP.clear()
        GLib.timeout_add(150, next_step)
        return False
    fn_name = [None]
    GLib.timeout_add(700, next_step)


def on_activate(_app):
    if args.dark:
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    run_steps()


app.connect("activate", on_activate)
app.run([sys.argv[0]])
shutil.rmtree(tmp, ignore_errors=True)
