"""Tests for the pure logic in ns_board.

Fixtures are trimmed copies of real responses from
reisinformatie-api/api/v2/departures, captured 2026-08-10. The filter is the
part that actually had bugs, so it gets the most coverage.
"""

from PIL import Image, ImageDraw

import ns_board as nb


def station(name, uic="0000000"):
    return {"uicCode": uic, "mediumName": name}


# Direct Intercity Utrecht -> Rotterdam, terminating at the target.
DIRECT = {
    "direction": "Rotterdam Centraal",
    "plannedDateTime": "2026-08-10T19:48:00+0200",
    "actualDateTime": "2026-08-10T19:49:00+0200",
    "plannedTrack": "11",
    "actualTrack": "11",
    "trainCategory": "IC",
    "cancelled": False,
    "routeStations": [station("Gouda", "8400258"), station("Alexander", "8400507")],
    "departureStatus": "ON_STATION",
}

# Runs the direct corridor via Gouda and calls at Utrecht on its way north.
# Utrecht appears only in routeStations, never in direction.
THROUGH = {
    "direction": "Enschede",
    "plannedDateTime": "2026-08-10T20:50:00+0200",
    "actualDateTime": "2026-08-10T20:50:00+0200",
    "plannedTrack": "14",
    "actualTrack": "14",
    "trainCategory": "IC",
    "cancelled": False,
    "routeStations": [
        station("Alexander", "8400507"),
        station("Gouda", "8400258"),
        station("Utrecht C.", "8400621"),
        station("Amersfoort C.", "8400034"),
    ],
    "departureStatus": "UNKNOWN",
}

# Reaches Rotterdam, but via Amsterdam Zuid and Schiphol at roughly double the
# journey time. Must not appear on a Utrecht -> Rotterdam board.
DETOUR = {
    "direction": "Dordrecht",
    "plannedDateTime": "2026-08-10T19:41:00+0200",
    "actualDateTime": "2026-08-10T19:41:00+0200",
    "plannedTrack": "7",
    "actualTrack": "7",
    "trainCategory": "IC",
    "cancelled": False,
    "routeStations": [
        station("Amsterdam Zuid", "8400061"),
        station("Schiphol Airport", "8400561"),
        station("Leiden C.", "8400390"),
        station("Rotterdam C.", "8400530"),
    ],
    "departureStatus": "UNKNOWN",
}

# Terminates at Utrecht Centraal, but via Den Haag and Schiphol at roughly
# double the journey time. Looks identical to the fast train on the board.
DETOUR_TERMINATING = {
    "direction": "Utrecht Centraal",
    "plannedDateTime": "2026-08-11T08:56:00+0200",
    "actualDateTime": "2026-08-11T08:56:00+0200",
    "plannedTrack": "7",
    "actualTrack": "7",
    "trainCategory": "IC",
    "cancelled": False,
    "routeStations": [
        station("Delft", "8400170"),
        station("Den Haag HS", "8400280"),
        station("Leiden C.", "8400390"),
        station("Schiphol Airport", "8400561"),
    ],
    "departureStatus": "UNKNOWN",
}

# Runs the direct corridor and continues past Rotterdam to Brabant.
THROUGH_EINDHOVEN = {
    "direction": "Eindhoven Centraal",
    "plannedDateTime": "2026-08-11T09:03:00+0200",
    "actualDateTime": "2026-08-11T09:04:00+0200",
    "plannedTrack": "11",
    "actualTrack": "11",
    "trainCategory": "IC",
    "cancelled": False,
    "routeStations": [
        station("Gouda", "8400258"),
        station("Alexander", "8400507"),
        station("Rotterdam C.", "8400530"),
        station("Breda", "8400131"),
    ],
    "departureStatus": "UNKNOWN",
}

UNRELATED = {
    "direction": "Den Haag Centraal",
    "plannedDateTime": "2026-08-10T19:45:00+0200",
    "actualDateTime": "2026-08-10T19:45:00+0200",
    "plannedTrack": "13",
    "actualTrack": "13",
    "trainCategory": "IC",
    "cancelled": False,
    "routeStations": [station("Delft", "8400170"), station("Den Haag HS", "8400280")],
    "departureStatus": "UNKNOWN",
}


class TestFilter:
    def test_terminating_train_is_kept(self):
        assert nb.goes_to(DIRECT, "rotterdam c", "gouda")

    def test_through_train_is_kept(self):
        """Regression: a terminus-only filter silently dropped this."""
        assert nb.goes_to(THROUGH, "utrecht c", "gouda")

    def test_detour_via_schiphol_is_dropped(self):
        """Regression: matching routeStations alone let this onto the board."""
        assert not nb.goes_to(DETOUR, "rotterdam c", "gouda")

    def test_detour_that_terminates_at_target_is_dropped(self):
        """Regression: terminating at the target was treated as a free pass,
        so this 80-minute service via Den Haag and Schiphol rendered as plain
        'Utrecht Centraal', indistinguishable from the 40-minute direct."""
        assert not nb.goes_to(DETOUR_TERMINATING, "utrecht c", "gouda")

    def test_through_train_past_rotterdam_is_kept(self):
        """Utrecht -> Gouda -> Rotterdam -> Breda -> Eindhoven genuinely
        serves Rotterdam over the direct corridor."""
        assert nb.goes_to(THROUGH_EINDHOVEN, "rotterdam c", "gouda")

    def test_unrelated_train_is_dropped(self):
        assert not nb.goes_to(UNRELATED, "rotterdam c", "gouda")

    def test_rotterdam_prefix_does_not_match_other_rotterdam_stations(self):
        """Zuid, Blaak, Lombardijen and Alexander must not count as Rotterdam C."""
        decoy = {
            "direction": "Dordrecht",
            "routeStations": [
                station("Rotterdam Zuid", "8400533"),
                station("Blaak", "8400529"),
                station("Lombardijen", "8400542"),
                station("Gouda", "8400258"),
            ],
        }
        assert not nb.goes_to(decoy, "rotterdam c", "gouda")

    def test_missing_route_stations_does_not_raise(self):
        assert not nb.goes_to({"direction": "Venlo"}, "utrecht c", "gouda")


class TestParsing:
    def test_compact_utc_offset_is_accepted(self):
        """NS returns +0200; datetime.fromisoformat needs +02:00 before 3.11."""
        parsed = nb.parse_dt("2026-08-10T19:48:00+0200")
        assert parsed.hour == 19
        assert parsed.minute == 48
        assert parsed.utcoffset().total_seconds() == 7200

    def test_expanded_offset_still_works(self):
        assert nb.parse_dt("2026-08-10T19:48:00+02:00").hour == 19


class TestSummarise:
    def test_delay_is_rounded_minutes(self):
        assert nb.summarise(DIRECT)["delay"] == 1

    def test_no_delay_when_actual_matches_planned(self):
        assert nb.summarise(THROUGH)["delay"] == 0

    def test_delay_is_never_negative(self):
        early = dict(DIRECT, actualDateTime="2026-08-10T19:45:00+0200")
        assert nb.summarise(early)["delay"] == 0

    def test_track_change_detected(self):
        changed = dict(DIRECT, actualTrack="5")
        summary = nb.summarise(changed)
        assert summary["track_changed"]
        assert summary["track"] == "5"

    def test_unchanged_track_not_flagged(self):
        assert not nb.summarise(DIRECT)["track_changed"]

    def test_missing_actual_datetime_falls_back_to_planned(self):
        partial = {k: v for k, v in DIRECT.items() if k != "actualDateTime"}
        assert nb.summarise(partial)["delay"] == 0

    def test_destination_and_status_carried_through(self):
        summary = nb.summarise(DIRECT)
        assert summary["destination"] == "Rotterdam Centraal"
        assert summary["on_station"] is True
        assert summary["time"] == "19:48"


class TestClip:
    def setup_method(self):
        self.draw = ImageDraw.Draw(Image.new("L", (800, 480), 255))
        self.font = nb.font(nb.REGULAR_FONTS, 17)

    def test_short_text_is_untouched(self):
        assert nb.clip(self.draw, "Enschede", self.font, 400) == "Enschede"

    def test_long_text_is_truncated_and_fits(self):
        text = "Rotterdam Centraal via Gouda and Alexander and more besides"
        result = nb.clip(self.draw, text, self.font, 120)
        assert result.endswith("…")
        assert len(result) < len(text)
        assert self.draw.textlength(result, font=self.font) <= 120
