"""Exports of a meeting's notes: plain text for an email, Markdown, and a
Word document (the macOS edition's ``Export.swift``, ``DOCX.swift`` and
``Zip.swift``). The content is a short header, the notes in their order with
decisions and action items labelled, and a recap of the action items."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone

from .formatting import MeetingFormatter
from .models import NoteKind
from .people import merge


@dataclass
class Item:
    kind: NoteKind
    text: str
    assignees: list[str]


class ExportContent:
    def __init__(self, m, formatter: MeetingFormatter, plain: bool = False):
        self.title = m.title
        self.when = tidy_spaces(formatter.when(m, dash="-" if plain else "\u2013"))
        self.location = formatter.location_line(m)
        self.location_url = m.location.strip() if m.location_kind.is_link else None
        self.people = merge(m.people)
        self.details = m.details.strip()
        self.items = [Item(n.kind, n.text.strip(), merge(n.active_assignees))
                      for n in m.written_notes]

    @property
    def action_items(self):
        return [i for i in self.items if i.kind is NoteKind.ACTION]


def tidy_spaces(s: str) -> str:
    """Formatters use no-break and narrow no-break spaces; use plain spaces."""
    return s.replace("\u202f", " ").replace("\u00a0", " ")


def label(item: Item, plain: bool) -> str:
    """"DECISION: ", "ACTION (Alice Smith): " in plain text; "Decision: ",
    "Action (Alice Smith): " otherwise; "" for a plain note."""
    if item.kind is NoteKind.NOTE:
        return ""
    if item.kind is NoteKind.DECISION:
        return "DECISION: " if plain else "Decision: "
    base = "ACTION" if plain else "Action"
    return f"{base}: " if not item.assignees else f"{base} ({', '.join(item.assignees)}): "


def owner(item: Item) -> str:
    return ", ".join(item.assignees) if item.assignees else "Unassigned"


def bullet(text: str) -> str:
    """"- " and the text, with any further lines indented to line up."""
    return "- " + "\n  ".join(text.split("\n"))


def plain_text(m, formatter: MeetingFormatter | None = None) -> str:
    c = ExportContent(m, formatter or MeetingFormatter(), plain=True)
    lines = [c.title, c.when]
    if c.location:
        lines.append(f"Location: {c.location}")
    if c.people:
        lines.append(f"People: {', '.join(c.people)}")
    if c.details:
        lines += ["", c.details]
    lines += ["", "Notes"]
    if not c.items:
        lines.append("No notes.")
    for item in c.items:
        lines.append(bullet(label(item, True) + item.text))
    if c.action_items:
        lines += ["", "Action items"]
        for item in c.action_items:
            lines.append(bullet(owner(item) + ": " + item.text))
    return "\n".join(lines) + "\n"


def markdown(m, formatter: MeetingFormatter | None = None) -> str:
    c = ExportContent(m, formatter or MeetingFormatter())
    lines = [f"# {' '.join(c.title.splitlines())}", "", f"- **When:** {c.when}"]
    if c.location:
        if c.location_url:
            service = m.location_kind.service_name or c.location_url
            text = service.replace("[", "\\[").replace("]", "\\]")
            lines.append(f"- **Location:** [{text}]({c.location_url})")
        else:
            lines.append(f"- **Location:** {c.location}")
    if c.people:
        lines.append(f"- **People:** {', '.join(c.people)}")
    if c.details:
        lines += ["", c.details]
    lines += ["", "## Notes", ""]
    if not c.items:
        lines.append("No notes.")
    for item in c.items:
        lab = label(item, False)
        lines.append(bullet((f"**{lab[:-1]}** " if lab else "") + item.text))
    if c.action_items:
        lines += ["", "## Action items", ""]
        for item in c.action_items:
            lines.append(bullet(f"**{owner(item)}:** " + item.text))
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ Word

def xml_escape(s: str) -> str:
    """XML-escapes text and drops characters XML 1.0 cannot hold."""
    out = []
    for ch in s:
        if ch == "&":
            out.append("&amp;")
        elif ch == "<":
            out.append("&lt;")
        elif ch == ">":
            out.append("&gt;")
        elif ch == '"':
            out.append("&quot;")
        elif ch == "'":
            out.append("&apos;")
        else:
            v = ord(ch)
            if v in (0x9, 0xA, 0xD) or 0x20 <= v <= 0xD7FF or 0xE000 <= v <= 0xFFFD \
                    or 0x10000 <= v <= 0x10FFFF:
                out.append(ch)
    return "".join(out)


class _Body:
    def __init__(self):
        self.paragraphs, self.links = [], []

    def paragraph(self, runs, style=None, space_before=False):
        ppr = ""
        if style:
            ppr += f'<w:pStyle w:val="{style}"/>'
        if space_before:
            ppr += '<w:spacing w:before="160"/>'
        xml = "<w:p>" + (f"<w:pPr>{ppr}</w:pPr>" if ppr else "")
        for kind, text, *rest in runs:
            if kind == "text":
                xml += self._run(text, "")
            elif kind == "bold":
                xml += self._run(text, "<w:b/>")
            elif kind == "italic":
                xml += self._run(text, "<w:i/>")
            elif kind == "link":
                self.links.append(rest[0])
                xml += (f'<w:hyperlink r:id="rIdLink{len(self.links)}" w:history="1">'
                        + self._run(text, '<w:rStyle w:val="Hyperlink"/>') + "</w:hyperlink>")
        self.paragraphs.append(xml + "</w:p>")

    @staticmethod
    def _run(s, props):
        xml = "<w:r>" + (f"<w:rPr>{props}</w:rPr>" if props else "")
        for i, line in enumerate(s.split("\n")):
            if i:
                xml += "<w:br/>"
            xml += f'<w:t xml:space="preserve">{xml_escape(line)}</w:t>'
        return xml + "</w:r>"

    def document_xml(self):
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<w:body>{"".join(self.paragraphs)}'
                '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
                'w:header="708" w:footer="708" w:gutter="0"/>'
                '</w:sectPr></w:body></w:document>')

    def rels_xml(self):
        rels = ('<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/'
                'officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                '<Relationship Id="rIdNumbering" Type="http://schemas.openxmlformats.org/'
                'officeDocument/2006/relationships/numbering" Target="numbering.xml"/>')
        for i, url in enumerate(self.links, 1):
            rels += (f'<Relationship Id="rIdLink{i}" Type="http://schemas.openxmlformats.org/'
                     'officeDocument/2006/relationships/hyperlink" '
                     f'Target="{xml_escape(url)}" TargetMode="External"/>')
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                f'relationships">{rels}</Relationships>')


CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.wordprocessingml.numbering+xml"/>'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-'
    'package.core-properties+xml"/>'
    '</Types>')

PACKAGE_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships/officeDocument" Target="word/document.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/'
    'relationships/metadata/core-properties" Target="docProps/core.xml"/>'
    '</Relationships>')

STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:docDefaults><w:rPrDefault><w:rPr>'
    '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/>'
    '<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="80" w:line="264" w:lineRule="auto"/></w:pPr>'
    '</w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>'
    '<w:qFormat/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>'
    '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:spacing w:after="120"/><w:contextualSpacing/></w:pPr>'
    '<w:rPr><w:rFonts w:ascii="Calibri Light" w:hAnsi="Calibri Light"/><w:kern w:val="28"/>'
    '<w:sz w:val="52"/><w:szCs w:val="52"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
    '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:keepLines/>'
    '<w:spacing w:before="280" w:after="80"/><w:outlineLvl w:val="0"/></w:pPr>'
    '<w:rPr><w:rFonts w:ascii="Calibri Light" w:hAnsi="Calibri Light"/><w:color w:val="2F5496"/>'
    '<w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="ListBullet"><w:name w:val="List Bullet"/>'
    '<w:basedOn w:val="Normal"/><w:qFormat/><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr>'
    '<w:spacing w:after="60"/></w:pPr></w:style>'
    '<w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont">'
    '<w:name w:val="Default Paragraph Font"/><w:uiPriority w:val="1"/><w:semiHidden/></w:style>'
    '<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/>'
    '<w:basedOn w:val="DefaultParagraphFont"/><w:rPr><w:color w:val="0563C1"/>'
    '<w:u w:val="single"/></w:rPr></w:style>'
    '</w:styles>')

NUMBERING = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="singleLevel"/>'
    '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="\u2022"/>'
    '<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr></w:lvl>'
    '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
    '</w:numbering>')


def _core_properties(title: str, created: datetime) -> str:
    stamp = created.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/'
            'metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{xml_escape(title)}</dc:title><dc:creator>QDVC Meetings</dc:creator>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{stamp}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{stamp}</dcterms:modified>'
            '</cp:coreProperties>')


def docx(m, formatter: MeetingFormatter | None = None, created: datetime | None = None) -> bytes:
    """A Word document using the built-in Title, Heading 1, List Bullet and
    Hyperlink styles, as stored (uncompressed) ZIP entries."""
    c = ExportContent(m, formatter or MeetingFormatter())
    created = created or datetime.now(timezone.utc)
    body = _Body()
    body.paragraph([("text", c.title)], style="Title")
    body.paragraph([("text", c.when)])
    if c.location:
        if c.location_url:
            service = m.location_kind.service_name
            if service:
                body.paragraph([("bold", "Location: "), ("text", f"{service} ("),
                                ("link", c.location_url, c.location_url), ("text", ")")])
            else:
                body.paragraph([("bold", "Location: "), ("link", c.location_url, c.location_url)])
        else:
            body.paragraph([("bold", "Location: "), ("text", c.location)])
    if c.people:
        body.paragraph([("bold", "People: "), ("text", ", ".join(c.people))])
    if c.details:
        body.paragraph([("text", c.details)], space_before=True)
    body.paragraph([("text", "Notes")], style="Heading1")
    if not c.items:
        body.paragraph([("italic", "No notes.")])
    for item in c.items:
        lab = label(item, False)
        runs = [("bold", lab)] if lab else []
        body.paragraph(runs + [("text", item.text)], style="ListBullet")
    if c.action_items:
        body.paragraph([("text", "Action items")], style="Heading1")
        for item in c.action_items:
            body.paragraph([("bold", owner(item) + ": "), ("text", item.text)], style="ListBullet")

    utc = created.astimezone(timezone.utc)
    stamp = (max(1980, min(2107, utc.year)), utc.month, utc.day, utc.hour, utc.minute, utc.second)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name, text in (("[Content_Types].xml", CONTENT_TYPES), ("_rels/.rels", PACKAGE_RELS),
                           ("docProps/core.xml", _core_properties(c.title, created)),
                           ("word/document.xml", body.document_xml()),
                           ("word/_rels/document.xml.rels", body.rels_xml()),
                           ("word/styles.xml", STYLES), ("word/numbering.xml", NUMBERING)):
            info = zipfile.ZipInfo(name, stamp)
            info.compress_type = zipfile.ZIP_STORED
            info.flag_bits |= 0x800
            z.writestr(info, text.encode("utf-8"))
    return buf.getvalue()
