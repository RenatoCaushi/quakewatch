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


def _clamp(value, low, high):
    return min(max(value, low), high)


def index(request):
    min_mag = _clamp(_number(request.GET.get("min_mag"), 2.5, float), 0.0, 10.0)
    days = _clamp(_number(request.GET.get("days"), 7, int), 1, 30)
    q = request.GET.get("q", "").strip()[:MAX_QUERY_LENGTH]

    since = timezone.now() - timedelta(days=days)
    qs = Earthquake.objects.filter(time__gte=since, magnitude__gte=min_mag)
    if q:
        qs = qs.filter(place__icontains=q)

    stats = qs.aggregate(total=Count("id"), strongest=Max("magnitude"), average=Avg("magnitude"))

    per_day = (
        qs.annotate(day=TruncDate("time"))
        .values("day")
        .annotate(n=Count("id"))
        .order_by("day")
    )
    chart = {
        "labels": [row["day"].isoformat() for row in per_day],
        "values": [row["n"] for row in per_day],
    }

    points = list(
        qs.values("place", "magnitude", "latitude", "longitude", "depth_km", "url")[:MAX_POINTS]
    )

    return render(request, "earthquakes/index.html", {
        "earthquakes": qs[:50],
        "stats": stats,
        "chart": chart,
        "points": points,
        "points_shown": len(points),
        "min_mag": min_mag,
        "days": days,
        "q": q,
    })
