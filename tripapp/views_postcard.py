"""
Postcard-data for one DayProgram.

Prepares items for frontend to create shareable postcard(1080x1920).
"""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.text import Truncator
from django.utils import timezone
from django.views.decorators.http import require_GET
from django.conf import settings

from .models import DayProgram, Poll, Location
from .utils import distance_per_day

import re

MAX_PHOTOS = 12
MAX_VIBES = 6


def _user_can_see_trip(user, trip):
    if user.is_superuser:
        return True
    tripper = getattr(user, "tripper", None)
    return tripper is not None and tripper.trips.filter(pk=trip.pk).exists()


@login_required
@require_GET
def dayprogram_postcard_data(request, dayprogram_id):
    dp = get_object_or_404(DayProgram.objects.select_related("trip"), pk=dayprogram_id)
    trippers_on_this_trip = dp.trip.trippers.all()

    if not _user_can_see_trip(request.user, dp.trip):
        raise PermissionDenied

    # ── Points ────────────────────────────────────────────────────────────
    points = [
        {
            "lat": p.latitude,
            "lng": p.longitude,
            "name": p.name,
            "type": p.marker_type,
        }
        for p in dp.points.order_by("created_at", "id")
    ]

    # ── Locations / GPS-route ──────────────────────────────────────────────
    locations = [
        {
            "lat": float(loc.latitude),
            "lng": float(loc.longitude),
            "timestamp": loc.timestamp.isoformat(),
        }
        for loc in Location.objects.filter(
            tripper__trips=dp.trip,
            timestamp__date=dp.tripdate
        ).order_by("timestamp")
    ]

    # ── Name for in stamp ────────────────────────────────────
    bed = next((p for p in points if p["type"] == "bed"), None)
    place = dp.overnight_location or (bed["name"] if bed else "") or dp.trip.name

    # ── Text on polaroid ──────────────────────────────────────
    desc = (dp.description or "").strip()
    first_line = desc.splitlines()[0] if desc else ""
    caption = Truncator(first_line).chars(30)

    # ── Photos ────────────────────────────────────────────────────────────
    photos = [
        {"id": img.id, "url": img.image.url}
        for img in dp.images.order_by("id")[:MAX_PHOTOS]
    ]

    # ── Vibes ─────────────────────────────────────────────────────────────
    vibes = []
    for v in dp.vibes.select_related("tripper").order_by("created_at")[:MAX_VIBES]:
        name = (v.tripper.name or "").split()
        vibes.append({"emoji": v.vibe, "name": name[0] if name else ""})

    # ── Poll-result (poll that got most votes this day) ─────────────
    poll_data = None
    poll = (
        Poll.objects.filter(dayprogram=dp)
        .annotate(total=Count("options__votes"))
        .filter(total__gt=0)
        .order_by("-total", "-created_at")
        .first()
    )
    if poll:
        options = list(poll.options.annotate(n=Count("votes")).order_by("-n", "id"))
        top = options[0].n
        poll_data = {
            "question": Truncator(poll.question).chars(40),
            "winners": [o.text for o in options if o.n == top][:2],
            "votes": top,
            "total": poll.total,
        }

    # ── Distance ─────────────

    tracked_distance = None
    distance_unit = None
    if dp.tripdate < timezone.now().date():
        tripper_with_dawarich = next(
            (t for t in trippers_on_this_trip if t.dawarich_url and t.dawarich_api_key),
            None
        )
        if tripper_with_dawarich:
            tracked_distance = distance_per_day(tripper_with_dawarich, dp.tripdate)
            distance_unit = settings.DISTANCE_UNIT if settings.DISTANCE_UNIT in ('km', 'mi') else None
            if distance_unit == 'mi':
                tracked_distance = tracked_distance / 1.609
            elif distance_unit is None:
                tracked_distance = None

    max_temp = None
    temp_unit = None
    if dp.recorded_weather_text:
        m = re.search(r'Max:\s*(-?\d+(?:[.,]\d+)?)\s*°\s*([CF])', dp.recorded_weather_text)
        max_temp = float(m.group(1).replace(',', '.'))
        temp_unit = "°" + m.group(2)

    return JsonResponse(
        {
            "tripName": dp.trip.name,
            "dayNumber": dp.dayprogramnumber,
            "date": dp.tripdate.isoformat(),
            "caption": caption,
            "place": place,
            "points": points,
            "photos": photos,
            "photoCount": dp.images.count(),
            "vibes": vibes,
            "poll": poll_data,
            "locations": locations,
            "tracked_distance" : tracked_distance,
            "distance_unit": distance_unit,
            "max_temp": max_temp,
            "temp_unit": temp_unit,
        }
    )
