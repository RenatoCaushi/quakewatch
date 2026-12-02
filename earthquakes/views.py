import math
from datetime import timedelta

from django.db.models import Avg, Count, Max
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.utils import timezone

from .models import Earthquake

# Leaflet draws a few thousand circles fine with the canvas renderer.
MAX_POINTS = 3000
MAX_QUERY_LENGTH = 100

# The filter form offers only these values; any other input snaps to one of them
# so the dropdowns always show the filter that was actually applied.
MAG_OPTIONS = (2.5, 3.0, 4.0, 5.0, 6.0)
DAY_OPTIONS = (1, 7, 30)


def _number(value, default, cast):
    """Convert a GET value to a number; fall back to `default` if it's invalid."""
    try:
        result = cast(value)
    except (TypeError, ValueError):
        return default
    # float("nan") and float("inf") are valid floats but meaningless here.
    if isinstance(result, float) and not math.isfinite(result):
        return default
    return result


def _snap(value, options):
    """Largest option <= value (the smallest option if value is below all of them)."""
    return max((o for o in options if o <= value), default=options[0])


def index(request):
    min_mag = _snap(_number(request.GET.get("min_mag"), 2.5, float), MAG_OPTIONS)
    days = _snap(_number(request.GET.get("days"), 7, int), DAY_OPTIONS)
    q = request.GET.get("q", "").strip()[:MAX_QUERY_LENGTH]

    now = timezone.now()
    since = now - timedelta(days=days)
    qs = Earthquake.objects.filter(time__gte=since, magnitude__gte=min_mag)
    if q:
        qs = qs.filter(place__icontains=q)

    stats = qs.aggregate(total=Count("id"), strongest=Max("magnitude"), average=Avg("magnitude"))
    strongest_quake = qs.order_by("-magnitude", "-time").first()

    # TruncDate groups by the current time zone, so build the day range the same way.
    counts = dict(
        qs.annotate(day=TruncDate("time"))
        .values("day")
        .annotate(n=Count("id"))
        .values_list("day", "n")
    )
    first_day, last_day = timezone.localdate(since), timezone.localdate(now)
    all_days = [first_day + timedelta(days=i) for i in range((last_day - first_day).days + 1)]
    # Days with no quakes get an explicit 0 so gaps are visible on the chart.
    chart = {
        "labels": [d.isoformat() for d in all_days],
        "values": [counts.get(d, 0) for d in all_days],
    }

    points = list(
        qs.values("place", "magnitude", "latitude", "longitude", "depth_km", "url")[:MAX_POINTS]
    )

    return render(request, "earthquakes/index.html", {
        "earthquakes": qs[:50],
        "stats": stats,
        "strongest_quake": strongest_quake,
        "chart": chart,
        "points": points,
        "points_shown": len(points),
        "min_mag": min_mag,
        "days": days,
        "mag_options": MAG_OPTIONS,
        "day_options": DAY_OPTIONS,
        "q": q,
    })
