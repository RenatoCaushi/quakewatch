from datetime import timedelta
from io import StringIO
from unittest.mock import MagicMock, patch

import requests
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Earthquake
from .management.commands.fetch_earthquakes import parse_feature

FETCH_GET = "earthquakes.management.commands.fetch_earthquakes.requests.get"


def make_quake(usgs_id, magnitude=3.0, place="10 km N of Tirana, Albania", hours_ago=1, depth=10.0):
    return Earthquake.objects.create(
        usgs_id=usgs_id,
        magnitude=magnitude,
        place=place,
        time=timezone.now() - timedelta(hours=hours_ago),
        latitude=41.3,
        longitude=19.8,
        depth_km=depth,
        url=f"https://earthquake.usgs.gov/earthquakes/eventpage/{usgs_id}",
    )


def usgs_feature(usgs_id, mag=4.2, place="5 km S of Durres, Albania", time_ms=1764300000000):
    return {
        "id": usgs_id,
        "properties": {"mag": mag, "place": place, "time": time_ms, "url": "https://example.com/" + usgs_id},
        "geometry": {"coordinates": [19.45, 41.32, 12.5]},
    }


def fake_response(features):
    response = MagicMock()
    response.json.return_value = {"features": features}
    response.raise_for_status.return_value = None
    return response


class IndexViewTests(TestCase):
    url = reverse("index")

    def test_empty_database_loads(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stats"]["total"], 0)
        self.assertContains(response, "Asnjë tërmet")

    def test_shows_recent_quakes_and_stats(self):
        make_quake("a", magnitude=3.0)
        make_quake("b", magnitude=5.0)
        response = self.client.get(self.url)
        stats = response.context["stats"]
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["strongest"], 5.0)
        self.assertAlmostEqual(stats["average"], 4.0)

    def test_filters_by_min_magnitude(self):
        make_quake("small", magnitude=2.6)
        make_quake("big", magnitude=5.5)
        response = self.client.get(self.url, {"min_mag": "5.0"})
        ids = [e.usgs_id for e in response.context["earthquakes"]]
        self.assertEqual(ids, ["big"])

    def test_filters_by_days(self):
        make_quake("today", hours_ago=2)
        make_quake("old", hours_ago=24 * 10)
        response = self.client.get(self.url, {"days": "7"})
        ids = [e.usgs_id for e in response.context["earthquakes"]]
        self.assertEqual(ids, ["today"])

    def test_search_is_case_insensitive(self):
        make_quake("al", place="12 km W of Fier, Albania")
        make_quake("jp", place="Izu Islands, Japan region")
        response = self.client.get(self.url, {"q": "albania"})
        ids = [e.usgs_id for e in response.context["earthquakes"]]
        self.assertEqual(ids, ["al"])

    def test_bad_parameters_fall_back_to_defaults(self):
        for params in (
            {"min_mag": "abc"},
            {"min_mag": "nan"},
            {"min_mag": "inf"},
            {"days": "xyz"},
            {"q": "x" * 5000},
        ):
            with self.subTest(params=params):
                response = self.client.get(self.url, params)
                self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(self.url, {"min_mag": "nan"}).context["min_mag"], 2.5)

    def test_days_are_clamped_between_1_and_30(self):
        self.assertEqual(self.client.get(self.url, {"days": "9999"}).context["days"], 30)
        self.assertEqual(self.client.get(self.url, {"days": "-5"}).context["days"], 1)

    def test_chart_counts_quakes_per_day(self):
        a = make_quake("a", hours_ago=1)
        make_quake("b", hours_ago=1)
        c = make_quake("c", hours_ago=48)
        chart = self.client.get(self.url).context["chart"]
        counts = dict(zip(chart["labels"], chart["values"]))
        self.assertEqual(counts[a.time.date().isoformat()], 2)
        self.assertEqual(counts[c.time.date().isoformat()], 1)
        self.assertEqual(sum(chart["values"]), 3)

    def test_map_notice_when_points_are_capped(self):
        make_quake("a")
        make_quake("b")
        with patch("earthquakes.views.MAX_POINTS", 1):
            response = self.client.get(self.url)
        self.assertEqual(response.context["points_shown"], 1)
        self.assertContains(response, "Harta tregon 1 tërmetet më të fundit nga 2")

    def test_place_name_is_escaped_in_table(self):
        make_quake("x", place="<script>alert(1)</script>")
        response = self.client.get(self.url)
        self.assertNotContains(response, "<script>alert(1)</script>")


class ParseFeatureTests(TestCase):
    def test_parses_a_normal_feature(self):
        usgs_id, fields = parse_feature(usgs_feature("us1"))
        self.assertEqual(usgs_id, "us1")
        self.assertEqual(fields["magnitude"], 4.2)
        self.assertEqual(fields["latitude"], 41.32)
        self.assertEqual(fields["depth_km"], 12.5)
        self.assertIsNotNone(fields["time"].tzinfo)

    def test_returns_none_without_magnitude(self):
        self.assertIsNone(parse_feature(usgs_feature("us2", mag=None)))

    def test_missing_place_gets_default_name(self):
        _, fields = parse_feature(usgs_feature("us3", place=None))
        self.assertEqual(fields["place"], "Pa emër")


class FetchEarthquakesCommandTests(TestCase):
    def run_command(self):
        out, err = StringIO(), StringIO()
        call_command("fetch_earthquakes", "--feed", "2.5_week", stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    @patch(FETCH_GET)
    def test_creates_earthquakes(self, mock_get):
        mock_get.return_value = fake_response([usgs_feature("a"), usgs_feature("b")])
        out, _ = self.run_command()
        self.assertEqual(Earthquake.objects.count(), 2)
        self.assertIn("2 të reja", out)
        self.assertIn("2.5_week", mock_get.call_args.args[0])

    @patch(FETCH_GET)
    def test_running_twice_does_not_duplicate(self, mock_get):
        mock_get.return_value = fake_response([usgs_feature("a")])
        self.run_command()
        mock_get.return_value = fake_response([usgs_feature("a", mag=4.9)])
        self.run_command()
        self.assertEqual(Earthquake.objects.count(), 1)
        self.assertEqual(Earthquake.objects.get(usgs_id="a").magnitude, 4.9)

    @patch(FETCH_GET)
    def test_bad_feature_does_not_stop_the_import(self, mock_get):
        broken = {"id": "broken", "properties": {"mag": 3.0}}  # no geometry, no time
        mock_get.return_value = fake_response([broken, usgs_feature("ok"), usgs_feature("nomag", mag=None)])
        out, err = self.run_command()
        self.assertEqual(list(Earthquake.objects.values_list("usgs_id", flat=True)), ["ok"])
        self.assertIn("1 pa magnitudë, 1 me gabime", out)
        self.assertIn("broken", err)

    @patch(FETCH_GET, side_effect=requests.ConnectionError("no internet"))
    def test_usgs_down_raises_clear_error(self, _mock_get):
        with self.assertRaises(CommandError):
            self.run_command()
        self.assertEqual(Earthquake.objects.count(), 0)
