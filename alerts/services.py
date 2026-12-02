"""Match new earthquakes against users' alerts and email them."""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from earthquakes.models import Earthquake

from .geo import distance_km
from .models import Alert, AlertNotification

logger = logging.getLogger(__name__)

# Only quakes from the last day are emailed, so a big import (e.g. a fresh
# database loading a whole month) never floods anyone's inbox.
LOOKBACK = timedelta(hours=24)


def find_matches(now=None):
    """Return [(alert, [(quake, distance_km), ...]), ...] for quakes not yet emailed."""
    now = now or timezone.now()
    alerts = list(
        Alert.objects.filter(active=True, user__is_active=True)
        .exclude(user__email="")
        .select_related("user")
    )
    if not alerts:
        return []

    lowest = min(a.min_magnitude for a in alerts)
    quakes = list(Earthquake.objects.filter(time__gte=now - LOOKBACK, magnitude__gte=lowest))
    already_sent = set(
        AlertNotification.objects.filter(alert__in=alerts, earthquake__in=quakes)
        .values_list("alert_id", "earthquake_id")
    )

    matches = []
    for alert in alerts:
        hits = []
        for quake in quakes:
            if (
                quake.magnitude < alert.min_magnitude
                or quake.time < alert.created_at  # no alerts for quakes before the alert existed
                or (alert.id, quake.id) in already_sent
            ):
                continue
            km = distance_km(alert.latitude, alert.longitude, quake.latitude, quake.longitude)
            if km <= alert.radius_km:
                hits.append((quake, km))
        if hits:
            hits.sort(key=lambda hit: hit[0].time)
            matches.append((alert, hits))
    return matches


def send_alerts(now=None):
    """Email every alert with new matches. Returns (emails_sent, emails_failed)."""
    sent = failed = 0
    manage_url = settings.SITE_URL + reverse("alerts:list")
    for alert, hits in find_matches(now):
        strongest = max(quake.magnitude for quake, _ in hits)
        subject = f"QuakeWatch: M{strongest:.1f} brenda {alert.radius_km} km nga {alert.name}"
        body = render_to_string("alerts/email.txt", {
            "alert": alert, "hits": hits, "manage_url": manage_url,
        })
        try:
            send_mail(subject, body, None, [alert.user.email])
        except Exception:
            # Not recorded as sent, so the next run tries again.
            logger.exception("Could not send alert %s to user %s", alert.pk, alert.user_id)
            failed += 1
            continue
        AlertNotification.objects.bulk_create(
            [AlertNotification(alert=alert, earthquake=quake) for quake, _ in hits],
            ignore_conflicts=True,
        )
        sent += 1
    return sent, failed
