"""Launching and asking the system for things, without GTK (spec §11).

The GTK front-end opens files and links through GTK's portals-aware
launchers; these helpers cover what it cannot: the Trash for the session
(``gio trash``), the locale's first day of the week, and the Maps search URI.
"""

from __future__ import annotations

import functools
import os
import subprocess
from datetime import date
from urllib.parse import quote


def trash(path: str) -> None:
    """Moves a file or folder to the Trash, so it can be put back from Files."""
    try:
        r = subprocess.run(["gio", "trash", "--", path], capture_output=True, text=True,
                           timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        raise OSError(f"Could not move {os.path.basename(path)} to the Trash ({e}).") from None
    if r.returncode != 0:
        raise OSError((r.stderr or r.stdout).strip()
                      or f"Could not move {os.path.basename(path)} to the Trash.")


@functools.lru_cache(maxsize=1)
def locale_first_weekday() -> int:
    """The first day of the week for the user's LC_TIME, as Python numbers
    weekdays (0 = Monday … 6 = Sunday); Monday if it cannot be read."""
    try:
        r = subprocess.run(["locale", "week-1stday", "first_weekday"], capture_output=True,
                           text=True, timeout=5)
        lines = [line.strip() for line in r.stdout.splitlines() if line.strip()]
        base = date(int(lines[0][:4]), int(lines[0][4:6]), int(lines[0][6:8]))
        return (base.weekday() + int(lines[1]) - 1) % 7
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return 0


def first_weekday(preference: str) -> int:
    return {"monday": 0, "sunday": 6, "saturday": 5}.get(preference, 0) \
        if preference != "auto" else locale_first_weekday()


def maps_uri(query: str) -> str:
    """GNOME Maps' search URI (x-scheme-handler/maps)."""
    return "maps:q=" + quote(query)


def web_maps_url(query: str) -> str:
    """Google Maps' documented search URL, when no Maps app is installed."""
    return "https://www.google.com/maps/search/?api=1&query=" + quote(query)


def tilde(path: str) -> str:
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path
