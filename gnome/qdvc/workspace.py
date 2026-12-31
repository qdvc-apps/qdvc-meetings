"""A workspace folder (FILE_FORMAT.md §1; the macOS edition's
``Workspace.swift``). Every write is atomic and immediate. Reads are cached
by modification time and size, so a refresh re-parses only files that
changed on disk."""

from __future__ import annotations

import copy
import os
import re
import shutil
from dataclasses import dataclass

from . import meeting_file as MF
from . import naming as N
from .models import Meeting, PlatformInstructions, new_id

PLATFORMS_FILE = "platforms.yml"


@dataclass(frozen=True)
class LoadFailure:
    relative_path: str
    message: str


@dataclass(frozen=True)
class Attachment:
    """A file in the folder beside its meeting's file."""

    name: str
    relative_path: str
    size: int
    modified: float | None
    is_folder: bool


@dataclass
class LoadResult:
    meetings: list[Meeting]
    failures: list[LoadFailure]
    #: Each meeting's attachments, by the meeting's relative path.
    attachments: dict[str, list[Attachment]]


def attachments_folder(meeting_path: str) -> str:
    """``meetings/2026/x.yml`` → ``meetings/2026/x``."""
    return os.path.splitext(meeting_path)[0]


def natural_key(name: str):
    """Finder's order: case-insensitive, numbers by value."""
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", name.casefold())]


def unique_attachment_name(name: str, taken) -> str:
    """``name``, or Finder's "name 2.ext", "name 3.ext"… if taken (ignoring case)."""
    if name.lower() not in taken:
        return name
    base, ext = os.path.splitext(name)
    n = 2
    while True:
        candidate = f"{base} {n}{ext}"
        if candidate.lower() not in taken:
            return candidate
        n += 1


def write_atomic(path: str, data: bytes) -> None:
    """Writes ``data`` to ``path`` via a temporary file and a rename, keeping
    an existing file's permissions."""
    directory, name = os.path.split(path)
    tmp = os.path.join(directory, f".{name}.{os.getpid()}.tmp")
    try:
        mode = os.stat(path).st_mode & 0o7777
    except OSError:
        mode = None
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class Workspace:
    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self._cache: dict[str, tuple[tuple, Meeting]] = {}

    @staticmethod
    def looks_like_workspace(path: str) -> bool:
        return os.path.isdir(os.path.join(path, N.MEETINGS_FOLDER))

    def ensure_layout(self) -> None:
        os.makedirs(os.path.join(self.root, N.MEETINGS_FOLDER), exist_ok=True)

    def path(self, relative: str) -> str:
        return os.path.join(self.root, *relative.split("/"))

    # -------------------------------------------------------------- reading

    def scan(self):
        """(sorted meeting paths, set of attachments folders), relative."""
        base = os.path.join(self.root, N.MEETINGS_FOLDER)
        paths, folders = [], set()
        if not os.path.isdir(base):
            return paths, folders
        for dirpath, dirnames, filenames in os.walk(base):
            rel_dir = os.path.relpath(dirpath, base).replace(os.sep, "/")
            prefix = N.MEETINGS_FOLDER + ("" if rel_dir == "." else "/" + rel_dir)
            keep = []
            for d in sorted(dirnames):
                if d.startswith("."):
                    continue
                full = os.path.join(dirpath, d)
                if os.path.isfile(full + ".yml") or os.path.isfile(full + ".yaml"):
                    folders.add(f"{prefix}/{d}")
                    continue
                if os.path.islink(full):
                    continue
                keep.append(d)
            dirnames[:] = keep
            for f in filenames:
                if f.startswith("."):
                    continue
                if os.path.splitext(f)[1].lower() not in (".yml", ".yaml"):
                    continue
                if os.path.isfile(os.path.join(dirpath, f)):
                    paths.append(f"{prefix}/{f}")
        return sorted(paths), folders

    def meeting_paths(self) -> list[str]:
        return self.scan()[0]

    def _stamp(self, relative: str):
        try:
            st = os.stat(self.path(relative))
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return (None, None)

    def load(self) -> LoadResult:
        meetings, failures, attachments, seen = [], [], {}, set()
        paths, folders = self.scan()
        for p in paths:
            folder = attachments_folder(p)
            if folder in folders:
                items = self._list_attachments(folder)
                if items:
                    attachments[p] = items
            seen.add(p)
            stamp = self._stamp(p)
            cached = self._cache.get(p)
            if cached and cached[0] == stamp:
                meetings.append(copy.deepcopy(cached[1]))
                continue
            try:
                with open(self.path(p), "rb") as f:
                    data = f.read()
                try:
                    text = data.decode("utf-8")
                except UnicodeDecodeError:
                    raise MF.MeetingFileError("The file is not valid YAML (not UTF-8 text).")
                m = MF.parse(text, p, cached[1].id if cached else new_id())
                self._cache[p] = (stamp, m)
                meetings.append(copy.deepcopy(m))
            except (OSError, MF.MeetingFileError) as e:
                self._cache.pop(p, None)
                failures.append(LoadFailure(p, str(e) if isinstance(e, MF.MeetingFileError)
                                            else e.strerror or str(e)))
        for k in list(self._cache):
            if k not in seen:
                del self._cache[k]
        return LoadResult(meetings, failures, attachments)

    # -------------------------------------------------------------- writing

    def save(self, meeting: Meeting) -> Meeting:
        """Writes the meeting, choosing or updating its file name (renaming it,
        and its attachments folder, when the date, time or title changed).
        Returns a copy with ``relative_path`` set."""
        m = copy.deepcopy(meeting)
        stem, folder = N.stem(m), N.folder(m)
        old = m.relative_path
        if old and N.path_fits(old, stem, folder):
            new = old
        else:
            taken = set(self.meeting_paths())
            try:
                for name in os.listdir(self.path(folder)):
                    taken.add(f"{folder}/{name}.{N.FILE_EXTENSION}")
            except OSError:
                pass
            if old:
                taken.discard(old)
                taken.discard(f"{attachments_folder(old)}.{N.FILE_EXTENSION}")
            new = N.unique_path(stem, folder, taken)
        m.relative_path = new
        target = self.path(new)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if old and old != new:
            old_folder = self.path(attachments_folder(old))
            if os.path.isdir(old_folder):
                os.rename(old_folder, self.path(attachments_folder(new)))
        write_atomic(target, MF.render(m).encode("utf-8"))
        if old and old != new:
            try:
                os.unlink(self.path(old))
            except OSError:
                pass
            self._cache.pop(old, None)
            self._remove_folder_if_empty(os.path.dirname(self.path(old)))
        self._cache[new] = (self._stamp(new), copy.deepcopy(m))
        return m

    def forget(self, relative: str) -> None:
        """Forgets a meeting whose file has been moved away, and removes its
        year folder if that is now empty."""
        self._cache.pop(relative, None)
        self._remove_folder_if_empty(os.path.dirname(self.path(relative)))

    def _remove_folder_if_empty(self, folder: str) -> None:
        meetings = os.path.join(self.root, N.MEETINGS_FOLDER)
        folder = os.path.abspath(folder)
        if folder == meetings or not folder.startswith(meetings + os.sep):
            return
        try:
            items = os.listdir(folder)
        except OSError:
            return
        if all(i == ".DS_Store" for i in items):
            shutil.rmtree(folder, ignore_errors=True)

    # -------------------------------------------------------------- attachments

    def attachments(self, meeting_path: str) -> list[Attachment]:
        return self._list_attachments(attachments_folder(meeting_path))

    def _list_attachments(self, folder: str) -> list[Attachment]:
        directory = self.path(folder)
        try:
            names = os.listdir(directory)
        except OSError:
            return []
        out = []
        for name in names:
            if name.startswith("."):
                continue
            full = os.path.join(directory, name)
            try:
                st = os.stat(full)
                size, modified = st.st_size, st.st_mtime
            except OSError:
                size, modified = 0, None
            out.append(Attachment(name, f"{folder}/{name}", size, modified, os.path.isdir(full)))
        out.sort(key=lambda a: natural_key(a.name))
        return out

    def add_attachments(self, sources, meeting_path: str) -> list[str]:
        """Copies files into the meeting's attachments folder (created if
        needed), keeping their names; a taken name gets a number. Files
        already in the folder are skipped. Returns the names given."""
        directory = self.path(attachments_folder(meeting_path))
        real_dir = os.path.realpath(directory)
        todo = [s for s in sources
                if not os.path.realpath(s).startswith(real_dir + os.sep)]
        if not todo:
            return []
        os.makedirs(directory, exist_ok=True)
        taken = {n.lower() for n in os.listdir(directory)}
        added = []
        for source in todo:
            name = unique_attachment_name(os.path.basename(source.rstrip(os.sep)), taken)
            target = os.path.join(directory, name)
            if os.path.isdir(source):
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
            taken.add(name.lower())
            added.append(name)
        return added

    def remove_attachments_folder_if_empty(self, meeting_path: str) -> None:
        directory = self.path(attachments_folder(meeting_path))
        try:
            items = os.listdir(directory)
        except OSError:
            return
        if all(i == ".DS_Store" for i in items):
            shutil.rmtree(directory, ignore_errors=True)

    # -------------------------------------------------------------- platforms.yml

    @property
    def platforms_path(self) -> str:
        return os.path.join(self.root, PLATFORMS_FILE)

    def load_platform_instructions(self) -> PlatformInstructions:
        if not os.path.exists(self.platforms_path):
            return PlatformInstructions()
        with open(self.platforms_path, "rb") as f:
            return MF.parse_platforms(f.read().decode("utf-8", errors="replace"))

    def save_platform_instructions(self, p: PlatformInstructions) -> None:
        write_atomic(self.platforms_path, MF.render_platforms(p).encode("utf-8"))
