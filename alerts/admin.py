from django.contrib import admin

from .models import Alert, AlertNotification


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "min_magnitude", "radius_km", "active", "created_at")
    list_filter = ("active",)
    search_fields = ("name", "user__username", "user__email")


@admin.register(AlertNotification)
class AlertNotificationAdmin(admin.ModelAdmin):
    list_display = ("alert", "earthquake", "sent_at")
    list_select_related = ("alert", "earthquake")
