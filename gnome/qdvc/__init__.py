"""QDVC Meetings for GNOME — the pure core package.

Nothing in this package imports GTK (or ``gi``), except the front-end in
``qdvc/gtk4/``. It is a port of the macOS edition's ``MeetingsCore`` (and of
the toolkit-independent half of its ``AppModel``), reading and writing the
same workspace format (docs/FILE_FORMAT.md at the repository root).
"""

APP_ID = "qdvc.Meetings"
APP_NAME = "QDVC Meetings"
PRGNAME = "qdvc-meetings"
__version__ = "1.0.0"
