from datetime import timedelta

from django.db.models import Avg, Count, Max
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.utils import timezone

from .filters import DAY_OPTIONS, MAG_OPTIONS, filter_quakes, parse_filters

# Leaflet draws a few thousand circles fine with the canvas renderer.
MAX_POINTS = 3000


def index(request):
    filters = parse_filters(request.GET)
    now = timezone.now()
    since = now - timedelta(days=filters["days"])
    qs = filter_quakes(**filters, now=now)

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
        "mag_options": MAG_OPTIONS,
        "day_options": DAY_OPTIONS,
        **filters,
    })
