"""Tests for the TV board page.

Fixtures are trimmed copies of real Rotterdam Centraal departures from
reisinformatie-api/api/v2/departures, captured 2026-12-01.
"""

from datetime import datetime

import tv_board as tv


def station(name):
    return {"uicCode": "0000000", "mediumName": name}


def departure(direction, route, category="IC", **extra):
    base = {
        "direction": direction,
        "plannedDateTime": "2026-12-01T14:05:00+0100",
        "actualDateTime": "2026-12-01T14:05:00+0100",
        "plannedTrack": "9",
        "actualTrack": "9",
        "trainCategory": category,
        "cancelled": False,
        "routeStations": [station(name) for name in route],
        "departureStatus": "INCOMING",
    }
    base.update(extra)
    return base


UTRECHT_DIRECT = departure("Utrecht Centraal", ["Alexander", "Gouda"])
# Reaches Utrecht, but the long way round via Den Haag and Schiphol.
UTRECHT_DETOUR = departure(
    "Arnhem Centraal", ["Delft", "Den Haag HS", "Schiphol Airport", "Utrecht C."]
)
AMSTERDAM_IC = departure(
    "Amsterdam Centraal", ["Delft", "Den Haag HS", "Leiden C.", "Heemstede-A."]
)
# Amsterdam C. appears only in routeStations, never in direction.
AMSTERDAM_SPR = departure(
    "Uitgeest", ["Gouda", "Woerden", "Breukelen", "Amsterdam C."], category="SPR"
)
# The fast train, but it serves Amsterdam Zuid, not Centraal.
AMSTERDAM_ZUID = departure(
    "Lelystad Centrum",
    ["Schiphol Airport", "Amsterdam Zuid", "Duivendrecht", "Almere C."],
    category="ICD",
)

ALL = [UTRECHT_DIRECT, UTRECHT_DETOUR, AMSTERDAM_IC, AMSTERDAM_SPR, AMSTERDAM_ZUID]

UTRECHT_BOARD, AMSTERDAM_BOARD = tv.BOARDS


def destinations(board):
    return [train["destination"] for train in tv.select(ALL, board)]


def test_utrecht_board_keeps_direct_and_drops_detour():
    assert destinations(UTRECHT_BOARD) == ["Utrecht Centraal"]


def test_amsterdam_board_keeps_both_centraal_services_and_drops_zuid():
    assert destinations(AMSTERDAM_BOARD) == ["Amsterdam Centraal", "Uitgeest"]


def test_both_boards_depart_from_rotterdam_centraal():
    assert {board["station"] for board in tv.BOARDS} == {"RTD"}


def test_collect_fetches_each_station_once():
    calls = []

    def fake_fetch(code, key):
        calls.append(code)
        return ALL

    sections = tv.collect("key", fetch=fake_fetch)

    assert calls == ["RTD"]
    assert [len(section["trains"]) for section in sections] == [1, 2]
    assert all(section["error"] is None for section in sections)


def test_collect_reports_fetch_failure_per_section():
    def failing_fetch(code, key):
        raise tv.urllib.error.URLError("no route to host")

    sections = tv.collect("key", fetch=failing_fetch)

    assert all(section["trains"] == [] for section in sections)
    assert all(section["error"] for section in sections)


def page(trains=None, error=None):
    sections = [{"title": "ROTTERDAM C.  →  UTRECHT C.", "trains": trains or [], "error": error}]
    return tv.render(sections, datetime(2026, 12, 1, 14, 0))


def test_page_refreshes_itself_and_shows_update_time():
    html = page()
    assert '<meta http-equiv="refresh" content="60">' in html
    assert "bijgewerkt 14:00" in html


def test_page_counts_down_to_the_next_update():
    html = page()
    assert "bijgewerkt 14:00:00" in html
    assert 'volgende over <span id="countdown">60</span> s' in html
    assert "var left = 60;" in html


def test_page_has_countdown_bar_that_drains_over_one_refresh():
    html = page()
    assert '<div class="countdown"></div>' in html
    assert "animation: drain 60s linear forwards" in html


def test_page_shows_time_category_destination_and_track():
    html = page(tv.select([UTRECHT_DIRECT], UTRECHT_BOARD))
    for text in ("14:05", "IC", "Utrecht Centraal", ">9<"):
        assert text in html
    assert 'class="delay"></span>' in html


def test_page_shows_delay_in_minutes():
    late = dict(UTRECHT_DIRECT, actualDateTime="2026-12-01T14:09:00+0100")
    assert "+4" in page(tv.select([late], UTRECHT_BOARD))


def test_page_marks_cancelled_train():
    gone = dict(UTRECHT_DIRECT, cancelled=True)
    html = page(tv.select([gone], UTRECHT_BOARD))
    assert 'class="row cancelled"' in html
    assert "RIJDT NIET" in html


def test_page_marks_platform_change():
    moved = dict(UTRECHT_DIRECT, actualTrack="12")
    html = page(tv.select([moved], UTRECHT_BOARD))
    assert 'class="track changed">12<' in html


def test_page_shows_ns_messages_under_the_destination():
    # Both styles as NS sends them, captured 2026-12-01.
    crowded = dict(
        UTRECHT_DIRECT,
        messages=[
            {"message": "Kortere trein, extra druk en mogelijk vol", "style": "WARNING"},
            {"message": "16:35 IC Utrecht C. spoor 14 eerder in Utrecht C.", "style": "INFO"},
        ],
    )
    html = page(tv.select([crowded], UTRECHT_BOARD))
    assert (
        '<small class="note">Kortere trein, extra druk en mogelijk vol'
        " · 16:35 IC Utrecht C. spoor 14 eerder in Utrecht C.</small>"
    ) in html


def test_page_has_no_note_for_a_train_without_messages():
    assert 'class="note"' not in page(tv.select([UTRECHT_DIRECT], UTRECHT_BOARD))


def test_page_escapes_ns_messages():
    odd = dict(UTRECHT_DIRECT, messages=[{"message": "<i>vol</i>", "style": "WARNING"}])
    html = page(tv.select([odd], UTRECHT_BOARD))
    assert "<i>vol</i>" not in html
    assert "&lt;i&gt;vol&lt;/i&gt;" in html


def test_page_says_so_when_no_trains_match():
    assert "geen directe treinen gevonden" in page()


def test_page_shows_fetch_error_instead_of_empty_message():
    html = page(error="geen verbinding met NS")
    assert "geen verbinding met NS" in html
    assert "geen directe treinen gevonden" not in html


def test_page_shows_live_indicator_when_data_arrived():
    html = page(tv.select([UTRECHT_DIRECT], UTRECHT_BOARD))
    assert '<span class="live">' in html
    assert "LIVE" in html


def test_page_shows_no_connection_instead_of_live_on_fetch_error():
    html = page(error="geen verbinding met NS")
    assert '<span class="live off">' in html
    assert "GEEN VERBINDING" in html
    assert "LIVE" not in html


def test_page_escapes_text_from_the_api():
    odd = dict(UTRECHT_DIRECT, direction="Utrecht Centraal <b>x</b>")
    html = page(tv.select([odd], UTRECHT_BOARD))
    assert "<b>x</b>" not in html
    assert "Utrecht Centraal &lt;b&gt;x&lt;/b&gt;" in html


def test_page_shows_at_most_four_rows():
    many = tv.select([UTRECHT_DIRECT] * 9, UTRECHT_BOARD)
    assert page(many).count('class="row') == tv.nb.ROWS
