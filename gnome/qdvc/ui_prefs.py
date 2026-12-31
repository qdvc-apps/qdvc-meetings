"""Pure, toolkit-independent UI helpers shared by the front-end: the
shortcuts table, the sidebar's date filters, icons and labels for location
and note kinds, and a few phrases (spec §1, §10)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .models import LocationKind, NoteKind


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


class DateFilter(Enum):
    TODAY = "today"
    UPCOMING = "upcoming"
    PAST = "past"
    ALL = "all"

    @property
    def title(self) -> str:
        return {DateFilter.TODAY: "Today", DateFilter.UPCOMING: "Upcoming",
                DateFilter.PAST: "Past", DateFilter.ALL: "All Meetings"}[self]

    @property
    def icon(self) -> str:
        return {DateFilter.TODAY: "meetings-today-symbolic",
                DateFilter.UPCOMING: "appointment-soon-symbolic",
                DateFilter.PAST: "document-open-recent-symbolic",
                DateFilter.ALL: "meetings-all-symbolic"}[self]

    @property
    def ascending(self) -> bool:
        """Today and Upcoming read soonest first; Past and All latest first."""
        return self in (DateFilter.TODAY, DateFilter.UPCOMING)

    def includes(self, day, today) -> bool:
        if self is DateFilter.TODAY:
            return day == today
        if self is DateFilter.UPCOMING:
            return day >= today
        if self is DateFilter.PAST:
            return day < today
        return True


LOCATION_ICONS = {
    LocationKind.NONE: "mark-location-symbolic",
    LocationKind.TEXT: "mark-location-symbolic",
    LocationKind.LINK: "insert-link-symbolic",
    LocationKind.GOOGLE_MAPS: "meetings-map-symbolic",
    LocationKind.TEAMS: "camera-web-symbolic",
    LocationKind.ZOOM: "camera-web-symbolic",
}

#: The location row's button, and the Meeting menu's command (Ctrl+J).
LOCATION_ACTIONS = {
    LocationKind.TEAMS: "Join",
    LocationKind.ZOOM: "Join",
    LocationKind.GOOGLE_MAPS: "Open Map",
    LocationKind.TEXT: "Show in Maps",
    LocationKind.LINK: "Open Link",
}

#: The kind as a phrase, beside the location field in the editor.
LOCATION_DETECTED = {
    LocationKind.NONE: "No location",
    LocationKind.TEXT: "Place",
    LocationKind.LINK: "Web link",
    LocationKind.GOOGLE_MAPS: "Google Maps link",
    LocationKind.TEAMS: "Microsoft Teams link",
    LocationKind.ZOOM: "Zoom link",
}

NOTE_ICONS = {
    NoteKind.NOTE: "meetings-note-symbolic",
    NoteKind.ACTION: "meetings-action-symbolic",
    NoteKind.DECISION: "meetings-decision-symbolic",
}

NOTE_PLACEHOLDERS = {NoteKind.NOTE: "Note", NoteKind.ACTION: "Action item",
                     NoteKind.DECISION: "Decision"}

#: New meetings last … (Preferences); 0 = no end time.
DURATIONS = [(0, "No end time"), (15, "15 minutes"), (30, "30 minutes"), (45, "45 minutes"),
             (60, "1 hour"), (90, "90 minutes"), (120, "2 hours")]

WEEK_START_TITLES = [("auto", "Automatic"), ("monday", "Monday"), ("sunday", "Sunday"),
                     ("saturday", "Saturday")]


def notes_summary(m) -> str:
    parts = [plural(m.note_count, "note")]
    if m.action_item_count:
        parts.append(plural(m.action_item_count, "action item"))
    if m.decision_count:
        parts.append(plural(m.decision_count, "decision"))
    return ", ".join(parts)


# ------------------------------------------------------------------ shortcuts

@dataclass(frozen=True)
class Shortcut:
    title: str
    #: GTK accelerator strings; the first is the one shown.
    accels: tuple[str, ...]
    #: The ``win.``/``app.`` action (detailed name allowed) it triggers, or
    #: None for keys a widget handles itself (documented only).
    action: str | None = None
    #: Registered on the window in the bubble phase instead of as an
    #: application accelerator, so a focused text field gets the key first
    #: (Ctrl+Z undoes typing there).
    local: bool = False


SHORTCUTS: list[tuple[str, list[Shortcut]]] = [
    ("Meetings", [
        Shortcut("New meeting", ("<Control>n",), "win.new-meeting"),
        Shortcut("Edit meeting", ("<Control>e",), "win.edit-meeting"),
        Shortcut("Duplicate meeting a week later", ("<Control>d",), "win.duplicate-meeting"),
        Shortcut("Delete meeting (in the list or calendar)", ("Delete",)),
        Shortcut("Join, open map or show in Maps", ("<Control>j",), "win.open-location"),
        Shortcut("Add attachments", ("<Control><Shift>a",), "win.add-attachments"),
        Shortcut("Export notes as a Word document", ("<Control><Shift>s",), "win.export-word"),
        Shortcut("Copy notes as plain text", ("<Control><Shift>c",), "win.copy-notes"),
    ]),
    ("Notes", [
        Shortcut("New note", ("<Control><Shift>n",), "win.new-note"),
        Shortcut("Make it a note", ("<Control>0",), "win.note-kind::note"),
        Shortcut("Make it an action item", ("<Control>1",), "win.note-kind::action"),
        Shortcut("Make it a decision", ("<Control>2",), "win.note-kind::decision"),
        Shortcut("Move note up", ("<Alt>Up",), "win.move-note-up"),
        Shortcut("Move note down", ("<Alt>Down",), "win.move-note-down"),
        Shortcut("Start the next note", ("Return",)),
        Shortcut("New line in a note", ("<Shift>Return",)),
        Shortcut("Delete an empty note", ("BackSpace",)),
    ]),
    ("View", [
        Shortcut("List", ("<Alt>1",), "win.view-mode::list"),
        Shortcut("Calendar", ("<Alt>2",), "win.view-mode::calendar"),
        Shortcut("Previous month", ("<Alt>Left", "<Control>bracketleft"), "win.previous-month"),
        Shortcut("Next month", ("<Alt>Right", "<Control>bracketright"), "win.next-month"),
        Shortcut("This month", ("<Control>t",), "win.today"),
        Shortcut("Search", ("<Control>f",), "win.search"),
        Shortcut("Show or hide the sidebar", ("F9",), "win.toggle-sidebar"),
        Shortcut("Refresh from disk", ("<Control>r", "F5"), "win.refresh"),
    ]),
    ("Editing", [
        Shortcut("Undo", ("<Control>z",), "win.undo", local=True),
        Shortcut("Redo", ("<Control><Shift>z",), "win.redo", local=True),
    ]),
    ("General", [
        Shortcut("Open workspace", ("<Control>o",), "win.open-workspace"),
        Shortcut("Close workspace", ("<Control><Shift>w",), "win.close-workspace"),
        Shortcut("Preferences", ("<Control>comma",), "win.preferences"),
        Shortcut("Keyboard shortcuts", ("<Control>question",), "win.show-help-overlay"),
        Shortcut("Close window", ("<Control>w",), "window.close"),
        Shortcut("Quit", ("<Control>q",), "app.quit"),
    ]),
]


def accelerators(local: bool = False) -> dict[str, list[str]]:
    """Action → accelerators, for the application (or, with ``local``, for
    the window's bubble-phase shortcut controller)."""
    out: dict[str, list[str]] = {}
    for _section, items in SHORTCUTS:
        for s in items:
            if s.action and s.local == local:
                out.setdefault(s.action, []).extend(s.accels)
    return out
