from datetime import datetime, timezone

import requests
from django.core.management.base import BaseCommand, CommandError

from earthquakes.models import Earthquake

BASE = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/{}.geojson"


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
        "place": (props.get("place") or "Pa emër")[:255],
        "time": datetime.fromtimestamp(props["time"] / 1000, tz=timezone.utc),
        "latitude": float(lat),
        "longitude": float(lon),
        "depth_km": float(depth) if depth is not None else None,
        "url": props.get("url") or "",
    }


class Command(BaseCommand):
    help = "Merr tërmetet e fundit nga USGS dhe i ruan në bazën e të dhënave."

    def add_arguments(self, parser):
        parser.add_argument(
            "--feed",
            default="2.5_month",
            help="p.sh. 2.5_week, 2.5_month, 4.5_month, all_day",
        )

    def handle(self, *args, **options):
        url = BASE.format(options["feed"])
        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            features = response.json()["features"]
        except (requests.RequestException, ValueError, KeyError) as exc:
            raise CommandError(f"Nuk u morën të dhënat nga USGS ({url}): {exc}") from exc

        created = skipped = errors = 0
        for feature in features:
            # One broken entry must not stop the whole import.
            try:
                parsed = parse_feature(feature)
            except (KeyError, TypeError, ValueError) as exc:
                errors += 1
                self.stderr.write(f"Gabim te {feature.get('id', '?')}: {exc!r}")
                continue
            if parsed is None:
                skipped += 1
                continue

            usgs_id, fields = parsed
            _, is_new = Earthquake.objects.update_or_create(usgs_id=usgs_id, defaults=fields)
            created += is_new

        self.stdout.write(self.style.SUCCESS(
            f"U procesuan {len(features)} tërmete: {created} të reja, "
            f"{skipped} pa magnitudë, {errors} me gabime."
        ))
