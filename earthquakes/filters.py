"""Filter parsing shared by the HTML page and the JSON API."""
import math
from datetime import timedelta

from django.utils import timezone

from .models import Earthquake

MAX_QUERY_LENGTH = 100

# The filter form offers only these values; any other input snaps to one of them
# so the dropdowns always show the filter that was actually applied.
MAG_OPTIONS = (2.5, 3.0, 4.0, 5.0, 6.0)
DAY_OPTIONS = (1, 7, 30)
DEFAULT_MIN_MAG = 2.5
DEFAULT_DAYS = 7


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


def parse_filters(params):
    """Read min_mag / days / q from a QueryDict, always returning safe values."""
    return {
        "min_mag": _snap(_number(params.get("min_mag"), DEFAULT_MIN_MAG, float), MAG_OPTIONS),
        "days": _snap(_number(params.get("days"), DEFAULT_DAYS, int), DAY_OPTIONS),
        "q": params.get("q", "").strip()[:MAX_QUERY_LENGTH],
    }


def filter_quakes(min_mag, days, q, now=None):
    """Earthquakes matching the filters, newest first."""
    since = (now or timezone.now()) - timedelta(days=days)
    qs = Earthquake.objects.filter(time__gte=since, magnitude__gte=min_mag)
    if q:
        qs = qs.filter(place__icontains=q)
    return qs
