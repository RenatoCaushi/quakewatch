from django.urls import path

from . import views

app_name = "alerts"
urlpatterns = [
    path("", views.alert_list, name="list"),
    path("<int:pk>/toggle/", views.alert_toggle, name="toggle"),
    path("<int:pk>/delete/", views.alert_delete, name="delete"),
]
