from django import forms

from .models import Alert


class AlertForm(forms.ModelForm):
    class Meta:
        model = Alert
        fields = ["name", "latitude", "longitude", "radius_km", "min_magnitude"]
        widgets = {
            "latitude": forms.NumberInput(attrs={"step": "any"}),
            "longitude": forms.NumberInput(attrs={"step": "any"}),
            "radius_km": forms.NumberInput(attrs={"step": 10, "min": 10, "max": 2000}),
            "min_magnitude": forms.NumberInput(attrs={"step": 0.1, "min": 2.5, "max": 10}),
        }
