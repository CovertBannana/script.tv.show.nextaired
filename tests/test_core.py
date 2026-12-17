import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(
    os.path.dirname(__file__), "..", "resources", "lib"))

import core
from tvmaze import TVMazeClient, TVMazeError


def kodi_show(**overrides):
    show = {
        "tvshowid": 42,
        "title": "Severance",
        "originaltitle": "Severance",
        "year": 2022,
        "premiered": "2022-02-18",
        "status": "Continuing",
        "genre": ["Drama"],
        "studio": ["Apple TV+"],
        "uniqueid": {"imdb": "tt11280740", "tvdb": "371980", "tmdb": "95396"},
        "imdbnumber": "tt11280740",
        "art": {"poster": "image://poster.jpg", "fanart": "image://fanart.jpg"},
        "file": "/media/Sabre2/TV Shows/Severance/",
        "episode": 19,
        "watchedepisodes": 19,
    }
    show.update(overrides)
    return show


def tvmaze_show(next_airstamp=None, **overrides):
    show = {
        "id": 44933,
        "name": "Severance",
        "status": "Running",
        "premiered": "2022-02-18",
        "genres": ["Drama"],
        "network": None,
        "webChannel": {"name": "Apple TV+", "country": {"name": "United States"}},
        "schedule": {"days": ["Friday"], "time": ""},
        "averageRuntime": 50,
        "rating": {"average": 8.4},
        "summary": "<p>Work-life <b>balance</b>.</p>",
        "externals": {"imdb": "tt11280740", "thetvdb": 371980},
        "_embedded": {
            "nextepisode": {
                "id": 1, "season": 3, "number": 1, "name": "Return",
                "airdate": "2026-12-18", "airtime": "",
                "airstamp": next_airstamp or "2026-12-18T00:00:00-07:00",
                "runtime": 52, "summary": "<p>Back.</p>",
            },
            "previousepisode": {
                "id": 2, "season": 2, "number": 10, "name": "Cold Harbor",
                "airdate": "2025-03-21", "airtime": "",
                "airstamp": "2025-03-21T00:00:00-06:00", "runtime": 76,
            },
        },
    }
    show.update(overrides)
    return show


class TestIdsAndTitles(unittest.TestCase):
    def test_unique_ids_normalised(self):
        ids = core.kodi_unique_ids(kodi_show())
        self.assertEqual(ids, {"imdb": "tt11280740", "tvdb": "371980", "tmdb": "95396"})

    def test_bare_imdb_digits_get_tt_prefix(self):
        show = kodi_show(uniqueid={"imdb": "11280740"}, imdbnumber="")
        self.assertEqual(core.kodi_unique_ids(show)["imdb"], "tt11280740")

    def test_title_normalisation(self):
        self.assertEqual(core.normalize_title("The Last of Us"), "last of us")
        self.assertEqual(core.normalize_title("Law & Order: SVU"), "law and order svu")
        self.assertEqual(core.normalize_title("Shōgun"), "shogun")


class TestMatching(unittest.TestCase):
    def test_exact_title_and_year_matches(self):
        chosen = core.choose_candidate(kodi_show(), [tvmaze_show()])
        self.assertIsNotNone(chosen)

    def test_wrong_year_rejected(self):
        candidate = tvmaze_show(premiered="1998-01-01",
                                externals={"imdb": None, "thetvdb": None})
        self.assertIsNone(core.choose_candidate(kodi_show(), [candidate]))

    def test_ambiguous_titles_rejected(self):
        a = tvmaze_show(id=1, externals={})
        b = tvmaze_show(id=2, externals={})
        self.assertIsNone(core.choose_candidate(kodi_show(), [a, b]))

    def test_external_id_breaks_ambiguity(self):
        a = tvmaze_show(id=1, externals={})
        b = tvmaze_show(id=2)  # carries matching imdb/tvdb externals
        chosen = core.choose_candidate(kodi_show(), [a, b])
        self.assertEqual(chosen["id"], 2)


class TestRecordsAndGrouping(unittest.TestCase):
    def test_record_merge(self):
        record = core.record_from(kodi_show(), tvmaze_show(), "imdb")
        self.assertEqual(record["network"], "Apple TV+")
        self.assertEqual(record["summary"], "Work-life balance.")
        self.assertEqual(core.episode_code(record["next_episode"]), "S03E01")
        self.assertEqual(record["previous_episode"]["title"], "Cold Harbor")

    def test_upcoming_window_and_sorting(self):
        now = datetime(2026, 12, 16, 15, 0, tzinfo=timezone(timedelta(hours=-7)))
        soon = core.record_from(kodi_show(), tvmaze_show("2026-12-18T00:00:00-07:00"), "imdb")
        today = core.record_from(
            kodi_show(tvshowid=7, title="Silo"),
            tvmaze_show("2026-12-16T20:00:00-07:00", id=99, name="Silo"), "imdb")
        far = core.record_from(
            kodi_show(tvshowid=8, title="Far Show"),
            tvmaze_show("2027-03-01T20:00:00-07:00", id=100, name="Far Show"), "imdb")
        past = core.record_from(
            kodi_show(tvshowid=9, title="Past Show"),
            tvmaze_show("2026-12-01T20:00:00-07:00", id=101, name="Past Show"), "imdb")
        result = core.upcoming([soon, far, today, past], now=now, days=14)
        self.assertEqual([r["title"] for _dt, r in result], ["Silo", "Severance"])
        self.assertEqual([r["title"] for _dt, r in core.airing_today(
            [soon, today], now=now)], ["Silo"])

    def test_running_without_date(self):
        show = tvmaze_show()
        show["_embedded"] = {}
        record = core.record_from(kodi_show(), show, "imdb")
        self.assertEqual(core.running_without_date([record]), [record])

    def test_flatten_properties_compat_names(self):
        record = core.record_from(kodi_show(), tvmaze_show(), "imdb")
        props = core.flatten_properties(record)
        self.assertEqual(props["NextAired.Label"], "Severance")
        self.assertEqual(props["NextAired.NextNumber"], "S03E01")
        self.assertEqual(props["NextAired.NextTitle"], "Return")
        self.assertEqual(props["NextAired.Library"], "videodb://tvshows/titles/42/")
        indexed = core.flatten_properties(record, prefix="NextAired.0")
        self.assertIn("NextAired.0.NextDate", indexed)


class FakeResponse:
    def __init__(self, body):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TestTVMazeClient(unittest.TestCase):
    def test_lookup_and_404(self):
        calls = []

        def opener(request, timeout=None):
            calls.append(request.full_url)
            if "tt0000000" in request.full_url:
                import urllib.error
                raise urllib.error.HTTPError(request.full_url, 404, "nope", {}, None)
            return FakeResponse(b'{"id": 44933, "name": "Severance"}')

        client = TVMazeClient(min_interval=0, opener=opener, sleeper=lambda s: None)
        self.assertEqual(client.lookup("imdb", "tt11280740")["id"], 44933)
        self.assertIsNone(client.lookup("imdb", "tt0000000"))
        self.assertEqual(client.request_count, 2)

    def test_pacing(self):
        sleeps = []
        clock = [100.0]

        def opener(request, timeout=None):
            return FakeResponse(b"[]")

        client = TVMazeClient(min_interval=0.55, opener=opener,
                              sleeper=sleeps.append, clock=lambda: clock[0])
        client.search("Severance")
        client.search("Silo")  # immediate second call must wait
        self.assertTrue(sleeps and sleeps[-1] > 0.5)


class ContextMessageTests(unittest.TestCase):
    def test_next_episode_summary(self):
        record = {
            "tvmaze_id": 1, "status": "Running", "network": "Apple TV",
            "next_episode": {"season": 3, "number": 1, "title": "Return",
                             "airdate": "2027-01-15", "airstamp": None,
                             "local_iso": None},
            "previous_episode": {"season": 2, "number": 10, "title": "Cold Harbor",
                                 "airdate": "2025-03-21"},
        }
        msg = core.context_message(record, title="Severance")
        self.assertIn("S03E01", msg)
        self.assertIn("2027-01-15", msg)
        self.assertIn("Running", msg)
        self.assertIn("S02E10", msg)

    def test_no_next_episode_and_unmatched_and_missing(self):
        msg = core.context_message(
            {"tvmaze_id": 2, "status": "Ended", "network": "Peacock",
             "next_episode": None,
             "previous_episode": {"season": 1, "number": 6, "title": "End",
                                  "airdate": "2026-11-12"}})
        self.assertIn("No next episode announced", msg)
        self.assertIn("Ended", msg)
        msg = core.context_message(
            {"tvmaze_id": None, "unmatched_reason": "Year mismatch"})
        self.assertIn("could not be matched", msg)
        self.assertIn("Year mismatch", msg)
        self.assertIn("No Next Aired data for Silo",
                      core.context_message(None, title="Silo"))


if __name__ == "__main__":
    unittest.main()
