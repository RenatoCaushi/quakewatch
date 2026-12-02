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


def usgs_feature(usgs_id, mag=4.2, place="5 km S of Durres, Albania", time_ms=None, days_ago=1):
    if time_ms is None:
        time_ms = int((timezone.now() - timedelta(days=days_ago)).timestamp() * 1000)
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
        self.assertContains(response, "No earthquakes yet")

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
        self.assertContains(response, "The map shows the 1 most recent of 2 earthquakes")

    def test_place_name_is_escaped_in_table(self):
        make_quake("x", place="<script>alert(1)</script>")
        response = self.client.get(self.url)
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_chart_shows_zero_for_quiet_days(self):
        make_quake("recent", hours_ago=1)
        make_quake("older", hours_ago=24 * 4)
        chart = self.client.get(self.url, {"days": "7"}).context["chart"]
        # 7 days back up to today, inclusive.
        self.assertEqual(len(chart["labels"]), 8)
        self.assertEqual(sum(chart["values"]), 2)
        self.assertEqual(chart["values"].count(0), 6)
        self.assertEqual(chart["labels"], sorted(chart["labels"]))

    def test_unlisted_values_snap_to_a_dropdown_option(self):
        response = self.client.get(self.url, {"min_mag": "3.7", "days": "14"})
        self.assertEqual(response.context["min_mag"], 3.0)
        self.assertEqual(response.context["days"], 7)
        self.assertContains(response, '<option value="3.0" selected>M 3+</option>', html=True)
        self.assertContains(response, '<option value="7" selected>Last 7 days</option>', html=True)
        self.assertEqual(self.client.get(self.url, {"min_mag": "0.1"}).context["min_mag"], 2.5)

    def test_dropdown_values_are_not_localized(self):
        # Some locales write "2,5", which float() can't read back.
        response = self.client.get(self.url)
        self.assertContains(response, 'value="2.5"')
        self.assertNotContains(response, 'value="2,5"')

    def test_strongest_card_names_the_place(self):
        make_quake("weak", magnitude=3.0, place="Somewhere small")
        make_quake("strong", magnitude=6.1, place="Off the coast of Chile")
        response = self.client.get(self.url)
        self.assertEqual(response.context["strongest_quake"].usgs_id, "strong")
        self.assertContains(response, "Off the coast of Chile")

    def test_external_scripts_have_integrity_hashes(self):
        html = self.client.get(self.url).content.decode()
        for cdn in ("unpkg.com", "cdn.jsdelivr.net"):
            for tag in html.split("<")[1:]:
                if cdn in tag and (tag.startswith("script") or tag.startswith("link")):
                    self.assertIn('integrity="sha384-', tag)


class EarthquakeApiTests(TestCase):
    list_url = reverse("earthquake-list")

    def test_lists_quakes_newest_first(self):
        make_quake("old", hours_ago=5)
        make_quake("new", hours_ago=1)
        data = self.client.get(self.list_url).json()
        self.assertEqual(data["count"], 2)
        self.assertEqual([r["usgs_id"] for r in data["results"]], ["new", "old"])
        self.assertEqual(
            set(data["results"][0]),
            {"usgs_id", "magnitude", "place", "time", "latitude", "longitude", "depth_km", "url"},
        )

    def test_applies_the_same_filters_as_the_page(self):
        make_quake("small", magnitude=3.1)
        make_quake("big", magnitude=5.6, place="Off the coast of Chile")
        make_quake("old", magnitude=6.0, hours_ago=24 * 10)
        data = self.client.get(self.list_url, {"min_mag": "5.2", "days": "7", "q": "chile"}).json()
        self.assertEqual([r["usgs_id"] for r in data["results"]], ["big"])
        self.assertEqual(data["filters"], {"min_mag": 5.0, "days": 7, "q": "chile"})

    def test_bad_parameters_fall_back_to_defaults(self):
        response = self.client.get(self.list_url, {"min_mag": "nan", "days": "abc"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["filters"]["min_mag"], 2.5)

    def test_pagination(self):
        for i in range(3):
            make_quake(f"q{i}")
        data = self.client.get(self.list_url, {"page_size": "2"}).json()
        self.assertEqual(len(data["results"]), 2)
        self.assertIsNotNone(data["next"])

    def test_detail_by_usgs_id(self):
        make_quake("us7000abcd", magnitude=4.4)
        response = self.client.get(reverse("earthquake-detail", args=["us7000abcd"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["magnitude"], 4.4)
        self.assertEqual(self.client.get(reverse("earthquake-detail", args=["nope"])).status_code, 404)

    def test_api_is_read_only(self):
        response = self.client.post(self.list_url, {"usgs_id": "x"}, content_type="application/json")
        self.assertEqual(response.status_code, 405)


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
        self.assertEqual(fields["place"], "Unknown location")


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
        self.assertIn("2 new", out)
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
        self.assertIn("1 without magnitude, 1 malformed", out)
        self.assertIn("broken", err)

    @patch(FETCH_GET)
    def test_duplicate_ids_in_feed_are_merged(self, mock_get):
        mock_get.return_value = fake_response([usgs_feature("a", mag=3.0), usgs_feature("a", mag=3.3)])
        out, _ = self.run_command()
        self.assertEqual(Earthquake.objects.get(usgs_id="a").magnitude, 3.3)
        self.assertIn("1 new", out)

    @patch(FETCH_GET)
    def test_new_count_ignores_updated_quakes(self, mock_get):
        make_quake("a")
        mock_get.return_value = fake_response([usgs_feature("a"), usgs_feature("b")])
        out, _ = self.run_command()
        self.assertIn("1 new", out)

    @patch(FETCH_GET)
    def test_old_quakes_are_deleted(self, mock_get):
        make_quake("ancient", hours_ago=24 * 60)
        make_quake("recent", hours_ago=24 * 10)
        mock_get.return_value = fake_response([])
        out, _ = self.run_command()
        self.assertEqual(list(Earthquake.objects.values_list("usgs_id", flat=True)), ["recent"])
        self.assertIn("Deleted 1 older than 35 days", out)

    @patch(FETCH_GET)
    def test_keep_days_zero_deletes_nothing(self, mock_get):
        make_quake("ancient", hours_ago=24 * 60)
        mock_get.return_value = fake_response([])
        call_command("fetch_earthquakes", "--keep-days", "0", stdout=StringIO(), stderr=StringIO())
        self.assertEqual(Earthquake.objects.count(), 1)

    @patch(FETCH_GET, side_effect=requests.ConnectionError("no internet"))
    def test_usgs_down_raises_clear_error(self, _mock_get):
        with self.assertRaises(CommandError):
            self.run_command()
        self.assertEqual(Earthquake.objects.count(), 0)
