"""File and folder names (FILE_FORMAT.md §2). Every name the app makes uses
only ``a–z``, ``0–9`` and ``-``, plus ``/`` between folders and the ``.yml``
extension."""

from __future__ import annotations

import unicodedata

from . import dates as D

MEETINGS_FOLDER = "meetings"
FILE_EXTENSION = "yml"
MAX_SLUG_LENGTH = 40

#: Letters that do not decompose into a base letter plus accents.
_SPECIAL = {"ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "ł": "l", "đ": "d", "ð": "d",
            "þ": "th", "ı": "i", "ħ": "h", "ŋ": "n", "ſ": "s"}


def slugify(text: str, max_length: int = MAX_SLUG_LENGTH, fallback: str = "meeting") -> str:
    """Arbitrary text as a slug of ``a–z``, ``0–9`` and single ``-``
    (FILE_FORMAT.md §2.1)."""
    s = text.lower().replace("&", " and ").replace("@", " at ")
    s = "".join(c for c in s if c not in "'\u2019\u2018`")
    s = "".join(_SPECIAL.get(c, c) for c in s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    out = []
    pending = False
    for c in s:
        if ("a" <= c <= "z") or ("0" <= c <= "9"):
            if pending and out:
                out.append("-")
            pending = False
            out.append(c)
        else:
            pending = True
    slug = "".join(out)
    if len(slug) > max_length:
        cut = slug[:max_length]
        next_is_break = slug[max_length] == "-"
        dash = cut.rfind("-")
        if not next_is_break and dash >= 0 and dash >= max_length // 2:
            slug = cut[:dash]
        else:
            slug = cut
        slug = slug.rstrip("-")
    return slug or fallback


def stem(meeting) -> str:
    """``yyyy-mm-dd-hhmm-<title-slug>``, at most 56 characters."""
    return f"{D.iso(meeting.date)}-{D.time_compact(meeting.time)}-{slugify(meeting.title)}"


def folder(meeting) -> str:
    """``meetings/<yyyy>``."""
    return "%s/%04d" % (MEETINGS_FOLDER, meeting.date.year)


def path_fits(relative_path: str, stem_: str, folder_: str) -> bool:
    """Whether the file already has the right name for ``stem_`` in
    ``folder_``: the same name, or with a collision suffix (``-2``…)."""
    prefix, suffix = folder_ + "/", "." + FILE_EXTENSION
    if not (relative_path.startswith(prefix) and relative_path.endswith(suffix)):
        return False
    name = relative_path[len(prefix):-len(suffix)]
    if name == stem_:
        return True
    if not name.startswith(stem_ + "-"):
        return False
    tail = name[len(stem_) + 1:]
    return bool(tail) and tail.isascii() and tail.isdigit() and tail[0] != "0"


def unique_path(stem_: str, folder_: str, taken) -> str:
    """The first free path: ``<stem>.yml``, then ``<stem>-2.yml``…; ``taken``
    holds relative paths (compared case-insensitively)."""
    lowered = {t.lower() for t in taken}
    n = 1
    while True:
        name = stem_ if n == 1 else f"{stem_}-{n}"
        path = f"{folder_}/{name}.{FILE_EXTENSION}"
        if path.lower() not in lowered:
            return path
        n += 1


def export_file_name(meeting, ext: str) -> str:
    """``yyyy-mm-dd-<title-slug>-notes.<ext>``."""
    return f"{D.iso(meeting.date)}-{slugify(meeting.title)}-notes.{ext}"
