from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views
from .api import EarthquakeViewSet

router = DefaultRouter()
router.register("earthquakes", EarthquakeViewSet, basename="earthquake")

urlpatterns = [
    path("", views.index, name="index"),
    path("api/", include(router.urls)),
]
