from datetime import datetime, timedelta, timezone

import requests
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone as dj_timezone

from alerts.services import send_alerts
from earthquakes.models import Earthquake

BASE = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/{}.geojson"
# The site shows at most 30 days; keep a little extra as a safety margin.
DEFAULT_KEEP_DAYS = 35
UPDATE_FIELDS = ["magnitude", "place", "time", "latitude", "longitude", "depth_km", "url"]


def parse_feature(feature):
    """Turn one USGS GeoJSON feature into (usgs_id, fields), or None if it has no magnitude.

    Raises KeyError / TypeError / ValueError if the feature is malformed.
    """
    props = feature["properties"]
    if props.get("mag") is None:
        return None
    lon, lat, depth = feature["geometry"]["coordinates"][:3]
    return feature["id"], {
        "magnitude": float(props["mag"]),
        "place": (props.get("place") or "Unknown location")[:255],
        "time": datetime.fromtimestamp(props["time"] / 1000, tz=timezone.utc),
        "latitude": float(lat),
        "longitude": float(lon),
        "depth_km": float(depth) if depth is not None else None,
        "url": props.get("url") or "",
    }


class Command(BaseCommand):
    help = "Import recent earthquakes from the USGS feed and send alert emails."

    def add_arguments(self, parser):
        parser.add_argument(
            "--feed",
            default="2.5_month",
            help="USGS feed name, e.g. 2.5_week, 2.5_month, 4.5_month, all_day",
        )
        parser.add_argument(
            "--keep-days",
            type=int,
            default=DEFAULT_KEEP_DAYS,
            help=f"Delete quakes older than this many days (default {DEFAULT_KEEP_DAYS}; 0 keeps everything).",
        )
        parser.add_argument(
            "--no-alerts",
            dest="alerts",
            action="store_false",
            help="Import without sending alert emails.",
        )

    def handle(self, *args, **options):
        url = BASE.format(options["feed"])
        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            features = response.json()["features"]
        except (requests.RequestException, ValueError, KeyError) as exc:
            raise CommandError(f"Could not fetch data from USGS ({url}): {exc}") from exc

        skipped = errors = 0
        rows = {}  # keyed by usgs_id, so a duplicate in the feed can't break the upsert
        for feature in features:
            # One broken entry must not stop the whole import.
            try:
                parsed = parse_feature(feature)
            except (KeyError, TypeError, ValueError) as exc:
                errors += 1
                self.stderr.write(f"Skipped malformed feature {feature.get('id', '?')}: {exc!r}")
                continue
            if parsed is None:
                skipped += 1
                continue

            usgs_id, fields = parsed
            rows[usgs_id] = Earthquake(usgs_id=usgs_id, **fields)

        deleted = 0
        with transaction.atomic():
            existing = set(
                Earthquake.objects.filter(usgs_id__in=list(rows)).values_list("usgs_id", flat=True)
            )
            # One INSERT ... ON CONFLICT (usgs_id) DO UPDATE per batch instead of a query per quake.
            Earthquake.objects.bulk_create(
                rows.values(),
                batch_size=500,
                update_conflicts=True,
                unique_fields=["usgs_id"],
                update_fields=UPDATE_FIELDS,
            )
            if options["keep_days"] > 0:
                cutoff = dj_timezone.now() - timedelta(days=options["keep_days"])
                # The total from delete() also counts cascaded rows (alert notifications).
                _, per_model = Earthquake.objects.filter(time__lt=cutoff).delete()
                deleted = per_model.get(Earthquake._meta.label, 0)

        created = len(rows) - len(existing)
        self.stdout.write(self.style.SUCCESS(
            f"Processed {len(features)} earthquakes: {created} new, "
            f"{skipped} without magnitude, {errors} malformed. Deleted {deleted} older than {options['keep_days']} days."
        ))

        if options["alerts"]:
            sent, failed = send_alerts()
            self.stdout.write(f"Alert emails: {sent} sent, {failed} failed.")
