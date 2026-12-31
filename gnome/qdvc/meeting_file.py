"""Reading and writing meeting files and ``platforms.yml``
(FILE_FORMAT.md §3–4; the macOS edition's ``MeetingFile.swift``).

Both editions write the same bytes: keys in a fixed order, then unknown keys
as read; times single-quoted; strings plain where that reads back as the same
string, single-quoted where it would not, literal blocks for several lines.
The macOS edition uses Yams (libyaml); PyYAML's emitter is a port of
libyaml's, so the scalar analysis and layout agree. Every scalar is read as
the text written, so a bare ``14:00`` is the time 14:00, not 840.
"""

from __future__ import annotations

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from . import dates as D
from .models import (ConferencePlatform, ExtraField, Meeting, Note, NoteKind,
                     PlatformInstructions)
from .people import merge

STR = "tag:yaml.org,2002:str"
MEETING_KEYS = ["title", "date", "time", "end_time", "location", "people", "description",
                "notes"]
NOTE_KEYS = ["text", "kind", "assignees"]
_RESOLVER = yaml.resolver.Resolver()


class MeetingFileError(Exception):
    """A meeting file that cannot be read; the message is shown to the user."""


# ------------------------------------------------------------------ reading

def _pairs(text: str):
    """The top-level mapping as (key, value-node) pairs in file order."""
    try:
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as e:
        first = str(e).strip().split("\n")[0]
        raise MeetingFileError(f"The file is not valid YAML ({first}).") from None
    if root is None or _is_null(root):
        return []
    if not isinstance(root, MappingNode):
        raise MeetingFileError("The file does not hold a YAML mapping.")
    return [(k.value if isinstance(k, ScalarNode) else "", v) for k, v in root.value]


def _is_null(node) -> bool:
    return (isinstance(node, ScalarNode) and node.style is None
            and node.value in ("", "~", "null", "Null", "NULL"))


def _string(node) -> str | None:
    """A scalar's text, or None for null and non-scalars."""
    if not isinstance(node, ScalarNode) or _is_null(node):
        return None
    return node.value


def _sequence(node) -> list:
    if isinstance(node, SequenceNode):
        return list(node.value)
    if node is None or _is_null(node):
        return []
    return [node]


def _strings(node) -> list[str]:
    return [s for s in (_string(n) for n in _sequence(node)) if s is not None]


def one_line(s: str) -> str:
    return " ".join(s.splitlines()).strip(" \t")


def parse(text: str, relative_path: str | None = None, id: str | None = None) -> Meeting:
    values, extras = {}, []
    for k, v in _pairs(text):
        if k in MEETING_KEYS:
            values.setdefault(k, v)
        else:
            extras.append(ExtraField(k, v))
    date_text = _string(values.get("date"))
    if date_text is None:
        raise MeetingFileError("The file has no date.")
    day = D.parse_date(date_text)
    if day is None:
        raise MeetingFileError(f"The date \u201c{date_text}\u201d is not a yyyy-mm-dd date.")
    time_text = _string(values.get("time"))
    if time_text is None:
        raise MeetingFileError("The file has no time.")
    start = D.parse_time(time_text)
    if start is None:
        raise MeetingFileError(f"The time \u201c{time_text}\u201d is not an HH:MM time.")
    end = None
    end_text = _string(values.get("end_time"))
    if end_text is not None:
        end = D.parse_time(end_text)
        if end is None:
            raise MeetingFileError(f"The end time \u201c{end_text}\u201d is not an HH:MM time.")
    title = one_line(_string(values.get("title")) or "") or "Untitled Meeting"
    notes = [n for n in (_parse_note(x) for x in _sequence(values.get("notes"))) if n]
    m = Meeting(title=title, date=day, time=start, end_time=end,
                location=one_line(_string(values.get("location")) or ""),
                people=merge(_strings(values.get("people"))),
                details=_string(values.get("description")) or "",
                notes=notes, extras=extras, relative_path=relative_path)
    if id:
        m.id = id
    return m


def _parse_note(node) -> Note | None:
    text = _string(node)
    if text is not None:
        return Note(text=text)
    if not isinstance(node, MappingNode):
        return None
    values, extras = {}, []
    for k, v in node.value:
        name = k.value if isinstance(k, ScalarNode) else ""
        if name in NOTE_KEYS:
            values.setdefault(name, v)
        else:
            extras.append(ExtraField(name, v))
    kind = _string(values.get("kind"))
    return Note(text=_string(values.get("text")) or "",
                kind=NoteKind.from_file(kind) if kind is not None else NoteKind.NOTE,
                assignees=merge(_strings(values.get("assignees"))), extras=extras)


# ------------------------------------------------------------------ writing

def _plain(s: str) -> ScalarNode:
    """A plain scalar, tagged as a reader would resolve it, so the emitter
    writes it plain (as Yams does for an implicit tag)."""
    return ScalarNode(_RESOLVER.resolve(ScalarNode, s, (True, False)), s, style=None)


def _key(k: str) -> ScalarNode:
    return _plain(k)


def needs_quotes(s: str) -> bool:
    if not s or s != s.strip(" \t"):
        return True
    if s.lower() in ("y", "n", "yes", "no", "true", "false", "on", "off", "null", "~"):
        return True
    if s[0] in "0123456789+-.:?!&*#|>'\"%@`,[]{}=":
        return True
    return ": " in s or " #" in s or s.endswith(":")


def _str(s: str) -> ScalarNode:
    if "\n" in s:
        return ScalarNode(STR, s, style="|")
    return ScalarNode(STR, s, style="'") if needs_quotes(s) else _plain(s)


def trim_trailing(s: str) -> str:
    return s.rstrip(" \t\r\n\u2028\u2029\x85\x0b\x0c")


def _block(node):
    """Unknown keys come back in block style (as the macOS edition writes them)."""
    if isinstance(node, (MappingNode, SequenceNode)):
        node.flow_style = False
        for item in node.value:
            if isinstance(item, tuple):
                _block(item[0])
                _block(item[1])
            else:
                _block(item)
    return node


def _seq(items) -> SequenceNode:
    return SequenceNode("tag:yaml.org,2002:seq", list(items), flow_style=False)


def _map(pairs) -> MappingNode:
    return MappingNode("tag:yaml.org,2002:map", list(pairs), flow_style=False)


def _emit(node) -> str:
    return yaml.serialize(node, Dumper=yaml.SafeDumper, allow_unicode=True, width=10 ** 9,
                          indent=2, line_break="\n")


def render(m: Meeting) -> str:
    """The file's text: ``title``, ``date``, ``time``, ``end_time``,
    ``location``, ``people``, ``description``, ``notes``, then any unknown
    keys as read. Empty optional keys and blank notes are left out."""
    pairs = [(_key("title"), _str(one_line(m.title))),
             (_key("date"), _plain(D.iso(m.date))),
             (_key("time"), ScalarNode(STR, D.time_text(m.time), style="'"))]
    if m.end_time is not None:
        pairs.append((_key("end_time"), ScalarNode(STR, D.time_text(m.end_time), style="'")))
    location = one_line(m.location)
    if location:
        pairs.append((_key("location"), _str(location)))
    people = merge(m.people)
    if people:
        pairs.append((_key("people"), _seq(_str(p) for p in people)))
    details = trim_trailing(m.details)
    if details.strip():
        pairs.append((_key("description"), _str(details)))
    notes = [_render_note(n) for n in m.notes if not n.is_blank]
    if notes:
        pairs.append((_key("notes"), _seq(notes)))
    for extra in m.extras:
        pairs.append((_key(extra.key), _block(extra.value)))
    return _emit(_map(pairs))


def _render_note(n: Note) -> MappingNode:
    pairs = [(_key("text"), _str(trim_trailing(n.text)))]
    if n.kind is not NoteKind.NOTE:
        pairs.append((_key("kind"), _str(n.kind.value)))
    assignees = merge(n.assignees)
    if assignees:
        pairs.append((_key("assignees"), _seq(_str(a) for a in assignees)))
    for extra in n.extras:
        pairs.append((_key(extra.key), _block(extra.value)))
    return _map(pairs)


# ------------------------------------------------------------------ platforms.yml

def parse_platforms(text: str) -> PlatformInstructions:
    result = PlatformInstructions()
    for k, v in _pairs(text):
        try:
            platform = ConferencePlatform(k)
        except ValueError:
            result.extras.append(ExtraField(k, v))
            continue
        s = _string(v)
        result.set(platform, trim_trailing(s) if s is not None else "")
    return result


def render_platforms(p: PlatformInstructions) -> str:
    pairs = []
    for platform in ConferencePlatform:
        text = trim_trailing(p.get(platform).strip(" \t"))
        if text:
            pairs.append((_key(platform.value), _str(text)))
    for extra in p.extras:
        pairs.append((_key(extra.key), _block(extra.value)))
    return _emit(_map(pairs)) if pairs else "{}\n"
