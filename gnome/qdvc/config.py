"""App preferences, stored as YAML at
``$XDG_CONFIG_HOME/qdvc-meetings/config.yml`` (spec §5).

These are the reader's own preferences only. The platform instructions
belong to the workspace (``platforms.yml``), so they travel with it.
"""

from __future__ import annotations

import os

import yaml

DEFAULTS = {
    "recent_workspaces": [],
    "last_workspace": "",
    "reopen_last": True,
    "view_mode": "list",
    "default_duration": 60,        # minutes; 0 = no end time
    "week_start": "auto",          # auto, monday, sunday, saturday
    "window_width": 1240,
    "window_height": 800,
    "window_maximized": False,
}

VIEW_MODES = ("list", "calendar")
WEEK_STARTS = ("auto", "monday", "sunday", "saturday")
MAX_RECENT = 10


def config_path() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "qdvc-meetings", "config.yml")


class Config:
    def __init__(self, path: str | None = None, data: dict | None = None, persist: bool = True):
        self.path = path or config_path()
        self.data = dict(data or {})
        self.persist = persist

    @classmethod
    def load(cls, path: str | None = None) -> "Config":
        path = path or config_path()
        data = {}
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    loaded = yaml.safe_load(f)
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, yaml.YAMLError):
                data = {}
        return cls(path, data)

    @classmethod
    def in_memory(cls, data: dict | None = None) -> "Config":
        return cls("/dev/null", data, persist=False)

    def get(self, key, default=None):
        value = self.data.get(key)
        if value is not None:
            return value
        return DEFAULTS.get(key) if default is None else default

    def set(self, key, value, save: bool = True) -> None:
        self.data[key] = value
        if save:
            self.save()

    def save(self) -> None:
        if not self.persist:
            return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                yaml.safe_dump(self.data, f, allow_unicode=True, sort_keys=True)
            os.replace(tmp, self.path)
        except OSError:
            pass

    # ---------------------------------------------------------- validated accessors

    def flag(self, key) -> bool:
        return bool(self.get(key))

    @property
    def view_mode(self) -> str:
        v = str(self.get("view_mode")).lower()
        return v if v in VIEW_MODES else "list"

    @property
    def default_duration(self) -> int:
        try:
            v = int(self.get("default_duration"))
        except (TypeError, ValueError):
            return 60
        return v if 0 <= v <= 24 * 60 else 60

    @property
    def week_start(self) -> str:
        v = str(self.get("week_start")).lower()
        return v if v in WEEK_STARTS else "auto"

    @property
    def recent_workspaces(self) -> list[str]:
        raw = self.get("recent_workspaces")
        return [p for p in raw if isinstance(p, str)] if isinstance(raw, list) else []

    def add_recent(self, path: str) -> None:
        recent = [p for p in self.recent_workspaces if p != path]
        recent.insert(0, path)
        self.data["recent_workspaces"] = recent[:MAX_RECENT]
        self.data["last_workspace"] = path
        self.save()

    def remove_recent(self, path: str) -> None:
        self.set("recent_workspaces", [p for p in self.recent_workspaces if p != path])

    def clear_recent(self) -> None:
        self.set("recent_workspaces", [])
