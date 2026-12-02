from datetime import timedelta
from io import StringIO
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from earthquakes.models import Earthquake

from .geo import distance_km
from .models import MAX_ALERTS_PER_USER, Alert, AlertNotification
from .services import send_alerts

TIRANA = (41.33, 19.82)


def make_user(name="ana"):
    return User.objects.create_user(name, f"{name}@example.com", "a-Strong-pass-123")


def make_alert(user, lat=TIRANA[0], lon=TIRANA[1], radius_km=200, min_magnitude=4.0,
               active=True, created_hours_ago=48):
    alert = Alert.objects.create(
        user=user, name="Tirana", latitude=lat, longitude=lon,
        radius_km=radius_km, min_magnitude=min_magnitude, active=active,
    )
    # auto_now_add can't be set on create, so backdate it afterwards.
    Alert.objects.filter(pk=alert.pk).update(created_at=timezone.now() - timedelta(hours=created_hours_ago))
    alert.refresh_from_db()
    return alert


def make_quake(usgs_id, lat=41.32, lon=19.45, magnitude=5.0, hours_ago=1):
    return Earthquake.objects.create(
        usgs_id=usgs_id, magnitude=magnitude, place=f"Near {usgs_id}",
        time=timezone.now() - timedelta(hours=hours_ago),
        latitude=lat, longitude=lon, depth_km=10,
        url=f"https://earthquake.usgs.gov/earthquakes/eventpage/{usgs_id}",
    )


class DistanceTests(TestCase):
    def test_one_degree_on_the_equator(self):
        self.assertAlmostEqual(distance_km(0, 0, 0, 1), 111.19, places=1)

    def test_same_point_is_zero(self):
        self.assertEqual(distance_km(*TIRANA, *TIRANA), 0)

    def test_across_the_date_line(self):
        # 179.5°E and 179.5°W are 1° apart, not 359°.
        self.assertAlmostEqual(distance_km(0, 179.5, 0, -179.5), 111.19, places=1)


class SendAlertsTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_emails_a_quake_inside_the_zone(self):
        make_alert(self.user)
        make_quake("near", magnitude=5.3)  # ~31 km from Tirana
        self.assertEqual(send_alerts(), (1, 0))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["ana@example.com"])
        self.assertIn("M5.3", message.subject)
        self.assertIn("Near near", message.body)
        self.assertIn("31 km away", message.body)
        self.assertIn("/alerts/", message.body)
        self.assertEqual(AlertNotification.objects.count(), 1)

    def test_email_has_a_designed_html_version(self):
        make_alert(self.user)
        make_quake("near", magnitude=5.3)
        send_alerts()
        html, mimetype = mail.outbox[0].alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn("Near near", html)
        self.assertIn(">5.3<", html)         # badge shows the magnitude with a dot
        self.assertIn("#c0392b", html)       # M5–6 badge color, same as the map
        self.assertIn("/alerts/", html)

    def test_place_names_are_escaped_in_html(self):
        make_alert(self.user)
        quake = make_quake("x")
        Earthquake.objects.filter(pk=quake.pk).update(place="<img src=x onerror=alert(1)>")
        send_alerts()
        html = mail.outbox[0].alternatives[0][0]
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;img src=x", html)

    def test_never_emails_the_same_quake_twice(self):
        make_alert(self.user)
        make_quake("near")
        send_alerts()
        self.assertEqual(send_alerts(), (0, 0))
        self.assertEqual(len(mail.outbox), 1)

    def test_several_quakes_go_in_one_email(self):
        make_alert(self.user)
        make_quake("a")
        make_quake("b", magnitude=4.5)
        send_alerts()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("2 new earthquakes", mail.outbox[0].body)

    def test_ignores_quakes_that_do_not_match(self):
        make_alert(self.user)
        make_quake("far", lat=35.68, lon=139.69)            # Tokyo
        make_quake("weak", magnitude=3.5)                   # below M4
        make_quake("stale", hours_ago=30)                   # older than the 24 h window
        self.assertEqual(send_alerts(), (0, 0))
        self.assertEqual(mail.outbox, [])

    def test_ignores_quakes_from_before_the_alert_existed(self):
        make_alert(self.user, created_hours_ago=0)
        make_quake("earlier", hours_ago=2)
        self.assertEqual(send_alerts(), (0, 0))

    def test_paused_alerts_and_inactive_users_get_nothing(self):
        make_alert(self.user, active=False)
        other = make_user("ben")
        make_alert(other)
        User.objects.filter(pk=other.pk).update(is_active=False)
        make_quake("near")
        self.assertEqual(send_alerts(), (0, 0))

    def test_failed_email_is_retried_next_run(self):
        make_alert(self.user)
        make_quake("near")
        with patch("alerts.services.EmailMultiAlternatives.send", side_effect=OSError("SMTP down")), \
             self.assertLogs("alerts.services", level="ERROR"):
            self.assertEqual(send_alerts(), (0, 1))
        self.assertEqual(AlertNotification.objects.count(), 0)
        self.assertEqual(send_alerts(), (1, 0))


FETCH_GET = "earthquakes.management.commands.fetch_earthquakes.requests.get"


def usgs_response(features):
    response = MagicMock()
    response.json.return_value = {"features": features}
    return response


def near_feature(usgs_id):
    time_ms = int((timezone.now() - timedelta(hours=1)).timestamp() * 1000)
    return {
        "id": usgs_id,
        "properties": {"mag": 5.0, "place": "Near Durres", "time": time_ms, "url": ""},
        "geometry": {"coordinates": [19.45, 41.32, 10]},
    }


class FetchCommandSendsAlertsTests(TestCase):
    def setUp(self):
        make_alert(make_user())

    @patch(FETCH_GET)
    def test_import_triggers_alerts(self, mock_get):
        mock_get.return_value = usgs_response([near_feature("us1")])
        out = StringIO()
        call_command("fetch_earthquakes", stdout=out, stderr=StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("1 sent", out.getvalue())

    @patch(FETCH_GET)
    def test_no_alerts_flag(self, mock_get):
        mock_get.return_value = usgs_response([near_feature("us1")])
        call_command("fetch_earthquakes", "--no-alerts", stdout=StringIO(), stderr=StringIO())
        self.assertEqual(mail.outbox, [])


class AlertViewTests(TestCase):
    url = reverse("alerts:list")
    valid = {"name": "Home", "latitude": "41.33", "longitude": "19.82",
             "radius_km": "300", "min_magnitude": "4.5"}

    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('login')}?next={self.url}")

    def test_create_alert(self):
        response = self.client.post(self.url, self.valid)
        self.assertRedirects(response, self.url)
        alert = Alert.objects.get()
        self.assertEqual((alert.user, alert.name, alert.radius_km), (self.user, "Home", 300))

    def test_rejects_out_of_range_values(self):
        for field, value in [("latitude", "95"), ("longitude", "-181"),
                             ("radius_km", "5"), ("min_magnitude", "1.0")]:
            with self.subTest(field=field):
                response = self.client.post(self.url, {**self.valid, field: value})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors[field])
        self.assertFalse(Alert.objects.exists())

    def test_limit_per_user(self):
        for _ in range(MAX_ALERTS_PER_USER):
            make_alert(self.user)
        response = self.client.post(self.url, self.valid)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Alert.objects.count(), MAX_ALERTS_PER_USER)

    def test_only_own_alerts_are_listed(self):
        make_alert(make_user("ben"))
        self.assertEqual(list(self.client.get(self.url).context["alerts"]), [])

    def test_toggle_and_delete(self):
        alert = make_alert(self.user)
        self.client.post(reverse("alerts:toggle", args=[alert.pk]))
        alert.refresh_from_db()
        self.assertFalse(alert.active)
        self.client.post(reverse("alerts:delete", args=[alert.pk]))
        self.assertFalse(Alert.objects.exists())

    def test_cannot_touch_another_users_alert(self):
        theirs = make_alert(make_user("ben"))
        for name in ("alerts:toggle", "alerts:delete"):
            with self.subTest(name=name):
                self.assertEqual(self.client.post(reverse(name, args=[theirs.pk])).status_code, 404)
        self.assertTrue(Alert.objects.filter(pk=theirs.pk, active=True).exists())

    def test_delete_requires_post(self):
        alert = make_alert(self.user)
        self.assertEqual(self.client.get(reverse("alerts:delete", args=[alert.pk])).status_code, 405)
        self.assertTrue(Alert.objects.filter(pk=alert.pk).exists())
