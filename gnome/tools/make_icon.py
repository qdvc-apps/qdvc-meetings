#!/usr/bin/env python3
"""Generate the GNOME edition's icons.

    python3 tools/make_icon.py            # writes data/icons/hicolor/...
    python3 tools/make_icon.py --preview  # also build/icon-preview.png (needs rsvg-convert)

The app icon follows the macOS edition's (a calendar card sealed with a blue
two-person badge, in its "Lagoon" blues) in GNOME's idiom: a flat white card
with a soft bottom edge for thickness, on the 128 × 128 app icon grid. The
symbolic icons are 16 × 16 single-colour shapes, recoloured by GTK.

Writes:
  data/icons/hicolor/scalable/apps/qdvc.Meetings.svg
  data/icons/hicolor/symbolic/apps/qdvc.Meetings-symbolic.svg
  data/icons/hicolor/scalable/actions/meetings-*-symbolic.svg
"""

import argparse
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICONS = os.path.join(ROOT, "data", "icons", "hicolor")
APP_ID = "qdvc.Meetings"

LAGOON_LIGHT, LAGOON, LAGOON_DEEP = "#5C9FD0", "#2F8BE6", "#1A5FB0"
INK = "#241f31"


def app_icon() -> str:
    x0, y0, w, h, r = 14, 16, 100, 96, 14
    head = 30
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">',
        "<defs>",
        '<linearGradient id="head" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{LAGOON_LIGHT}"/><stop offset="1" stop-color="{LAGOON}"/>'
        "</linearGradient>",
        '<linearGradient id="seal" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="#4fa3f0"/><stop offset="1" stop-color="{LAGOON_DEEP}"/>'
        "</linearGradient>",
        "</defs>",
        # Thickness, then the card.
        f'<rect x="{x0}" y="{y0 + 6}" width="{w}" height="{h}" rx="{r}" fill="#c0bfbc"/>',
        f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" rx="{r}" fill="#ffffff"/>',
        # The calendar's header band.
        f'<path d="M{x0} {y0 + r} a{r} {r} 0 0 1 {r} -{r} h{w - 2 * r} a{r} {r} 0 0 1 {r} {r} '
        f'v{head - r} h-{w} z" fill="url(#head)"/>',
        # Binder rings.
        f'<rect x="38" y="8" width="8" height="18" rx="4" fill="#deddda"/>',
        f'<rect x="82" y="8" width="8" height="18" rx="4" fill="#deddda"/>',
    ]
    # Note lines: a plain note, a decision, an action item.
    lines = [(58, 66, "#c0bfbc"), (72, 52, "#c0bfbc"), (86, 40, "#c0bfbc")]
    for y, length, colour in lines:
        out.append(f'<circle cx="30" cy="{y}" r="3.5" fill="{LAGOON}"/>')
        out.append(f'<rect x="40" y="{y - 3}" width="{length}" height="6" rx="3" fill="{colour}"/>')
    # The seal: a two-person badge.
    cx, cy, sr = 92, 92, 26
    out += [
        f'<circle cx="{cx}" cy="{cy + 3}" r="{sr}" fill="{LAGOON_DEEP}" opacity="0.35"/>',
        f'<circle cx="{cx}" cy="{cy}" r="{sr}" fill="url(#seal)"/>',
        f'<circle cx="{cx}" cy="{cy}" r="{sr - 3}" fill="none" stroke="#ffffff" '
        'stroke-opacity="0.45" stroke-width="2"/>',
        # Back person, then front person.
        f'<circle cx="{cx + 8}" cy="{cy - 7}" r="6" fill="#ffffff" opacity="0.8"/>',
        f'<path d="M{cx - 1} {cy + 14} a9 9 0 0 1 18 0 z" fill="#ffffff" opacity="0.8"/>',
        f'<circle cx="{cx - 5}" cy="{cy - 4}" r="7" fill="#ffffff"/>',
        f'<path d="M{cx - 17} {cy + 16} a12 11 0 0 1 24 0 z" fill="#ffffff"/>',
        "</svg>",
    ]
    return "\n".join(out) + "\n"


def symbolic(body: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">'
            f'<g fill="{INK}">{body}</g></svg>\n')


SYMBOLIC = {
    # The app: a calendar page with two people.
    f"{APP_ID}-symbolic": (
        '<path d="M3 1h1.5v2H3zM11.5 1H13v2h-1.5z"/>'
        '<path d="M2.5 2h11A1.5 1.5 0 0 1 15 3.5v3h-1.5V5h-11v7.5H7V14H2.5A1.5 1.5 0 0 1 1 12.5v-9'
        'A1.5 1.5 0 0 1 2.5 2z"/>'
        '<circle cx="10" cy="9.5" r="1.6"/><path d="M7.5 15a2.5 2.5 0 0 1 5 0z"/>'
        '<circle cx="13.5" cy="9" r="1.3" opacity=".7"/><path d="M12.6 12.2a2.2 2.2 0 0 1 3.4 1.8V15h-2.4'
        'a3.4 3.4 0 0 0-1-2.8z" opacity=".7"/>'),
    # Today: a calendar page with one day marked.
    "meetings-today-symbolic": (
        '<path d="M3 0h2v2H3zM11 0h2v2h-2z"/>'
        '<path d="M2.5 1h11A1.5 1.5 0 0 1 15 2.5v11a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 1 13.5v-11'
        'A1.5 1.5 0 0 1 2.5 1zM3 5v8h10V5z"/><rect x="5" y="7" width="4" height="4" rx="1"/>'),
    # All meetings: a stack of cards.
    "meetings-all-symbolic": (
        '<rect x="3" y="1" width="10" height="1.5" rx=".75"/><rect x="2" y="3.5" width="12" height="1.5" rx=".75"/>'
        '<path d="M2.5 6h11A1.5 1.5 0 0 1 15 7.5v6a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 1 13.5v-6'
        'A1.5 1.5 0 0 1 2.5 6zM3 8v5h10V8z"/>'),
    # Google Maps: a folded map.
    "meetings-map-symbolic": (
        '<path d="M1 3l4.5-2 5 2L15 1v12l-4.5 2-5-2L1 15zm1.5 1v8.7l2.5-1.1V2.9zm4 -1.1v8.7l3 1.2V4.1z'
        'm4.5 1.2v8.6l2.5-1.1V2.9z"/>'),
    # A plain note: a small dot.
    "meetings-note-symbolic": '<circle cx="8" cy="8" r="2.6"/>',
    # An action item: a ticked box and two lines.
    "meetings-action-symbolic": (
        '<path d="M2.5 2h6A1.5 1.5 0 0 1 10 3.5V5H8.5V3.5h-6v6h6V9H10v.5A1.5 1.5 0 0 1 8.5 11h-6'
        'A1.5 1.5 0 0 1 1 9.5v-6A1.5 1.5 0 0 1 2.5 2z"/>'
        '<path d="M12.3 3.3l1.4 1.4-7.2 7.2-3.4-3.4 1.4-1.4 2 2z"/>'
        '<rect x="1" y="13" width="14" height="1.5" rx=".75"/>'),
    # A decision: a seal with a tick.
    "meetings-decision-symbolic": (
        '<path d="M8 .5a5.75 5.75 0 1 1 0 11.5A5.75 5.75 0 0 1 8 .5zM8 2a4.25 4.25 0 1 0 0 8.5A4.25 4.25 0 0 0 8 2z"/>'
        '<path d="M10.4 4.4l1.1 1.1-4.3 4.3-2.7-2.7 1.1-1.1 1.6 1.6z"/>'
        '<path d="M4.2 11.4L3.2 15.5l2.1-.9 1.3 1.4.7-3.4a6.7 6.7 0 0 1-3.1-1.2zm7.6 0l1 4.1-2.1-.9-1.3 1.4-.7-3.4a6.7 6.7 0 0 0 3.1-1.2z"/>'),
    # Notes, for the notes badge: lines of text.
    "meetings-notes-symbolic": (
        '<rect x="1" y="2" width="14" height="2" rx="1"/><rect x="1" y="7" width="14" height="2" rx="1"/>'
        '<rect x="1" y="12" width="9" height="2" rx="1"/>'),
    # The drag handle of a note: six dots.
    "meetings-drag-handle-symbolic": (
        '<circle cx="5.5" cy="3" r="1.5"/><circle cx="10.5" cy="3" r="1.5"/>'
        '<circle cx="5.5" cy="8" r="1.5"/><circle cx="10.5" cy="8" r="1.5"/>'
        '<circle cx="5.5" cy="13" r="1.5"/><circle cx="10.5" cy="13" r="1.5"/>'),
}


def write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote", os.path.relpath(path, ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    write(os.path.join(ICONS, "scalable", "apps", f"{APP_ID}.svg"), app_icon())
    for name, body in SYMBOLIC.items():
        folder = ("symbolic", "apps") if name.startswith(APP_ID) else ("scalable", "actions")
        write(os.path.join(ICONS, *folder, f"{name}.svg"), symbolic(body))
    if args.preview:
        os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)
        out = os.path.join(ROOT, "build", "icon-preview.png")
        subprocess.run(["rsvg-convert", "-w", "256", "-h", "256", "-o", out,
                        os.path.join(ICONS, "scalable", "apps", f"{APP_ID}.svg")], check=True)
        print("wrote", os.path.relpath(out, ROOT))


if __name__ == "__main__":
    main()
