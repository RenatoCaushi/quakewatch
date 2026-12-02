from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import AlertForm
from .models import MAX_ALERTS_PER_USER, Alert


@login_required
def alert_list(request):
    alerts = request.user.alerts.all()
    form = AlertForm(request.POST or None)
    if request.method == "POST":
        if alerts.count() >= MAX_ALERTS_PER_USER:
            form.add_error(None, f"You can have at most {MAX_ALERTS_PER_USER} alert zones.")
        elif form.is_valid():
            alert = form.save(commit=False)
            alert.user = request.user
            alert.save()
            messages.success(request, f"Alert zone “{alert.name}” saved.")
            return redirect("alerts:list")
    shapes = [
        {"name": a.name, "lat": a.latitude, "lon": a.longitude, "radius_km": a.radius_km, "active": a.active}
        for a in alerts
    ]
    return render(request, "alerts/alert_list.html", {
        "alerts": alerts,
        "shapes": shapes,
        "form": form,
        "max_alerts": MAX_ALERTS_PER_USER,
    })


@login_required
@require_POST
def alert_toggle(request, pk):
    # Filtering by user means another user's alert id gives 404, not access.
    alert = get_object_or_404(Alert, pk=pk, user=request.user)
    alert.active = not alert.active
    alert.save(update_fields=["active"])
    return redirect("alerts:list")


@login_required
@require_POST
def alert_delete(request, pk):
    alert = get_object_or_404(Alert, pk=pk, user=request.user)
    alert.delete()
    messages.success(request, f"Alert zone “{alert.name}” deleted.")
    return redirect("alerts:list")
