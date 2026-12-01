#!/usr/bin/env python3
"""Render an 800x480 1-bit e-ink departure board for Utrecht C. <-> Rotterdam C.

Usage:
    python3 ns_board.py [output.png]

Reads NS_API_KEY from ~/.config/ns-eink/.env
"""

import json
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# The timetable-api/v2 successor NS documents is not reachable with an Ns-App
# subscription (401). When that changes, this is the only line to update.
API_BASE = "https://gateway.apiportal.ns.nl/reisinformatie-api/api/v2"

# Utrecht CS emits ~45 departures/hour, of which ~2 go to Rotterdam. Filling
# four rows needs roughly two hours of source data.
MAX_JOURNEYS = 100

WIDTH, HEIGHT = 800, 480
HALF_H = 232
ROW_H = 46
ROWS = 4
FOOTER_Y = 466

# "via" is the corridor marker that separates the direct line from services
# that reach the same station the long way round via Amsterdam and Schiphol.
BOARDS = [
    {
        "station": "UT",
        "match": "rotterdam c",
        "via": "gouda",
        "title": "UTRECHT C.  →  ROTTERDAM C.",
    },
    {
        "station": "RTD",
        "match": "utrecht c",
        "via": "gouda",
        "title": "ROTTERDAM C.  →  UTRECHT C.",
    },
]

BOLD_FONTS = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
REGULAR_FONTS = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def font(candidates, size):
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def load_key():
    path = Path.home() / ".config" / "ns-eink" / ".env"
    for line in path.read_text().splitlines():
        if line.startswith("NS_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit(f"NS_API_KEY not found in {path}")


def fetch(station, key):
    url = f"{API_BASE}/departures?station={station}&maxJourneys={MAX_JOURNEYS}"
    req = urllib.request.Request(url, headers={"Ocp-Apim-Subscription-Key": key})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp)["payload"]["departures"]


def parse_dt(value):
    """NS returns +0200 offsets; Python < 3.11 needs +02:00."""
    if len(value) >= 5 and value[-5] in "+-" and value[-3] != ":":
        value = value[:-2] + ":" + value[-2:]
    return datetime.fromisoformat(value)


def goes_to(departure, needle, via):
    """Keep trains that serve the target station over the direct corridor.

    Four patterns exist in the live data:

      dir=Rotterdam Centraal  route=[Gouda, Alexander]                  direct,  keep
      dir=Eindhoven Centraal  route=[Gouda, Alexander, Rotterdam C...]  through, keep
      dir=Dordrecht           route=[Amsterdam Zuid, Schiphol, ...]     detour,  drop
      dir=Utrecht Centraal    route=[Delft, Den Haag HS, Leiden C...]   detour,  drop

    That last one is why terminating at the target cannot be a free pass: it
    ends at Utrecht Centraal but travels via Den Haag and Schiphol, taking
    roughly twice as long, and on the board it looks identical to the fast
    train. Serving the target is necessary but not sufficient.

    The corridor is what decides it. Every direct service runs via Gouda and
    every detour avoids it, so a train must both serve the target and list
    `via`.
    """
    route = [
        stop.get("mediumName", "").strip().lower()
        for stop in departure.get("routeStations", [])
    ]
    serves_target = departure.get("direction", "").strip().lower().startswith(
        needle
    ) or any(name.startswith(needle) for name in route)
    return serves_target and any(name.startswith(via) for name in route)


def clip(draw, text, fnt, max_width):
    """Trim text with an ellipsis so it cannot run into the platform column."""
    if draw.textlength(text, font=fnt) <= max_width:
        return text
    while text and draw.textlength(text + "…", font=fnt) > max_width:
        text = text[:-1]
    return text + "…"


def summarise(departure):
    planned = parse_dt(departure["plannedDateTime"])
    actual = parse_dt(departure.get("actualDateTime") or departure["plannedDateTime"])
    planned_track = departure.get("plannedTrack") or ""
    actual_track = departure.get("actualTrack") or planned_track
    return {
        "time": planned.strftime("%H:%M"),
        "delay": max(0, round((actual - planned).total_seconds() / 60)),
        "category": departure.get("trainCategory", ""),
        "track": actual_track,
        "track_changed": bool(planned_track and actual_track != planned_track),
        "destination": departure.get("direction", ""),
        "cancelled": departure.get("cancelled", False),
        "on_station": departure.get("departureStatus") == "ON_STATION",
    }


def draw_half(draw, y0, title, trains, fonts):
    draw.text((12, y0 + 4), title, font=fonts["title"], fill=0)
    draw.rectangle([12, y0 + 33, WIDTH - 12, y0 + 35], fill=0)

    if not trains:
        draw.text((12, y0 + 60), "geen directe treinen gevonden", font=fonts["via"], fill=0)
        return

    for index, train in enumerate(trains[:ROWS]):
        ry = y0 + 38 + index * ROW_H

        draw.text((12, ry + 2), train["time"], font=fonts["time"], fill=0)
        if train["cancelled"]:
            width = draw.textlength(train["time"], font=fonts["time"])
            draw.rectangle([12, ry + 18, 12 + width, ry + 21], fill=0)

        if train["delay"]:
            draw.text((112, ry + 10), f"+{train['delay']}", font=fonts["delay"], fill=0)

        draw.text((172, ry + 12), train["category"], font=fonts["cat"], fill=0)

        track = train["track"]
        tw = draw.textlength(track, font=fonts["track"]) if track else 0
        tx = WIDTH - 16 - tw

        # Everything between the category and the platform number is available
        # for the destination, so the two can never overlap.
        avail = tx - 24 - 214
        if train["cancelled"]:
            note = "RIJDT NIET  " + train["destination"]
        else:
            note = train["destination"]
            if train["on_station"]:
                full = note + "   • op perron"
                if draw.textlength(full, font=fonts["via"]) <= avail:
                    note = full
        draw.text(
            (214, ry + 12), clip(draw, note, fonts["via"], avail), font=fonts["via"], fill=0
        )

        if track:
            if train["track_changed"]:
                draw.rectangle([tx - 8, ry + 4, WIDTH - 8, ry + ROW_H - 6], fill=0)
                draw.text((tx, ry + 6), track, font=fonts["track"], fill=255)
            else:
                draw.text((tx, ry + 6), track, font=fonts["track"], fill=0)


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("board.png")
    key = load_key()

    fonts = {
        "title": font(BOLD_FONTS, 21),
        "time": font(BOLD_FONTS, 32),
        "delay": font(BOLD_FONTS, 21),
        "cat": font(REGULAR_FONTS, 17),
        "via": font(REGULAR_FONTS, 17),
        "track": font(BOLD_FONTS, 28),
        "footer": font(REGULAR_FONTS, 13),
    }

    image = Image.new("L", (WIDTH, HEIGHT), 255)
    draw = ImageDraw.Draw(image)

    for index, board in enumerate(BOARDS):
        try:
            departures = fetch(board["station"], key)
        except (urllib.error.URLError, urllib.error.HTTPError) as exc:
            print(f"fetch failed for {board['station']}: {exc}", file=sys.stderr)
            departures = []
        trains = [
            summarise(d)
            for d in departures
            if goes_to(d, board["match"], board["via"])
        ]
        draw_half(draw, index * HALF_H, board["title"], trains, fonts)

    draw.rectangle([0, HALF_H - 2, WIDTH, HALF_H], fill=0)

    stamp = "bijgewerkt " + datetime.now().strftime("%H:%M")
    sw = draw.textlength(stamp, font=fonts["footer"])
    draw.text((WIDTH - 16 - sw, FOOTER_Y), stamp, font=fonts["footer"], fill=0)

    image.convert("1", dither=Image.Dither.NONE).save(out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
