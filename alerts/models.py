from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from earthquakes.models import Earthquake

MAX_ALERTS_PER_USER = 5


class Alert(models.Model):
    """'Email me about quakes of at least M within R km of this point.'"""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alerts")
    name = models.CharField("Emri", max_length=60, help_text="p.sh. Shtëpia, Tirana")
    latitude = models.FloatField("Gjerësia", validators=[MinValueValidator(-90), MaxValueValidator(90)])
    longitude = models.FloatField("Gjatësia", validators=[MinValueValidator(-180), MaxValueValidator(180)])
    radius_km = models.PositiveIntegerField(
        "Rrezja (km)", default=300, validators=[MinValueValidator(10), MaxValueValidator(2000)]
    )
    min_magnitude = models.FloatField(
        "Magnituda minimale", default=4.5, validators=[MinValueValidator(2.5), MaxValueValidator(10)]
    )
    active = models.BooleanField("Aktiv", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name}: M{self.min_magnitude}+ brenda {self.radius_km} km"


class AlertNotification(models.Model):
    """Records that an alert already emailed about a quake, so it is never sent twice."""

    alert = models.ForeignKey(Alert, on_delete=models.CASCADE, related_name="notifications")
    earthquake = models.ForeignKey(Earthquake, on_delete=models.CASCADE, related_name="+")
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["alert", "earthquake"], name="one_notification_per_quake"),
        ]
