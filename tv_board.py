#!/usr/bin/env python3
"""Serve the departure board as a web page for a TV or Chromecast.

Usage:
    python3 tv_board.py [port]

Shows Rotterdam C. -> Utrecht C. and Rotterdam C. -> Amsterdam C. The page
reloads itself every minute. Reads NS_API_KEY from ~/.config/ns-eink/.env
"""

import sys
import urllib.error
from datetime import datetime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ns_board as nb

PORT = 8080
REFRESH_SECONDS = 60

# "vias" are the corridor markers, as in ns_board.BOARDS. Amsterdam Centraal is
# served over two corridors: the Intercity via Leiden and Haarlem, and the
# Sprinter via Gouda and Breukelen. The Intercity direct via Schiphol goes to
# Amsterdam Zuid, so "amsterdam c" leaves it out on purpose.
BOARDS = [
    {
        "station": "RTD",
        "match": "utrecht c",
        "vias": ["gouda"],
        "title": "ROTTERDAM C.  →  UTRECHT C.",
    },
    {
        "station": "RTD",
        "match": "amsterdam c",
        "vias": ["leiden", "gouda"],
        "title": "ROTTERDAM C.  →  AMSTERDAM C.",
    },
]

PAGE = """<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="{refresh}">
<title>Vertrektijden</title>
<style>
  /* An e-ink panel is light grey with dark grey ink, never pure white on black. */
  :root {{
    --paper: #e6dfc7;
    --ink: #1e1e1c;
    /* Paper, not grain: an even sheet with faint horizontal fibres only
       (tiled SVG noise, low frequency across, high frequency down). */
    --fibre: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='400'%3E%3Cfilter id='n' x='0' y='0' width='100%25' height='100%25'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.012 0.7' numOctaves='2' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 0.3  0 0 0 0 0.24  0 0 0 0 0.14  0.12 0 0 0 -0.03'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    height: 100vh;
    padding: 2vh 3vw;
    display: flex;
    flex-direction: column;
    background: var(--fibre), var(--paper);
    color: var(--ink);
    font-family: Arial, Helvetica, sans-serif;
    overflow: hidden;
  }}
  section {{ flex: 1; }}
  section + section {{ border-top: 0.5vh solid var(--ink); padding-top: 1vh; }}
  h1 {{
    margin: 0 0 1vh;
    padding-bottom: 0.8vh;
    border-bottom: 0.4vh solid var(--ink);
    font-size: 4.2vh;
  }}
  .row {{
    display: grid;
    grid-template-columns: 13vw 8vw 7vw 1fr auto;
    align-items: center;
    height: 9.4vh;
  }}
  .time {{ font-size: 6.4vh; font-weight: bold; }}
  .delay {{ font-size: 4.2vh; font-weight: bold; }}
  .cat, .dest, .empty {{ font-size: 3.6vh; }}
  .dest {{ overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }}
  /* NS remark on its own line under the destination, cut off with an ellipsis. */
  .note {{
    display: block;
    font-size: 2.4vh;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
  }}
  .track {{ font-size: 5.6vh; font-weight: bold; padding: 0 1vw; }}
  /* Same emphasis as the e-ink panel: inverted block, no colour. */
  .track.changed {{ background: var(--ink); color: var(--paper); }}
  .cancelled .time {{ text-decoration: line-through; }}
  footer {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 2.6vh;
  }}
  .live {{ font-weight: bold; letter-spacing: 0.1em; }}
  .live::before {{
    content: "";
    display: inline-block;
    width: 1.8vh;
    height: 1.8vh;
    margin-right: 0.8vw;
    border-radius: 50%;
    background: var(--ink);
    animation: pulse 2s ease-in-out infinite;
  }}
  /* No connection: a hollow dot that does not pulse. */
  .live.off::before {{
    background: none;
    border: 0.3vh solid var(--ink);
    animation: none;
  }}
  @keyframes pulse {{ 50% {{ opacity: 0.15; }} }}
  /* Shrinks from full width to nothing in exactly one refresh interval. */
  .countdown {{
    height: 0.6vh;
    margin-bottom: 0.8vh;
    background: var(--ink);
    transform-origin: left;
    animation: drain {refresh}s linear forwards;
  }}
  @keyframes drain {{ to {{ transform: scaleX(0); }} }}
</style>
</head>
<body>
{sections}
<div class="countdown"></div>
<footer>{live}<span>bijgewerkt {stamp} · volgende over <span id="countdown">{refresh}</span> s</span></footer>
<script>
  // Plain ES5 so older Chromecast browsers run it. Stops at zero; the page reload resets it.
  var left = {refresh};
  var el = document.getElementById("countdown");
  setInterval(function () {{ if (left > 0) el.textContent = --left; }}, 1000);
</script>
</body>
</html>
"""


def select(departures, board):
    trains = []
    for departure in departures:
        if any(nb.goes_to(departure, board["match"], via) for via in board["vias"]):
            train = nb.summarise(departure)
            # NS remarks about this train: a shorter train, a cancellation reason,
            # a faster alternative. Kept here so the e-ink summary stays unchanged.
            train["notes"] = [m["message"] for m in departure.get("messages") or []]
            trains.append(train)
    return trains


def collect(key, fetch=nb.fetch):
    """Build one section per board, fetching each station only once."""
    by_station = {}
    sections = []
    for board in BOARDS:
        code = board["station"]
        if code not in by_station:
            try:
                by_station[code] = fetch(code, key)
            except OSError as exc:  # URLError, HTTPError and socket timeouts
                print(f"fetch failed for {code}: {exc}", file=sys.stderr)
                by_station[code] = None
        departures = by_station[code]
        sections.append(
            {
                "title": board["title"],
                "trains": select(departures, board) if departures else [],
                "error": "geen verbinding met NS" if departures is None else None,
            }
        )
    return sections


def render_row(train):
    destination = train["destination"]
    if train["cancelled"]:
        destination = "RIJDT NIET  " + destination
    elif train["on_station"]:
        destination += "   • op perron"
    row_class = "row cancelled" if train["cancelled"] else "row"
    track_class = "track changed" if train["track_changed"] else "track"
    delay = f"+{train['delay']}" if train["delay"] else ""
    note = ""
    if train["notes"]:
        note = f'<small class="note">{escape(" · ".join(train["notes"]))}</small>'
    return (
        f'<div class="{row_class}">'
        f'<span class="time">{escape(train["time"])}</span>'
        f'<span class="delay">{delay}</span>'
        f'<span class="cat">{escape(train["category"])}</span>'
        f'<span class="dest">{escape(destination)}{note}</span>'
        f'<span class="{track_class}">{escape(train["track"])}</span>'
        "</div>"
    )


def render(sections, now):
    parts = []
    for section in sections:
        if section["error"]:
            body = f'<p class="empty">{escape(section["error"])}</p>'
        elif not section["trains"]:
            body = '<p class="empty">geen directe treinen gevonden</p>'
        else:
            body = "\n".join(render_row(train) for train in section["trains"][: nb.ROWS])
        parts.append(f"<section>\n<h1>{escape(section['title'])}</h1>\n{body}\n</section>")
    # Only claim LIVE when every block was filled from a fresh NS response.
    if any(section["error"] for section in sections):
        live = '<span class="live off">GEEN VERBINDING</span>'
    else:
        live = '<span class="live">LIVE</span>'
    return PAGE.format(
        live=live,
        refresh=REFRESH_SECONDS,
        sections="\n".join(parts),
        stamp=now.strftime("%H:%M:%S"),
    )


def make_handler(key):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/":
                self.send_error(404)
                return
            body = render(collect(key), datetime.now()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    # All interfaces, so the Chromecast can reach the page over the local network.
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(nb.load_key()))
    print(f"serving on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
