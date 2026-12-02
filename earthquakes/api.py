"""Read-only JSON API: /api/earthquakes/ and /api/earthquakes/<usgs_id>/."""
from rest_framework import serializers, viewsets
from rest_framework.pagination import PageNumberPagination

from .filters import filter_quakes, parse_filters
from .models import Earthquake


class EarthquakeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Earthquake
        fields = ["usgs_id", "magnitude", "place", "time", "latitude", "longitude", "depth_km", "url"]


class EarthquakePagination(PageNumberPagination):
    page_size = 100
    page_size_query_param = "page_size"
    max_page_size = 500


class EarthquakeViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Earthquakes from the USGS feed, newest first.

    Filters (same as the website): `min_mag` (2.5, 3, 4, 5, 6), `days` (1, 7, 30), `q` (place text).
    Other values snap to the nearest lower option; the response's `filters` shows what was applied.
    """

    serializer_class = EarthquakeSerializer
    pagination_class = EarthquakePagination
    lookup_field = "usgs_id"
    lookup_value_regex = "[^/]+"

    def get_queryset(self):
        if self.action == "list":
            return filter_quakes(**parse_filters(self.request.query_params))
        return Earthquake.objects.all()

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        response.data["filters"] = parse_filters(request.query_params)
        return response
