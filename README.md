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
at about four entries and never includes the terminus. Filtering therefore checks both
`direction` (the final destination) and `routeStations`.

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
