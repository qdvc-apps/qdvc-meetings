"""The domain records: meetings, notes, location kinds, platform
instructions (the macOS edition's ``Models.swift``)."""

from __future__ import annotations

import copy
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import date, time
from enum import Enum
from urllib.parse import urlsplit

from . import dates as D


def new_id() -> str:
    return uuid.uuid4().hex


@dataclass
class ExtraField:
    """A key this version does not know about, kept (as a composed YAML
    node) so that it survives a save."""

    key: str
    value: object

    def __eq__(self, other):
        return (isinstance(other, ExtraField) and self.key == other.key
                and _node_repr(self.value) == _node_repr(other.value))


def _node_repr(node):
    """A comparable form of a composed YAML node (tags and values, not styles)."""
    value = getattr(node, "value", None)
    if isinstance(value, list):
        items = []
        for item in value:
            if isinstance(item, tuple):
                items.append((_node_repr(item[0]), _node_repr(item[1])))
            else:
                items.append(_node_repr(item))
        return (type(node).__name__, items)
    return (getattr(node, "tag", None), value)


class NoteKind(Enum):
    NOTE = "note"
    ACTION = "action"
    DECISION = "decision"

    @property
    def title(self) -> str:
        return {NoteKind.NOTE: "Note", NoteKind.ACTION: "Action Item",
                NoteKind.DECISION: "Decision"}[self]

    @classmethod
    def from_file(cls, value: str) -> "NoteKind":
        """Reads the ``kind`` value, accepting a few spellings people type by hand."""
        v = value.strip().lower().replace("_", " ").replace("-", " ")
        if v in ("action", "action item", "todo", "to do", "task"):
            return cls.ACTION
        if v in ("decision", "decided"):
            return cls.DECISION
        return cls.NOTE


@dataclass
class Note:
    text: str = ""
    kind: NoteKind = NoteKind.NOTE
    #: Kept when the note is not an action item, so switching kinds back and
    #: forth loses nothing, but only shown and exported for action items.
    assignees: list[str] = field(default_factory=list)
    extras: list[ExtraField] = field(default_factory=list)
    #: Identifies the note while the app runs; not stored.
    id: str = field(default_factory=new_id)

    @property
    def is_blank(self) -> bool:
        return not self.text.strip()

    @property
    def active_assignees(self) -> list[str]:
        return list(self.assignees) if self.kind is NoteKind.ACTION else []


class LocationKind(Enum):
    NONE = "none"
    TEXT = "text"
    LINK = "link"            # a link that is not one of the recognised services
    GOOGLE_MAPS = "google-maps"
    TEAMS = "teams"
    ZOOM = "zoom"

    @property
    def conference_platform(self) -> "ConferencePlatform | None":
        return {LocationKind.TEAMS: ConferencePlatform.TEAMS,
                LocationKind.ZOOM: ConferencePlatform.ZOOM}.get(self)

    @property
    def is_link(self) -> bool:
        return self in (LocationKind.LINK, LocationKind.GOOGLE_MAPS, LocationKind.TEAMS,
                        LocationKind.ZOOM)

    @property
    def service_name(self) -> str | None:
        """A short label for lists ("Microsoft Teams"), or None to show the text."""
        return {LocationKind.GOOGLE_MAPS: "Google Maps", LocationKind.TEAMS: "Microsoft Teams",
                LocationKind.ZOOM: "Zoom"}.get(self)

    @classmethod
    def of(cls, location: str) -> "LocationKind":
        """Classifies a location (FILE_FORMAT.md §3.1). Matching is
        case-insensitive, on the URL's scheme and host."""
        text = location.strip()
        if not text:
            return cls.NONE
        if any(c in text for c in " \n\t"):
            return cls.TEXT
        try:
            url = urlsplit(text)
            host = (url.hostname or "").lower()
        except ValueError:
            return cls.TEXT
        scheme = url.scheme.lower()
        if not scheme or not host or not url.netloc:
            return cls.TEXT
        if scheme == "https":
            i = host.find("teams")
            if i >= 0 and "microsoft" in host[i + 5:]:
                return cls.TEAMS
            if "zoom" in host:
                return cls.ZOOM
            path = url.path.lower()
            bare = host[4:] if host.startswith("www.") else host
            if (bare.startswith("maps.google.") or bare == "maps.app.goo.gl"
                    or (bare.startswith("google.") and path.startswith("/maps"))
                    or (bare == "goo.gl" and path.startswith("/maps"))):
                return cls.GOOGLE_MAPS
        if scheme in ("https", "http"):
            return cls.LINK
        return cls.TEXT


class ConferencePlatform(Enum):
    TEAMS = "teams"
    ZOOM = "zoom"

    @property
    def title(self) -> str:
        return {ConferencePlatform.TEAMS: "Microsoft Teams", ConferencePlatform.ZOOM: "Zoom"}[self]


def fold(s: str) -> str:
    """Case- and diacritic-insensitive form of a string."""
    decomposed = unicodedata.normalize("NFKD", s)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


@dataclass
class Meeting:
    title: str
    date: date
    time: time
    end_time: time | None = None
    location: str = ""
    people: list[str] = field(default_factory=list)
    #: The ``description`` key.
    details: str = ""
    notes: list[Note] = field(default_factory=list)
    extras: list[ExtraField] = field(default_factory=list)
    #: The file's path relative to the workspace root, or None before the
    #: meeting is first saved.
    relative_path: str | None = None
    #: Identifies the meeting while the app runs (it survives renames).
    id: str = field(default_factory=new_id)

    def copy(self) -> "Meeting":
        return copy.deepcopy(self)

    @property
    def location_kind(self) -> LocationKind:
        return LocationKind.of(self.location)

    @property
    def sort_key(self) -> int:
        """Minutes since 0001-01-01 00:00, for sorting."""
        return self.date.toordinal() * 1440 + D.minutes(self.time)

    @property
    def written_notes(self) -> list[Note]:
        return [n for n in self.notes if not n.is_blank]

    @property
    def has_notes(self) -> bool:
        return any(not n.is_blank for n in self.notes)

    @property
    def note_count(self) -> int:
        return len(self.written_notes)

    @property
    def action_item_count(self) -> int:
        return sum(1 for n in self.written_notes if n.kind is NoteKind.ACTION)

    @property
    def decision_count(self) -> int:
        return sum(1 for n in self.written_notes if n.kind is NoteKind.DECISION)

    @property
    def everyone(self) -> list[str]:
        """Everyone named in the meeting: its people, then any other assignees."""
        from .people import merge
        names = list(self.people)
        for n in self.notes:
            names.extend(n.active_assignees)
        return merge(names)

    def involves(self, person_key: str) -> bool:
        from .people import key
        return any(key(n) == person_key for n in self.everyone)

    def matches(self, query: str) -> bool:
        """Case- and diacritic-insensitive search over every text field."""
        terms = query.split()
        if not terms:
            return True
        hay = [self.title, self.location, self.details] + list(self.people)
        for n in self.notes:
            hay.append(n.text)
            hay.extend(n.active_assignees)
        joined = fold("\n".join(hay))
        return all(fold(t) in joined for t in terms)

    def duplicated(self, weeks_later: int = 1) -> "Meeting":
        """A copy for Duplicate Meeting: same title, time, location, people and
        description a week later, with no notes and a new identity."""
        return Meeting(title=self.title, date=D.add_days(self.date, 7 * weeks_later),
                       time=self.time, end_time=self.end_time, location=self.location,
                       people=list(self.people), details=self.details, notes=[],
                       extras=copy.deepcopy(self.extras))

    def same_content(self, other: "Meeting") -> bool:
        """Equal apart from note ids (what a file round trip keeps)."""
        def notes(m):
            return [(n.text, n.kind, n.assignees, n.extras) for n in m.notes]
        return (self.title, self.date, self.time, self.end_time, self.location, self.people,
                self.details, notes(self), self.extras) == \
            (other.title, other.date, other.time, other.end_time, other.location, other.people,
             other.details, notes(other), other.extras)


@dataclass
class PlatformInstructions:
    """The short instructions shown as a callout for each platform (``platforms.yml``)."""

    teams: str = ""
    zoom: str = ""
    extras: list[ExtraField] = field(default_factory=list)

    #: The suggested maximum, about two sentences.
    SUGGESTED_LENGTH = 200

    def get(self, platform: ConferencePlatform) -> str:
        return self.teams if platform is ConferencePlatform.TEAMS else self.zoom

    def set(self, platform: ConferencePlatform, text: str) -> None:
        if platform is ConferencePlatform.TEAMS:
            self.teams = text
        else:
            self.zoom = text
