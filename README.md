# ns-eink

An 800x480 1-bit departure board for an e-ink panel, showing live NS trains in both
directions between Utrecht Centraal and Rotterdam Centraal.

## Run

```
python3 ns_board.py board.png
```

Requires Pillow. Everything else is standard library.

## Configuration

The API key is read from `~/.config/ns-eink/.env`, outside this repo, as:

```
NS_API_KEY=<your Ns-App subscription key>
```

Get a key at https://apiportal.ns.nl by subscribing to the **Ns-App** product. The
subscription activates immediately, no NS approval needed.

## TV board

`tv_board.py` serves the same kind of board as a web page, for a TV or Chromecast. It
shows Rotterdam C. to Utrecht C. and Rotterdam C. to Amsterdam C., and the page reloads
itself every minute.

```
python3 tv_board.py [port]
```

The default port is 8080. The server listens on all interfaces, so any device on the
local network can open `http://<this machine's address>:8080/`. It reuses the key
loading, fetch and corridor filter from `ns_board.py`, so Pillow must be installed.

Both blocks read the same Rotterdam Centraal response, so one page load is one request.

Remarks that NS attaches to a train (`messages[]`, for example "Kortere trein, extra druk")
are shown in small type under the destination. They come with the same response.

To make a Chromecast open the page itself, use [catt](https://github.com/skorokithakis/catt)
(`uv tool install catt`, tested with v0.13.3 on a Chromecast Ultra):

```
catt -d <chromecast address> cast_site http://<this machine's address>:8080/
catt -d <chromecast address> stop
```

Pass the Chromecast's IP address to `-d` when `catt scan` finds no devices.

On the MacBook the server is kept running by the launch agent
`~/Library/LaunchAgents/com.ns-eink.tvboard.plist`, which logs to `/tmp/ns-tv-board.log`.

**Amsterdam Centraal has two corridors.** The Intercity runs via Leiden and Haarlem, the
Sprinter (shown with its terminus, Uitgeest) runs via Gouda and Breukelen. Both are
listed in `vias`. The Intercity direct via Schiphol goes to Amsterdam Zuid and does not
serve Centraal, so it is left out on purpose.

## API notes

These are the non-obvious things, learned the hard way against the live API.

**The endpoint is deprecated but it is the only one that works.** NS documents
`timetable-api/v2/departures` as the successor, but an Ns-App subscription returns
`401 invalid subscription key` on that path, and no Timetable API is published in the
portal catalog. The working path is `reisinformatie-api/api/v2/departures`. It is
isolated in the `API_BASE` constant so migration is a one-line change.

**Rate limit is 300 requests per 5 minutes** for external non-paying users. Exceeding it
returns `429` with a `Retry-After` header. Each render makes 2 requests, so refreshing
once a minute uses 10 of the 300.

**You must over-fetch.** Utrecht Centraal emits roughly 45 departures per hour, of which
only about 2 go to Rotterdam. `MAX_JOURNEYS` is 100 so that four rows can actually fill.
Requesting the API default of 40 renders a near-empty board.

**`routeStations` is a truncated via-list, not the full stopping pattern.** It is capped
at about four entries and never includes the terminus.

**Serving the target station is not the same as being useful.** Three patterns appear in
the live data:

```
dir=Rotterdam Centraal  route=[Gouda, Alexander]                   direct,  keep
dir=Eindhoven Centraal  route=[Gouda, Alexander, Rotterdam C...]   through, keep
dir=Dordrecht           route=[Amsterdam Zuid, Schiphol, ...]      detour,  drop
dir=Utrecht Centraal    route=[Delft, Den Haag HS, Leiden C...]    detour,  drop
```

The Dordrecht and Venlo services genuinely reach the target, but via Amsterdam Zuid,
Schiphol and Leiden, at roughly double the journey time. The Eindhoven service runs the
direct line and continues past Rotterdam to Brabant, and it appears only in
`routeStations`, never in `direction`, so a terminus-only filter would silently drop it.

The fourth pattern is the nasty one, and it only appears in the morning peak: a service
that **terminates at Utrecht Centraal** but travels via Den Haag and Schiphol, taking
about 80 minutes against the direct 40. It renders as plain "Utrecht Centraal",
indistinguishable from the fast train. So terminating at the target cannot be a free pass.

The rule that separates all four is the corridor: every direct service runs via **Gouda**
and every detour avoids it. A train is kept only if it both serves the target and lists
Gouda. That is the `via` key in `BOARDS`.

**Station name spelling differs by field.** `direction` uses full names
("Utrecht Centraal"), while `routeStations.mediumName` is abbreviated ("Leiden C.",
"Schiedam C."). Matching uses a normalised prefix such as `utrecht c`, which catches both
without needing UIC code lookups, and cannot collide with Rotterdam Zuid, Blaak,
Lombardijen or Alexander.

## Rendering notes

Two choices are specific to 1-bit e-ink:

Platform changes are drawn as inverted text on a filled block, because a one-bit panel has
no colour, grey or opacity available for emphasis.

The final conversion uses `dither=Image.Dither.NONE`. Pillow defaults to Floyd-Steinberg,
which turns antialiased glyph edges into stipple and looks like fuzz on a real panel.

## Status

Renderer works standalone. Not yet wired to hardware.

Planned architecture: this script runs on the always-on Mac Mini and writes a PNG that a
Waveshare 7.5" panel driven by an ESP32 fetches over HTTP and blits. Keeping the device
dumb means layout changes never require reflashing firmware.
