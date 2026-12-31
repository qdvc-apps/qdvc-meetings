"""People's names (plain strings), the people index and suggestions
(the macOS edition's ``People.swift``)."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import date

from .models import fold


def normalize(name: str) -> str:
    """Trims and collapses runs of whitespace to single spaces."""
    return " ".join(name.split())


def key(name: str) -> str:
    """The comparison key: "alice  SMITH" and "Alice Smith" are one person."""
    return normalize(name).lower()


def merge(names) -> list[str]:
    """Normalises, drops empty names and removes later duplicates."""
    seen, out = set(), []
    for name in names:
        n = normalize(name)
        if n and key(n) not in seen:
            seen.add(key(n))
            out.append(n)
    return out


def name_matches(name: str, query: str) -> bool:
    """Whether ``query`` matches the start of the name or of any word in it,
    ignoring case and accents ("smi" and "ali" both match "Alice Smith")."""
    q = fold(normalize(query))
    if not q:
        return True
    n = fold(name)
    if n.startswith(q):
        return True
    return any(w.startswith(q) for w in n.replace("-", " ").split(" ") if w)


def renaming(meeting, old_key: str, new_name: str):
    """The meeting with every mention of ``old_key`` (people and assignees)
    replaced by ``new_name``; None if it does not mention them."""
    replacement = normalize(new_name)
    if not replacement:
        return None

    def swap(names):
        return merge(replacement if key(n) == old_key else n for n in names)

    m = copy.deepcopy(meeting)
    m.people = swap(m.people)
    for n in m.notes:
        n.assignees = swap(n.assignees)
    if m.people == meeting.people and [n.assignees for n in m.notes] == \
            [n.assignees for n in meeting.notes]:
        return None
    return m


@dataclass(frozen=True)
class PersonSummary:
    id: str            # key()
    name: str          # the most common spelling
    meeting_count: int
    last_date: date


def _upper_count(s: str) -> int:
    return sum(1 for c in s if c.isupper())


class PeopleIndex:
    """Everyone who appears in any meeting, as people or as assignees."""

    def __init__(self, meetings=()):
        spellings: dict[str, dict[str, int]] = {}
        counts: dict[str, int] = {}
        last: dict[str, date] = {}
        for m in meetings:
            seen = set()
            names = list(m.people)
            for n in m.notes:
                names.extend(n.active_assignees)
            for raw in names:
                n = normalize(raw)
                if not n:
                    continue
                k = key(n)
                spellings.setdefault(k, {})
                spellings[k][n] = spellings[k].get(n, 0) + 1
                if k not in seen:
                    seen.add(k)
                    counts[k] = counts.get(k, 0) + 1
                    last[k] = max(last[k], m.date) if k in last else m.date
        self._by_key: dict[str, PersonSummary] = {}
        for k, variants in spellings.items():
            # Most common spelling; ties to more capitals, then alphabetical.
            name = sorted(variants.items(),
                          key=lambda kv: (-kv[1], -_upper_count(kv[0]), kv[0]))[0][0]
            self._by_key[k] = PersonSummary(k, name, counts.get(k, 0), last[k])
        self.all: list[PersonSummary] = sorted(self._by_key.values(),
                                               key=lambda p: (fold(p.name), p.name))

    def __bool__(self):
        return bool(self.all)

    def person(self, k: str) -> PersonSummary | None:
        return self._by_key.get(k)

    def canonical_name(self, typed: str) -> str:
        p = self._by_key.get(key(typed))
        return p.name if p else normalize(typed)

    def suggestions(self, query: str, excluding=frozenset(), limit: int = 12):
        hits = [p for p in self.all if p.id not in excluding and name_matches(p.name, query)]
        hits.sort(key=lambda p: (-p.meeting_count, -p.last_date.toordinal(), p.name.lower()))
        return hits[:limit]

    def assignee_suggestions(self, query: str, meeting_people, excluding=frozenset(),
                             limit: int = 12) -> list[str]:
        """The meeting's own people first (in the meeting's order), then everyone else."""
        out, used = [], set(excluding)
        for name in meeting_people:
            if name_matches(name, query) and key(name) not in used:
                used.add(key(name))
                out.append(self.canonical_name(name))
        out.extend(p.name for p in self.suggestions(query, used, limit))
        return out[:limit]

    def short_name(self, name: str) -> str:
        """First names where no one else in the index shares that first name."""
        n = normalize(name)
        parts = n.split(" ")
        if len(parts) < 2:
            return n
        fk = parts[0].lower()
        clash = any(p.id != key(n) and p.name.split(" ")[0].lower() == fk for p in self.all)
        return n if clash else parts[0]
