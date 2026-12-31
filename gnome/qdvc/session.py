"""All window state and actions, with no GTK (the macOS edition's
``AppModel``). The front-end calls these methods and listens for events;
it never changes the model itself.

Every change to a meeting is written to its file straight away, except
typing in a note, which is written after a short pause (and whenever the
selection changes, the window loses the focus or closes, or the workspace is
refreshed). Undo restores whole-meeting snapshots, so every undoable action
is one step whatever it touched.

Events (``connect(fn)``; ``fn(event, payload)``):

``changed``     payload: a set of meeting ids whose contents changed, or None
                for "anything may have changed" (selection, filters, loads).
``alert``       payload: (title, message).
``toast``       payload: a ``Toast``.
``scroll-to``   payload: a meeting id the list should scroll to.
``focus-note``  payload: (meeting id, note id) that should take the focus.
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from . import dates as D
from . import export as X
from . import naming as N
from .formatting import DateBucketer, MeetingFormatter
from .models import ConferencePlatform, LocationKind, Meeting, Note, NoteKind, PlatformInstructions
from .people import PeopleIndex, key as person_key, merge, normalize, renaming
from .ui_prefs import DateFilter
from .workspace import Attachment, Workspace, attachments_folder, write_atomic

SAVE_DELAY_MS = 700


@dataclass
class Toast:
    text: str
    button: str | None = None
    #: Called when the button is pressed.
    on_button: object = None
    #: Called when the toast goes away without its button being pressed.
    on_dismissed: object = None


@dataclass
class Draft:
    """The fields of the New / Edit Meeting dialog."""

    title: str = ""
    date: date = field(default_factory=D.today)
    start: time = time(9, 0)
    has_end: bool = True
    end: time = time(10, 0)
    location: str = ""
    people: list[str] = field(default_factory=list)
    details: str = ""

    @classmethod
    def of(cls, m: Meeting) -> "Draft":
        return cls(m.title, m.date, m.time, m.end_time is not None,
                   m.end_time or D.add_minutes(m.time, 60), m.location, list(m.people), m.details)

    @property
    def end_time(self) -> time | None:
        return self.end if self.has_end else None

    @property
    def ends_before_start(self) -> bool:
        return self.has_end and D.minutes(self.end) <= D.minutes(self.start)

    @property
    def is_valid(self) -> bool:
        return bool(self.title.strip()) and not self.ends_before_start

    def apply(self, m: Meeting) -> None:
        """Writes the fields into ``m``, keeping its notes and identity."""
        m.title = normalize(self.title)
        m.date = self.date
        m.time = self.start
        m.end_time = self.end_time
        m.location = self.location.strip()
        m.people = merge(self.people)
        m.details = self.details


class _Undo:
    """NSUndoManager's semantics, for whole-meeting snapshots."""

    def __init__(self):
        self.undo_stack: list[tuple[str, Meeting]] = []
        self.redo_stack: list[tuple[str, Meeting]] = []
        self._mode = None   # None, "undo" or "redo"

    def register(self, name: str, snapshot: Meeting) -> None:
        entry = (name, copy.deepcopy(snapshot))
        if self._mode == "undo":
            self.redo_stack.append(entry)
        else:
            self.undo_stack.append(entry)
            if self._mode is None:
                self.redo_stack.clear()
        del self.undo_stack[:-200]

    def clear(self) -> None:
        self.undo_stack.clear()
        self.redo_stack.clear()


@dataclass
class _PendingTrash:
    paths: list[str]
    meeting: Meeting | None = None
    attachments: list[Attachment] | None = None
    meeting_id: str | None = None


class Session:
    def __init__(self, config, scheduler=None, trash=None, today=None, formatter=None,
                 first_weekday: int = 0):
        self.config = config
        #: ``scheduler(delay_ms, fn) -> handle`` and ``scheduler.cancel(handle)``;
        #: None runs nothing later (tests call flush_saves()).
        self.scheduler = scheduler
        if trash is None:
            from .platform_utils import trash as system_trash
            trash = system_trash
        self._trash = trash
        self._today_fn = today or D.today
        self.fmt = formatter or MeetingFormatter()
        self.first_weekday = first_weekday
        self._listeners = []

        self.workspace: Workspace | None = None
        self.meetings: list[Meeting] = []
        self.failures = []
        self.attachments: dict[str, list[Attachment]] = {}
        self.people = PeopleIndex([])
        self.instructions = PlatformInstructions()
        self.instructions_error: str | None = None

        self.sidebar = ("dates", DateFilter.UPCOMING)
        self._last_date_filter = DateFilter.UPCOMING
        self.view_mode = config.view_mode
        self.selected_id: str | None = None
        self.search_text = ""
        self.today = self._today_fn()
        self.displayed_month = D.first_of_month(self.today)
        #: The note whose text field has the keyboard focus (set by the front-end).
        self.focused_note_id: str | None = None

        self.undo_manager = _Undo()
        self._pending_saves: set[str] = set()
        self._save_handle = None
        self._pending_trash: dict[int, _PendingTrash] = {}
        self._next_token = 1

    # ============================================================ events

    def connect(self, fn) -> None:
        self._listeners.append(fn)

    def emit(self, event: str, payload=None) -> None:
        for fn in list(self._listeners):
            fn(event, payload)

    def bump(self, ids=None) -> None:
        self.emit("changed", set(ids) if ids is not None else None)

    def alert(self, title: str, message: str) -> None:
        self.emit("alert", (title, message))

    # ============================================================ workspace

    @property
    def window_title(self) -> str:
        return os.path.basename(self.workspace.root) if self.workspace else "QDVC Meetings"

    def open(self, path: str) -> None:
        """Opens (creating ``meetings/`` if needed) the folder; raises OSError."""
        root = os.path.abspath(path)
        if not os.path.isdir(root):
            self.config.remove_recent(root)
            raise FileNotFoundError(f"{root} no longer exists.")
        self.flush_saves()
        self.commit_pending_trash()
        ws = Workspace(root)
        ws.ensure_layout()
        self.workspace = ws
        self.selected_id = None
        self.search_text = ""
        self.focused_note_id = None
        self.undo_manager.clear()
        self._reload()
        self._load_instructions()
        self.config.add_recent(root)
        self.bump()

    def close_workspace(self) -> None:
        self.flush_saves()
        self.commit_pending_trash()
        self.workspace = None
        self.meetings, self.failures, self.attachments = [], [], {}
        self.people = PeopleIndex([])
        self.instructions = PlatformInstructions()
        self.instructions_error = None
        self.selected_id = None
        self.focused_note_id = None
        self.undo_manager.clear()
        self.config.set("last_workspace", "")
        self.bump()

    def refresh(self) -> None:
        """Re-reads files that changed on disk."""
        if self.workspace is None:
            return
        self.flush_saves()
        self.today = self._today_fn()
        self._reload()
        self._load_instructions()
        self.bump()

    def check_day(self) -> None:
        """Called every minute or so: a new day moves Today, Upcoming and Past."""
        t = self._today_fn()
        if t != self.today:
            self.today = t
            self.bump()

    def _pending_meeting_paths(self) -> set[str]:
        return {p.meeting.relative_path for p in self._pending_trash.values()
                if p.meeting and p.meeting.relative_path}

    def _pending_attachment_paths(self) -> set[str]:
        return {a.relative_path for p in self._pending_trash.values() for a in (p.attachments or [])}

    def _reload(self) -> None:
        ws = self.workspace
        if ws is None:
            return
        result = ws.load()
        hidden = self._pending_meeting_paths()
        loaded = [m for m in result.meetings if m.relative_path not in hidden]
        current = {m.id: m for m in self.meetings}
        for i, m in enumerate(loaded):
            # A meeting with unsaved typing keeps its in-memory version.
            if m.id in self._pending_saves and m.id in current:
                loaded[i] = current[m.id]
            # Keep the blank note being typed into, which is never written.
            elif m.id == self.selected_id and m.id in current:
                cur = current[m.id]
                if any(n.is_blank for n in cur.notes) and \
                        [n.text for n in m.notes] == [n.text for n in cur.notes if not n.is_blank]:
                    m.notes = cur.notes
                elif [n.text for n in m.notes] == [n.text for n in cur.notes] and \
                        [n.kind for n in m.notes] == [n.kind for n in cur.notes]:
                    # Unchanged on disk: keep the note ids the front-end knows.
                    for a, b in zip(m.notes, cur.notes):
                        a.id = b.id
        self.meetings = loaded
        self.failures = result.failures
        hidden_files = self._pending_attachment_paths()
        self.attachments = {}
        for m in loaded:
            items = [a for a in result.attachments.get(m.relative_path, [])
                     if a.relative_path not in hidden_files]
            if items:
                self.attachments[m.id] = items
        self._rebuild_indexes()
        if self.selected_id and self.meeting(self.selected_id) is None:
            self.selected_id = None

    def _rebuild_indexes(self) -> None:
        self.people = PeopleIndex(self.meetings)
        if self.sidebar and self.sidebar[0] == "person" and self.people.person(self.sidebar[1]) is None:
            self.sidebar = ("dates", self._last_date_filter) if self.view_mode == "list" else None

    def _load_instructions(self) -> None:
        if self.workspace is None:
            return
        try:
            self.instructions = self.workspace.load_platform_instructions()
            self.instructions_error = None
        except Exception as e:  # noqa: BLE001 - any read or parse problem is shown
            self.instructions = PlatformInstructions()
            self.instructions_error = str(e)

    def set_instructions(self, platform: ConferencePlatform, text: str) -> None:
        if self.workspace is None or self.instructions.get(platform) == text:
            return
        self.instructions.set(platform, text)
        try:
            self.workspace.save_platform_instructions(self.instructions)
            self.instructions_error = None
        except OSError as e:
            self.alert("Couldn\u2019t Save Instructions", str(e))
        self.bump()

    def instructions_for(self, m: Meeting):
        """(platform, text) for the meeting's callout, or None."""
        p = m.location_kind.conference_platform
        if p is None:
            return None
        text = self.instructions.get(p).strip()
        return (p, text) if text else None

    # ============================================================ lookups and filtering

    def meeting(self, mid) -> Meeting | None:
        if mid is None:
            return None
        for m in self.meetings:
            if m.id == mid:
                return m
        return None

    def _index(self, mid) -> int | None:
        for i, m in enumerate(self.meetings):
            if m.id == mid:
                return i
        return None

    @property
    def selected(self) -> Meeting | None:
        return self.meeting(self.selected_id)

    @property
    def is_searching(self) -> bool:
        return bool(self.search_text.strip())

    @property
    def selected_person_key(self) -> str | None:
        return self.sidebar[1] if self.sidebar and self.sidebar[0] == "person" else None

    @property
    def date_filter(self) -> DateFilter | None:
        return self.sidebar[1] if self.sidebar and self.sidebar[0] == "dates" else None

    def _person_and_search_matches(self) -> list[Meeting]:
        items = self.meetings
        k = self.selected_person_key
        if k:
            items = [m for m in items if m.involves(k)]
        q = self.search_text.strip()
        if q:
            items = [m for m in items if m.matches(q)]
        return items

    def list_meetings(self) -> list[Meeting]:
        """The list's meetings in order. A search looks through every date."""
        items = self._person_and_search_matches()
        ascending = False
        f = self.date_filter
        if not self.is_searching and f is not None:
            items = [m for m in items if f.includes(m.date, self.today)]
            ascending = f.ascending
        return sorted(items, key=lambda m: m.sort_key, reverse=not ascending)

    def bucketer(self) -> DateBucketer:
        return DateBucketer(self.today, self.first_weekday, self.fmt)

    def list_sections(self):
        """[(DateBucket, [Meeting])]."""
        b = self.bucketer()
        sections = []
        for m in self.list_meetings():
            bucket = b.bucket(m.date)
            if sections and sections[-1][0] == bucket:
                sections[-1][1].append(m)
            else:
                sections.append((bucket, [m]))
        return sections

    @property
    def list_title(self) -> str:
        if self.is_searching:
            return "Search Results"
        k = self.selected_person_key
        if k:
            p = self.people.person(k)
            return p.name if p else "Person"
        return (self.date_filter or DateFilter.ALL).title

    def calendar_meetings(self) -> dict[date, list[Meeting]]:
        by_day: dict[date, list[Meeting]] = {}
        for m in self._person_and_search_matches():
            by_day.setdefault(m.date, []).append(m)
        for v in by_day.values():
            v.sort(key=lambda m: m.sort_key)
        return by_day

    def count(self, f: DateFilter) -> int:
        return sum(1 for m in self.meetings if f.includes(m.date, self.today))

    def short_people(self, m: Meeting) -> str:
        return ", ".join(self.people.short_name(p) for p in m.people)

    def is_past(self, m: Meeting) -> bool:
        return m.date <= self.today

    # ============================================================ navigation

    def select_sidebar(self, item) -> None:
        if item == self.sidebar:
            return
        self.sidebar = item
        if item and item[0] == "dates":
            self._last_date_filter = item[1]
            # The calendar is itself the date filter: choosing one shows the list.
            if self.view_mode == "calendar":
                self._set_view_mode("list")
        self.search_text = ""
        self.bump()

    def set_view_mode(self, mode: str) -> None:
        if mode not in ("list", "calendar") or mode == self.view_mode:
            return
        self._set_view_mode(mode)
        self.bump()

    def _set_view_mode(self, mode: str) -> None:
        self.view_mode = mode
        self.config.set("view_mode", mode)
        if mode == "calendar":
            if self.sidebar and self.sidebar[0] == "dates":
                self.sidebar = None
            if self.selected:
                self.displayed_month = D.first_of_month(self.selected.date)
        else:
            if self.sidebar is None:
                self.sidebar = ("dates", self._last_date_filter)
            if self.selected_id and all(m.id != self.selected_id for m in self.list_meetings()):
                self.sidebar = ("dates", DateFilter.ALL)

    def set_search(self, text: str) -> None:
        if text == self.search_text:
            return
        self.search_text = text
        self.bump()

    def select(self, mid) -> None:
        if mid == self.selected_id:
            return
        self.flush_saves()
        old = self.meeting(self.selected_id)
        if old is not None and any(n.is_blank for n in old.notes):
            old.notes = [n for n in old.notes if not n.is_blank]
        self.focused_note_id = None
        self.selected_id = mid
        self.bump()

    def select_person(self, name: str) -> None:
        k = person_key(name)
        if self.people.person(k) is not None:
            self.select_sidebar(("person", k))

    def show_in_list(self, mid) -> None:
        """Calendar → list: the meeting under Upcoming (today onwards) or Past,
        selected and scrolled to."""
        m = self.meeting(mid)
        if m is None:
            return
        self.select(mid)
        f = DateFilter.UPCOMING if m.date >= self.today else DateFilter.PAST
        self.sidebar = ("dates", f)
        self._last_date_filter = f
        self.search_text = ""
        if self.view_mode != "list":
            self._set_view_mode("list")
        self.bump()
        self.emit("scroll-to", mid)

    def show_previous_month(self) -> None:
        self.displayed_month = D.add_months(self.displayed_month, -1)
        self.bump()

    def show_next_month(self) -> None:
        self.displayed_month = D.add_months(self.displayed_month, 1)
        self.bump()

    def show_today(self) -> None:
        self.today = self._today_fn()
        self.displayed_month = D.first_of_month(self.today)
        self.bump()

    # ============================================================ saving and undo

    def _update(self, mid, change, undo: str | None = None, debounce: bool = False) -> bool:
        i = self._index(mid)
        if i is None:
            return False
        before = self.meetings[i]
        after = copy.deepcopy(before)
        change(after)
        if after == before:
            return False
        self.meetings[i] = after
        if undo:
            self.undo_manager.register(undo, before)
        if debounce:
            self._schedule_save(mid)
        else:
            self._persist(mid)
        if before.people != after.people or before.date != after.date or \
                [n.active_assignees for n in before.notes] != [n.active_assignees for n in after.notes]:
            self._rebuild_indexes()
            self.bump()
        else:
            self.bump({mid})
        return True

    @property
    def can_undo(self) -> bool:
        return bool(self.undo_manager.undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self.undo_manager.redo_stack)

    @property
    def undo_name(self) -> str | None:
        return self.undo_manager.undo_stack[-1][0] if self.can_undo else None

    def undo(self) -> None:
        self._step("undo")

    def redo(self) -> None:
        self._step("redo")

    def _step(self, mode: str) -> None:
        stack = self.undo_manager.undo_stack if mode == "undo" else self.undo_manager.redo_stack
        self.flush_saves()
        while stack:
            name, snapshot = stack.pop()
            i = self._index(snapshot.id)
            if i is None:
                continue    # the meeting has gone (deleted or refreshed away)
            current = self.meetings[i]
            self.undo_manager._mode = mode
            try:
                self.undo_manager.register(name, current)
            finally:
                self.undo_manager._mode = None
            restored = copy.deepcopy(snapshot)
            restored.relative_path = current.relative_path
            self.meetings[i] = restored
            self._persist(snapshot.id)
            self._rebuild_indexes()
            if self.view_mode == "calendar" and self.selected_id == snapshot.id:
                self.displayed_month = D.first_of_month(restored.date)
            self.bump()
            return

    def _persist(self, mid) -> None:
        self._pending_saves.discard(mid)
        i = self._index(mid)
        if self.workspace is None or i is None:
            return
        m = self.meetings[i]
        before = m.relative_path
        try:
            saved = self.workspace.save(m)
        except OSError as e:
            self.alert(f"Couldn\u2019t Save \u201c{m.title}\u201d", str(e))
            return
        m.relative_path = saved.relative_path
        if before != saved.relative_path and mid in self.attachments:
            self._reload_attachments(mid)

    def _schedule_save(self, mid) -> None:
        self._pending_saves.add(mid)
        if self.scheduler is None:
            return
        if self._save_handle is not None:
            self.scheduler.cancel(self._save_handle)
        self._save_handle = self.scheduler(SAVE_DELAY_MS, self._on_save_timer)

    def _on_save_timer(self) -> None:
        self._save_handle = None
        self.flush_saves()

    def flush_saves(self) -> None:
        """Writes any meeting with unsaved typing."""
        if self._save_handle is not None and self.scheduler is not None:
            self.scheduler.cancel(self._save_handle)
        self._save_handle = None
        for mid in list(self._pending_saves):
            self._persist(mid)
        self._pending_saves.clear()

    @property
    def has_pending_saves(self) -> bool:
        return bool(self._pending_saves)

    # ============================================================ meetings

    def new_meeting_draft(self, day: date | None = None) -> Draft:
        """The New Meeting dialog's fields: on ``day`` at 09:00, or today at
        the next whole hour."""
        if day is not None:
            d, t = day, time(9, 0)
        else:
            nxt = D.now() + timedelta(hours=1)
            d, t = nxt.date(), time(nxt.hour, 0)
        duration = self.config.default_duration
        end = D.add_minutes(t, duration) if duration > 0 else None
        if end is not None and D.minutes(end) <= D.minutes(t):
            end = None
        draft = Draft(date=d, start=t, has_end=end is not None,
                      end=end or D.add_minutes(t, 60))
        k = self.selected_person_key
        if k and self.people.person(k):
            draft.people = [self.people.person(k).name]
        return draft

    def edit_draft(self, mid) -> Draft | None:
        m = self.meeting(mid)
        if m is None:
            return None
        self.flush_saves()
        return Draft.of(m)

    def commit_editor(self, mid, draft: Draft) -> str | None:
        """Saves the dialog's fields; a new meeting (``mid`` None) is added and
        selected. Returns the meeting's id."""
        if self.workspace is None:
            return None
        if mid is not None:
            self._update(mid, draft.apply, undo="Edit Meeting")
            m = self.meeting(mid)
            if self.view_mode == "calendar" and m:
                self.displayed_month = D.first_of_month(m.date)
            self.bump()
            return mid
        m = Meeting(title="", date=draft.date, time=draft.start)
        draft.apply(m)
        try:
            m = self.workspace.save(m)
        except OSError as e:
            self.alert("Couldn\u2019t Add Meeting", str(e))
            return None
        self.meetings.append(m)
        self._rebuild_indexes()
        self._reveal(m)
        return m.id

    def _reveal(self, m: Meeting) -> None:
        """Makes sure a meeting can be seen, then selects it."""
        if self.view_mode == "list":
            k = self.selected_person_key
            f = self.date_filter
            if k and not m.involves(k):
                self.sidebar = ("dates", DateFilter.ALL)
            elif f is not None and not f.includes(m.date, self.today):
                self.sidebar = ("dates", DateFilter.ALL)
            if self.is_searching and not m.matches(self.search_text):
                self.search_text = ""
        else:
            self.displayed_month = D.first_of_month(m.date)
        self.select(m.id)
        self.bump()
        if self.view_mode == "list":
            self.emit("scroll-to", m.id)

    def duplicate_meeting(self, mid=None) -> None:
        original = self.meeting(mid or self.selected_id)
        if self.workspace is None or original is None:
            return
        self.flush_saves()
        try:
            copy_ = self.workspace.save(original.duplicated())
        except OSError as e:
            self.alert("Couldn\u2019t Duplicate Meeting", str(e))
            return
        self.meetings.append(copy_)
        self._rebuild_indexes()
        self._reveal(copy_)
        self.emit("toast", Toast(f"Duplicated to {self.fmt.medium_date(copy_.date)}"))

    def delete_meeting(self, mid=None) -> None:
        """Removes the meeting at once and offers Undo; its file (and its
        attachments folder) go to the Trash when the notification goes away."""
        m = self.meeting(mid or self.selected_id)
        if m is None:
            return
        self._pending_saves.discard(m.id)
        if m.has_notes or m.notes:
            m.notes = [n for n in m.notes if not n.is_blank]
        token = self._next_token
        self._next_token += 1
        paths = []
        if m.relative_path and self.workspace:
            paths.append(m.relative_path)
            folder = attachments_folder(m.relative_path)
            if os.path.isdir(self.workspace.path(folder)):
                paths.append(folder)
        self._pending_trash[token] = _PendingTrash(paths, meeting=m,
                                                   attachments=self.attachments.pop(m.id, None))
        if self.selected_id == m.id:
            self.selected_id = None
            self.focused_note_id = None
        self.meetings = [x for x in self.meetings if x.id != m.id]
        self._rebuild_indexes()
        self.bump()
        self.emit("toast", Toast(f"\u201c{m.title}\u201d moved to the Trash", "Undo",
                                 on_button=lambda: self.undo_trash(token),
                                 on_dismissed=lambda: self.commit_trash(token)))

    def undo_trash(self, token: int) -> None:
        p = self._pending_trash.pop(token, None)
        if p is None:
            return
        if p.meeting is not None:
            self.meetings.append(p.meeting)
            if p.attachments:
                self.attachments[p.meeting.id] = p.attachments
            self._rebuild_indexes()
            self._reveal(p.meeting)
        elif p.meeting_id is not None:
            self._reload_attachments(p.meeting_id)
            self.bump({p.meeting_id})

    def commit_trash(self, token: int) -> None:
        p = self._pending_trash.pop(token, None)
        if p is None or self.workspace is None:
            return
        ws = self.workspace
        for rel in p.paths:
            full = ws.path(rel)
            if not os.path.exists(full):
                continue
            try:
                self._trash(full)
            except OSError as e:
                self.alert("Couldn\u2019t Move to the Trash", str(e))
                self.refresh()
                return
        if p.meeting is not None and p.meeting.relative_path:
            ws.forget(p.meeting.relative_path)
        if p.meeting_id is not None:
            m = self.meeting(p.meeting_id)
            if m and m.relative_path:
                ws.remove_attachments_folder_if_empty(m.relative_path)
            self._reload_attachments(p.meeting_id)
            self.bump({p.meeting_id})

    def commit_pending_trash(self) -> None:
        for token in sorted(self._pending_trash):
            self.commit_trash(token)

    def move_meeting(self, mid, day: date) -> None:
        """Calendar drag and drop: the same time on another day."""
        m = self.meeting(mid)
        if m is None or m.date == day:
            return

        def change(x):
            x.date = day
        self._update(mid, change, undo="Move Meeting")
        self.select(mid)
        self.emit("toast", Toast(f"Moved \u201c{m.title}\u201d to {self.fmt.medium_date(day)}",
                                 "Undo", on_button=self.undo))

    # ============================================================ location

    def location_target(self, m: Meeting):
        """("uri", url) for a link, ("place", text) for free text, or None."""
        text = m.location.strip()
        kind = m.location_kind
        if kind is LocationKind.NONE:
            return None
        if kind is LocationKind.TEXT:
            return ("place", text)
        return ("uri", text)

    # ============================================================ attachments

    def attachment_path(self, a: Attachment) -> str | None:
        return self.workspace.path(a.relative_path) if self.workspace else None

    def _reload_attachments(self, mid) -> None:
        m = self.meeting(mid)
        if self.workspace is None or m is None or not m.relative_path:
            return
        hidden = self._pending_attachment_paths()
        items = [a for a in self.workspace.attachments(m.relative_path)
                 if a.relative_path not in hidden]
        if items:
            self.attachments[mid] = items
        else:
            self.attachments.pop(mid, None)

    def add_attachments(self, mid, paths) -> list[str]:
        if self.workspace is None or not paths:
            return []
        self.flush_saves()
        m = self.meeting(mid)
        if m is None or not m.relative_path:
            return []
        try:
            added = self.workspace.add_attachments(paths, m.relative_path)
        except OSError as e:
            self.alert("Couldn\u2019t Attach Files", str(e))
            added = []
        self._reload_attachments(mid)
        self.bump({mid})
        if added:
            what = f"\u201c{added[0]}\u201d" if len(added) == 1 else f"{len(added)} files"
            self.emit("toast", Toast(f"Attached {what}"))
        return added

    def remove_attachment(self, mid, a: Attachment) -> None:
        """Hides the attachment at once, offering Undo; it goes to the Trash
        when the notification goes away."""
        token = self._next_token
        self._next_token += 1
        self._pending_trash[token] = _PendingTrash([a.relative_path], attachments=[a],
                                                   meeting_id=mid)
        items = [x for x in self.attachments.get(mid, []) if x.relative_path != a.relative_path]
        if items:
            self.attachments[mid] = items
        else:
            self.attachments.pop(mid, None)
        self.bump({mid})
        self.emit("toast", Toast(f"\u201c{a.name}\u201d moved to the Trash", "Undo",
                                 on_button=lambda: self.undo_trash(token),
                                 on_dismissed=lambda: self.commit_trash(token)))

    # ============================================================ notes

    def note(self, mid, nid) -> Note | None:
        m = self.meeting(mid)
        if m is None:
            return None
        for n in m.notes:
            if n.id == nid:
                return n
        return None

    @property
    def focused_note(self):
        """(meeting, note) the Note commands act on, or None."""
        m = self.selected
        if m is None or self.focused_note_id is None:
            return None
        for n in m.notes:
            if n.id == self.focused_note_id:
                return m, n
        return None

    def add_note(self, mid=None, after=None, kind: NoteKind = NoteKind.NOTE) -> str | None:
        """Adds an empty note after ``after`` (or at the end) and focuses it.
        Blank notes are never written, and not undoable until typed in."""
        mid = mid or self.selected_id
        i = self._index(mid)
        if i is None:
            return None
        new = Note(kind=kind)
        notes = self.meetings[i].notes
        at = next((j for j, n in enumerate(notes) if n.id == after), None)
        if at is None:
            notes.append(new)
        else:
            notes.insert(at + 1, new)
        self.bump({mid})
        self.emit("focus-note", (mid, new.id))
        return new.id

    def new_note(self) -> str | None:
        """New Note: after the focused note, or at the end."""
        m = self.selected
        if m is None:
            return None
        f = self.focused_note
        return self.add_note(m.id, after=f[1].id if f else None)

    def set_note_text(self, mid, nid, text: str) -> None:
        def change(m):
            for n in m.notes:
                if n.id == nid:
                    n.text = text
        self._update(mid, change, debounce=True)

    def note_submitted(self, mid, nid) -> None:
        """Return in a note: start the next one, or end the run if this one
        is empty (as in Reminders)."""
        n = self.note(mid, nid)
        if n is None:
            return
        if n.is_blank:
            self.delete_note(mid, nid)
            self.focused_note_id = None
            self.emit("focus-note", (mid, None))
        else:
            self.flush_saves()
            self.add_note(mid, after=nid)

    def set_note_kind(self, mid, nid, kind: NoteKind) -> None:
        def change(m):
            for n in m.notes:
                if n.id == nid:
                    n.kind = kind
        self._update(mid, change, undo="Change Note Kind")

    def set_assignees(self, mid, nid, names) -> None:
        canonical = merge(self.people.canonical_name(n) for n in names)

        def change(m):
            for n in m.notes:
                if n.id == nid:
                    n.assignees = canonical
        self._update(mid, change, undo="Assign")

    def delete_note(self, mid, nid, offer_undo: bool = False) -> None:
        n = self.note(mid, nid)
        if n is None:
            return
        blank = n.is_blank

        def change(m):
            m.notes = [x for x in m.notes if x.id != nid]
        self._update(mid, change, undo=None if blank else "Delete Note")
        i = self._index(mid)
        if i is not None:   # a blank note is not on disk, so _update may have seen no change
            self.meetings[i].notes = [x for x in self.meetings[i].notes if x.id != nid]
        if self.focused_note_id == nid:
            self.focused_note_id = None
        self.bump({mid})
        if offer_undo and not blank:
            self.emit("toast", Toast("Note deleted", "Undo", on_button=self.undo))

    def can_move_note(self, mid, nid, by: int) -> bool:
        m = self.meeting(mid)
        if m is None:
            return False
        ids = [n.id for n in m.notes]
        return nid in ids and 0 <= ids.index(nid) + by < len(ids)

    def move_note(self, mid, nid, by: int) -> None:
        if not self.can_move_note(mid, nid, by):
            return
        m = self.meeting(mid)
        frm = [n.id for n in m.notes].index(nid)
        self.move_note_to(mid, nid, frm + by)
        self.emit("focus-note", (mid, nid))

    def move_note_to(self, mid, nid, index: int) -> None:
        """Drag and drop (and Move Up / Down): the note goes to ``index`` in
        the list without it; one undo step."""
        self.flush_saves()

        def change(m):
            notes = m.notes
            frm = next((j for j, n in enumerate(notes) if n.id == nid), None)
            if frm is None:
                return
            n = notes.pop(frm)
            notes.insert(max(0, min(index, len(notes))), n)
        self._update(mid, change, undo="Move Note")

    # ============================================================ people

    def rename_person(self, old_key: str, new_name: str) -> None:
        """Renames a person in every meeting that mentions them. Not undoable as
        one step (it may touch many files); renaming back restores them."""
        name = normalize(new_name)
        if not name:
            return
        self.flush_saves()
        for i, m in enumerate(list(self.meetings)):
            renamed = renaming(m, old_key, name)
            if renamed is None:
                continue
            self.meetings[i] = renamed
            self._persist(m.id)
        self._rebuild_indexes()
        if self.selected_person_key == old_key:
            self.sidebar = ("person", person_key(name))
        self.undo_manager.clear()
        self.bump()

    def people_suggestions(self, query: str, excluding) -> list[str]:
        return [p.name for p in self.people.suggestions(query, {person_key(n) for n in excluding})]

    def assignee_suggestions(self, query: str, m: Meeting, excluding) -> list[str]:
        return self.people.assignee_suggestions(query, m.people,
                                                {person_key(n) for n in excluding})

    # ============================================================ export

    def export_docx(self, mid, path: str) -> None:
        m = self.meeting(mid)
        if m is None:
            return
        self.flush_saves()
        self._write(path, X.docx(m, self.fmt))

    def export_markdown(self, mid, path: str) -> None:
        m = self.meeting(mid)
        if m is None:
            return
        self.flush_saves()
        self._write(path, X.markdown(m, self.fmt).encode("utf-8"))

    def _write(self, path: str, data: bytes) -> None:
        try:
            write_atomic(path, data)
        except OSError as e:
            self.alert("Couldn\u2019t Export Notes", str(e))
            return
        self.emit("toast", Toast(f"Exported \u201c{os.path.basename(path)}\u201d"))

    def plain_text(self, mid) -> str | None:
        m = self.meeting(mid)
        return X.plain_text(m, self.fmt) if m else None

    def export_name(self, mid, ext: str) -> str:
        m = self.meeting(mid)
        return N.export_file_name(m, ext) if m else f"notes.{ext}"
