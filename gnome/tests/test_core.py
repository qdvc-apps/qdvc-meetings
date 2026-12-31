"""The pure core: a port of the macOS edition's CoreTests, the file-format
parity test against the shared sample-workspace/, and the session."""

import glob
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from datetime import date, datetime, time, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(ROOT)
SAMPLE = os.path.join(REPO, "sample-workspace")
sys.path.insert(0, ROOT)

from qdvc import dates as D  # noqa: E402
from qdvc import export as X  # noqa: E402
from qdvc import meeting_file as MF  # noqa: E402
from qdvc import naming as N  # noqa: E402
from qdvc import people as P  # noqa: E402
from qdvc.config import Config  # noqa: E402
from qdvc.formatting import DateBucketer, MeetingFormatter  # noqa: E402
from qdvc.models import LocationKind, Meeting, Note, NoteKind, PlatformInstructions  # noqa: E402
from qdvc.session import Draft, Session  # noqa: E402
from qdvc.ui_prefs import SHORTCUTS, DateFilter, accelerators  # noqa: E402
from qdvc.workspace import Workspace, attachments_folder, unique_attachment_name  # noqa: E402


def d(s):
    return D.parse_date(s)


def t(s):
    return D.parse_time(s)


class DateTests(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(D.iso(D.add_days(d("2024-02-28"), 1)), "2024-02-29")
        self.assertEqual(D.iso(D.add_days(d("2026-12-31"), 1)), "2027-01-01")
        self.assertEqual(D.iso(D.add_months(d("2026-01-31"), 1)), "2026-02-28")
        self.assertEqual(D.iso(D.add_months(d("2026-11-15"), 3)), "2027-02-15")
        self.assertEqual(D.iso(D.add_months(d("2026-01-15"), -1)), "2025-12-15")

    def test_weeks(self):
        monday = d("2026-10-05")
        self.assertEqual(D.start_of_week(d("2026-10-08"), 0), monday)
        self.assertEqual(D.iso(D.start_of_week(d("2026-10-08"), 6)), "2026-10-04")
        self.assertEqual(D.iso(D.start_of_week(d("2026-10-04"), 0)), "2026-09-28")

    def test_parsing(self):
        self.assertIsNone(d("2026-02-30"))
        self.assertIsNone(d("26-02-03"))
        self.assertEqual(D.time_text(t("9:05")), "09:05")
        self.assertEqual(D.time_text(t("14:00:30")), "14:00")
        self.assertIsNone(t("24:00"))
        self.assertIsNone(t("1400"))
        self.assertEqual(D.time_text(D.add_minutes(t("23:30"), 60)), "00:30")


class LocationTests(unittest.TestCase):
    def test_kinds(self):
        K = LocationKind
        cases = {"": K.NONE, "  Room 4.12 ": K.TEXT,
                 "https://teams.microsoft.com/l/meetup-join/19%3ameeting_abc": K.TEAMS,
                 "HTTPS://Teams.Microsoft.com/l/x": K.TEAMS,
                 "https://teams.live.com/meet/123": K.LINK,
                 "https://zoom.us/j/123456": K.ZOOM,
                 "https://us02web.zoom.us/j/123?pwd=x": K.ZOOM,
                 "http://zoom.us/j/1": K.LINK,
                 "https://maps.app.goo.gl/AbC123": K.GOOGLE_MAPS,
                 "https://www.google.com/maps/place/Sydney": K.GOOGLE_MAPS,
                 "https://maps.google.com.au/?q=x": K.GOOGLE_MAPS,
                 "https://goo.gl/maps/xyz": K.GOOGLE_MAPS,
                 "https://www.google.com/search?q=maps": K.LINK,
                 "https://example.com/teams-microsoft": K.LINK,
                 "Zoom room on level 2": K.TEXT}
        for text, kind in cases.items():
            self.assertIs(LocationKind.of(text), kind, text)


class NamingTests(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(N.slugify("Budget review"), "budget-review")
        self.assertEqual(N.slugify("  Q4 Budget — Review!! "), "q4-budget-review")
        self.assertEqual(N.slugify("Café crème with Zoë"), "cafe-creme-with-zoe")
        self.assertEqual(N.slugify("Straße & Ørsted"), "strasse-and-orsted")
        self.assertEqual(N.slugify("Bob's 1:1"), "bobs-1-1")
        self.assertEqual(N.slugify("会议"), "meeting")
        self.assertEqual(N.slugify("R&D"), "r-and-d")
        self.assertEqual(N.slugify("--__--"), "meeting")
        self.assertEqual(N.slugify("Supplier call: Ørsted & Co"), "supplier-call-orsted-and-co")

    def test_length_and_alphabet(self):
        long = N.slugify("Quarterly planning workshop for the regional operations leadership team")
        self.assertEqual(long, "quarterly-planning-workshop-for-the")
        self.assertEqual(len(N.slugify("a" * 60)), 40)
        self.assertEqual(N.slugify("abc def", max_length=3), "abc")
        for s in ["Ünïcødé 2026/10 – planning?", "a/b\\c", "Ελληνικά test", "x\ny\tz"]:
            slug = N.slugify(s)
            self.assertTrue(all(c.isascii() and (c.isalnum() or c == "-") for c in slug), slug)
            self.assertFalse(slug.startswith("-") or slug.endswith("-") or "--" in slug, slug)

    def test_stems_and_paths(self):
        m = Meeting("Budget Review", d("2026-10-05"), t("9:30"))
        self.assertEqual(N.stem(m), "2026-10-05-0930-budget-review")
        self.assertEqual(N.folder(m), "meetings/2026")
        f, s = "meetings/2026", "2026-10-05-0930-budget-review"
        self.assertTrue(N.path_fits(f"{f}/{s}.yml", s, f))
        self.assertTrue(N.path_fits(f"{f}/{s}-3.yml", s, f))
        self.assertFalse(N.path_fits(f"{f}/{s}-x.yml", s, f))
        self.assertFalse(N.path_fits(f"meetings/2025/{s}.yml", s, f))
        self.assertEqual(N.unique_path("a", f, {f"{f}/a.yml", f"{f}/a-2.yml"}), f"{f}/a-3.yml")
        self.assertEqual(N.export_file_name(m, "docx"), "2026-10-05-budget-review-notes.docx")


class PeopleTests(unittest.TestCase):
    def meetings(self):
        day = d("2026-10-01")
        return [
            Meeting("A", day, t("09:00"), people=["Alice Smith", "Bob Jones"]),
            Meeting("B", D.add_days(day, 2), t("09:00"), people=["alice smith", "Carol White"],
                    notes=[Note("Do it", NoteKind.ACTION, ["Erin Brown"]),
                           Note("Hidden", NoteKind.NOTE, ["Zed Hidden"])]),
            Meeting("C", D.add_days(day, 4), t("09:00"), people=["Alice Smith", "Alice Walker"]),
        ]

    def test_index(self):
        index = P.PeopleIndex(self.meetings())
        self.assertEqual([p.name for p in index.all],
                         ["Alice Smith", "Alice Walker", "Bob Jones", "Carol White", "Erin Brown"])
        self.assertEqual(index.person("alice smith").meeting_count, 3)
        self.assertEqual(index.canonical_name("ALICE   smith"), "Alice Smith")
        self.assertEqual(index.canonical_name(" new  person "), "new person")

    def test_suggestions(self):
        index = P.PeopleIndex(self.meetings())
        self.assertEqual([p.name for p in index.suggestions("a")], ["Alice Smith", "Alice Walker"])
        self.assertEqual([p.name for p in index.suggestions("smi")], ["Alice Smith"])
        self.assertEqual(index.suggestions("", {"alice smith"})[0].name, "Alice Walker")
        self.assertEqual(index.assignee_suggestions("", ["Carol White", "Bob Jones"])[:3],
                         ["Carol White", "Bob Jones", "Alice Smith"])
        self.assertTrue(P.name_matches("José García", "garc"))

    def test_short_names_and_rename(self):
        index = P.PeopleIndex(self.meetings())
        self.assertEqual(index.short_name("Bob Jones"), "Bob")
        self.assertEqual(index.short_name("Alice Smith"), "Alice Smith")
        m = self.meetings()[1]
        self.assertEqual(P.renaming(m, "alice smith", "Carol White").people, ["Carol White"])
        self.assertIsNone(P.renaming(m, "nobody", "X"))
        self.assertEqual(P.merge([" a ", "A", "b", ""]), ["a", "b"])


SAMPLE_FILE = """title: Budget review
date: 2026-10-05
time: '14:00'
end_time: 15:00
location: https://teams.microsoft.com/l/meetup-join/19%3ameeting_abc
people:
- Alice Smith
- Bob Jones
description: |-
  Q4 forecast.
  Discretionary spend.
notes:
- text: Forecast is on track.
- text: Freeze spend.
  kind: decision
- text: Send forecast.
  kind: action
  assignees:
  - Alice Smith
  - Erin Brown
  due: 2026-10-10
- Plain string note
custom_key:
  nested: [1, 2]

"""

RENDERED = """title: Budget review
date: 2026-10-05
time: '14:00'
end_time: '15:00'
location: https://teams.microsoft.com/l/meetup-join/19%3ameeting_abc
people:
- Alice Smith
- Bob Jones
description: |-
  Q4 forecast.
  Discretionary spend.
notes:
- text: Forecast is on track.
- text: Freeze spend.
  kind: decision
- text: Send forecast.
  kind: action
  assignees:
  - Alice Smith
  - Erin Brown
  due: 2026-10-10
- text: Plain string note
custom_key:
  nested:
  - 1
  - 2
"""


class MeetingFileTests(unittest.TestCase):
    def test_parse(self):
        m = MF.parse(SAMPLE_FILE, "meetings/2026/x.yml")
        self.assertEqual(m.title, "Budget review")
        self.assertEqual(D.iso(m.date), "2026-10-05")
        self.assertEqual(D.time_text(m.end_time), "15:00")
        self.assertIs(m.location_kind, LocationKind.TEAMS)
        self.assertEqual(m.details, "Q4 forecast.\nDiscretionary spend.")
        self.assertEqual([n.kind for n in m.notes],
                         [NoteKind.NOTE, NoteKind.DECISION, NoteKind.ACTION, NoteKind.NOTE])
        self.assertEqual(m.notes[2].assignees, ["Alice Smith", "Erin Brown"])
        self.assertEqual([e.key for e in m.notes[2].extras], ["due"])
        self.assertEqual(m.notes[3].text, "Plain string note")
        self.assertEqual([e.key for e in m.extras], ["custom_key"])
        self.assertEqual((m.note_count, m.action_item_count, m.decision_count), (4, 1, 1))

    def test_render_round_trip(self):
        m = MF.parse(SAMPLE_FILE)
        text = MF.render(m)
        self.assertEqual(text, RENDERED)
        self.assertTrue(MF.parse(text).same_content(MF.parse(RENDERED)))

    def test_quoting_and_unicode(self):
        m = Meeting("yes", d("2026-01-02"), t("08:00"), location="Café: level 2",
                    people=["Zoë 12", "123"],
                    notes=[Note("- not a list"), Note("  "), Note("a #tag # here"),
                           Note("multi\nline\n", NoteKind.ACTION, ["true"])])
        text = MF.render(m)
        self.assertIn("title: 'yes'", text)
        self.assertIn("Zoë", text)
        back = MF.parse(text)
        self.assertEqual(back.title, "yes")
        self.assertEqual(back.location, "Café: level 2")
        self.assertEqual(back.people, ["Zoë 12", "123"])
        self.assertEqual([n.text for n in back.notes], ["- not a list", "a #tag # here", "multi\nline"])
        self.assertEqual(back.notes[-1].assignees, ["true"])

    def test_errors(self):
        for text in ("title: x\ntime: '10:00'\n", "date: 2026-13-01\ntime: '10:00'\n",
                     "- a\n- b\n", "date: [unclosed\n"):
            with self.assertRaises(MF.MeetingFileError):
                MF.parse(text)
        self.assertEqual(MF.parse("date: 2026-01-01\ntime: 9:00\n").title, "Untitled Meeting")

    def test_platforms(self):
        p = MF.parse_platforms("teams: Use the desktop app.\nzoom: 'Join: via SSO'\nwebex: later\n")
        self.assertEqual((p.teams, p.zoom), ("Use the desktop app.", "Join: via SSO"))
        self.assertEqual(MF.render_platforms(p),
                         "teams: Use the desktop app.\nzoom: 'Join: via SSO'\nwebex: later\n")
        self.assertEqual(MF.render_platforms(PlatformInstructions()), "{}\n")
        self.assertEqual(MF.parse_platforms("{}\n"), PlatformInstructions())
        self.assertEqual(MF.parse_platforms(""), PlatformInstructions())


class ParityTests(unittest.TestCase):
    """The macOS edition wrote sample-workspace/; re-rendering it here must
    give the same bytes, so the two editions can share a workspace."""

    def test_sample_workspace_round_trips_byte_for_byte(self):
        files = sorted(glob.glob(os.path.join(SAMPLE, "meetings", "*", "*.yml")))
        self.assertGreaterEqual(len(files), 9)
        for path in files:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(MF.render(MF.parse(text)), text, path)
        with open(os.path.join(SAMPLE, "platforms.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(MF.render_platforms(MF.parse_platforms(text)), text)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="meetings-test-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def exists(self, rel):
        return os.path.exists(os.path.join(self.root, rel))

    def test_save_rename_and_load(self):
        ws = Workspace(self.root)
        self.assertFalse(Workspace.looks_like_workspace(self.root))
        ws.ensure_layout()
        self.assertTrue(Workspace.looks_like_workspace(self.root))
        a = ws.save(Meeting("Design sync", d("2026-10-05"), t("16:30")))
        self.assertEqual(a.relative_path, "meetings/2026/2026-10-05-1630-design-sync.yml")
        b = ws.save(Meeting("Design Sync!", d("2026-10-05"), t("16:30")))
        self.assertEqual(b.relative_path, "meetings/2026/2026-10-05-1630-design-sync-2.yml")
        b.people = ["Alice"]
        b = ws.save(b)
        self.assertEqual(b.relative_path, "meetings/2026/2026-10-05-1630-design-sync-2.yml")
        a.date, a.title = d("2027-01-04"), "Kick-off"
        a = ws.save(a)
        self.assertEqual(a.relative_path, "meetings/2027/2027-01-04-1630-kick-off.yml")
        self.assertFalse(self.exists("meetings/2026/2026-10-05-1630-design-sync.yml"))
        result = ws.load()
        self.assertEqual(result.failures, [])
        self.assertEqual({m.id for m in result.meetings}, {a.id, b.id})
        with open(os.path.join(self.root, "meetings/2026/bad.yml"), "w") as f:
            f.write("date: nope\n")
        again = ws.load()
        self.assertEqual(len(again.meetings), 2)
        self.assertEqual([x.relative_path for x in again.failures], ["meetings/2026/bad.yml"])
        b.date = d("2027-02-01")
        b = ws.save(b)
        self.assertTrue(self.exists("meetings/2026"))
        os.unlink(os.path.join(self.root, "meetings/2026/bad.yml"))
        ws.forget("meetings/2026/bad.yml")
        self.assertFalse(self.exists("meetings/2026"))

    def test_attachments(self):
        ws = Workspace(self.root)
        ws.ensure_layout()
        m = ws.save(Meeting("Site visit", d("2026-10-07"), t("11:00")))
        self.assertEqual(attachments_folder(m.relative_path), "meetings/2026/2026-10-07-1100-site-visit")
        src = os.path.join(self.root, "src")
        os.makedirs(src)
        photo, config = os.path.join(src, "Photo.PNG"), os.path.join(src, "config.yml")
        with open(photo, "wb") as f:
            f.write(b"png")
        with open(config, "w") as f:
            f.write("date: 2026-01-01\ntime: '09:00'\n")
        self.assertEqual(ws.add_attachments([photo, config], m.relative_path), ["Photo.PNG", "config.yml"])
        self.assertEqual(ws.add_attachments([photo], m.relative_path), ["Photo 2.PNG"])
        inside = ws.path("meetings/2026/2026-10-07-1100-site-visit/Photo.PNG")
        self.assertEqual(ws.add_attachments([inside], m.relative_path), [])
        result = ws.load()
        self.assertEqual(len(result.meetings), 1)
        names = [a.name for a in result.attachments[m.relative_path]]
        self.assertEqual(names, ["config.yml", "Photo 2.PNG", "Photo.PNG"])
        self.assertEqual(result.attachments[m.relative_path][0].size, 31)
        m.title, m.date = "Site walk", d("2027-03-01")
        m = ws.save(m)
        self.assertEqual(m.relative_path, "meetings/2027/2027-03-01-1100-site-walk.yml")
        self.assertEqual(len(ws.attachments(m.relative_path)), 3)
        self.assertFalse(self.exists("meetings/2026"))
        os.makedirs(ws.path("meetings/2027/2027-03-02-0900-x"))
        other = ws.save(Meeting("X", d("2027-03-02"), t("09:00")))
        self.assertEqual(other.relative_path, "meetings/2027/2027-03-02-0900-x-2.yml")
        for a in ws.attachments(m.relative_path):
            os.unlink(ws.path(a.relative_path))
        ws.remove_attachments_folder_if_empty(m.relative_path)
        self.assertFalse(self.exists("meetings/2027/2027-03-01-1100-site-walk"))
        self.assertEqual(unique_attachment_name("notes", {"notes", "notes 2"}), "notes 3")

    def test_platforms_file(self):
        ws = Workspace(self.root)
        self.assertEqual(ws.load_platform_instructions(), PlatformInstructions())
        ws.save_platform_instructions(PlatformInstructions(teams="Desktop app."))
        with open(ws.platforms_path) as f:
            self.assertEqual(f.read(), "teams: Desktop app.\n")
        self.assertEqual(ws.load_platform_instructions().teams, "Desktop app.")

    def test_writes_keep_the_file_mode(self):
        ws = Workspace(self.root)
        ws.ensure_layout()
        m = ws.save(Meeting("Mode", d("2026-10-07"), t("11:00")))
        path = ws.path(m.relative_path)
        os.chmod(path, 0o644)
        m.details = "changed"
        ws.save(m)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o644)


class BucketTests(unittest.TestCase):
    def test_buckets(self):
        b = DateBucketer(d("2026-10-07"), first_weekday=0)   # Wednesday

        def title(s):
            return b.bucket(d(s)).title
        expected = {"2026-10-07": "Today", "2026-10-08": "Tomorrow", "2026-10-10": "Saturday",
                    "2026-10-11": "Sunday", "2026-10-12": "Next Week",
                    "2026-10-19": "Later This Month", "2026-11-02": "November",
                    "2027-01-02": "January 2027", "2026-10-06": "Yesterday",
                    "2026-10-05": "Monday", "2026-09-28": "Last Week", "2026-10-01": "Last Week",
                    "2026-09-20": "September", "2025-12-20": "December 2025"}
        for day, want in expected.items():
            self.assertEqual(title(day), want, day)


def export_meeting():
    return Meeting("Budget review", d("2026-10-05"), t("14:00"), t("15:00"),
                   location="https://teams.microsoft.com/l/x", people=["Alice Smith", "Bob Jones"],
                   details="Q4 forecast.",
                   notes=[Note("Forecast is on track."), Note("Freeze spend.", NoteKind.DECISION),
                          Note("Send forecast.\nBy Friday.", NoteKind.ACTION,
                               ["Alice Smith", "Erin Brown"]),
                          Note("Book room.", NoteKind.ACTION), Note("   ")])


class ExportTests(unittest.TestCase):
    fmt = MeetingFormatter()

    def test_plain_text(self):
        self.assertEqual(X.plain_text(export_meeting(), self.fmt), """Budget review
Monday 5 October 2026, 14:00-15:00
Location: Microsoft Teams (https://teams.microsoft.com/l/x)
People: Alice Smith, Bob Jones

Q4 forecast.

Notes
- Forecast is on track.
- DECISION: Freeze spend.
- ACTION (Alice Smith, Erin Brown): Send forecast.
  By Friday.
- ACTION: Book room.

Action items
- Alice Smith, Erin Brown: Send forecast.
  By Friday.
- Unassigned: Book room.
""")

    def test_markdown(self):
        md = X.markdown(export_meeting(), self.fmt)
        self.assertTrue(md.startswith("# Budget review\n\n- **When:** "), md)
        self.assertIn("- **Location:** [Microsoft Teams](https://teams.microsoft.com/l/x)\n", md)
        self.assertIn("- **Decision:** Freeze spend.\n", md)
        self.assertIn("- **Action (Alice Smith, Erin Brown):** Send forecast.\n  By Friday.\n", md)
        self.assertIn("## Action items\n\n- **Alice Smith, Erin Brown:** Send forecast.", md)
        empty = export_meeting()
        empty.notes = []
        self.assertIn("## Notes\n\nNo notes.\n", X.markdown(empty, self.fmt))
        self.assertNotIn("Action items", X.markdown(empty, self.fmt))

    def test_docx(self):
        data = X.docx(export_meeting(), self.fmt, datetime(2026, 9, 21, 12, tzinfo=timezone.utc))
        self.assertEqual(data[:4], b"PK\x03\x04")
        with zipfile.ZipFile(__import__("io").BytesIO(data)) as z:
            self.assertEqual(z.testzip(), None)
            names = z.namelist()
            doc = z.read("word/document.xml").decode()
            rels = z.read("word/_rels/document.xml.rels").decode()
        self.assertIn("[Content_Types].xml", names)
        self.assertIn('<w:pStyle w:val="ListBullet"/>', doc)
        self.assertIn('Send forecast.</w:t><w:br/><w:t xml:space="preserve">By Friday.', doc)
        self.assertIn('TargetMode="External"', rels)
        self.assertEqual(X.xml_escape('a<b & "c"\x01'), "a&lt;b &amp; &quot;c&quot;")

    def test_search_and_duplicate(self):
        m = export_meeting()
        self.assertTrue(m.matches("erin"))
        self.assertTrue(m.matches("budget FORECAST"))
        self.assertFalse(m.matches("budget nothing"))
        self.assertTrue(m.matches(""))
        self.assertTrue(m.involves("erin brown"))
        self.assertEqual(D.iso(m.duplicated().date), "2026-10-12")
        self.assertEqual(m.duplicated().notes, [])

    def test_twelve_hour_and_month_first(self):
        us = MeetingFormatter(month_first=True, clock24=False)
        self.assertEqual(us.long_date(d("2026-10-05")), "Monday, October 5, 2026")
        self.assertEqual(us.time(t("14:05")), "2:05\u202fPM")
        self.assertIn("2:00 PM-3:00 PM", X.plain_text(export_meeting(), us))


class FakeScheduler:
    def __init__(self):
        self.pending = {}
        self.n = 0

    def __call__(self, _ms, fn):
        self.n += 1
        self.pending[self.n] = fn
        return self.n

    def cancel(self, handle):
        self.pending.pop(handle, None)

    def run(self):
        for k in list(self.pending):
            self.pending.pop(k)()


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="meetings-session-")
        self.ws = os.path.join(self.tmp, "ws")
        shutil.copytree(SAMPLE, self.ws)
        self.trashed = []
        self.sched = FakeScheduler()
        self.events = []
        self.s = Session(Config.in_memory(), scheduler=self.sched,
                         trash=self.fake_trash,
                         today=lambda: date(2026, 10, 7))
        self.s.connect(lambda e, p: self.events.append((e, p)))
        self.s.open(self.ws)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fake_trash(self, path):
        self.trashed.append(path)
        bin_ = os.path.join(self.tmp, "trash", str(len(self.trashed)))
        os.makedirs(bin_)
        shutil.move(path, bin_)

    def find(self, title):
        return next(m for m in self.s.meetings if m.title == title)

    def read(self, m):
        with open(os.path.join(self.ws, m.relative_path), encoding="utf-8") as f:
            return f.read()

    def test_open_lists_and_counts(self):
        s = self.s
        self.assertEqual(len(s.meetings), 9)
        self.assertEqual(s.failures, [])
        self.assertEqual(s.count(DateFilter.TODAY), 1)
        self.assertEqual(s.count(DateFilter.UPCOMING), 4)
        self.assertEqual(s.count(DateFilter.PAST), 5)
        titles = [b.title for b, _ in s.list_sections()]
        self.assertEqual(titles, ["Today", "Tomorrow", "Later This Month", "November"])
        s.select_sidebar(("dates", DateFilter.PAST))
        self.assertEqual(s.list_meetings()[0].title, "Weekly sync")
        self.assertEqual(s.list_title, "Past")
        kick = self.find("Project kick-off")
        self.assertEqual([a.name for a in s.attachments[kick.id]], ["Agenda.pdf", "Whiteboard photo.png"])
        self.assertEqual(s.instructions_for(self.find("Design review"))[0].value, "zoom")
        s.select_person("erin brown")
        self.assertEqual(s.list_title, "Erin Brown")
        self.assertEqual(len(s.list_meetings()), 3)
        s.select_sidebar(("dates", DateFilter.ALL))
        s.set_search("hard hats")
        self.assertEqual([m.title for m in s.list_meetings()], ["Site visit"])

    def test_note_typing_is_debounced_and_blank_notes_are_not_written(self):
        s = self.s
        m = self.find("Design review")
        s.select(m.id)
        nid = s.add_note()
        self.assertNotIn("notes:", self.read(m))
        s.set_note_text(m.id, nid, "Use the new palette")
        self.assertNotIn("palette", self.read(m))
        self.sched.run()
        self.assertIn("- text: Use the new palette", self.read(m))
        s.note_submitted(m.id, nid)
        blank = s.selected.notes[-1]
        self.assertTrue(blank.is_blank)
        s.note_submitted(m.id, blank.id)
        self.assertEqual(len(s.selected.notes), 1)
        s.set_note_kind(m.id, nid, NoteKind.ACTION)
        s.set_assignees(m.id, nid, ["alice smith", "New Person"])
        self.assertIn("  assignees:\n  - Alice Smith\n  - New Person\n", self.read(m))
        self.assertIsNotNone(s.people.person("new person"))
        s.undo()
        self.assertNotIn("assignees", self.read(m))
        s.undo()
        self.assertNotIn("kind: action", self.read(m))
        s.redo()
        self.assertIn("kind: action", self.read(m))

    def test_moving_notes(self):
        s = self.s
        m = self.find("Project kick-off")
        s.select(m.id)
        first, second = m.notes[0].id, m.notes[1].id
        s.move_note(m.id, first, 1)
        self.assertEqual([n.id for n in s.selected.notes][:2], [second, first])
        s.move_note_to(m.id, first, 3)
        self.assertEqual(s.selected.notes[-1].id, first)
        self.assertTrue(self.read(s.selected).endswith(
            "- text: Scope agreed as in the proposal, minus the reporting module.\n"))
        s.undo()
        s.undo()
        self.assertEqual(s.selected.notes[0].id, first)

    def test_edit_rename_and_move(self):
        s = self.s
        m = self.find("Site visit")
        old = m.relative_path
        draft = s.edit_draft(m.id)
        draft.title, draft.date = "Site walk", d("2026-10-09")
        s.commit_editor(m.id, draft)
        m = s.meeting(m.id)
        self.assertEqual(m.relative_path, "meetings/2026/2026-10-09-1100-site-walk.yml")
        self.assertFalse(os.path.exists(os.path.join(self.ws, old)))
        s.move_meeting(m.id, d("2026-10-12"))
        self.assertEqual(s.meeting(m.id).relative_path, "meetings/2026/2026-10-12-1100-site-walk.yml")
        s.undo()
        self.assertEqual(s.meeting(m.id).relative_path, "meetings/2026/2026-10-09-1100-site-walk.yml")
        kick = self.find("Project kick-off")
        draft = s.edit_draft(kick.id)
        draft.title = "Project kick-off meeting"
        s.commit_editor(kick.id, draft)
        self.assertEqual(len(s.attachments[kick.id]), 2)
        self.assertTrue(os.path.isdir(os.path.join(
            self.ws, "meetings/2026/2026-09-14-1000-project-kick-off-meeting")))

    def test_new_duplicate_and_delete_with_undo(self):
        s = self.s
        draft = s.new_meeting_draft(d("2026-10-21"))
        self.assertEqual((draft.start, draft.end, draft.has_end), (time(9), time(10), True))
        draft.title = "Retro"
        draft.people = ["carol white", "Carol White", "Zed"]
        mid = s.commit_editor(None, draft)
        m = s.meeting(mid)
        self.assertEqual(m.people, ["carol white", "Zed"])
        self.assertEqual(s.selected_id, mid)
        s.duplicate_meeting(mid)
        dup = s.selected
        self.assertEqual(D.iso(dup.date), "2026-10-28")
        s.delete_meeting(dup.id)
        self.assertIsNone(s.meeting(dup.id))
        toast = [p for e, p in self.events if e == "toast"][-1]
        toast.on_button()
        self.assertIsNotNone(s.meeting(dup.id))
        s.delete_meeting(dup.id)
        toast = [p for e, p in self.events if e == "toast"][-1]
        s.refresh()     # a refresh while the notification is up keeps it hidden
        self.assertIsNone(s.meeting(dup.id))
        toast.on_dismissed()
        self.assertEqual(self.trashed, [os.path.join(self.ws, dup.relative_path)])
        kick = self.find("Project kick-off")
        s.delete_meeting(kick.id)
        s.commit_pending_trash()
        self.assertEqual(len(self.trashed), 3)

    def test_attachments_and_rename_person(self):
        s = self.s
        m = self.find("Design review")
        f = os.path.join(self.tmp, "slides.pdf")
        with open(f, "wb") as fh:
            fh.write(b"%PDF")
        self.assertEqual(s.add_attachments(m.id, [f]), ["slides.pdf"])
        a = s.attachments[m.id][0]
        s.remove_attachment(m.id, a)
        self.assertNotIn(m.id, s.attachments)
        [p for e, p in self.events if e == "toast"][-1].on_dismissed()
        self.assertFalse(os.path.isdir(os.path.join(self.ws, attachments_folder(m.relative_path))))
        s.rename_person("alice smith", "Alicia Smith")
        self.assertIsNone(s.people.person("alice smith"))
        self.assertEqual(s.people.person("alicia smith").meeting_count, 6)
        self.assertIn("- Alicia Smith", self.read(self.find("Project kick-off")))

    def test_view_modes_and_show_in_list(self):
        s = self.s
        s.set_view_mode("calendar")
        self.assertIsNone(s.sidebar)
        cal = s.calendar_meetings()
        self.assertEqual(len(cal[d("2026-10-07")]), 1)
        old = self.find("Weekly sync")
        s.show_in_list(old.id)
        self.assertEqual(s.view_mode, "list")
        self.assertEqual(s.sidebar, ("dates", DateFilter.PAST))
        self.assertEqual(s.selected_id, old.id)
        self.assertIn(("scroll-to", old.id), self.events)

    def test_platform_instructions_and_exports(self):
        s = self.s
        s.set_instructions(list(__import__("qdvc.models", fromlist=["x"]).ConferencePlatform)[0], "")
        with open(os.path.join(self.ws, "platforms.yml")) as f:
            self.assertTrue(f.read().startswith("zoom:"))
        m = self.find("Supplier call: Ørsted & Co")
        out = os.path.join(self.tmp, s.export_name(m.id, "docx"))
        s.export_docx(m.id, out)
        self.assertTrue(zipfile.is_zipfile(out))
        self.assertIn("ACTION (Erin Brown): Send revised scope by Friday.\n  Copy finance.",
                      s.plain_text(m.id))

    def test_external_edit_is_picked_up_on_refresh(self):
        s = self.s
        m = self.find("Café catch-up")
        path = os.path.join(self.ws, m.relative_path)
        with open(path, "a", encoding="utf-8") as f:
            f.write("description: Bring the book.\n")
        os.utime(path, (1, 1))
        s.refresh()
        self.assertEqual(s.meeting(m.id).details, "Bring the book.")


class ShortcutTests(unittest.TestCase):
    def test_table(self):
        accels = accelerators()
        self.assertEqual(accels["win.new-meeting"], ["<Control>n"])
        self.assertIn("win.undo", accelerators(local=True))
        seen = {}
        for _section, items in SHORTCUTS:
            for s in items:
                for a in s.accels:
                    self.assertNotIn(a, seen, f"{a} is used twice")
                    seen[a] = s.title


if __name__ == "__main__":
    unittest.main()
