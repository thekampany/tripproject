from django.shortcuts import render, get_object_or_404, redirect
from .models import Trip, Tripper, Badge, DayProgram, Checklist, ChecklistItem, Image, Question, Point
from .models import BingoCard, BingoAnswer, BadgeAssignment
from .models import Tribe, UserProfile, LogEntry, Link, Route, TripExpense, Location, ImmichPhotos, ScheduledItem
from .models import TripperDocument, LogEntryLike, Comment, InviteCode, TripBudget
from .models import TripOutline, MapMarkerDraft, OllamaJob, DayVibe, ItineraryNote, TripDocument
from .models import Poll, PollOption, PollVote, ThingToDo
from .forms import BadgeForm, TripForm, ChecklistItemForm, ImageForm, BingoAnswerForm
from .forms import CustomUserCreationForm
from .forms import AnswerForm, TripperForm, TripperAdminForm
from .forms import TribeCreationForm, AddTrippersForm, DayProgramForm
from .forms import QuestionForm, PointForm, BingoCardForm
from .forms import BadgeAssignmentFormSet, LogEntryForm
from .forms import BadgeplusQForm, QuestionplusBForm
from .forms import LinkForm, RouteForm, SuggestionForm, TripExpenseForm, TripUpdateForm, UserUpdateForm, ScheduledItemForm, ScheduledItemFlightForm
from .forms import TripperDocumentForm, TripDocumentForm, TripBudgetForm, ThingToDoForm, LinkEditForm, TripDocumentEditForm
from .serializers import TripOutlineSerializer
from .serializers import TripSerializer, TripMapDataSerializer, LogEntryLikeSerializer

from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.views.decorators.http import require_POST, require_GET
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from .decorators import tripper_required, user_owns_tripper, is_in_tribe, is_tripper_in_same_trip, is_tripper_in_same_tribe

from django.contrib.auth.models import User
from .utils import get_random_unsplash_image
from .utils import generate_static_map_for_trip
from .utils import country_code_to_name
from .utils import reverse_geocode_area
from .utils import distance_per_day
from .utils import distance_per_tripper
from .utils import get_latest_github_version
from .utils import is_update_available
from .utils import get_response_language
from .utils import reverse_geocode_country_code
from .utils import get_travel_risk_alerts
from .utils import alpha2_to_alpha3
from .utils import haversine
from .utils import flight_timezones

from django.db.models import Count, Q
from django.db.models import Prefetch
from django.db.models import Max

from django.core.mail import send_mail
from django.core.mail import EmailMultiAlternatives

from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.contrib import messages


from django.urls import reverse
from django.conf import settings
from django.contrib.sites.shortcuts import get_current_site
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.utils import timezone
from datetime import timedelta, date, datetime
from django.utils.formats import date_format
import uuid
from django.http import JsonResponse
from django.http import HttpResponse
from django.http import HttpResponseForbidden
import json
import requests

from django.utils.timezone import now
from django_q.tasks import async_task
from django_q.models import Task

import os
import zipfile
import base64
from django.http import FileResponse
from io import BytesIO
from PIL import Image as PILImage
from collections import Counter
from statistics import mean

from rest_framework import viewsets, status, generics
from django.contrib.auth.forms import AuthenticationForm
from rest_framework.decorators import action
from django.templatetags.static import static

from rdp import rdp

from django.db.models import F
from django.db.models.functions import Coalesce
from django.db.models import Sum

import qrcode
import random

from django.db.models import Min, Avg
from django.db.models.expressions import RawSQL
from django.utils.translation import gettext as _
from django.core.exceptions import PermissionDenied


import traceback
import logging

import polyline as polyline_decoder

from django.core.cache import cache
from django.utils.hashable import make_hashable

from .ics import build_calendar
from .models import CalendarFeedToken

from django.utils.http import url_has_allowed_host_and_scheme


import hashlib




logger = logging.getLogger(__name__)


def index(request):
    category = settings.UNSPLASH_CATEGORY
    background_image_url = get_random_unsplash_image(category)

    latest_version = get_latest_github_version("thekampany/tripproject")
    update_available = is_update_available(settings.VERSION, latest_version)

    return render(request, 'tripapp/index.html', {
        'background_image_url': background_image_url,
        'APP_NAME': settings.APP_NAME,
        'VERSION': settings.VERSION,
        'ALLOW_REGISTRATION': settings.ALLOW_REGISTRATION,
        'form': AuthenticationForm(),
        'latest_version': latest_version,
        'update_available': update_available,
    })

@login_required
def tribe_trips(request):
    user = request.user
    user_profile = request.user.userprofile
    tribes = user_profile.tribes.all()
    today = timezone.now().date()
    trips = (
        Trip.objects.filter(
            tribe__in=tribes,
            date_to__gte=today
        )
        .order_by('-date_from', '-id')
    )

    category = "roadtrip"
    background_image_url = get_random_unsplash_image(category)
    for trip in trips:
        trip.country_codes_list = trip.country_codes.split(',') if trip.country_codes else []
    admin_trips = Trip.objects.filter(trippers__name=user, trippers__is_trip_admin=True)
    tripper = None
    if request.user.is_authenticated:
        tripper = Tripper.objects.filter(user=request.user).first()

    enable_admin = settings.ENABLE_ADMIN

    return render(request, 'tripapp/tribe_trips.html',
        {'tribes': tribes,
         'trips': trips,
         'background_image_url': background_image_url,
         'admin_trips': admin_trips,
         'tripper' : tripper,
         'logged_on_tripper':tripper,
         'enable_admin': enable_admin,
         'today': date.today(),
         'ollama_configured': bool(getattr(settings, 'OLLAMA_URL', None)),
        })


@login_required
def invite_to_tribe(request):
    if request.method == 'POST':
        invite_type = request.POST.get('invite_type')
        tribe_id = request.POST['tribe_id']
        tribe = get_object_or_404(Tribe, id=tribe_id)

        if invite_type == "email":
            raw_emails = request.POST.getlist('emails')
            emails = [e.strip() for e in raw_emails if e.strip()]

            valid_emails = []
            invalid_emails = []
            for e in emails:
                try:
                    validate_email(e)
                    valid_emails.append(e)
                except ValidationError:
                    invalid_emails.append(e)

            current_site = request.get_host()
            current_port = request.get_port()
            invite_url = request.build_absolute_uri(
                f'/register/invite/{urlsafe_base64_encode(force_bytes(tribe_id))}/'
            )
            app_url = settings.APP_URL
            subject = 'Invitation to join a tribe'
            uid = urlsafe_base64_encode(force_bytes(tribe_id))

            html_content = render_to_string('tripapp/invite_email.html', {
                'user': request.user,
                'tribe_id': tribe_id,
                'tribe_name': tribe.name,
                'domain': current_site,
                'port': current_port,
                'uid': uid,
                'protocol': 'https' if request.is_secure() else 'http',
                'invite_url': invite_url,
                'app_url': app_url
            })
            text_content = strip_tags(html_content)

            sent_count = 0
            for recipient in valid_emails:
                email_msg = EmailMultiAlternatives(
                    subject, text_content, settings.DEFAULT_FROM_EMAIL, [recipient]
                )
                email_msg.attach_alternative(html_content, "text/html")
                email_msg.send()
                sent_count += 1

            if sent_count:
                messages.success(request, f"{sent_count} invite(s) verstuurd.")
            if invalid_emails:
                messages.warning(
                    request,
                    f"Ongeldige adres(sen) overgeslagen: {', '.join(invalid_emails)}"
                )

        elif invite_type == "code":
            invite = InviteCode.create_code(tribe)
            uid = urlsafe_base64_encode(force_bytes(tribe.id))
            invite_url = request.build_absolute_uri(
                reverse('tripapp:register_invite', kwargs={'uid': uid})
            )
            qr = qrcode.QRCode(box_size=6, border=4)
            qr.add_data(invite_url)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = BytesIO()
            img.save(buffer)
            qr_base64 = base64.b64encode(buffer.getvalue()).decode()
            return render(request, "tripapp/invite_code_success.html", {
                "tribe": tribe,
                "invite_code": invite.code,
                "invite_url": invite_url,
                "qr_base64": qr_base64,
            })

        return redirect('tripapp:trip_list')

    tribes = request.user.userprofile.tribes.all()
    return render(request, 'tripapp/invite_to_tribe.html', {'tribes': tribes})


def get_past_distance(tripper, past_trips):
    relevant = sorted(
        (t.id, t.date_from, t.date_to)
        for t in past_trips
        if t.is_tripper and t.date_from and t.date_to
    )
    if not relevant:
        return 0

    signature = hashlib.md5(repr(relevant).encode()).hexdigest()
    cache_key = f"past_distance:{tripper.pk}:{signature}"

    return cache.get_or_set(
        cache_key,
        lambda: sum(
            distance_per_tripper(tripper, date_from, date_to)
            for _, date_from, date_to in relevant
        ),
        timeout=60 * 60 * 24 * 30,
    )

@login_required
def trip_list(request):
    user_profile = request.user.userprofile
    tribes = user_profile.tribes.all()
    tripper = None
    today = timezone.now().date()

    if request.user.is_authenticated:
        tripper = Tripper.objects.filter(user=request.user).first()

    only_mine = request.GET.get("only_mine") == "true"

    trips = Trip.objects.filter(tribe__in=tribes).order_by('-date_from', '-id')

    if only_mine and tripper:
        trips = trips.filter(trippers=tripper)

    for trip in trips:
        trip.is_tripper = tripper in trip.trippers.all() if tripper else False
        trip.country_codes_list = trip.country_codes.split(',') if trip.country_codes else []

    upcoming = sorted(
        (t for t in trips if t.date_to and t.date_to >= today),
        key=lambda t: t.date_from or t.date_to,
    )
    past = [t for t in trips if not t.date_to or t.date_to < today]

    ongoing = any(t.date_from and t.date_from <= today for t in upcoming)
    next_trip = next((t for t in upcoming if t.date_from and t.date_from > today), None)

    days_until_next = (next_trip.date_from - today).days if next_trip else None

    distance_unit = settings.DISTANCE_UNIT if settings.DISTANCE_UNIT in ('km', 'mi') else None
    past_distance = None
    if distance_unit:
        past_distance = get_past_distance(tripper, past)
        if distance_unit == 'mi':
            past_distance /= 1.609

    return render(request, 'tripapp/trip_list.html', {
        'tribes': tribes,
        'trips': trips,
        'upcoming': upcoming,
        'ongoing': ongoing,
        'past': past,
        'background_image_url': get_random_unsplash_image(settings.UNSPLASH_CATEGORY),
        'tripper':tripper,
        'logged_on_tripper':tripper,
        "only_mine": only_mine,
        "enable_admin": settings.ENABLE_ADMIN,
        'days_until_next': days_until_next,
        'past_distance': past_distance,
        'distance_unit': distance_unit
        })



@is_in_tribe
def trip_detail(request, slug):
    trip = get_object_or_404(Trip, slug=slug)
    dayprograms = DayProgram.objects.filter(trip=trip).order_by('tripdate')
    checklist = Checklist.objects.get_or_create(trip=trip)[0]
    checklist_items = ChecklistItem.objects.filter(checklist=checklist).order_by('is_completed', 'id')
    items = checklist.items.all()
    today = date.today()
    tripper = None
    if request.user.is_authenticated:
        tripper = Tripper.objects.filter(user=request.user).first()

    enable_admin = settings.ENABLE_ADMIN

    vibe_days = []
    for dp in dayprograms:
        vibes = DayVibe.objects.filter(dayprogram=dp).select_related('tripper')
        vibe_days.append({
            'dayprogram': dp,
            'vibes': vibes,
            'state': 'today' if dp.tripdate == today else ('past' if dp.tripdate < today else 'future'),
        })

    yesterday = today - timedelta(days=1)
    focus_days = []
    trip_ended = False
    for dp in dayprograms:
        if dp.tripdate < yesterday:
            continue
        state = 'today' if dp.tripdate == today else ('yesterday' if dp.tripdate == yesterday else 'future')
        focus_days.append({'dayprogram': dp, 'state': state})

    if dayprograms and not focus_days:
        # last day of the trip is before yesterday
        trip_ended = True

    default_view = 'day'
    if request.user.is_authenticated:
        default_view = request.user.userprofile.preferred_itinerary_view

    view_mode = request.GET.get('view', default_view)

    map_points = []
    map_extra_points = []
    simplified_locations =[]
    map_track = []

    if view_mode == "map":
        for dp in dayprograms:
            bed = dp.bed_point
            if not bed:
                continue

            # same bed on subsequent days is one stop
            if map_points and map_points[-1]["id"] == bed.id:
                map_points[-1]["last_day"] = dp.dayprogramnumber
                map_points[-1]["last_date"] = dp.tripdate
                continue

            map_points.append({
                "id": bed.id,
                "name": bed.name,
                "lat": bed.latitude,
                "lng": bed.longitude,
                "first_day": dp.dayprogramnumber,
                "last_day": dp.dayprogramnumber,
                "first_date": dp.tripdate,
                "last_date": dp.tripdate,
                "url": reverse("tripapp:dayprogram_detail", args=[dp.id]),
                "map_url": reverse("tripapp:trip_dayprogram_points", args=[trip.id, dp.id]),
            })

        for p in map_points:
            p["label"] = (
                _("Day %(n)s") % {"n": p["first_day"]} if p["first_day"] == p["last_day"]
                else _("Days %(a)s–%(b)s") % {"a": p["first_day"], "b": p["last_day"]}
            )
            if p["last_date"] < today:
                p["state"] = "past"
            elif p["first_date"] <= today:
                p["state"] = "today"
            else:
                p["state"] = "future"
            del p["first_date"], p["last_date"]

        bed_ids = {p["id"] for p in map_points}
        for pt in trip.points.prefetch_related('dayprograms'):
            if pt.id in bed_ids or pt.latitude is None or pt.longitude is None:
                continue
            first_dp = min(pt.dayprograms.all(), key=lambda d: d.tripdate, default=None)
            map_extra_points.append({
                "id": pt.id,
                "name": pt.name,
                "lat": float(pt.latitude),
                "lng": float(pt.longitude),
                "url": reverse("tripapp:dayprogram_detail", args=[first_dp.id]) if first_dp else None,
                "date": date_format(first_dp.tripdate, "D d M") if first_dp else None,
            })

        if trip.date_from and trip.date_to:
            points_list = list(trip.points.prefetch_related('dayprograms'))
            for p in points_list:
                dates = [dp.tripdate for dp in p.dayprograms.all()]
                p.avg_tripdate = (
                    sum(d.toordinal() for d in dates) / len(dates) if dates else None
                )

            points = sorted(points_list, key=lambda p: p.id)
            projected_itinerary_points = sorted(
                points_list, key=lambda p: (p.avg_tripdate is None, p.avg_tripdate)
            )

            start_of_day = timezone.make_aware(datetime.combine(trip.date_from, datetime.min.time()))
            end_of_day = timezone.make_aware(datetime.combine(trip.date_to, datetime.max.time()))
            trippers = trip.trippers.all()

            locations_qs = Location.objects.filter(
                tripper__in=trippers,
                timestamp__range=(start_of_day, end_of_day),
            )
            last_location = locations_qs.order_by('-timestamp').first()
            locations_version = last_location.timestamp.isoformat() if last_location else 'none'
            locations_cache_key = f"trip_map_locations_{trip.id}_{locations_version}"

            cached_locations = cache.get(locations_cache_key)
            if cached_locations is not None:
                simplified_ids, all_locations_count = cached_locations
                simplified_locations = list(
                    Location.objects.filter(id__in=simplified_ids).order_by('timestamp')
                )
                simplified_locations_count = len(simplified_ids)
            else:
                all_locations = list(locations_qs.order_by('timestamp'))
                all_locations_count = len(all_locations)

                coords = [(float(loc.latitude), float(loc.longitude)) for loc in all_locations]
                simplified_coords = coords

                if coords:
                    cleaned = [coords[0]]
                    for c in coords[1:]:
                        if abs(c[0] - cleaned[-1][0]) > 1e-5 or abs(c[1] - cleaned[-1][1]) > 1e-5:
                            cleaned.append(c)
                    coords = cleaned

                    if len(coords) > 5000:
                        step = len(coords) // 5000
                        coords = coords[::step]

                    if len(coords) > 150:
                        simplified_coords = rdp(coords, epsilon=0.01)
                    else:
                        simplified_coords = coords

                latlon_set = {(float(lat), float(lon)) for lat, lon in simplified_coords}
                for loc in all_locations:
                    key = (float(loc.latitude), float(loc.longitude))
                    if key in latlon_set:
                        simplified_locations.append(loc)
                        latlon_set.remove(key)

                simplified_locations_count = len(simplified_locations)
                cache.set(
                    locations_cache_key,
                    ([loc.id for loc in simplified_locations], all_locations_count),
                    timeout=36000,
                )
    # Per tripper 1 line
    tracks = {}
    for loc in simplified_locations:
        tracks.setdefault(loc.tripper_id, []).append(
            [float(loc.longitude), float(loc.latitude)]   # MapLibre: eerst lng!
        )
    map_track = [line for line in tracks.values() if len(line) > 1]

    return render(request, 'tripapp/trip_detail.html', {
        'trip': trip,
        'dayprograms': dayprograms,
        'checklist': checklist,
        'items': checklist_items,
        'today': today,
        'tripper': tripper,
        'logged_on_tripper': tripper,
        'view_mode': view_mode,
        'enable_admin': enable_admin,
        'vibe_days': vibe_days,
        'focus_days': focus_days,
        'trip_ended': trip_ended,
        'map_points': map_points,
        'map_extra_points': map_extra_points,
        'map_track': map_track,
    })

@login_required
def create_trip(request, tribe_id):
    tribe = get_object_or_404(Tribe, pk=str(tribe_id))
    if request.method == 'POST':
        form = TripForm(request.POST,user=request.user)
        if form.is_valid():
            trip = form.save()
            if trip.date_from:
                date_from = trip.date_from
                date_to = trip.date_to
                current_date = date_from
                daynumber =1

                # Create DayProgram entries for each day in the trip
                while current_date <= date_to:
                    DayProgram.objects.create(trip=trip, tripdate=current_date, dayprogramnumber=daynumber)
                    current_date += timedelta(days=1)
                    daynumber += 1

            # Ensure the logged-in user is also a Tripper for this trip
            user = request.user
            tripper, created = Tripper.objects.get_or_create(user=user, defaults={'name': user.username})
            tripper.trips.add(trip)
            tripper.is_trip_admin = True
            tripper.save()


            return redirect('tripapp:tribe_trips')
    else:
        form = TripForm(user=request.user, tribe=tribe)
    return render(request, 'tripapp/create_trip.html', {'form': form})

@login_required
def delete_trip(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)

    if request.method != 'POST':
        return redirect('tripapp:trip_list')

    user = request.user
    try:
        tripper = Tripper.objects.get(user=user, trips=trip)
    except Tripper.DoesNotExist:
        return HttpResponseForbidden("No tripper on this trip.")

    if not tripper.is_trip_admin:
        return HttpResponseForbidden("Only trip admin can remove trip")

    if trip.date_from is None or trip.date_from > date.today():
        trip.delete()
        return redirect('tripapp:trip_list')

    return HttpResponseForbidden("Trip has started and can not be removed.")

@is_in_tribe
def trip_trippers(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    trippers = trip.trippers.annotate(
        badge_count=Count('badge_assignments', filter=Q(badge_assignments__trip=trip)),
        total_badge_count=Count('badge_assignments')
    ).order_by('-badge_count', '-total_badge_count')

    return render(request, 'tripapp/trip_trippers.html', {'trip': trip, 'trippers': trippers})

@login_required
def upload_badge(request):

    user = request.user
    user_profile = user.userprofile
    tribes = user_profile.tribes.all()

    if request.method == 'POST':
        form = BadgeForm(request.POST, request.FILES)
        form.fields['tribe'].queryset = tribes
        if form.is_valid():
            badge = form.save(commit=False)
            badge.save()
            return redirect('tripapp:trip_list')
        else:
            print(form.errors)

    else:
        form = BadgeForm()
        form.fields['tribe'].queryset = tribes

    return render(request, 'tripapp/upload_badge.html', {'form': form})


@is_tripper_in_same_tribe
def tripper_badgeassignments(request, tripper_id):
    tripper = get_object_or_404(Tripper, id=tripper_id)
    badge_assignments = BadgeAssignment.objects.filter(tripper=tripper).select_related('badge', 'trip').order_by(F('trip__id').desc(nulls_last=True))
    badges = [assignment.badge for assignment in badge_assignments]
    count_tripper_badges = BadgeAssignment.objects.filter(tripper=tripper).count()
    return render(request, 'tripapp/tripper_badgeassignments.html', {'tripper': tripper, 'badges': badges, 'count_tripper_badges':count_tripper_badges})


@is_in_tribe
def trip_tripper_badgeassignments(request, trip_id, tripper_id):
    trip = get_object_or_404(Trip, id=trip_id)
    tripper = get_object_or_404(Tripper, id=tripper_id)
    badge_assignments = BadgeAssignment.objects.filter(trip=trip, tripper=tripper).select_related('badge')
    badges = [assignment.badge for assignment in badge_assignments]
    return render(request, 'tripapp/trip_tripper_badgeassignments.html', {'trip': trip, 'tripper': tripper, 'badges': badges})

@is_in_tribe
def dayprogram_detail(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
    questions = Question.objects.filter(dayprogram=dayprogram).all()
    form = AnswerForm() if request.user.is_authenticated else None
    suggestionform = SuggestionForm() if request.user.is_authenticated else None
    images = dayprogram.images.all()
    trippers_on_this_trip = dayprogram.trip.trippers.all()
    trippers_names = [tripper.name for tripper in trippers_on_this_trip]

    routes = dayprogram.routes.all()
    log_entries = dayprogram.logentries.all()
    logentry_ids = [le.id for le in log_entries]
    likes = LogEntryLike.objects.filter(logentry_id__in=logentry_ids).select_related('user', 'user__tripper')

    likes_per_logentry = {}
    for like in likes:
        likes_per_logentry.setdefault(like.logentry_id, []).append(like)

    for le in log_entries:
        le.likes_list = likes_per_logentry.get(le.id, [])
        le.likes_display = [f"{like.display_name} {like.emoji}" for like in le.likes_list]

        counts = Counter([like.emoji for like in le.likes_list])
        le.emoji_counts = dict(counts)

    emoji_options = ["👍", "❤️", "🔥", "😂", "🎉","💪","🤩","😱"]

    logged_on_tripper = Tripper.objects.filter(name=request.user.username).first()

    previous_dayprogram = DayProgram.objects.filter(
        trip=dayprogram.trip,
        dayprogramnumber__lt=dayprogram.dayprogramnumber
    ).order_by('-dayprogramnumber').first()

    next_dayprogram = DayProgram.objects.filter(
        trip=dayprogram.trip,
        dayprogramnumber__gt=dayprogram.dayprogramnumber
    ).order_by('dayprogramnumber').first()

    is_day_in_future = None
    day_state = None

    if dayprogram.tripdate > timezone.now().date():
        is_day_in_future = True
        day_state = "future"

    if dayprogram.tripdate == timezone.now().date():
        day_state = "today"
    if dayprogram.tripdate < timezone.now().date():
        day_state = "past"

    tracked_distance = None
    distance_unit = None
    if dayprogram.tripdate < timezone.now().date():
        tripper_with_dawarich = next(
            (t for t in trippers_on_this_trip if t.dawarich_url and t.dawarich_api_key),
            None
        )
        if tripper_with_dawarich:
            tracked_distance = distance_per_day(tripper_with_dawarich, dayprogram.tripdate)
            distance_unit = settings.DISTANCE_UNIT if settings.DISTANCE_UNIT in ('km', 'mi') else None
            if distance_unit == 'mi':
                tracked_distance = tracked_distance / 1.609
            elif distance_unit is None:
                tracked_distance = None

    questions_with_badge_info = []
    for question in questions:
        question_info = {
            'question': question,
            'trippers_badge_info': []
        }
        for tripper in trippers_on_this_trip:
            has_badge = BadgeAssignment.objects.filter(
                tripper=tripper,
                badge=question.badge
            ).exists()
            question_info['trippers_badge_info'].append({
                'tripper': tripper,
                'has_badge': has_badge
            })
        questions_with_badge_info.append(question_info)

    badge_id = request.GET.get('badge')
    badge = None
    if badge_id:
        badge = Badge.objects.filter(pk=badge_id).first()

    links_without_scheduled_item = dayprogram.links.filter(scheduled_item__isnull=True)
    links_with_scheduled_item = dayprogram.links.filter(scheduled_item__isnull=False)
    scheduled_items = dayprogram.scheduled_items.all().order_by('start_time')

    # -------- Weather --------
    weather_forecast_data = None
    if dayprogram.tripdate in [ date.today() + timedelta(days=i) for i in range(0, 4)]:
        points = dayprogram.points.all()
        if points.exists():
            lat = sum(p.latitude for p in points) / len(points)
            lon = sum(p.longitude for p in points) / len(points)

            trip_date = dayprogram.tripdate

            # Open-Meteo API
            url = settings.OPEN_METEO_API_URL

            params = {
                'latitude': lat,
                'longitude': lon,
                'hourly': 'temperature_2m,weather_code',
                'timezone': settings.OPEN_METEO_TIMEZONE,
                'start_date': trip_date,
                'end_date': trip_date,
            }
            if settings.TEMPERATURE_UNIT == 'F':
                params['temperature_unit'] = 'fahrenheit'

            try:
                response = requests.get(url, params=params, timeout=5)
                if response.status_code == 200:
                    data = response.json()
                    times = data["hourly"]["time"]
                    weather_codes = data["hourly"]["weather_code"]
                    temperatures = data["hourly"]["temperature_2m"]

                    if weather_codes:
                        avg_code = round(mean(weather_codes))
                        max_code = max(weather_codes)
                        most_common_code = Counter(weather_codes).most_common(1)[0][0]
                        max_temp = max(temperatures)

                        weather_forecast_data = {
                            "date": trip_date.isoformat(),
                            "weather_code_avg": avg_code,
                            "weather_code_max": max_code,
                            "weather_code_mode": most_common_code,
                            "temperature_max": max_temp,
                         }
            except Exception as e:
                print(f"Error retrieving weather: {e}")
    # -------- End Weather --------

    # -------- Travel risk --------
    travel_risk_alerts = []
    if dayprogram.tripdate in [date.today() + timedelta(days=i) for i in range(0, 2)]:
        points = dayprogram.points.all()
        if points.exists():
            first_point = points.first()
            alpha2_code = reverse_geocode_country_code(first_point.latitude, first_point.longitude)
            # print(f"[travel_risk] geocode van point ({first_point.latitude}, {first_point.longitude}) -> {alpha2_code}")
            if not alpha2_code:
                alpha2_code = dayprogram.trip.get_first_country_code()
                # print(f"[travel_risk] geocode leeg, fallback naar trip country: {alpha2_code}")
        else:
            alpha2_code = dayprogram.trip.get_first_country_code()
            # print(f"[travel_risk] geen points, trip country: {alpha2_code}")

        country_iso = alpha2_to_alpha3(alpha2_code)
        # print(f"[travel_risk] alpha2 {alpha2_code} -> alpha3 {country_iso}")

        if country_iso:
            alerts_data = get_travel_risk_alerts(country_iso, "High")
            if alerts_data and alerts_data.get('data'):
                cutoff = timezone.now() - timedelta(days=14)
                for alert in alerts_data['data']:
                    event_date_str = alert.get('event_date')
                    if not event_date_str:
                        continue
                    try:
                        event_date = datetime.fromisoformat(event_date_str)
                    except ValueError:
                        continue
                    if timezone.is_naive(event_date):
                        event_date = timezone.make_aware(event_date, timezone.get_default_timezone())
                    if event_date < cutoff:
                        continue

                    alert_lat = alert.get('latitude')
                    alert_lon = alert.get('longitude')
                    if alert_lat is None or alert_lon is None:
                        continue
                    if points:
                        for point in points:
                            distance = haversine(
                                point.latitude, point.longitude, alert_lat, alert_lon
                            )
                            if distance <= 50:
                                travel_risk_alerts.append(alert)
                                break
                    else:
                        travel_risk_alerts.append(alert)
    # -------- End Travel risk --------

    DEFAULT_VIBES = ['🏖️', '🏃', '🌧️', '🏛️', '🍽️', '🚗', '🎉']
    tripper   = Tripper.objects.filter(user=request.user).first()
    my_vibe   = DayVibe.objects.filter(dayprogram=dayprogram, tripper=tripper).first() if tripper else None
    other_vibes = DayVibe.objects.filter(dayprogram=dayprogram).exclude(tripper=tripper).select_related('tripper') if tripper else []

    polls    = Poll.objects.filter(dayprogram=dayprogram).prefetch_related(
        'options__votes__tripper'
    )
    my_vote_ids = set()
    if tripper:
        my_vote_ids = set(
            PollVote.objects.filter(
                option__poll__dayprogram=dayprogram,
                tripper=tripper
            ).values_list('option_id', flat=True)
        )

    selected_things = ThingToDo.objects.filter(
        trip=dayprogram.trip,
        assigned_date=dayprogram.tripdate
    )

    available_things = ThingToDo.objects.filter(
        trip=dayprogram.trip,
        assigned_date__isnull=True
    ).exclude(
    ).filter(
        Q(overnight_location__isnull=True) |
        Q(overnight_location='') |
        Q(overnight_location=dayprogram.overnight_location)
    )


    return render(request, 'tripapp/dayprogram_detail.html',
         {'dayprogram': dayprogram,
          'trip': dayprogram.trip,
          'images': images,
          'questions': questions,
          'questions_with_badge_info': questions_with_badge_info,
          'form': form,
          'suggestionform':suggestionform,
          'today': timezone.now().date(),
          'trippers_names': trippers_names,
          'routes':routes,
          'log_entries': log_entries,
          'emoji_options': emoji_options,
          'previous_dayprogram' : previous_dayprogram,
          'next_dayprogram' : next_dayprogram,
          'logged_on_tripper' : logged_on_tripper,
          'links_without_scheduled_item' : links_without_scheduled_item,
          'links_with_scheduled_item' : links_with_scheduled_item,
          'scheduled_items' : scheduled_items,
          'weather_forecast_data' : weather_forecast_data,
          'badge_overlay': badge,
          'is_day_in_future' : is_day_in_future,
          'ollama_configured': bool(getattr(settings, 'OLLAMA_URL', None)),
          'ollama_url': getattr(settings, 'OLLAMA_URL', None),
          'flight_api_configured': bool(getattr(settings, 'AIRLABS_API_KEY', None)),
          'tracked_distance': tracked_distance,
          'distance_unit' : distance_unit,
          'my_vibe':      my_vibe,
          'other_vibes':  other_vibes,
          'default_vibes': DEFAULT_VIBES,
          'day_state': day_state,
          'polls':       polls,
          'my_vote_ids': my_vote_ids,
          'selected_things':   selected_things,
          'available_things':  available_things,
          'travel_risk_alerts': travel_risk_alerts,
         })


@is_in_tribe
def add_image(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, id=dayprogram_id)
    if request.method == 'POST':
        files = request.FILES.getlist('images')
        for file in files:
            Image.objects.create(day_program=dayprogram, image=file)
        return redirect('tripapp:dayprogram_detail', dayprogram_id=dayprogram_id)

    form = ImageForm(initial={'day_program': dayprogram})
    return render(request, 'tripapp/add_image.html', {'form': form, 'dayprogram': dayprogram})

@is_in_tribe
def add_checklist_item(request, trip_id):
    trip = get_object_or_404(Trip, id=trip_id)
    checklist = Checklist.objects.get_or_create(trip=trip)[0]

    if request.method == 'POST':
        form = ChecklistItemForm(request.POST)
        if form.is_valid():
            item = form.save(commit=False)
            item.checklist = checklist
            item.save()
            return redirect('tripapp:trip_detail', trip.slug)
    else:
        form = ChecklistItemForm()

    return render(request, 'tripapp/add_checklist_item.html', {'form': form, 'trip': trip})

@login_required
def toggle_checklist_item(request, item_id):
    item = get_object_or_404(ChecklistItem, id=item_id)
    item.is_completed = not item.is_completed
    item.save()
    return redirect('tripapp:trip_detail', item.checklist.trip.slug)

@login_required
def delete_checklist_item(request, item_id):
    item = get_object_or_404(ChecklistItem, id=item_id)
    if request.method == 'POST':
        item.delete()
        return JsonResponse({'deleted': True})
    return JsonResponse({'error': 'Method not allowed'}, status=405)

def register(request):
    if not settings.ALLOW_REGISTRATION:
        raise PermissionDenied

    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('tripapp:tribe_trips')
    else:
        form = CustomUserCreationForm()
    return render(request, 'registration/register.html', {'form': form})

@is_in_tribe
def check_answer(request, dayprogram_id, questionid):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
    question = get_object_or_404(Question, id=questionid)

    if question is None:
        return redirect('tripapp:dayprogram_detail', dayprogram_id=dayprogram.id)

    if request.method == 'POST':
        form = AnswerForm(request.POST)
        if form.is_valid():
            answer = form.cleaned_data['answer']
            if answer.lower() in question.correct_answer.lower():
                current_user = request.user
                tripper = Tripper.objects.filter(name=current_user.username).first()

                already_assigned = BadgeAssignment.objects.filter(
                    tripper=tripper,
                    badge=question.badge,
                    trip=dayprogram.trip
                ).exists()

                if not already_assigned:
                    tripper.badges.add(question.badge)
                    BadgeAssignment.objects.create(
                        tripper=tripper,
                        badge=question.badge,
                        trip=dayprogram.trip
                    )

                url = reverse('tripapp:dayprogram_detail', args=[dayprogram.id])
                return redirect(f"{url}?badge={question.badge.id}")
            else:
                return redirect('tripapp:dayprogram_detail', dayprogram_id=dayprogram.id)

    return redirect('tripapp:dayprogram_detail', dayprogram_id=dayprogram.id)
@login_required
def badge_claimed(request, badge_id):
    badge = get_object_or_404(Badge, pk=badge_id)
    return render(request, 'tripapp/badge_claimed.html', {'badge': badge})

@login_required
def badge_list(request):
    badges = Badge.objects.all()
    return render(request, 'tripapp/badge_list.html', {'badges': badges})


@login_required
def mytribes_badges_view(request):
    user = request.user
    user_profile = user.userprofile
    tribes = user_profile.tribes.all()
    tribal_badges = Badge.objects.filter(level='tribal', tribe__in=tribes)
    global_badges = Badge.objects.filter(level='global')

    return render(request, 'tripapp/mytribes_badges.html', {
        'global_badges': global_badges,
        'tribal_badges': tribal_badges,
    })

from .utils import get_country_coords


def _version_token(queryset):
    agg = queryset.aggregate(count=Count('id'), max_id=Max('id'))
    return f"{agg['count']}-{agg['max_id']}"



import math
import numpy as np

def rdp_importance(coords):
    n = len(coords)
    BIG = 1e9
    if n < 3:
        return [BIG] * n

    arr = np.asarray(coords, dtype=float)
    k = math.cos(math.radians(arr[n // 2, 0]))
    x, y = arr[:, 1] * k, arr[:, 0]

    imp = np.zeros(n)
    imp[0] = imp[-1] = BIG
    stack = [(0, n - 1, BIG)]
    while stack:
        s, e, parent = stack.pop()
        if e <= s + 1:
            continue
        dx, dy = x[e] - x[s], y[e] - y[s]
        px, py = x[s + 1:e] - x[s], y[s + 1:e] - y[s]
        L = math.hypot(dx, dy)
        d = np.hypot(px, py) if L == 0 else np.abs(dx * py - dy * px) / L
        j = int(d.argmax())
        idx = s + 1 + j
        v = min(float(d[j]), parent)
        imp[idx] = v
        stack.append((s, idx, v))
        stack.append((idx, e, v))
    return imp.tolist()

def build_tracks(trip):
    today = timezone.localdate()
    start = timezone.make_aware(datetime.combine(trip.date_from, datetime.min.time()))
    end = timezone.make_aware(datetime.combine(trip.date_to, datetime.max.time()))

    rows = (Location.objects
            .filter(tripper__in=trip.trippers.all(), timestamp__range=(start, end))
            .order_by('timestamp')
            .values_list('tripper_id', 'timestamp', 'latitude', 'longitude'))

    # groeperen per (tripper, dag)
    chunks = {}
    for tid, ts, lat, lon in rows.iterator():
        day = timezone.localtime(ts).date()
        pts = chunks.setdefault((tid, day), [])
        lat, lon = float(lat), float(lon)
        if not pts or abs(lat - pts[-1][0]) > 1e-5 or abs(lon - pts[-1][1]) > 1e-5:
            pts.append((lat, lon))

    per_tripper = {}
    for (tid, day), pts in sorted(chunks.items()):
        key = f"trip_track_{trip.id}_{tid}_{day}_{len(pts)}"
        line = cache.get(key)
        if line is None:
            imp = rdp_importance(pts)
            line = [[round(lo, 6), round(la, 6), round(i, 7)]
                    for (la, lo), i in zip(pts, imp) if i >= MIN_EPS]
            cache.set(key, line, timeout=None if day < today else 600)
        per_tripper.setdefault(tid, []).extend(line)

    return [l for l in per_tripper.values() if len(l) > 1]


@is_in_tribe
def tribe_map_view(request, tribe_id):
    tribe = get_object_or_404(Tribe, id=tribe_id)
    trips = Trip.objects.filter(tribe=tribe)

    trip_locations = []
    for trip in trips:
        code = trip.get_first_country_code()
        coords = get_country_coords(code) if code else get_country_coords('nl')
        if coords:
            photo_url = trip.image.url if trip.image else static('favicon/apple-touch-icon.png')
            trip_locations.append({
                'name': trip.name,
                'latitude': coords[0],
                'longitude': coords[1],
                'photo_url': photo_url,
                'trip_url': reverse('tripapp:trip_detail', kwargs={'slug': trip.slug}),
            })

    preferred_map_view = 'osm'  # default
    if request.user.is_authenticated:
        preferred_map_view = request.user.userprofile.preferred_map_view


    return render(request, 'tripapp/tribe_map.html', {
        'tribe': tribe,
        'trip_locations': trip_locations,
        'CARTO_API_KEY' : getattr(settings, 'CARTO_API_KEY', None),
        'preferred_map_view': preferred_map_view,
    })

def convert_to_float(value):
    try:
        return float(value.replace(',', '.')) if isinstance(value, str) else float(value)
    except ValueError:
        raise ValidationError(f"No valid float: {value}")


@is_in_tribe
def trip_dayprogram_points(request, trip_id, dayprogram_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    trippers = trip.trippers.all()
    dayprogram = get_object_or_404(DayProgram, id=dayprogram_id)
    trippers_on_this_trip = dayprogram.trip.trippers.all()
    trippers_names = [tripper.name for tripper in trippers_on_this_trip]
    logged_on_tripper = Tripper.objects.filter(name=request.user.username).first()

    trip_points = Point.objects.filter(trip=trip)

    points = trip_points.filter(dayprograms=dayprogram)

    filter_date = dayprogram.tripdate
    start_of_day = timezone.make_aware(datetime.combine(filter_date, datetime.min.time()))
    end_of_day = start_of_day + timedelta(days=1)
    locations = Location.objects.filter(tripper__in=trippers,timestamp__range=(start_of_day, end_of_day)).order_by("timestamp")
    photolocations = ImmichPhotos.objects.filter(tripper__in=trippers,timestamp__range=(start_of_day, end_of_day)).order_by("timestamp")

    trip_name_no_spaces = trip.name.replace(" ", "")
    tribe_name_no_spaces = trip.tribe.name.replace(" ","")
    first_point = points.first() if points.exists() else None

    first_country_code = trip.get_first_country_code()
    country_coords = get_country_coords(first_country_code) if first_country_code else get_country_coords('nl')

    previous_dayprogram = DayProgram.objects.filter(
        trip=dayprogram.trip,
        dayprogramnumber__lt=dayprogram.dayprogramnumber
    ).order_by('-dayprogramnumber').first()

    next_dayprogram = DayProgram.objects.filter(
        trip=dayprogram.trip,
        dayprogramnumber__gt=dayprogram.dayprogramnumber
    ).order_by('dayprogramnumber').first()

    has_openrouteservice = bool(getattr(settings, 'OPENROUTESERVICE_API_KEY', None))
    distance_unit = settings.DISTANCE_UNIT

    tracked_distance = None
    if dayprogram.tripdate < timezone.now().date():
        tripper_with_dawarich = next(
            (t for t in trippers_on_this_trip if t.dawarich_url and t.dawarich_api_key),
            None
        )
        if tripper_with_dawarich:
            tracked_distance = distance_per_day(tripper_with_dawarich, dayprogram.tripdate)
            distance_unit = settings.DISTANCE_UNIT if settings.DISTANCE_UNIT in ('km', 'mi') else None
            if distance_unit == 'mi':
                tracked_distance = tracked_distance / 1.609
            elif distance_unit is None:
                tracked_distance = None

    preferred_map_view = 'osm'  # default
    if request.user.is_authenticated:
        preferred_map_view = request.user.userprofile.preferred_map_view


    enable_admin = settings.ENABLE_ADMIN

    context = {
        'trip': trip,
        'dayprogram': dayprogram,
        'points': points,
        'trip_name_no_spaces':trip_name_no_spaces,
        'tribe_name_no_spaces' : tribe_name_no_spaces,
        'trippers_names' : trippers_names,
        'logged_on_tripper' : logged_on_tripper,
        'first_point': first_point,
        'locations': locations,
        'photolocations': photolocations,
        'country_coords': country_coords,
        'previous_dayprogram' : previous_dayprogram,
        'next_dayprogram' : next_dayprogram,
        'has_openrouteservice' : has_openrouteservice,
        'distance_unit' : distance_unit,
        'tracked_distance' : tracked_distance,
        'preferred_map_view' : preferred_map_view,
        'CARTO_API_KEY' : getattr(settings, 'CARTO_API_KEY', None),
        'enable_admin' : enable_admin,
    }

    return render(request, 'tripapp/trip_dayprogram_points.html', context)


@tripper_required
def trip_tripper_bingocard(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    bingocards = trip.bingocards.all()
    bingo_answers = BingoAnswer.objects.filter(bingocard__in=bingocards)
    user_answers = BingoAnswer.objects.filter(tripper__name=request.user)
    user_answered_cards_ids = set(user_answers.values_list('bingocard_id', flat=True))
    trippers_on_this_trip = trip.trippers.annotate(
        answer_count=Count('bingoanswer', filter=Q(bingoanswer__bingocard__trip=trip))
    ).order_by('-answer_count')
    trippers_names = [tripper.name for tripper in trippers_on_this_trip]
    trip_active = trip.date_to is not None and trip.date_to >= timezone.now().date()

    return render(request, 'tripapp/trip_bingocard.html', {
        'trip': trip,
        'bingocards': bingocards,
        'user_answers': user_answers,
        'bingo_answers': bingo_answers,
        'user_answered_cards_ids': user_answered_cards_ids,
        'trippers_names': trippers_names,
        'trippers_on_this_trip': trippers_on_this_trip,
        'ollama_configured': bool(getattr(settings, 'OLLAMA_URL', None)),
        'trip_active':trip_active,
         })

@is_in_tribe
def trip_bingocards(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    bingocards = trip.bingocards.all()
    bingo_answers = BingoAnswer.objects.filter(bingocard__in=bingocards)
    user_answers = BingoAnswer.objects.filter(tripper__name=request.user)
    user_answered_cards_ids = set(user_answers.values_list('bingocard_id', flat=True))
    trippers_on_this_trip = trip.trippers.all()
    trippers_names = [tripper.name for tripper in trippers_on_this_trip]


    return render(request, 'tripapp/trip_bingocards.html', {
        'trip': trip,
        'bingocards': bingocards,
        'user_answers': user_answers,
        'bingo_answers': bingo_answers,
        'user_answered_cards_ids': user_answered_cards_ids,
        'trippers_names': trippers_names,
         })


@login_required
def bingocard_detail(request, pk):
    bingocard = get_object_or_404(BingoCard, pk=pk)
    return render(request, 'tripapp/bingocard_detail.html', {'bingocard': bingocard})

@login_required
def upload_answerimage(request, bingocard_id):
    bingocard = get_object_or_404(BingoCard, pk=bingocard_id)
    tripper = get_object_or_404(Tripper, name=request.user)

    answer = BingoAnswer.objects.filter(tripper=tripper, bingocard=bingocard).first()

    if request.method == 'POST':
        if answer is None:
            answer = BingoAnswer(tripper=tripper, bingocard=bingocard)
            created = True
        else:
            created = False

        form = BingoAnswerForm(request.POST, request.FILES, instance=answer)
        if form.is_valid():
            answer = form.save(commit=False)
            answer.tripper = tripper
            answer.bingocard = bingocard
            answer.save()
            trip_answer_count = answer.count_trip_answers()
            badges = Badge.objects.filter(achievement_method='threshold')
            for badge in badges:
                if badge.threshold_type == 'bingo_answer_uploads':
                   trip_answer_count = BingoAnswer.objects.filter(
                      tripper=tripper,
                      bingocard__trip=bingocard.trip
                   ).count()

                if trip_answer_count >= badge.threshold_value:
                    if not BadgeAssignment.objects.filter(tripper=tripper, badge=badge, trip=bingocard.trip).exists():
                        BadgeAssignment.objects.create(tripper=tripper, badge=badge, trip=bingocard.trip)
                        tripper.badges.add(badge)

            return redirect('tripapp:trip_tripper_bingocard',trip_id=bingocard.trip.id)
    else:
        form = BingoAnswerForm(instance=answer)
        created = False
    return render(request, 'tripapp/upload_answerimage.html',{'form': form, 'bingocard': bingocard, 'answer': answer, 'created': created})

@user_owns_tripper
def tripper_profile(request, tripper_id):
    tripper = get_object_or_404(Tripper, id=tripper_id)
    documents = TripperDocument.objects.filter(tripper=tripper)

    if request.method == 'POST':
        form = TripperForm(request.POST, request.FILES, instance=tripper)
        if form.is_valid():
            form.save()
            return redirect('tripapp:tripper_profile', tripper_id=tripper.id)
    else:
        form = TripperForm(instance=tripper)

    context = {
        'form': form,
        'tripper': tripper,
        'documents': documents,
        'document_form': TripperDocumentForm(),
    }
    context.update(calendar_context(request))

    return render(request, 'tripapp/tripper_profile.html', context)

@login_required
def assign_badge(request, tripper_id, badge_id, trip_id=None):
    tripper = get_object_or_404(Tripper, pk=tripper_id)
    badge = get_object_or_404(Badge, pk=badge_id)
    trip = None
    if trip_id:
        trip = get_object_or_404(Trip, pk=trip_id)
    BadgeAssignment.objects.create(tripper=tripper, badge=badge, trip=trip)

    tripper.badges.add(badge)

    return redirect('tripapp:trip_tripper_badges', trip_id= trip_id, tripper_id = tripper_id )


@login_required
def register_invite(request, uid):
    tribe_id = force_str(urlsafe_base64_decode(uid))
    tribe = get_object_or_404(Tribe, id=tribe_id)
    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            user_profile, created = UserProfile.objects.get_or_create(user=user)
            if not UserProfile.objects.filter(user=user).exists():
                user_profile, created = UserProfile.objects.get_or_create(user=user)
                user_profile.tribes.add(tribe)
                user_profile.save()
            else:
                user_profile = UserProfile.objects.get(user=user)
                user_profile.tribes.add(tribe)
                user_profile.save()
            return redirect('tripapp:login')
    else:
        form = CustomUserCreationForm()
    return render(request, 'tripapp/register_invite.html', {'form': form, 'tribe': tribe})


@login_required
def create_tribe(request):
    if request.method == 'POST':
        form = TribeCreationForm(request.POST)
        if form.is_valid():
            tribe = form.save(commit=False)
            tribe.created_by = request.user
            tribe.save()
            user_profile = request.user.userprofile
            user_profile.tribes.add(tribe)
            return redirect('tripapp:tribe_trips')
    else:
        form = TribeCreationForm()
    tribes = request.user.userprofile.tribes.all()
    return render(request, 'tripapp/create_tribe.html', {'form': form, 'tribes': tribes})

@is_in_tribe
def add_trippers(request, trip_id, tribe_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    tribe = get_object_or_404(Tribe, pk=str(tribe_id))
    next_url = request.GET.get('next')
    if request.method == 'POST':
        form = AddTrippersForm(request.POST, tribe=tribe)
        if form.is_valid():
            users = form.cleaned_data['users']
            trippers = trip.trippers.all()
            for user in users:
                tripper, created = Tripper.objects.get_or_create(name=user)
                tripper.trips.add(trip)
            for tripper in trippers.exclude(name__in=[user.username for user in users]):
                tripper.trips.remove(trip)
            if next_url == 'tt':
                return redirect('tripapp:tribe_trips')
            elif next_url == 'tto':
                return redirect('tripapp:tribe_trip_organize', tribe_id=tribe.id, trip_id=trip.id)
            else:
                return redirect('tripapp:tribe_trip_organize', tribe_id=tribe.id, trip_id=trip.id)

    else:
        form = AddTrippersForm(tribe=tribe, trip=trip)

    user_photos = {}
    for user in form.fields['users'].queryset.select_related('tripper'):
        tripper = getattr(user, 'tripper', None)
        if tripper and tripper.photo:
            user_photos[user.id] = tripper.photo.url

    return render(request, 'tripapp/add_trippers.html', {
        'form': form,
        'trip': trip,
        'next': request.GET.get('next', ''),
        'user_photos': user_photos,


    })


@is_in_tribe
def edit_tripper(request, tripper_id, trip_id):
    tripper = get_object_or_404(Tripper, id=tripper_id)
    trip = get_object_or_404(Trip, id=trip_id)

    if request.method == 'POST':
        form = TripperAdminForm(request.POST, request.FILES, instance=tripper)
        formset = BadgeAssignmentFormSet(
            request.POST,
            instance=tripper,
            queryset=BadgeAssignment.objects.filter(trip=trip,tripper=tripper),
            trip=trip,
            tripper=tripper
        )
        if form.is_valid() and formset.is_valid():
            form.save()
            instances = formset.save(commit=False)
            for instance in instances:
                instance.trip = trip
                instance.save()
            formset.save_m2m()
            return redirect('tripapp:tribe_trips')
    else:
        form = TripperAdminForm(instance=tripper)
        formset = BadgeAssignmentFormSet(
            instance=tripper,
            queryset=BadgeAssignment.objects.filter(trip=trip,tripper=tripper),
            trip=trip,
            tripper=tripper
        )

    return render(request, 'tripapp/edit_tripper.html', {
        'form': form,
        'formset': formset,
        'tripper': tripper,
        'trip': trip
    })

@is_in_tribe
def tripper_list(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    trippers = trip.trippers.all()
    return render(request, 'tripapp/tripper_list.html', {'trip': trip, 'trippers': trippers})


@is_in_tribe
def edit_dayprogram(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, id=dayprogram_id)
    trip = dayprogram.trip

    if request.method == 'POST':
        form = DayProgramForm(request.POST, instance=dayprogram, trip=trip)
        if form.is_valid():
            form.save()
            return redirect('tripapp:trip_dayprograms', trip_id=dayprogram.trip.id)
    else:
        form = DayProgramForm(instance=dayprogram, trip=trip)
    return render(request, 'tripapp/edit_dayprogram.html', {
        'form': form,
        'dayprogram': dayprogram,
    })

@is_in_tribe
def trip_dayprograms(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    dayprograms = trip.dayprograms.all().order_by('dayprogramnumber')
    user_is_tripper = Tripper.objects.filter(name=request.user, trips=trip).exists()
    admin_trips = Trip.objects.filter(trippers__name=request.user, trippers__is_trip_admin=True)

    return render(request, 'tripapp/trip_dayprograms.html', {
        'trip': trip,
        'dayprograms': dayprograms,
        'user_is_tripper': user_is_tripper,
        'admin_trips' : admin_trips
    })


@is_in_tribe
def add_question(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, id=dayprogram_id)

    if request.method == 'POST':
        form = QuestionForm(request.POST)
        if form.is_valid():
            question = form.save(commit=False)
            question.dayprogram = dayprogram
            question.save()
            return redirect('tripapp:dayprogram_questions', dayprogram_id=dayprogram.id)
    else:
        form = QuestionForm(dayprogram=dayprogram)

    return render(request, 'tripapp/add_question.html', {
        'form': form,
        'dayprogram': dayprogram,
    })

@login_required
def edit_question(request, question_id):
    question = get_object_or_404(Question, pk=question_id)

    if request.method == 'POST':
        form = QuestionForm(request.POST, instance=question)
        if form.is_valid():
            form.save()
            return redirect('tripapp:dayprogram_questions', dayprogram_id=question.dayprogram.id)
    else:
        form = QuestionForm(instance=question)

    return render(request, 'tripapp/edit_question.html', {
        'form': form,
        'dayprogram': question.dayprogram,
    })

@is_in_tribe
def dayprogram_questions(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
    questions = dayprogram.question_set.all()
    trip = dayprogram.trip
    try:
        tripper = Tripper.objects.get(name=request.user, trips=trip)
        is_trip_admin = tripper.is_trip_admin
    except Tripper.DoesNotExist:
        is_trip_admin = False
    return render(request, 'tripapp/dayprogram_questions.html', {
        'dayprogram': dayprogram,
        'questions': questions,
        'is_trip_admin': is_trip_admin,
    })

@tripper_required
def add_point(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    if not trip.trippers.filter(name=request.user).exists():
        return HttpResponseForbidden("You are not allowed to add points to this trip.")
    if request.method == 'POST':
        form = PointForm(request.POST)
        if form.is_valid():
            point = form.save(commit=False)
            point.trip = trip
            point.save()
            form.save_m2m()  # Save the many-to-many relationships
            return redirect('tripapp:trip_points', trip_id=trip.id)
    else:
        form = PointForm(trip=trip)
    return render(request, 'tripapp/add_point.html', {
        'form': form,
        'trip': trip,
    })

@tripper_required
def edit_point(request, trip_id, point_id):
    trip = get_object_or_404(Trip, id=trip_id)
    point = get_object_or_404(Point, id=point_id)
    next_url = request.GET.get("next") or request.POST.get("next")

    if request.method == 'POST':
        form = PointForm(request.POST, instance=point, trip=trip)
        if form.is_valid():
            form.save()
            return redirect('tripapp:trip_points', trip_id=trip.id)
    else:
        form = PointForm(instance=point, trip=trip)

    return render(request, 'tripapp/edit_point.html', {'form': form, 'trip': trip, 'next': next_url})

@tripper_required
def delete_point(request, trip_id, point_id):
    trip = get_object_or_404(Trip, id=trip_id)

    next_url = request.POST.get("next") or request.GET.get("next")

    if request.method == "POST":
        point = get_object_or_404(Point, id=point_id)
        point.delete()

    return redirect(next_url or 'tripapp:trip_points', trip_id=trip.id)

@is_in_tribe
def trip_points(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    tripper = Tripper.objects.filter(name=request.user, trips=trip).first()
    is_admin = tripper.is_trip_admin if tripper else False
    points = trip.points.all()
    routes = Route.objects.filter(dayprogram__trip=trip)
    return render(request, 'tripapp/trip_points.html', {
        'trip': trip,
        'points': points,
        'routes': routes,
        'is_admin': is_admin,
    })

@is_in_tribe
def add_bingocard(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    if request.method == 'POST':
        form = BingoCardForm(request.POST, request.FILES)
        if form.is_valid():
            bingocard = form.save(commit=False)
            bingocard.trip = trip
            bingocard.save()
            return redirect('tripapp:tripadmin_bingocards', trip_id=trip.id)
    else:
        form = BingoCardForm()

    return render(request, 'tripapp/add_bingocard.html', {
        'form': form,
        'trip': trip,
    })

@is_in_tribe
def tripadmin_bingocards(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    bingocards = trip.bingocards.all()
    user_is_tripper = Tripper.objects.filter(name=request.user, trips=trip).exists()
    return render(request, 'tripapp/tripadmin_bingocards.html', {
        'trip': trip,
        'bingocards': bingocards,
        'user_is_tripper': user_is_tripper,
    })

def permission_denied(request, exception=None):
    return render(request, 'tripapp/permission_denied.html')

@login_required
def save_event(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON'}, status=400)

        name = data.get('name')
        marker_type = data.get('type')
        latitude = data.get('latitude')
        longitude = data.get('longitude')
        address = data.get('address', '')   # <-- komma weg
        event_id = data.get('id')
        trip_id = data.get('trip')
        trip = get_object_or_404(Trip, pk=trip_id)
        dayprogram_id = data.get('dayprogram')

        if dayprogram_id:
            dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)

        if event_id:
            event = get_object_or_404(Point, pk=event_id)
            event.name = name
            event.marker_type = marker_type
            event.latitude = latitude
            event.longitude = longitude
            event.address = address
            event.trip = trip
            event.save()
            if dayprogram_id:
                event.dayprograms.add(dayprogram)
        else:
            event = Point.objects.create(
                name=name,
                marker_type=marker_type,
                latitude=latitude,
                longitude=longitude,
                address=address,
                trip=trip
            )
            if dayprogram_id:
                event.dayprograms.add(dayprogram)

        return JsonResponse({'message': 'Event saved successfully!'})

    return JsonResponse({'error': 'Invalid request'}, status=400)

@is_in_tribe
def add_logentry(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
    current_user = request.user
    tripper = Tripper.objects.filter(name=current_user.username).first()

    if request.method == 'POST':
        form = LogEntryForm(request.POST)
        if form.is_valid():
            log_entry = form.save(commit=False)
            log_entry.tripper = tripper
            log_entry.save()
            return redirect('tripapp:dayprogram_detail', dayprogram_id=dayprogram.id)
    else:
        form = LogEntryForm(initial={'dayprogram': dayprogram})

    return render(request, 'tripapp/add_logentry.html', {'form': form, 'dayprogram': dayprogram})

@tripper_required
def dayprogram_add(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)

    last_dayprogram = trip.dayprograms.order_by('-dayprogramnumber').first()
    if last_dayprogram:
        next_dayprogramnumber = last_dayprogram.dayprogramnumber + 1
        next_tripdate = last_dayprogram.tripdate + timedelta(days=1)
    else:
        next_dayprogramnumber = 1
        next_tripdate = trip.date_from

    if request.method == 'POST':
        form = DayProgramForm(request.POST)
        if form.is_valid():
            dayprogram = form.save(commit=False)
            dayprogram.trip = trip
            dayprogram.save()

            # Update Trip.date_to
            if trip.date_to is None or dayprogram.tripdate > trip.date_to:
                trip.date_to = dayprogram.tripdate
                trip.save()

            return redirect('tripapp:dayprogram_detail', dayprogram_id=dayprogram.pk)
    else:
        form = DayProgramForm(initial={
            'dayprogramnumber': next_dayprogramnumber,
            'tripdate': next_tripdate
        })

    return render(request, 'tripapp/dayprogram_add.html', {
        'form': form,
        'trip': trip,
    })

@is_in_tribe
def tribe_trip_organize(request,tribe_id,trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    tribe = get_object_or_404(Tribe, pk=tribe_id)
    admin_trips = Trip.objects.filter(trippers__name=request.user, trippers__is_trip_admin=True)
    tripper = None
    if request.user.is_authenticated:
        tripper = Tripper.objects.filter(user=request.user).first()
    logged_on_tripper = Tripper.objects.filter(name=request.user.username).first()

    enable_admin = settings.ENABLE_ADMIN

    return render(request, 'tripapp/tribe_trip_organize.html',
        {'tribe': tribe,
         'trip': trip,
         'admin_trips' : admin_trips,
         'tripper':tripper,
         'logged_on_tripper':logged_on_tripper,
         'enable_admin':enable_admin,
         'today': date.today(),
        })

@is_in_tribe
def add_badge_and_question(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
    if request.method == 'POST':
        badge_form = BadgeplusQForm(request.POST, request.FILES)
        question_form = QuestionplusBForm(request.POST)
        if badge_form.is_valid() and question_form.is_valid():
            badge = badge_form.save(commit=False)
            badge.achievement_method = 'question_correct'
            badge.tribe = dayprogram.trip.tribe
            badge.save()

            question = question_form.save(commit=False)
            question.dayprogram = dayprogram
            question.badge = badge
            question.save()

            return redirect('tripapp:dayprogram_questions', dayprogram_id=dayprogram.pk)
    else:
        badge_form = BadgeplusQForm()
        question_form = QuestionplusBForm()

    return render(request, 'tripapp/add_badge_and_question.html', {
        'badge_form': badge_form,
        'question_form': question_form,
        'dayprogram': dayprogram
    })


@is_in_tribe
def edit_link(request, dayprogram_id, link_id):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
    link = get_object_or_404(Link, pk=link_id)

    if request.method == 'POST':
        form = LinkForm(request.POST, instance=link, dayprogram=dayprogram)
        if form.is_valid():
            form.save()
            return redirect('tripapp:dayprogram_links', dayprogram_id=dayprogram.id)
    else:
        form = LinkForm(instance=link, dayprogram=dayprogram)

    return render(request, 'tripapp/edit_link.html', {'form': form, 'link': link})

@is_in_tribe
def delete_link(request, dayprogram_id, link_id):
    if request.method == 'POST':
       dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
       link = get_object_or_404(Link, id=link_id)
       link.delete()
       return redirect('tripapp:dayprogram_links', dayprogram_id=dayprogram.id)
    else:
       return redirect('tripapp:dayprogram_links', dayprogram_id=dayprogram.id)



@is_in_tribe
def dayprogram_links(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
    links = dayprogram.links.all()
    trip = dayprogram.trip
    try:
        tripper = Tripper.objects.get(name=request.user, trips=trip)
        is_trip_admin = tripper.is_trip_admin
    except Tripper.DoesNotExist:
        is_trip_admin = False
    return render(request, 'tripapp/dayprogram_links.html', {
        'dayprogram': dayprogram,
        'links': links,
        'is_trip_admin': is_trip_admin,
    })



@tripper_required
def upload_route(request,trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    if request.method == 'POST':
        form = RouteForm(request.POST, request.FILES)
        if form.is_valid():
            route = form.save()
            dayprogram = route.dayprogram
            trip_id = dayprogram.trip.id

            return redirect('tripapp:trip_points', trip_id=trip_id)
    else:
        form = RouteForm(trip=trip)
    return render(request, 'tripapp/upload_route.html', {'form': form, 'trip':trip})

@is_in_tribe
def delete_route(request, trip_id, route_id):
    if request.method == 'POST':
       trip = get_object_or_404(Trip, id=trip_id)
       route = get_object_or_404(Route, id=route_id)
       route.delete()
       return redirect('tripapp:trip_points', trip_id=trip.id)
    else:
       return redirect('tripapp:trip_points', trip_id=trip.id)


@is_in_tribe
def add_suggestion(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)

    if request.method == 'POST':
        form = SuggestionForm(request.POST)
        if form.is_valid():
            suggestion = form.cleaned_data['suggestion']
            user_suggestion = _("Suggestion by %(username)s: %(suggestion)s") % {
                "username": request.user.username,
                "suggestion": suggestion,
                }
            if dayprogram.possible_activities:
                dayprogram.possible_activities += f"\n{user_suggestion}"
            else:
                dayprogram.possible_activities = user_suggestion
            dayprogram.save()
            return redirect('tripapp:dayprogram_detail',  dayprogram_id=dayprogram.id)
    else:
        form = SuggestionForm()

    context = {
        'form': form,
        'dayprogram': dayprogram,
    }
    return render(request, 'tripapp/add_suggestion.html', context)

@is_tripper_in_same_trip
def add_expense(request, trip_id, tripper_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    tripper = get_object_or_404(Tripper, pk=tripper_id)
    next_url = request.GET.get('next')
    dayprogram_id = request.GET.get('dayprogram_id')

    if request.method == 'POST':
        form = TripExpenseForm(request.POST, request.FILES, trip =trip)
        if form.is_valid():
            expense = form.save(commit=False)
            expense.trip = trip
            expense.tripper = tripper
            expense.save()
            form.save_m2m()

            if next_url == 'balance':
                return redirect('tripapp:trip_balance', trip_id=trip.id)
            elif next_url == 'dayprogram_detail' and dayprogram_id:
                return redirect('tripapp:dayprogram_detail', dayprogram_id=dayprogram_id)
    else:
        last_expense = TripExpense.objects.filter(tripper=tripper).order_by('-date').first()
        last_currency = last_expense.currency if last_expense else settings.APP_CURRENCY
        form = TripExpenseForm(initial={'currency': last_currency},trip=trip)
    return render(request, 'tripapp/add_expense.html', {'form': form, 'trip': trip, 'tripper':tripper})

@is_in_tribe
def budget_add(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    tripper = get_object_or_404(Tripper, name=request.user)

    if request.method == "POST":
        form = TripBudgetForm(request.POST)
        if form.is_valid():
            budget = form.save(commit=False)
            budget.trip = trip
            budget.save()
            return redirect('tripapp:budget_list', trip_id=trip_id)
    else:
        form = TripBudgetForm(initial={'currency': tripper.currency})

    return render(request, 'tripapp/budget_form.html', {
        'form': form,
        'trip': trip,
        'action': "Create",
    })


@is_in_tribe
def budget_list(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    budgets = trip.budget.all()

    total = sum(b.amount for b in budgets)

    return render(request, 'tripapp/budget_list.html', {
        'trip': trip,
        'budgets': budgets,
        'total': total,
    })

@is_in_tribe
def budget_update(request, trip_id, budget_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    budget = get_object_or_404(TripBudget, id=budget_id, trip=trip)

    if request.method == "POST":
        form = TripBudgetForm(request.POST, instance=budget)
        if form.is_valid():
            form.save()
            return redirect('tripapp:budget_list', trip_id=trip.id)
    else:
        form = TripBudgetForm(instance=budget)

    return render(request, 'tripapp/budget_form.html', {
        'form': form,
        'trip': trip,
        'action': "Update",
    })


@is_in_tribe
def trip_budget_analysis(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)

    budgets = TripBudget.objects.filter(trip=trip)

    expenses_by_category = TripExpense.objects.filter(
        trip=trip
    ).values('category').annotate(
        total=Sum('converted_amount')
    )

    expenses_dict = {}
    for item in expenses_by_category:
        if item['total'] is not None:
            expenses_dict[item['category']] = float(item['total'])

    budgets_dict = {budget.category: float(budget.amount) for budget in budgets}

    all_categories = set(budgets_dict.keys()) | set(expenses_dict.keys())

    categories = []
    budget_amounts = []
    expense_amounts = []
    remaining_amounts = []
    category_details = []

    total_budget = 0
    total_expenses = 0

    for category_name in sorted(all_categories):
        budget_amount = budgets_dict.get(category_name, 0)
        expense_amount = expenses_dict.get(category_name, 0)
        remaining = budget_amount - expense_amount
        percentage_used = round((expense_amount / budget_amount * 100) if budget_amount > 0 else 0, 1)

        categories.append(category_name)
        budget_amounts.append(budget_amount)
        expense_amounts.append(expense_amount)
        remaining_amounts.append(max(0, remaining))

        category_details.append({
            'name': category_name,
            'budget': budget_amount,
            'expenses': expense_amount,
            'remaining': max(0, remaining),
            'percentage': percentage_used
        })

        total_budget += budget_amount
        total_expenses += expense_amount

    total_remaining = total_budget - total_expenses
    app_currency = settings.APP_CURRENCY

    context = {
        'trip': trip,
        'app_currency': app_currency,
        'categories': categories,
        'budget_amounts': budget_amounts,
        'expense_amounts': expense_amounts,
        'remaining_amounts': remaining_amounts,
        'category_details': category_details,
        'total_budget': total_budget,
        'total_expenses': total_expenses,
        'total_remaining': max(0, total_remaining),
        'budget_percentage': round((total_expenses / total_budget * 100) if total_budget > 0 else 0, 1),
    }

    return render(request, 'tripapp/budget_analysis.html', context)

@tripper_required
def trip_balance(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    balance = trip.calculate_balance()
    for tripper, value in balance.items():
        balance[tripper] = {
            'value': value,
            'abs_value': abs(value)
        }
    all_zero = all(balance_value == 0 for balance_value in balance.values())

    app_currency = settings.APP_CURRENCY
    return render(request, 'tripapp/trip_balance.html', {'trip': trip, 'balance': balance, 'app_currency':app_currency, 'all_zero':all_zero})

@tripper_required
def trip_expenses_list(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    expenses = trip.expenses.all().order_by('date').prefetch_related('split_among')
    tripper = Tripper.objects.filter(name=request.user.username).first()
    app_currency = settings.APP_CURRENCY
    filter_date = request.GET.get('filter_date')
    filter_category = request.GET.get('filter_category')

    if filter_date:
        expenses = expenses.filter(date=filter_date)
    if filter_category:
        expenses = expenses.filter(category=filter_category)

    total_amount = sum(expense.converted_amount for expense in expenses)

    return render(request, 'tripapp/trip_expenses_list.html', {'trip': trip, 'expenses': expenses, 'tripper':tripper, 'app_currency':app_currency, 'total_amount': total_amount})

@is_in_tribe
def trip_update(request, trip_id):
    trip = get_object_or_404(Trip, id=trip_id)

    if request.method == 'POST':
        form = TripUpdateForm(request.POST, request.FILES, instance=trip)
        if form.is_valid():
            form.save()
            return redirect('tripapp:tribe_trip_organize', tribe_id=trip.tribe.id, trip_id=trip.id)
    else:
        form = TripUpdateForm(instance=trip)

    return render(request, 'tripapp/trip_update.html', {'form': form, 'trip': trip})


def set_timezone(request):
    if request.method == "POST":
        data = json.loads(request.body)
        user_timezone = data.get("timezone")
        if user_timezone:
            timezone.activate(user_timezone)
            request.session['user_timezone'] = user_timezone
            return JsonResponse({"status": "success"})
    return JsonResponse({"status": "error"}, status=400)


@login_required
def update_profile(request):
    if request.method == 'POST':
        form = UserUpdateForm(request.POST, instance=request.user)
        if form.is_valid():
            user = form.save(commit=False)
            new_password = form.cleaned_data.get('new_password')
            if new_password:
                user.password = make_password(new_password)
            user.save()
            messages.success(request, "Your profile has been updated.")
            return redirect('tripapp:trip_list')
        else:
            messages.error(request, "There was an error updating your profile.")
    else:
        form = UserUpdateForm(instance=request.user)

    return render(request, 'tripapp/update_profile.html', {'form': form})

@is_in_tribe
def trip_checklist(request,slug):
    trip = get_object_or_404(Trip, slug=slug)
    checklist = Checklist.objects.get_or_create(trip=trip)[0]
    checklist_items = ChecklistItem.objects.filter(checklist=checklist).order_by('is_completed', 'id')
    items = checklist.items.all()
    tripper = None
    if request.user.is_authenticated:
        tripper = Tripper.objects.filter(user=request.user).first()
    job       = checklist.suggestion_job
    job_status = job.status if job else "none"

    trip_active = trip.date_to is not None and trip.date_to >= timezone.now().date()

    return render(request, 'tripapp/trip_checklist.html', {
        'trip': trip,
        'checklist': checklist,
        'items': checklist_items,
        'tripper': tripper,
        'job_status':        job_status,
        "ollama_configured": bool(getattr(settings, 'OLLAMA_URL', None)),
        'trip_active': trip_active
    })

@require_POST
@login_required
def toggle_checklist_item(request, item_id):
    item = get_object_or_404(ChecklistItem, id=item_id)
    if not item.checklist.trip.tribe.members.filter(user=request.user).exists():
        return JsonResponse({'error': 'permission denied'}, status=403)
    item.is_completed = not item.is_completed
    item.save()
    return JsonResponse({'is_completed': item.is_completed})

@is_in_tribe
def add_checklist_items_bulk(request, trip_id):
    trip = get_object_or_404(Trip, id=trip_id)
    checklist, _ = Checklist.objects.get_or_create(trip=trip)
    if request.method == 'POST':
        data = json.loads(request.body)
        text = data.get('text', '').strip()
        if text:
            item = ChecklistItem.objects.create(checklist=checklist, text=text)
            return JsonResponse({'id': item.id, 'text': item.text, 'is_completed': False})
    return JsonResponse({'error': 'invalid'}, status=400)

@login_required
def task_manager(request):
    tasks = [
        {"name": "assign_badges", "description": "Assign badges to trippers."},
        {"name": "fetch_locations_for_tripper", "description": "Fetch locations for trippers."},
        {"name": "fetch_and_store_immich_photos", "description": "Fetch and store Immich photos."},
        {"name": "update_dayprogram_maps", "description": "Add staticmaps per day for offline use."},
        {"name": "fetch_and_store_yesterdays_weather", "description": "Get weatherreports to show in offline zip"},
       ]

    for task in tasks:
        last_task = Task.objects.filter(func=f"tripapp.tasks.{task['name']}").order_by("-started").first()
        task["last_run"] = last_task.started if last_task else "Never"
        task["status"] = last_task.success if last_task else "Not Run"
        task["last_message"] = last_task.result if last_task else "No Message"

    previous_url = request.META.get('HTTP_REFERER', '/fallback-url/')

    if request.method == "POST":
        task_name = request.POST.get("task_name")

        async_task(f"tripapp.tasks.{task_name}")

        return redirect("tripapp:task_manager")

    return render(request, "tripapp/task_manager.html", {"tasks": tasks, "previous_url":previous_url})

@is_in_tribe
def trip_documents_view(request, trip_id):
    trip = get_object_or_404(Trip.objects.prefetch_related('dayprograms__links'), id=trip_id)
    trip_documents = Link.objects.filter(dayprogram__trip=trip).order_by('dayprogram__tripdate')
    tripper_documents = TripperDocument.objects.filter(tripper__trips=trip)
    trip_notes        = TripDocument.objects.filter(trip=trip).order_by('created_at')

    filter_date = request.GET.get('filter_date')
    filter_category = request.GET.get('filter_category')

    if filter_date:
        trip_documents = trip_documents.filter(dayprogram__tripdate=filter_date)

    if filter_category:
        trip_documents = trip_documents.filter(category=filter_category)
        tripper_documents = tripper_documents.filter(category=filter_category)
        trip_notes = trip_notes.filter(category=filter_category)

    trippers_on_this_trip = trip.trippers.all()
    trippers_names = [tripper.name for tripper in trippers_on_this_trip]
    logged_on_tripper = Tripper.objects.filter(name=request.user.username).first()

    return render(request, 'tripapp/trip_documents.html', {
        'trip': trip,
        'trip_documents': trip_documents,
        'tripper_documents': tripper_documents,
        'trip_notes':trip_notes,
        'trippers_names': trippers_names,
        'logged_on_tripper' : logged_on_tripper,
    })

@is_in_tribe
def trip_document_add(request, slug, dayprogram_id=None):
    trip = get_object_or_404(Trip, slug=slug)
    if not trip.trippers.filter(user=request.user).exists():
        raise PermissionDenied

    day = None
    if dayprogram_id:
        day = get_object_or_404(DayProgram, pk=dayprogram_id, trip=trip)

    form = TripDocumentForm(request.POST or None, request.FILES or None,
            trip=trip, initial={'day': day}, kind=request.GET.get('type'),
    )

    if request.method == 'POST' and form.is_valid():
        form.save(trip, request.user)
        next_url = request.GET.get('next')
        if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()},
                require_https=request.is_secure()):
            return redirect(next_url)
        return redirect('tripapp:trip_documents', trip_id=trip.id)

    return render(request, 'tripapp/trip_document_form.html', {'form': form, 'trip': trip})

def _member_trip(request, slug):
    trip = get_object_or_404(Trip, slug=slug)
    if not trip.trippers.filter(user=request.user).exists():
        raise PermissionDenied
    return trip

def _get_item(trip, kind, pk):
    if kind == 'link':
        return get_object_or_404(Link, pk=pk, dayprogram__trip=trip)
    if kind == 'doc':
        return get_object_or_404(TripDocument, pk=pk, trip=trip)
    raise Http404

@login_required
def document_manage(request, slug):
    trip = _member_trip(request, slug)
    return render(request, 'tripapp/document_manage.html', {
        'trip': trip,
        'links': Link.objects.filter(dayprogram__trip=trip)
                     .select_related('dayprogram').order_by('dayprogram__tripdate'),
        'docs': trip.documents.order_by('title'),
    })

@login_required
def document_edit(request, slug, kind, pk):
    trip = _member_trip(request, slug)
    item = _get_item(trip, kind, pk)
    extra = {'dayprogram': item.dayprogram} if kind == 'link' else {}
    form_class = LinkEditForm if kind == 'link' else TripDocumentEditForm
    form = form_class(request.POST or None, request.FILES or None, instance=item, **extra)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('tripapp:document_manage', slug=trip.slug)
    return render(request, 'tripapp/document_edit.html', {'form': form, 'trip': trip})

@login_required
@require_POST
def document_delete(request, slug, kind, pk):
    trip = _member_trip(request, slug)
    item = _get_item(trip, kind, pk)
    file = item.document
    item.delete()
    if file:
        file.delete(save=False)
    return redirect('tripapp:document_manage', slug=trip.slug)


@is_in_tribe
def add_or_edit_scheduled_item(request, dayprogram_id, scheduled_item_id=None):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)

    if scheduled_item_id:
        scheduled_item = get_object_or_404(ScheduledItem, id=scheduled_item_id, dayprogram=dayprogram)
    else:
        scheduled_item = None

    if request.method == 'POST':
        form = ScheduledItemForm(request.POST, instance=scheduled_item)
        if form.is_valid():
            scheduled_item = form.save(commit=False)
            scheduled_item.dayprogram = dayprogram
            scheduled_item.save()
            return redirect('tripapp:dayprogram_detail', dayprogram_id=dayprogram.id)
    else:
        form = ScheduledItemForm(instance=scheduled_item)

    return render(request, 'tripapp/scheduled_item_form.html', {'form': form, 'dayprogram': dayprogram, 'scheduled_item': scheduled_item})


@is_in_tribe
def dayprogram_scheduled_items(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
    scheduled_items = dayprogram.scheduled_items.all().order_by('start_time')

    return render(request, 'tripapp/dayprogram_scheduled_items.html',
         {'dayprogram': dayprogram,
          'scheduled_items' : scheduled_items,
         })

@is_in_tribe
def delete_scheduled_item(request, dayprogram_id, scheduled_item_id):
    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)
    scheduled_item = get_object_or_404(ScheduledItem, id=scheduled_item_id, dayprogram=dayprogram)

    if request.method == 'POST':
        scheduled_item.delete()
        return redirect('tripapp:dayprogram_scheduled_items', dayprogram_id=dayprogram.id)

    return render(request, 'tripapp/confirm_delete_scheduled_item.html',
        {'scheduled_item': scheduled_item, 'dayprogram': dayprogram})


@login_required
def upload_tripper_document(request):
    tripper = request.user.tripper
    if request.method == 'POST':
        form = TripperDocumentForm(request.POST, request.FILES)
        if form.is_valid():
            document = form.save(commit=False)
            document.tripper = tripper
            document.save()
            return redirect('tripapp:tripper_profile', tripper_id=tripper.id)
    return redirect('tripapp:tripper_profile', tripper_id=tripper.id)

@login_required
def delete_tripper_document(request, document_id):
    tripper = request.user.tripper
    document = get_object_or_404(TripperDocument, id=document_id)
    if document.tripper != request.user.tripper:
        return HttpResponseForbidden("You do not have permission to delete this document.")
    document.delete()
    return redirect('tripapp:tripper_profile', tripper_id=tripper.id)




def encode_image_to_base64(image_path, max_size=(300, 300)):
    full_path = os.path.join(settings.MEDIA_ROOT, image_path)

    if not os.path.exists(full_path):
        print(f"⚠️ file not found: {full_path}")
        #bypass for the globalbadges?
        full_path = os.path.join(settings.STATIC_ROOT, image_path)
        if not os.path.exists(full_path):
            return None

    try:
        with PILImage.open(full_path) as img:
            img.thumbnail(max_size)
            buffer = BytesIO()
            img.save(buffer, format="PNG")
            base64_str = base64.b64encode(buffer.getvalue()).decode("utf-8")
            return f"data:image/png;base64,{base64_str}"
    except Exception as e:
        print(f"⚠️ Error processing image: {e}")
        return None

def generate_html_with_images(trip):

    html_content = f"""
    <!DOCTYPE html>
    <html lang="nl">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>{trip.name}</title>
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; margin: 20px; }}
            h1, h2, h3 {{ color: #2c3e50; }}
            img {{ max-width: 100%; height: auto; margin-top: 10px; }}
            .container {{ max-width: 800px; margin: auto; }}
            .card {{ background: #f8f9fa; padding: 15px; border-radius: 8px; box-shadow: 2px 2px 10px rgba(0,0,0,0.1); margin-bottom: 20px; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>{trip.name}</h1>
            <p>{trip.description}</p>

    """
    if trip.image:
        img_base64 = encode_image_to_base64(trip.image.name,(800,600))

        if img_base64:
            html_content += f'<img src="{img_base64}" >'


    html_content += "<h2>📅 Dayprograms</h2>"


    for day in trip.dayprograms.all().order_by('dayprogramnumber'):
        trippers_on_this_trip = day.trip.trippers.all()
        tracked_distance = None
        distance_unit = None
        if day.tripdate < timezone.now().date():
            tripper_with_dawarich = next(
                (t for t in trippers_on_this_trip if t.dawarich_url and t.dawarich_api_key),
                None
            )
            if tripper_with_dawarich:
                tracked_distance = distance_per_day(tripper_with_dawarich, day.tripdate)
                distance_unit = settings.DISTANCE_UNIT if settings.DISTANCE_UNIT in ('km', 'mi') else None
                if distance_unit == 'mi':
                    tracked_distance = tracked_distance / 1.609
                elif distance_unit is None:
                    tracked_distance = None

        html_content += f"""
        <div class="card">
            <h3>🗓 {day.dayprogramnumber} - {day.tripdate} - {day.description}</h3>
            <p>{day.necessary_info}</p>
            <p>{day.possible_activities}</p>"""

        if day.recorded_weather_text:
            html_content += f"""<p>{day.recorded_weather_text}</p>"""

        if day.scheduled_items.exists():
            html_content += "<h4> Scheduled Items</h4><ul>"
            for item in day.scheduled_items.all():
                html_content += f"""
                <li>
                    <strong>{item.start_time} - {item.end_time}:</strong> {item.category}
                    <br>📍 {item.start_address}{f' ➝ {item.end_address}' if item.end_address else ''}
                </li>
                """
                if item.category == "Transportation" and item.transportation_type:
                    html_content += f"<br>🚗 Type: {item.transportation_type}"
            html_content += "</ul>"


        for image in day.images.all():
            img_base64 = encode_image_to_base64(image.image.name)
            angle = random.randint(-3, 3)

            if img_base64:
                html_content += f"""
                <div style="display:inline-block; background:#fff; padding:10px 10px 30px 10px;
                            margin:10px; box-shadow:2px 2px 8px rgba(0,0,0,0.3);
                            border:1px solid #ccc; transform:rotate({angle}deg);">
                <img src="{img_base64}" style="max-width:200px; display:block; margin:0 auto;">
                </div>
                """
            else:
                html_content += "<p>⚠️ No Image File</p>"

        if day.logentries.exists():
            html_content += "<h4>📝 Log Entries</h4>"
            for log in day.logentries.all():
                likes_str = ""
                if log.likes.exists():
                    likes_list = [f"{like.display_name} {like.emoji}" for like in log.likes.select_related("user", "user__tripper")]
                    likes_str = " [" + ", ".join(likes_list) + "]"
                html_content += f"<p><strong>{log.tripper.name}:</strong> {log.logentry_text}{likes_str}</p>"

                if log.comments.exists():
                    html_content += "<div style='margin-left:20px; padding-left:10px; border-left:2px solid #ddd;'>"
                    for comment in log.comments.select_related("user", "user__tripper").all():
                        html_content += f"""
                        <p style="font-size:10px; margin:4px 0;">
                            <strong>{comment.display_name}</strong>
                            <span style="color:#999;">({comment.created_at.strftime('%d-%m %H:%M')})</span>:
                            {comment.text}
                        </p>"""
                    html_content += "</div>"

        vibes = DayVibe.objects.filter(dayprogram=day).select_related('tripper')
        if vibes.exists():
            html_content += "<h4>✨ Vibes</h4>"
            html_content += "<div style='display:flex; flex-wrap:wrap; gap:8px; margin-bottom:10px;'>"
            for vibe in vibes:
                note_str = f" — <em>{vibe.note}</em>" if vibe.note else ""
                html_content += f"""
                <div style="display:inline-flex; align-items:center; gap:6px;
                            background:#f5f5f5; border-radius:20px; padding:4px 12px;
                            font-size:14px; border:1px solid #ddd;">
                    <span style="font-size:18px;">{vibe.vibe}</span>
                    <span style="color:#666; font-size:12px;">{vibe.tripper.name}{note_str}</span>
                </div>"""
            html_content += "</div>"


        if day.map_image:
            img_base64 = encode_image_to_base64(day.map_image.name)
            html_content += f'<p><img src="{img_base64}" ></p>'

        if tracked_distance:
            html_content += f"""<p>tracked distance { day.tripdate }: {tracked_distance } {distance_unit }</p>"""

        if day.question_set.exists():
            html_content += "<h4>❓ Question(s)</h4><ul>"
            for question in day.question_set.all():
                html_content += f"<strong>{question.question_text}</strong><br>"
                if trip.date_to > timezone.now().date():
                    html_content += f"not yet disclosed"
                else:
                    html_content += f"{_('Answer we were looking for')}: {question.correct_answer}"
            html_content += "</ul>"

        html_content += f"""</div>"""


    html_content += "<h2>Trippers</h2>"

    for tripper in trip.trippers.all():
        html_content += f"""
            <div class="card">
            <h3>{tripper.name}</h3>"""

        # Badges
        badge_assignments = BadgeAssignment.objects.filter(trip=trip, tripper=tripper).select_related('badge')
        badge_count = badge_assignments.count()
        html_content += f'<p>🏅 Badges this trip: {badge_count}</p>'

        for assignment in badge_assignments:
            if assignment.badge.image:
                img_base64 = encode_image_to_base64(assignment.badge.image.name)
                if img_base64:
                    html_content += f'<img src="{img_base64}" width="200px"  height="200px">'
                else:
                    html_content += f'<p>{assignment.badge.name}</p>'

        # Distance tracking
        tripper_tracked_distance = None
        tripper_distance_unit = None
        if tripper.dawarich_url and tripper.dawarich_api_key:
            tripper_tracked_distance = distance_per_tripper(tripper, trip.date_from, trip.date_to)
            tripper_distance_unit = settings.DISTANCE_UNIT if settings.DISTANCE_UNIT in ('km', 'mi') else None
            if tripper_distance_unit == 'mi':
                tripper_tracked_distance = tripper_tracked_distance / 1.609
            elif tripper_distance_unit is None:
                    tripper_tracked_distance = None

            html_content += f'<p>Tracked distance for {tripper.name}: {tripper_tracked_distance} {tripper_distance_unit}</p>'



        html_content += "</div>"


    #bingocards
    html_content += "<h2>TripBingo</h2>"
    trippers_on_this_trip = trip.trippers.annotate(
        answer_count=Count('bingoanswer', filter=Q(bingoanswer__bingocard__trip=trip))
    ).order_by('-answer_count')
    html_content += f""" <div class="card">"""
    html_content += f"""<table>"""
    for tripper in trippers_on_this_trip:
        html_content += f"""
        <tr>
            <td>{ tripper.name }</td>
            <td style="text-align:right;">{ tripper.answer_count }</td>
        </tr>"""
    html_content += f"""</table>"""
    html_content += "</div><br />"
    bingocards = trip.bingocards.all()
    for bingocard in bingocards:
        html_content += f""" <div class="card">"""
        html_content += "<table border='0' style='width:100%; border-collapse:collapse;'>"
        html_content += f'''
        <tr>
        <td style="vertical-align: top; padding: 8px;">
            <p style="font-variant-caps: all-small-caps;font-weight: bold;">{bingocard.description}</p>
        </td>
        </tr>
        <tr>
        <td style="vertical-align: top; padding: 8px;">
            <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px;">
        '''

        bingo_answers = BingoAnswer.objects.filter(bingocard=bingocard).select_related('tripper')

        if bingo_answers.exists():
            for answer in bingo_answers:
                if answer.answerimage:
                    img_base64 = encode_image_to_base64(answer.answerimage.name)
                    if img_base64:
                        html_content += f'''
                        <div style="text-align: center; border: 1px solid #ccc; padding: 6px; border-radius: 8px;">
                        <strong>{answer.tripper.name}</strong><br>
                        <img src="{img_base64}" style="max-width:200px; max-height:200px;">
                        </div>
                        '''
        else:
            html_content += _("No Answers")

        html_content += "</div></td></tr></table>"

        html_content += "</div>"

    html_content += """
        </div>
    </body>
    </html>
    """

    return html_content


def create_zip_with_html(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)
    zip_filename = f"{trip.slug}_export.zip"
    zip_path = os.path.join(settings.MEDIA_ROOT, "exports", zip_filename)
    os.makedirs(os.path.dirname(zip_path), exist_ok=True)

    html_content = generate_html_with_images(trip)
    html_filename = f"{trip.slug}_trip_export.html"

    with zipfile.ZipFile(zip_path, "w") as zip_file:
        zip_file.writestr(html_filename, html_content)

    return FileResponse(open(zip_path, "rb"), as_attachment=True, filename=zip_filename)


def generate_html_trip_outline(trip,map_path=None):
    map_html = ""
    if map_path:
        img_base64 = encode_image_to_base64(map_path, (800, 600))

        if img_base64:
            map_html = f'<img src="{img_base64}" >'



    html_content = f"""
    <!DOCTYPE html>
    <html lang="nl">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>{trip.name}</title>
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; margin: 20px; }}
            h1, h2, h3 {{ color: #2c3e50; }}
            img {{ max-width: 100%; height: auto; margin-top: 10px; }}
            .container {{ max-width: 800px; margin: auto; }}
            .card {{ background: #f8f9fa; padding: 15px; border-radius: 8px; box-shadow: 2px 2px 10px rgba(0,0,0,0.1); margin-bottom: 20px; }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>{trip.name}</h1>
            <p>{trip.description}</p>
            {map_html}

    """

    html_content += "<h2>Itinerary</h2>"

    for day in trip.dayprograms.all().order_by('dayprogramnumber'):

        html_content += f"""
        <div class="card">
            <div style="text-align:left;">
                {day.dayprogramnumber} - {day.description}
            </div>
            <div style="text-align:right; font-style:italic;">
                {day.overnight_location}
            </div>
       </div>"""

    html_content += """
        </div>
    </body>
    </html>
    """

    return html_content

from tempfile import NamedTemporaryFile

@is_in_tribe
def create_trip_outline_html(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id)

    map_path = None
    if settings.STATICMAPS_URL:
        map_path = generate_static_map_for_trip(trip)

    html_content = generate_html_trip_outline(trip, map_path=map_path)
    html_filename = f"{trip.slug}_trip_outline.html"

    with NamedTemporaryFile(suffix=".html", delete=False) as tmp_file:
        tmp_file.write(html_content.encode("utf-8"))
        tmp_file.flush()

        with open(tmp_file.name, "rb") as f:
            response = HttpResponse(f.read(), content_type="text/html")
            response["Content-Disposition"] = f'attachment; filename="{html_filename}"'
            return response


from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
import json
from datetime import timedelta
from .models import Trip, DayProgram
from django.contrib.auth.decorators import login_required

@csrf_exempt
@is_in_tribe
def reorder_dayprograms(request, trip_id):
    if request.method != 'POST':
        return JsonResponse({'error': 'Invalid method'}, status=405)

    try:
        trip = Trip.objects.get(id=trip_id)
    except Trip.DoesNotExist:
        return JsonResponse({'error': 'Trip not found'}, status=404)

    tripper = request.user.tripper
    if not tripper or not tripper.is_trip_admin or trip not in tripper.trips.all():
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    try:
        data = json.loads(request.body)
        order = data['order']

        programs = {dp.id: dp for dp in DayProgram.objects.filter(trip=trip)}

        current_date = trip.date_from

        for item in sorted(order, key=lambda x: x['new_order']):
            dp_id = int(item['id'])
            if dp_id in programs:
                dp = programs[dp_id]
                dp.dayprogramnumber = item['new_order']
                dp.tripdate = current_date
                dp.save()
                current_date += timedelta(days=1)

        return JsonResponse({'status': 'success'})

    except Exception as e:
        logger.error("Error Reordering Days: %s", str(e), exc_info=True)
        return JsonResponse({"error": "Error Reordering Days"}, status=400)


from rest_framework import generics
from rest_framework_api_key.permissions import HasAPIKey
from rest_framework.response import Response
from rest_framework.views import APIView

class TripViewSet(viewsets.ModelViewSet):
    permission_classes = [HasAPIKey]
    queryset = Trip.objects.all().order_by('-date_from')
    serializer_class = TripSerializer


class TripsByTribeView(generics.ListAPIView):
    permission_classes = [HasAPIKey]
    serializer_class = TripSerializer

    def get_queryset(self):
        tribe_id = self.kwargs['tribe_id']
        return Trip.objects.filter(tribe__id=tribe_id).order_by('-date_from')

class TripsByTripperView(generics.ListAPIView):
    permission_classes = [HasAPIKey]
    serializer_class = TripSerializer

    def get_queryset(self):
        tripper_id = self.kwargs['tripper_id']
        return Trip.objects.filter(trippers__id=tripper_id).order_by('-date_from')


class TribeMapDataAPIView(APIView):
    permission_classes = [HasAPIKey]

    def get(self, request, tribe_id):
        tribe = get_object_or_404(Tribe, id=tribe_id)
        trips = Trip.objects.filter(tribe=tribe)

        data = []
        for trip in trips:
            code = trip.get_first_country_code()
            coords = get_country_coords(code or 'nl')
            if coords:
                photo_url = trip.image.url if trip.image else static('favicon/apple-touch-icon.png')
                data.append({
                    'name': trip.name,
                    'latitude': coords[0],
                    'longitude': coords[1],
                    'photo_url': request.build_absolute_uri(photo_url),
                    'trip_url': request.build_absolute_uri(reverse('tripapp:trip_detail', kwargs={'slug': trip.slug})),
                })

        serializer = TripMapDataSerializer(data, many=True)
        return Response(serializer.data)



class LogEntryViewSet(viewsets.ModelViewSet):
    queryset = LogEntry.objects.all()

    @action(detail=True, methods=['post'], url_path='like')
    def like(self, request, pk=None):
        logentry = self.get_object()
        emoji = request.data.get('emoji')

        if not emoji:
            return Response(
                {"error": _("Emoji mandatory.")},
                status=status.HTTP_400_BAD_REQUEST
            )

        like, created = LogEntryLike.objects.get_or_create(
            logentry=logentry,
            user=request.user,
            emoji=emoji,
        )
        if not created:
            return Response(
                {"detail": _("You already liked this log with this emoji.")},
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer = LogEntryLikeSerializer(like)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='unlike')
    def unlike(self, request, pk=None):
        logentry = self.get_object()
        emoji = request.data.get('emoji')

        if not emoji:
            return Response(
                {"error": _("Emoji mandatory.")},
                status=status.HTTP_400_BAD_REQUEST
            )

        like = LogEntryLike.objects.filter(
            logentry=logentry,
            user=request.user,
            emoji=emoji
        ).first()

        if not like:
            return Response(
                {"detail": _("There is no like with this emoji that can be removed.")},
                status=status.HTTP_404_NOT_FOUND
            )

        like.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


@login_required
def badge_creator(request):
    user = request.user
    user_profile = request.user.userprofile
    tribes = user_profile.tribes.all()
    selected_tribe = tribes[0] if tribes.count() == 1 else None
    achievement_methods = ['admin_assigned', 'question_correct']
    today = timezone.now().date()
    dayprograms = DayProgram.objects.filter(
        trip__tribe__in=tribes,
        tripdate__gte=today
    ).order_by('tripdate')
    return render(request, "tripapp/badge_creator.html",
                   {"tribes": tribes,
                    "selected_tribe": selected_tribe,
                    "achievement_methods":achievement_methods,
                    "dayprograms": dayprograms
                    })


from django.core.files.base import ContentFile
from django.utils.text import slugify

@login_required
def save_badge(request):
    if request.method == "POST":
        badge_name = request.POST.get("badge_name")
        tribe_id = request.POST.get("tribe")
        method = request.POST.get("achievement_method")
        dayprogram_id = request.POST.get("dayprogram")
        question = request.POST.get("question")
        correct_answer = request.POST.get("correct_answer")
        image_data = request.POST.get("badge_image")

        format, imgstr = image_data.split(';base64,')
        ext = format.split('/')[-1]
        image_file = ContentFile(base64.b64decode(imgstr), name=f"{slugify(badge_name)}.{ext}")

        tribe = Tribe.objects.get(id=tribe_id)

        badge = Badge.objects.create(
            name=badge_name,
            tribe=tribe,
            achievement_method=method,
            image=image_file
        )
        if method == "question_correct" and question and correct_answer and dayprogram_id:
            dayprogram = DayProgram.objects.get(id=dayprogram_id)
            Question.objects.create(
                dayprogram=dayprogram,
                question_text=question,
                correct_answer=correct_answer,
                badge=badge
            )

        if method == "question_correct":
           return redirect('tripapp:dayprogram_questions', dayprogram_id=dayprogram_id)
        else:
           return redirect('tripapp:tribe_trips')

    return redirect('tripapp:badge_creator')


####tripoutline

class TripOutlineCreateView(generics.CreateAPIView):
    queryset = TripOutline.objects.all()
    serializer_class = TripOutlineSerializer


@login_required
def create_itineraryidea_daylocations(request):
    tripper = get_object_or_404(Tripper, user=request.user)
    return render(request, 'tripapp/create_trip_brainstorm.html', {
        'tripper': tripper,
        'CARTO_API_KEY':  getattr(settings, 'CARTO_API_KEY', None)
    })

@csrf_exempt
@login_required
def save_tripoutline(request):
    if request.method == "POST":
        try:
            payload = json.loads(request.body)

            name = str(payload.get("name") or "").strip()[:200]
            name = name or f"Itinerary {timezone.now().strftime('%Y-%m-%d %H:%M')}"

            MAX_ITEMS = 100
            if len(items_data) > MAX_ITEMS:
                return JsonResponse({"error": f"Max {MAX_ITEMS} items allowed"}, status=400)

            idea = ItineraryIdea.objects.create(
                name=name,
                created_by=request.user,
            )

            items_data = payload.get("items", [])
            day_counter = 1
            days_saved = 0

            for item in items_data:
                nights = int(item.get("nights", 1))  # default 1 night
                description = item.get("description", "")

                for n in range(nights):
                    day = ItineraryIdeaDay.objects.create(
                        itineraryidea=idea,
                        day_sequence=day_counter,
                        day_description=description,
                        day_possible_date=None,
                    )

                    OvernightLocation.objects.create(
                        day=day,
                        latitude=item.get("latitude"),
                        longitude=item.get("longitude"),
                        radius=item.get("radius", 100),
                        description=description,
                    )

                    day_counter += 1
                    days_saved += 1

            return JsonResponse({
                "status": "ok",
                "itinerary_id": idea.id,
                "days_saved": days_saved,
            })

        except Exception as e:
            logger.error("save_tripoutline failed: %s", str(e), exc_info=True)
            return JsonResponse({"error": "Internal Error"}, status=500)

    return JsonResponse({"error": "Method not allowed"}, status=405)

""" @csrf_exempt
def save_tripoutline_daylocations(request):
    if request.method == "POST":
        try:
            name = request.POST.get("name") or f"Itinerary {timezone.now().strftime('%Y-%m-%d %H:%M')}"
            idea = ItineraryIdea.objects.create(
                name=name,
                created_by=request.user,
            )

            items_data = json.loads(request.POST.get("items_json", "[]"))

            day_counter = 1
            for item in items_data:
                description = item.get("description", "")
                day = ItineraryIdeaDay.objects.create(
                    itineraryidea=idea,
                    day_sequence=day_counter,
                    day_description=description,
                )

                DayLocation.objects.create(
                    day=day,
                    sequence=item.get("sequence"),
                    latitude=item.get("latitude"),
                    longitude=item.get("longitude"),
                    radius=item.get("radius", 100),
                    description=description,
                )

                day_counter += 1

            return redirect('tripapp:itinerary_daylocations_dragdrop', pk=idea.id)

        except Exception as e:
            logger.error("Error Saving Itinerary Idea Daylocations: %s", str(e), exc_info=True)
            return JsonResponse({"error": "Error Saving Itinerary Idea Daylocations"}, status=500)

    return JsonResponse({"error": "Method not allowed"}, status=405)

 """

### itinerary ideas

from .models import ItineraryIdea, ItineraryIdeaDay, DayLocation, OvernightLocation

@login_required
def pastecreate_itineraryidea(request):
    return render(request, "tripapp/import_itinerary.html")


def import_itineraryidea(request):
    import_status = None

    if request.method == "POST":
        json_input = request.POST.get("json_input")
        if not json_input:
            import_status = "No JSON provided"
        else:
            try:
                data = json.loads(json_input)

                user = request.user if request.user.is_authenticated else None
                if not user:
                    import_status = "You must be logged in or provide a user_id in JSON"
                    return render(request, "tripapp/import_itinerary.html", {"import_status": import_status})

                # create itinerary
                itinerary = ItineraryIdea.objects.create(
                    name=data.get("name", f"Itinerary {timezone.now().strftime('%Y-%m-%d %H:%M')}"),
                    created_by=user
                )

                for day_data in data.get("days", []):
                    day = ItineraryIdeaDay.objects.create(
                        itineraryidea=itinerary,
                        day_sequence=day_data.get("day_sequence"),
                        day_description=day_data.get("day_description", ""),
                        day_possible_date=day_data.get("day_possible_date")
                    )

                    for loc in day_data.get("day_locations", []):
                        DayLocation.objects.create(
                            day=day,
                            sequence=loc.get("sequence"),
                            latitude=loc.get("lat"),
                            longitude=loc.get("long"),
                            radius=loc.get("radius", 100),
                            description=loc.get("description", "")
                        )

                    overnight_data = day_data.get("overnightlocation")
                    if overnight_data:
                        OvernightLocation.objects.create(
                            day=day,
                            latitude=overnight_data.get("lat"),
                            longitude=overnight_data.get("long"),
                            radius=overnight_data.get("radius", 100),
                            description=overnight_data.get("description", "")
                        )

                import_status = f"Success! Itinerary '{itinerary.name}' imported with {len(data.get('days', []))} days."
                return redirect("tripapp:itineraryidea-list")

            except json.JSONDecodeError:
                import_status = "Invalid JSON"
            except Exception as e:
                import_status = f"Error: {str(e)}"

    return render(request, "tripapp/import_itinerary.html", {"import_status": import_status})



def itineraryidea_list(request):
    itineraryideas = ItineraryIdea.objects.prefetch_related("itineraryidea_days", "notes").all().order_by("-created_at")
    category = "roadtrip"
    background_image_url = get_random_unsplash_image(category)
    enable_admin = settings.ENABLE_ADMIN
    editable_idea_ids = set()
    if request.user.is_authenticated:
        try:
            user_tribes = set(request.user.userprofile.tribes.values_list('id', flat=True))
            for idea in itineraryideas:
                try:
                    creator_tribes = set(idea.created_by.userprofile.tribes.values_list('id', flat=True))
                    if user_tribes & creator_tribes:  # overlap
                        editable_idea_ids.add(idea.id)
                except UserProfile.DoesNotExist:
                    pass
        except UserProfile.DoesNotExist:
            pass

    if request.user.is_authenticated:
        logged_on_tripper = Tripper.objects.filter(name=request.user.username).first()

    return render(request, "tripapp/itineraryidea_list.html", {
        "itineraryideas": itineraryideas,
        "editable_idea_ids": editable_idea_ids,
        "ollama_configured": bool(getattr(settings, 'OLLAMA_URL', None)),
        "background_image_url": background_image_url,
        "enable_admin": enable_admin,
        "logged_on_tripper": logged_on_tripper,
    })


# # show an itineraryidea on a map in order to have it edited
# def itineraryidea_edit(request, pk):
#     idea = get_object_or_404(ItineraryIdea, pk=pk)

#     days = []
#     for day in idea.itineraryidea_days.all().order_by("day_sequence"):
#         day_locations = list(day.day_locations.all().order_by("sequence"))
#         overnight = getattr(day, 'overnightlocation', None)

#         days.append({
#             'day_id': day.id,
#             'day_sequence': day.day_sequence,
#             'day_description': day.day_description,
#             'day_locations': day_locations,
#             'overnightlocation': overnight,
#         })

#     return render(request, 'tripapp/itineraryidea_update.html', {
#         'idea': idea,
#         'days': days
#     })

# from collections import defaultdict

# @login_required
# def update_itineraryidea(request, pk):
#     idea = get_object_or_404(ItineraryIdea, pk=pk)

#     if request.method != "POST":
#         return JsonResponse({"error": "Method not allowed"}, status=405)

#     try:
#         payload = json.loads(request.body)
#         items = payload.get("items", [])

#         # Update name
#         idea.name = payload.get("name", idea.name)
#         idea.updated_by = request.user
#         idea.save()

#         # Delete existing days and locations
#         for day in idea.itineraryidea_days.all():
#             day.day_locations.all().delete()
#             if hasattr(day, "overnightlocation"):
#                 day.overnightlocation.delete()
#         idea.itineraryidea_days.all().delete()

#         day_items = defaultdict(list)
#         for item in items:
#             day_seq = item.get("day_sequence", 1)
#             day_items[day_seq].append(item)

#         for day_seq in sorted(day_items.keys()):
#             day = ItineraryIdeaDay.objects.create(
#                 itineraryidea=idea,
#                 day_sequence=day_seq,
#                 day_description=""
#             )

#             for item in day_items[day_seq]:
#                 if item.get("overnight", False):
#                     OvernightLocation.objects.create(
#                         day=day,
#                         latitude=item["latitude"],
#                         longitude=item["longitude"],
#                         radius=item.get("radius", 100),
#                         description=item.get("description", "")
#                     )
#                 else:
#                     DayLocation.objects.create(
#                         day=day,
#                         sequence=item.get("sequence", 1),
#                         latitude=item["latitude"],
#                         longitude=item["longitude"],
#                         radius=item.get("radius", 100),
#                         description=item.get("description", "")
#                     )

#         return JsonResponse({"status": "ok", "itinerary_id": idea.id})

#     except Exception as e:
#         logger.error("Error Updating Itinerary Idea: %s", str(e), exc_info=True)
#         return JsonResponse({"error": "Error Updating Itinerary Idea"}, status=500)

@login_required
@require_POST
def itineraryidea_delete(request, pk):
    idea = get_object_or_404(ItineraryIdea, pk=pk)

    if idea.created_by != request.user:
        raise PermissionDenied

    idea.delete()
    return redirect("tripapp:itineraryidea-list")

from tripapp.schemas import ITINERARY_JSON_SCHEMA

def itinerary_schema_view(request):
    schema_json = json.dumps(ITINERARY_JSON_SCHEMA, indent=2)
    return render(request, "tripapp/itinerary_schema.html", {"schema": schema_json})



from .forms import CreateTripFromItineraryForm
from .utils import create_trip_from_itinerary

@login_required
def itineraryidea_to_trip(request, pk):
    itinerary = get_object_or_404(ItineraryIdea, pk=pk)

    if request.method == "POST":
        form = CreateTripFromItineraryForm(request.POST, user=request.user)
        if form.is_valid():
            tribe = form.cleaned_data["tribe"]
            start_date = form.cleaned_data["start_date"]

            import json
            excluded_pins = json.loads(request.POST.get('excluded_pins', '[]'))
            excluded_beds = json.loads(request.POST.get('excluded_beds', '[]'))

            trip = create_trip_from_itinerary(
                itinerary, tribe, start_date,
                user=request.user,
                excluded_pins=excluded_pins,
                excluded_beds=excluded_beds,
            )
            return redirect("tripapp:trip_list")
    else:
        form = CreateTripFromItineraryForm(user=request.user)

    return render(request, "tripapp/itineraryidea_to_trip.html", {
        "form": form,
        "itinerary": itinerary,
    })


@login_required
def itinerary_daylocations_dragdrop(request, pk):
    itinerary = get_object_or_404(ItineraryIdea, id=pk)
    unclustered_daylocations = DayLocation.objects.filter(day__itineraryidea=itinerary)
    itinerary_days = ItineraryIdeaDay.objects.filter(itineraryidea=itinerary).prefetch_related('day_locations')

    context = {
        'itinerary_idea': itinerary,
        'unclustered_daylocations': unclustered_daylocations,
        'itinerary_days': itinerary_days,
    }

    return render(request, 'tripapp/itinerary_dragdrop.html', context)


@csrf_exempt
def save_daylocation_assignments(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        payload = json.loads(request.body)
        itinerary_id = payload.get("itinerary_id")
        assignments = payload.get("assignments", [])
        overnight_data = payload.get("overnightlocations", [])

        itinerary = get_object_or_404(ItineraryIdea, id=itinerary_id)

        day_id_map = {}

        for item in assignments:
            day_id = item.get("day_id")
            day_sequence = item.get("day_sequence")

            if day_id is not None and int(day_id) < 0:
                new_day = ItineraryIdeaDay.objects.create(
                    itineraryidea=itinerary,
                    day_sequence=day_sequence,
                    day_description=f"Auto-generated Day {day_sequence}",
                    day_possible_date=None,
                )
                day_id_map[int(day_id)] = new_day.id

        for item in assignments:
            activity_id = item.get("activity_id")
            raw_day_id = item.get("day_id")
            day_sequence = item.get("day_sequence")
            sequence = item.get("sequence")

            try:
                act = DayLocation.objects.get(id=activity_id)
            except DayLocation.DoesNotExist:
                continue

            if raw_day_id is None:
                act.day = None
                act.sequence = None
            else:
                real_day_id = day_id_map.get(int(raw_day_id), raw_day_id)
                day = ItineraryIdeaDay.objects.get(id=real_day_id)
                act.day = day
                act.sequence = sequence
                day.day_sequence = day_sequence
                day.save(update_fields=["day_sequence"])

            act.save(update_fields=["day", "sequence"])

        for o in overnight_data:
            day_id = o.get("day_id")
            description = o.get("description", "").strip()
            lat = o.get("latitude")
            lng = o.get("longitude")

            if not day_id or lat is None or lng is None:
                continue

            real_day_id = day_id_map.get(int(day_id), day_id)
            day = ItineraryIdeaDay.objects.get(id=real_day_id)

            OvernightLocation.objects.update_or_create(
                day=day,
                defaults={
                    "latitude": lat,
                    "longitude": lng,
                    "description": description,
                    "radius": 100
                }
            )

        return JsonResponse({"status": "ok", "saved": len(assignments)})

    except Exception as e:
        logger.error("Error saving Daylocation Assignment: %s", str(e), exc_info=True)
        return JsonResponse({"error": "Error Saving Daylocation Assignment"}, status=500)


def export_trip_outline(trip_id):
    trip = get_object_or_404(Trip, id=trip_id)

    result = {
        "name": trip.name,
        "days": []
    }

    dayprograms = trip.dayprograms.order_by('dayprogramnumber')

    for dp in dayprograms:
        day_data = {
            "day_sequence": dp.dayprogramnumber,
        }

        if dp.description:
            day_data["day_description"] = dp.description


        points = dp.points.all().order_by('id')
        day_locations = []
        for idx, p in enumerate(points, start=1):
            day_locations.append({
                "sequence": idx,
                "lat": p.latitude,
                "long": p.longitude,
                "radius": 50,
                "description": p.name,
            })
        if day_locations:
            day_data["day_locations"] = day_locations

        # Overnight location
        bed_points = dp.points.filter(marker_type='bed')
        if bed_points.exists():
            b = bed_points.first()
            day_data["overnightlocation"] = {
                "lat": b.latitude,
                "long": b.longitude,
                "radius": 150,
                "description": b.name,
            }

        result["days"].append(day_data)

    return result


def export_trip_outline_json(request, trip_id):
    trip = get_object_or_404(Trip, id=trip_id)

    data = export_trip_outline(trip_id)

    response = HttpResponse(
        json.dumps(data, ensure_ascii=False, indent=2),
        content_type='application/json'
    )
    filename = f"{trip.slug or trip.name.replace(' ', '_')}_outline.json"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@is_in_tribe
def export_trip(request, trip_id):

    trip = get_object_or_404(Trip, id=trip_id)
    return render(request, 'tripapp/trip_export.html', {'trip': trip})



def decode_polyline(encoded, precision=6):
    coords = polyline_decoder.decode(encoded, precision)
    return [[lng, lat] for lat, lng in coords]


def transitous_legs_to_gpx(itinerary):
    """
    Convert a Transitous itinerary to GPX XML string.
    All legs combined to one route.
    """
    legs = itinerary.get('legs', [])

    all_trkpts = []

    for leg in legs:
        geometry = leg.get('legGeometry', {})
        encoded = geometry.get('points', '')
        precision = geometry.get('precision', 6)

        if not encoded:
            continue

        try:
            coords = polyline_decoder.decode(encoded, precision)  # (lat, lng) tuples
        except Exception:
            continue

        if all_trkpts and coords:
            coords = coords[1:]

        for lat, lng in coords:
            all_trkpts.append(f'      <trkpt lat="{lat}" lon="{lng}"></trkpt>')

    # Route name based on start and endpoint
    from_name = legs[0].get('from', {}).get('name', 'Start') if legs else 'Start'
    to_name = legs[-1].get('to', {}).get('name', 'End') if legs else 'End'
    duration_min = round(itinerary.get('duration', 0) / 60)
    transfers = itinerary.get('transfers', 0)

    gpx = f"""<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="TransitPlanner"
  xmlns="http://www.topografix.com/GPX/1/1">
  <metadata>
    <name>{from_name} → {to_name}</name>
    <desc>Duration: {duration_min} min, Transfers: {transfers}</desc>
  </metadata>
  <trk>
    <name>{from_name} → {to_name}</name>
    <trkseg>
{chr(10).join(all_trkpts)}
    </trkseg>
  </trk>
</gpx>"""
    return gpx

def transitous_legs_to_geojson_coordinates(itinerary):
    """
    Combine all leg-coördinates to one list for the map.
    Returns [lng, lat] coördinates (same format as ORS).
    """
    all_coords = []
    legs = itinerary.get('legs', [])

    for leg in legs:
        geometry = leg.get('legGeometry', {})
        encoded = geometry.get('points', '')
        precision = geometry.get('precision', 6)

        if not encoded:
            continue

        try:
            coords = polyline_decoder.decode(encoded, precision)  # (lat, lng) tuples
            leg_coords = [[lng, lat] for lat, lng in coords]

            if all_coords and leg_coords:
                all_coords.extend(leg_coords[1:])
            else:
                all_coords.extend(leg_coords)
        except Exception:
            continue

    return all_coords

def summarize_itinerary(itinerary):
    """Get relevant fields from an itinerary."""
    legs = itinerary.get('legs', [])
    summary = []

    for leg in legs:
        from_stop = leg.get('from', {})
        to_stop = leg.get('to', {})

        summary.append({
            'mode': leg.get('mode'),
            'from': {
                'name': from_stop.get('name'),
                'arrival': from_stop.get('arrival'),
                'departure': from_stop.get('departure'),
                'track': from_stop.get('track'),
            },
            'to': {
                'name': to_stop.get('name'),
                'arrival': to_stop.get('arrival'),
                'departure': to_stop.get('departure'),
                'track': to_stop.get('track'),
            },
        })

    return summary

def short_summary(itinerary):
    legs = itinerary.get('legs', [])
    transit_legs = [leg for leg in legs if leg.get('mode') != 'WALK']

    if not transit_legs:
        return None

    first_leg = transit_legs[0]
    last_leg = transit_legs[-1]

    total_duration = sum(leg.get('duration', 0) for leg in transit_legs)

    return {
        'from': {
            'name': first_leg.get('from', {}).get('name'),
            'departure': first_leg.get('from', {}).get('departure'),
            'track': first_leg.get('from', {}).get('track'),
        },
        'to': {
            'name': last_leg.get('to', {}).get('name'),
            'arrival': last_leg.get('to', {}).get('arrival'),
            'track': last_leg.get('to', {}).get('track'),
        },
        'duration': total_duration,  # in seconds
        'duration_min': round(total_duration / 60),
    }

def calculate_route(request):
    """
    Calculate route via OpenRouteService API or Transitous (public transport)

    Expected JSON body:
    {
        "start": [lng, lat],
        "end": [lng, lat],
        "mode": "driving-car" | "cycling-regular" | "foot-walking" | "publictransport"
    }
    """

    try:
        print(f"Method: {request.method}")
        print(f"Content-Type: {request.content_type}")
        print(f"Body length: {len(request.body) if request.body else 0}")

        if not request.body:
            return JsonResponse({'success': False, 'error': 'Empty request body'})

        try:
            body_str = request.body.decode('utf-8')
            data = json.loads(body_str)
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("Invalid JSON from %s", request.META.get('REMOTE_ADDR'))
            return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)

        if not isinstance(data, dict):
            return JsonResponse({'success': False, 'error': f'Expected JSON object, got {type(data).__name__}'})

        start = data.get('start')  # [lng, lat]
        end = data.get('end')      # [lng, lat]
        mode = data.get('mode', 'driving-car')

        print(f"Start: {start}, End: {end}, Mode: {mode}")

        if not start or not end:
            return JsonResponse({'success': False, 'error': 'Missing start or end coordinates'})

        if not isinstance(start, (list, tuple)) or len(start) != 2:
            return JsonResponse({'success': False, 'error': f'Invalid start coordinates: {start}'})

        if not isinstance(end, (list, tuple)) or len(end) != 2:
            return JsonResponse({'success': False, 'error': f'Invalid end coordinates: {end}'})

        # ─── PUBLIC TRANSPORT via Transitous ────────────────────────────────────
        if mode == 'publictransport':
            # start/end are [lng, lat], Transitous needs lat,lng
            start_lat, start_lng = start[1], start[0]
            end_lat, end_lng = end[1], end[0]

            route_date = data.get('date')  # 'YYYY-MM-DD'
            route_time = data.get('time')  # 'HH:MM'

            if route_date and route_time:
                datetime_str = f"{route_date}T{route_time}:00Z"
            else:
                from datetime import datetime, timezone
                datetime_str = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

            url = settings.TRANSITOUS_API_URL
            params = {
                'fromPlace': f'{start_lat},{start_lng}',
                'toPlace': f'{end_lat},{end_lng}',
                'time': datetime_str,
            }
            headers={"User-Agent": "Trippanion/1.0"}

            print(f"Calling Transitous API: {url} params={params}")
            response = requests.get(url, params=params, headers=headers,timeout=30)
            print(f"Transitous response status: {response.status_code}")

            if response.status_code != 200:
                return JsonResponse({
                    'success': False,
                    'error': f'Transitous API error ({response.status_code}): {response.text[:500]}'
                })

            route_data = response.json()
            itineraries = route_data.get('itineraries', [])

            if not itineraries:
                return JsonResponse({'success': False, 'error': 'No public transport routes found'})

            best = itineraries[0]

            duration = best.get('duration', 0)       # in seconds
            transfers = best.get('transfers', 0)
            legs = best.get('legs', [])

            distance = sum(leg.get('distance', 0) for leg in legs)
            coordinates = transitous_legs_to_geojson_coordinates(best)
            gpx_string = transitous_legs_to_gpx(best)

            legs_summary = []
            for leg in legs:
                legs_summary.append({
                    'mode': leg.get('mode'),
                    'from': leg.get('from', {}).get('name'),
                    'to': leg.get('to', {}).get('name'),
                    'duration': leg.get('duration'),
                    'distance': leg.get('distance'),
                    'startTime': leg.get('startTime'),
                    'endTime': leg.get('endTime'),
                    'headsign': leg.get('headsign', ''),
                    'routeShortName': leg.get('routeShortName', ''),
                    'agencyName': leg.get('agencyName', ''),
                })

            return JsonResponse({
                'success': True,
                'distance': distance,
                'duration': duration,
                'coordinates': coordinates,
                'transfers': transfers,
                'legs': legs_summary,
                'gpx': gpx_string,
                'raw_itinerary': best,
                'itinerary_summary': summarize_itinerary(best),
                'itinerary_short': short_summary(best),
                'itineraries_all': itineraries,
            })

        # ─── OVERIGE MODES via OpenRouteService ─────────────────────────────────
        else:
            api_key = getattr(settings, 'OPENROUTESERVICE_API_KEY', None)
            if not api_key:
                return JsonResponse({
                    'success': False,
                    'error': 'OpenRouteService API key not configured in settings.py'
                })

            url = f'{settings.OPENROUTESERVICE_API_URL}/{mode}/geojson'
            headers = {
                'Authorization': api_key,
                'Content-Type': 'application/json',
                'Accept': 'application/json, application/geo+json'
            }

            if settings.DISTANCE_UNIT != 'km':
                payload = {"coordinates": [start, end], "units": "mi"}
            else:
                payload = {"coordinates": [start, end]}

            print(f"Calling OpenRouteService: {url}")
            response = requests.post(url, json=payload, headers=headers, timeout=15)
            print(f"ORS response status: {response.status_code}")

            if response.status_code != 200:
                error_text = response.text[:500]
                return JsonResponse({
                    'success': False,
                    'error': f'OpenRouteService API error ({response.status_code}): {error_text}'
                })

            route_data = response.json()
            features = route_data.get('features', [])

            if not features:
                return JsonResponse({'success': False, 'error': 'No route found in response'})

            feature = features[0]
            properties = feature.get('properties', {})
            geometry = feature.get('geometry', {})
            summary = properties.get('summary', {})

            return JsonResponse({
                'success': True,
                'distance': summary.get('distance', 0),
                'duration': summary.get('duration', 0),
                'coordinates': geometry.get('coordinates', []),
            })

    except Exception as e:
        logger.error(
            "Error calculating route: %s: %s",
            type(e).__name__,
            str(e),
            exc_info=True
        )

        return JsonResponse({
            'success': False,
            'error': 'Error when calculating route'
        })


@require_POST
def save_route(request):
    """
    Save calculated route as GPX file

    Expected JSON body:
    {
        "dayprogram_id": 123,
        "description": "Route description",
        "route_data": {
            "coordinates": [[lng, lat], ...],
            "distance": 12345,
            "duration": 678,
            "mode": "driving-car"
        },
        "start": [lng, lat],
        "end": [lng, lat]
    }
    """

    try:
        # Parse request body
        if not request.body:
            return JsonResponse({
                'success': False,
                'error': 'Empty request body'
            })

        try:
            body_str = request.body.decode('utf-8')
            data = json.loads(body_str)
        except json.JSONDecodeError as e:
            return JsonResponse({'success': False, 'error': 'Inalid JSON'}, status=400)

        if not isinstance(data, dict):
            return JsonResponse({
                'success': False,
                'error': f'Expected JSON object, got {type(data).__name__}'
            })

        # Extract parameters
        dayprogram_id = data.get('dayprogram_id')
        description = data.get('description')
        route_data = data.get('route_data')
        start = data.get('start')
        end = data.get('end')

        print(f"DayProgram ID: {dayprogram_id}")
        print(f"Description: {description}")
        print(f"Route data present: {route_data is not None}")

        # Validate
        if not all([dayprogram_id, description, route_data]):
            return JsonResponse({
                'success': False,
                'error': 'Missing required fields: dayprogram_id, description, route_data'
            })

        # Import models here to avoid circular imports
        from .models import DayProgram, Route

        # Get dayprogram
        try:
            dayprogram = DayProgram.objects.get(id=dayprogram_id)
            print(f"Found DayProgram: {dayprogram}")
        except DayProgram.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': f'DayProgram with id {dayprogram_id} not found'
            })

        # Create GPX
        import gpxpy
        import gpxpy.gpx
        from datetime import datetime

        gpx = gpxpy.gpx.GPX()
        gpx.name = description
        gpx.description = f"Route created with {route_data.get('mode', 'unknown')} mode"
        gpx.time = datetime.now()

        # Create track
        gpx_track = gpxpy.gpx.GPXTrack()
        gpx_track.name = description
        gpx.tracks.append(gpx_track)

        # Create segment
        gpx_segment = gpxpy.gpx.GPXTrackSegment()
        gpx_track.segments.append(gpx_segment)

        # Add points
        coordinates = route_data.get('coordinates', [])
        print(f"Adding {len(coordinates)} points to GPX")

        for coord in coordinates:
            if len(coord) >= 2:
                gpx_segment.points.append(
                    gpxpy.gpx.GPXTrackPoint(
                        latitude=coord[1],
                        longitude=coord[0]
                    )
                )

        # Add waypoints
        if start and len(start) >= 2:
            gpx.waypoints.append(
                gpxpy.gpx.GPXWaypoint(
                    latitude=start[1],
                    longitude=start[0],
                    name='Start'
                )
            )

        if end and len(end) >= 2:
            gpx.waypoints.append(
                gpxpy.gpx.GPXWaypoint(
                    latitude=end[1],
                    longitude=end[0],
                    name='End'
                )
            )

        # Generate GPX XML
        gpx_xml = gpx.to_xml()

        # Save route
        from datetime import datetime
        filename = f"route_{dayprogram_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.gpx"

        route = Route(
            dayprogram=dayprogram,
            description=description
        )
        route.gpx_file.save(filename, ContentFile(gpx_xml.encode('utf-8')))
        route.save()

        print(f"Route saved successfully: ID={route.id}")

        return JsonResponse({
            'success': True,
            'route_id': route.id,
            'message': 'Route successfully saved'
        })

    except Exception as e:
        logger.error(
            "Error saving route: %s: %s",
            type(e).__name__,
            str(e),
            exc_info=True
        )

        return JsonResponse({
            'success': False,
            'error': 'Error when saving route.'
        })


@require_POST
def fetch_pois_overpass(request):
    """
    Fetch POIs from Overpass API
    """
    try:
        payload = json.loads(request.body.decode())
        lat = payload["lat"]
        lon = payload["lon"]
        radius = int(payload["radius"])
        filter_expr = payload["filter"]
    except Exception as e:
        print(f"POI request parsing error: {e}")
        return JsonResponse({"features": []})

    query = f"""
    [out:json][timeout:10];
    (
      node{filter_expr}(around:{radius},{lat},{lon});
      way{filter_expr}(around:{radius},{lat},{lon});
    );
    out center tags;
    """

    print(f"POI Query: lat={lat}, lon={lon}, radius={radius}")

    try:
        resp = requests.post(
            settings.OVERPASS_URL,
            data=query,
            timeout=15,
            headers={"User-Agent": "Trippanion/1.0"},
        )

        # Check response status
        if resp.status_code != 200:
            print(f"Overpass API returned status {resp.status_code}")
            return JsonResponse({"features": []})

        # Check if response has content
        if not resp.text or not resp.text.strip():
            print("Overpass API returned empty response")
            return JsonResponse({"features": []})

        # Try to parse JSON
        try:
            data = resp.json()
        except json.JSONDecodeError as e:
            print(f"Overpass API returned invalid JSON: {e}")
            print(f"Response text (first 200 chars): {resp.text[:200]}")
            return JsonResponse({"features": []})

    except requests.RequestException as e:
        print(f"Overpass API request failed: {e}")
        return JsonResponse({"features": []})
    except Exception as e:
        print(f"Unexpected error fetching POIs: {e}")
        return JsonResponse({"features": []})

    # Parse elements
    features = []
    for el in data.get("elements", []):
        lat_ = el.get("lat") or el.get("center", {}).get("lat")
        lon_ = el.get("lon") or el.get("center", {}).get("lon")
        tags = el.get("tags", {})

        if not lat_ or not lon_:
            continue

        features.append({
            "lat": lat_,
            "lon": lon_,
            "name": tags.get("name", "POI"),
            "category": (
                tags.get("amenity")
                or tags.get("tourism")
                or tags.get("leisure")
                or ""
            ),
        })

    print(f"Found {len(features)} POIs")
    return JsonResponse({"features": features})

@csrf_exempt
@require_POST
def ask(request):
    data   = json.loads(request.body)
    prompt = data.get("prompt", "").strip()
    model  = data.get("model", settings.OLLAMA_MODEL)

    if not prompt:
        return JsonResponse({"error": "prompt needed"}, status=400)

    job = OllamaJob.objects.create(prompt=prompt, model=model)

    async_task("tripapp.tasks.run_ollama", str(job.id))

    return JsonResponse({
        "job_id": str(job.id),
        "status": job.status,
    }, status=202)

@require_GET
def result(request, job_id):
    try:
        job = OllamaJob.objects.get(id=job_id)
    except OllamaJob.DoesNotExist:
        return JsonResponse({"error": "not found"}, status=404)

    return JsonResponse({
        "job_id":   str(job.id),
        "status":   job.status,
        "answer":   job.answer,
        "error":    job.error,
        "duration": job.duration(),
    })

@tripper_required
@csrf_exempt
@require_POST
def generate_bingocards_view(request, trip_id):
    trip = Trip.objects.get(id=trip_id)
    countrylist = country_code_to_name(trip.country_codes)
    language_name = get_response_language()

    prompt = f"""
    Generate road trip bingo items for a trip called "{trip.name}" in {countrylist}.

    Think of things that are distinctive for this region's culture, landscape, or daily life that travelers might see when visiting the region.

    Prefer specific local sights over generic objects.

    Rules:
    - 6 bingodescriptions
    - 3-8 words each
    - no duplicates
    - optionally add emoji to the bingodescription
    - Respond in {language_name}

    The response must contain ONLY valid JSON without any text before or after the array.
    Example:
    ["description 1", "description 2", "description 3", "description 4", "description 5", "description 6"]
    """

    job = OllamaJob.objects.create(prompt=prompt, model=settings.OLLAMA_MODEL)

    async_task(
        "tripapp.tasks.run_ollama",
        str(job.id),
        str(trip_id),
        hook="tripapp.tasks.process_bingocard_response",
    )

    return JsonResponse({"job_id": str(job.id), "status": "started"})

@tripper_required
@csrf_exempt
@require_POST
def generate_dayprogram_suggestions_view(request, dayprogram_id):
    dayprogram  = DayProgram.objects.get(id=dayprogram_id)
    trip        = dayprogram.trip
    countrylist = country_code_to_name(trip.country_codes)

    extra_context = []

    if dayprogram.overnight_location:
        extra_context.append(f"- Overnight stay: {dayprogram.overnight_location}")

    points = dayprogram.points.all()
    if points.exists():
        extra_context.append("- Known locations on this day's route:")
        for point in points:
            area = reverse_geocode_area(point.latitude, point.longitude)
            label = f"  • {point.name} ({point.marker_type}) near {area}"
            extra_context.append(label)

    extra_section = "\n".join(extra_context)
    if extra_section:
        extra_section = f"\nAdditional context:\n{extra_section}\n"

    language_name = get_response_language()

    prompt = f"""
    Suggest possible activities for day {dayprogram.dayprogramnumber} of a road trip called "{trip.name}" in {countrylist}.

    This day is described as: "{dayprogram.description}"
    {extra_section}
    Think of things to do, see, or experience that fit this day and location.
    Be specific and practical. Include a mix of must-sees and local hidden gems.

    Rules:
    - 2 to 4 suggestions
    - Keep each suggestion to 1-2 sentences
    - Add an emoji per suggestion
    - Respond in {language_name}

    Return plain text, one suggestion per line. No JSON, no numbering.
    """

    job = OllamaJob.objects.create(prompt=prompt, model=settings.OLLAMA_MODEL)

    async_task(
        "tripapp.tasks.run_ollama",
        str(job.id),
        str(dayprogram_id),
        hook="tripapp.tasks.process_dayprogram_suggestions",
    )

    return JsonResponse({"job_id": str(job.id), "status": "started"})

@login_required
def generate_itineraryidea(request):
    """
    Sends a user prompt to Ollama, which generates an ItineraryIdea JSON,
    then passes it to import_itineraryidea logic.
    """
    generate_status = None
    generated_json = None

    ITINERARY_JSON_SCHEMA = {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "days": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "day_sequence": {"type": "integer"},
                        "day_description": {"type": "string"},
                        "day_possible_date": {"type": "string", "format": "date"},
                        "day_locations": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "sequence": {"type": "integer"},
                                    "lat": {"type": "number"},
                                    "long": {"type": "number"},
                                    "radius": {"type": "number"},
                                    "description": {"type": "string"},
                                },
                                "required": ["sequence", "lat", "long"]
                            }
                        },
                        "overnightlocation": {
                            "type": "object",
                            "properties": {
                                "lat": {"type": "number"},
                                "long": {"type": "number"},
                                "radius": {"type": "number"},
                                "description": {"type": "string"},
                            },
                            "required": ["lat", "long"]
                        },
                    },
                    "required": ["day_sequence"]
                }
            },
        },
        "required": ["name", "days"]
    }

    if request.method == "POST":
        user_prompt = request.POST.get("prompt", "").strip()

        if not user_prompt:
            generate_status = "No prompt provided."
        else:
            prompt = f"""
You are a travel planner assistant. Convert the user's trip description into a JSON object matching this schema exactly:

{json.dumps(ITINERARY_JSON_SCHEMA, indent=2)}

Rules:
- Use realistic GPS coordinates for all locations.
- day_possible_date must be YYYY-MM-DD format, or omitted if unknown.
- radius is in meters, default 100 if unsure.
- day_sequence starts at 1.
- Respond ONLY with valid JSON. No explanation, no markdown, no code blocks.


User request: {user_prompt}

"""

        job = OllamaJob.objects.create(
            prompt=prompt,
            model=settings.OLLAMA_MODEL
        )

        async_task(
            "tripapp.tasks.run_ollama",
            str(job.id),
            str(request.user.id),
            hook="tripapp.tasks.process_generated_itinerary",
        )

        return JsonResponse({"job_id": str(job.id), "status": "started"})

    return render(request, "tripapp/generate_itinerary.html")

@login_required
def ollama_job_status(request, job_id):
    try:
        job = OllamaJob.objects.get(id=job_id)
        if job.error:
            logger.warning("OllamaJob %s failed: %s", job_id, job.error)

        error_msg = "An error occurred. Please try again." if job.error else ""

        return JsonResponse({
            "status": job.status,
            "error": error_msg,
        })
    except OllamaJob.DoesNotExist:
        return JsonResponse({"status": "not found"}, status=404)


@is_in_tribe
def suggest_checklist_items(request, trip_id):

    trip      = get_object_or_404(Trip, id=trip_id)
    checklist = Checklist.objects.get_or_create(trip=trip)[0]
    language_name = get_response_language()

    if checklist.suggestion_job and checklist.suggestion_job.status in ("pending", "running"):
        return redirect("tripapp:trip_checklist", slug=trip.slug)

    prompt = (
        f"You are a helpful travel assistant. "
        f"Suggest a practical packing list for the following trip.\n"
        f"Description: {trip.name} {trip.description}\n"
        f"Duration: {trip.date_from} to {trip.date_to}\n\n"
        f"Return ONLY a JSON array of short strings, no explanation, no markdown. "
        f'Example: ["Sunscreen", "Adapter plug", "Passport"]'
        f'Respond in {language_name}'
    )

    job = OllamaJob.objects.create(
        model=getattr(settings, "OLLAMA_MODEL", "mistral-small"),
        prompt=prompt,
    )
    checklist.suggestion_job = job
    checklist.save(update_fields=["suggestion_job"])

    async_task(
        "tripapp.tasks.run_ollama",
        str(job.id),
        str(checklist.id),
        hook="tripapp.tasks.process_checklist_suggestions",
    )

    return redirect("tripapp:trip_checklist", slug=trip.slug)

@login_required
def checklist_job_status(request, trip_id):
    trip      = get_object_or_404(Trip, id=trip_id)
    checklist = get_object_or_404(Checklist, trip=trip)
    job       = checklist.suggestion_job

    if not job:
        return JsonResponse({"status": "none"})

    return JsonResponse({
        "status": job.status,
        "items":  json.loads(job.answer) if job.status == "done" and job.answer else [],
    })

@login_required
def dismiss_checklist_suggestions(request, trip_id):
    trip      = get_object_or_404(Trip, id=trip_id)
    checklist = get_object_or_404(Checklist, trip=trip)
    checklist.suggestion_job = None
    checklist.save(update_fields=["suggestion_job"])
    return JsonResponse({"ok": True})

def _save_gpx_route(dayprogram_id, description, gpx_string):
    from .models import DayProgram, Route
    from django.core.files.base import ContentFile
    from datetime import datetime

    dayprogram = DayProgram.objects.get(id=dayprogram_id)
    filename = f"route_{dayprogram_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.gpx"

    route = Route(
        dayprogram=dayprogram,
        description=description
    )
    route.gpx_file.save(filename, ContentFile(gpx_string.encode('utf-8')))
    route.save()
    return route

@require_POST
def save_scheduled_route(request):
    try:
        data = json.loads(request.body)
        itinerary = data['itinerary']
        dayprogram_id = data['dayprogram_id']
        gpx_string = data.get('gpx')

        if gpx_string:
            first_leg = itinerary['legs'][0] if itinerary['legs'] else {}
            last_leg = itinerary['legs'][-1] if itinerary['legs'] else {}
            from_name = first_leg.get('from', {}).get('name', 'START') if isinstance(first_leg.get('from'), dict) else 'START'
            to_name = last_leg.get('to', {}).get('name', 'END') if isinstance(last_leg.get('to'), dict) else 'END'
            description = f"🚆 {from_name} → {to_name}"
            _save_gpx_route(dayprogram_id, description, gpx_string)

        for leg in itinerary['legs']:
            from_data = leg['from']
            to_data = leg['to']

            if isinstance(from_data, dict):
                start_address = from_data.get('name', '')
                track = from_data.get('track') or from_data.get('platformCode')
                if track:
                    start_address += f" (Platform {track})"
            else:
                start_address = str(from_data)

            if isinstance(to_data, dict):
                end_address = to_data.get('name', '')
                track = to_data.get('track') or to_data.get('platformCode')
                if track:
                    end_address += f" (Platform {track})"
            else:
                end_address = str(to_data)

            start_time = datetime.fromisoformat(leg['startTime'].replace('Z', '+00:00')).time()
            end_time = datetime.fromisoformat(leg['endTime'].replace('Z', '+00:00')).time()

            if leg['mode'] == 'WALK':
                transportation_type = 'Walking'
            elif 'RAIL' in leg['mode']:
                transportation_type = 'Train'
            else:
                transportation_type = 'Other'

            ScheduledItem.objects.create(
                dayprogram_id=dayprogram_id,
                start_time=start_time,
                end_time=end_time,
                start_address=start_address,
                end_address=end_address,
                category='Transportation',
                transportation_type=transportation_type
            )

        return JsonResponse({'success': True})
    except Exception as e:
        return JsonResponse({'success': False, 'error': 'An unexpected error occurred.'})

@login_required
def save_map_markers(request):
    if request.method != 'POST':
        return redirect('tripapp:create_itineraryidea_daylocations')

    name = request.POST.get('name', '').strip()
    items_json = request.POST.get('items_json', '[]')

    if not name:
        messages.error(request, "Please provide a name.")
        return redirect('tripapp:create_itineraryidea_daylocations')

    try:
        items = json.loads(items_json)
    except json.JSONDecodeError:
        messages.error(request, "Invalid data.")
        return redirect('tripapp:create_itineraryidea_daylocations')

    if not items:
        messages.error(request, "Add at least one marker.")
        return redirect('tripapp:create_itineraryidea_daylocations')

    idea = ItineraryIdea.objects.create(
        name       = name,
        created_by = request.user,
        updated_by = request.user,
    )

    MapMarkerDraft.objects.bulk_create([
        MapMarkerDraft(
            itinerary_idea = idea,
            icon           = item.get('icon', 'pin'),
            description    = item.get('description', ''),
            latitude       = item.get('latitude'),
            longitude      = item.get('longitude'),
            sequence       = idx + 1,
        )
        for idx, item in enumerate(items)
    ])

    messages.success(request, "Markers saved.")
    return redirect('tripapp:itineraryidea-list')

def user_shares_tribe_with(user, other_user):
    try:
        user_tribes    = set(user.userprofile.tribes.values_list('id', flat=True))
        creator_tribes = set(other_user.userprofile.tribes.values_list('id', flat=True))
        return bool(user_tribes & creator_tribes)
    except UserProfile.DoesNotExist:
        return False


@login_required
def edit_map_markers(request, idea_pk):
    idea      = get_object_or_404(ItineraryIdea, pk=idea_pk)
    drafts    = MapMarkerDraft.objects.filter(itinerary_idea=idea)
    day_locations       = DayLocation.objects.filter(day__itineraryidea=idea).select_related('day')
    overnight_locations = OvernightLocation.objects.filter(day__itineraryidea=idea).select_related('day')
    can_edit = False
    can_edit = user_shares_tribe_with(request.user, idea.created_by)
    notes  = idea.notes.select_related('author').all()


    return render(request, 'tripapp/map_markers_edit.html', {
        'idea':                idea,
        'drafts':              drafts,
        'can_edit':            can_edit,
        'day_locations':       day_locations,
        'overnight_locations': overnight_locations,
        'notes':               notes,
        'CARTO_API_KEY':       getattr(settings, 'CARTO_API_KEY', None)
    })


@login_required
def update_map_markers(request, idea_pk):
    if request.method != 'POST':
        return redirect('tripapp:itineraryidea-list')

    idea       = get_object_or_404(ItineraryIdea, pk=idea_pk, created_by=request.user)
    name       = request.POST.get('name', '').strip()
    items_json = request.POST.get('items_json', '[]')

    if not name:
        messages.error(request, "Please provide a name.")
        return redirect('tripapp:edit_map_markers', idea_pk=idea_pk)

    try:
        items = json.loads(items_json)
    except json.JSONDecodeError:
        messages.error(request, "Invalid data.")
        return redirect('tripapp:edit_map_markers', idea_pk=idea_pk)

    idea.name       = name
    idea.updated_by = request.user
    idea.save()

    # Split items by source
    draft_items     = [it for it in items if it.get('source') == 'draft']
    day_items       = [it for it in items if it.get('source') == 'day']
    overnight_items = [it for it in items if it.get('source') == 'overnight']

    # ── Drafts: vervang alles (zelfde als voorheen) ──────────────
    MapMarkerDraft.objects.filter(itinerary_idea=idea).delete()
    MapMarkerDraft.objects.bulk_create([
        MapMarkerDraft(
            itinerary_idea = idea,
            icon           = item.get('icon', 'pin'),
            description    = item.get('description', ''),
            latitude       = item.get('latitude'),
            longitude      = item.get('longitude'),
            sequence       = idx + 1,
        )
        for idx, item in enumerate(draft_items)
    ])

    # ── DayLocations: update individueel op PK ───────────────────
    for item in day_items:
        try:
            loc = DayLocation.objects.get(pk=int(item['source_id']), day__itineraryidea=idea)
        except (DayLocation.DoesNotExist, ValueError, KeyError):
            continue
        loc.description = item.get('description', '')
        loc.latitude    = item.get('latitude')
        loc.longitude   = item.get('longitude')
        loc.save()

    # ── OvernightLocations: update individueel op PK ─────────────
    for item in overnight_items:
        try:
            loc = OvernightLocation.objects.get(pk=int(item['source_id']), day__itinerary_idea=idea)
        except (OvernightLocation.DoesNotExist, ValueError, KeyError):
            continue
        loc.description = item.get('description', '')
        loc.latitude    = item.get('latitude')
        loc.longitude   = item.get('longitude')
        loc.save()

    messages.success(request, f"'{name}' updated.")
    return redirect('tripapp:itineraryidea-list')

@login_required
def assign_markers_view(request, idea_pk):
    idea   = get_object_or_404(ItineraryIdea, pk=idea_pk)
    days   = idea.itineraryidea_days.all()
    drafts = MapMarkerDraft.objects.filter(itinerary_idea=idea)
    can_edit = False
    if request.user.is_authenticated:
        try:
            user_tribes    = set(request.user.userprofile.tribes.values_list('id', flat=True))
            creator_tribes = set(idea.created_by.userprofile.tribes.values_list('id', flat=True))
            can_edit = bool(user_tribes & creator_tribes)
        except UserProfile.DoesNotExist:
            pass
    pin_assignments = {}
    bed_assignments = {}

    for loc in DayLocation.objects.filter(day__itineraryidea=idea).select_related('day'):
        draft = drafts.filter(latitude=loc.latitude, longitude=loc.longitude).first()
        if draft:
            pin_assignments[str(draft.pk)] = loc.day.pk

    for loc in OvernightLocation.objects.filter(day__itineraryidea=idea).select_related('day'):
        draft = drafts.filter(latitude=loc.latitude, longitude=loc.longitude).first()
        if draft:
            key = str(draft.pk)
            if key not in bed_assignments:
                bed_assignments[key] = []
            bed_assignments[key].append(loc.day.pk)

    return render(request, 'tripapp/assign_markers_to_days.html', {
        'idea':            idea,
        'days':            days,
        'drafts':          drafts,
        'can_edit':        can_edit,
        'pin_assignments': json.dumps(pin_assignments),
        'bed_assignments': json.dumps(bed_assignments),
        'CARTO_API_KEY':       getattr(settings, 'CARTO_API_KEY', None),
    })

@login_required
@require_POST
def assign_markers_to_days(request, idea_pk):
    idea = get_object_or_404(ItineraryIdea, pk=idea_pk, created_by=request.user)

    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    pin_mapping = payload.get('pin_mapping', {})  # {draftPk: dayPk}
    bed_mapping = payload.get('bed_mapping', {})  # {draftPk: [dayPk, ...]}

    # Pin markers → DayLocation
    for draft_pk, day_pk in pin_mapping.items():
        try:
            draft = MapMarkerDraft.objects.get(pk=draft_pk, itinerary_idea=idea)
            day   = ItineraryIdeaDay.objects.get(pk=day_pk, itineraryidea=idea)
            next_seq = DayLocation.objects.filter(day=day).count() + 1
            DayLocation.objects.create(
                day         = day,
                sequence    = next_seq,
                latitude    = draft.latitude,
                longitude   = draft.longitude,
                description = draft.description,
            )
            #draft.delete()
        except (MapMarkerDraft.DoesNotExist, ItineraryIdeaDay.DoesNotExist):
            continue

    # Bed markers → OvernightLocation
    for draft_pk, day_pks in bed_mapping.items():
        try:
            draft = MapMarkerDraft.objects.get(pk=draft_pk, itinerary_idea=idea)
            for day_pk in day_pks:
                day = ItineraryIdeaDay.objects.get(pk=day_pk, itineraryidea=idea)
                OvernightLocation.objects.create(
                    day         = day,
                    latitude    = draft.latitude,
                    longitude   = draft.longitude,
                    description = draft.description,
                )
            #draft.delete()
        except (MapMarkerDraft.DoesNotExist, ItineraryIdeaDay.DoesNotExist):
            continue

    return JsonResponse({'ok': True})

@login_required
@require_POST
def add_day_ajax(request, idea_pk):
    idea = get_object_or_404(ItineraryIdea, pk=idea_pk, created_by=request.user)
    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'ok': False, 'error': 'Invalid JSON'}, status=400)

    next_seq = idea.itineraryidea_days.count() + 1
    day = ItineraryIdeaDay.objects.create(
        itineraryidea       = idea,
        day_sequence        = next_seq,
        day_description     = payload.get('description') or None,
        day_possible_date   = payload.get('date') or None,
    )
    return JsonResponse({
        'ok':          True,
        'pk':          day.pk,
        'sequence':    day.day_sequence,
        'description': day.day_description or '',
    })


@login_required
@require_POST
def delete_day_ajax(request, idea_pk, day_pk):
    idea = get_object_or_404(ItineraryIdea, pk=idea_pk, created_by=request.user)
    day  = get_object_or_404(ItineraryIdeaDay, pk=day_pk, itineraryidea=idea)
    day.delete()
    return JsonResponse({'ok': True})


PALETTE = [
    '#534AB7','#0F6E56','#993C1D','#185FA5','#854F0B',
    '#72243E','#3B6D11','#5F5E5A','#A32D2D','#0C447C'
]

from .forms import CreateTripFromItineraryForm

@login_required
def itineraryidea_detail(request, pk):
    idea   = get_object_or_404(ItineraryIdea, pk=pk, created_by=request.user)
    days   = list(idea.itineraryidea_days.prefetch_related('day_locations', 'overnightlocations').all())
    drafts = MapMarkerDraft.objects.filter(itinerary_idea=idea)
    notes  = idea.notes.select_related('author').all()
    can_edit = user_shares_tribe_with(request.user, idea.created_by)


    for i, day in enumerate(days):
        day.color = PALETTE[i % len(PALETTE)]

    assigned_pks = set()
    for day in days:
        for loc in day.day_locations.all():
            match = drafts.filter(latitude=loc.latitude, longitude=loc.longitude).first()
            if match:
                assigned_pks.add(match.pk)
        for overnight in day.overnightlocations.all():
            match = drafts.filter(latitude=overnight.latitude, longitude=overnight.longitude).first()
            if match:
                assigned_pks.add(match.pk)

    unassigned_drafts = [d for d in drafts if d.pk not in assigned_pks]

    total_pins      = sum(day.day_locations.count() for day in days)
    total_overnights = sum(day.overnightlocations.count() for day in days)

    form = CreateTripFromItineraryForm(user=request.user)

    return render(request, 'tripapp/itineraryidea_detail.html', {
        'idea':              idea,
        'days':              days,
        'drafts':            drafts,
        'unassigned_drafts': unassigned_drafts,
        'unassigned_count':  len(unassigned_drafts),
        'total_pins':        total_pins,
        'total_overnights':  total_overnights,
        'total_days':        len(days),
        'has_days':          len(days) > 0,
        'form': form,
        'notes':notes,
        'can_edit':can_edit,
    })


def address_search(request):
    query = request.GET.get('q', '')
    if len(query) < 3:
        return JsonResponse([], safe=False)

    try:
        response = requests.get(
            settings.NOMINATIM_API_URL,
            params={
                'format': 'json',
                'q': query,
            },
            headers={
                'User-Agent': settings.NOMINATIM_USER_AGENT,
            },
            timeout=5
        )
        #print(f"Nominatim status: {response.status_code}")
        #print(f"Nominatim response: {response.text[:200]}")

        data = response.json()
        return JsonResponse(data, safe=False)

    except requests.exceptions.JSONDecodeError:
        print(f"Nominatim gaf geen JSON terug: {response.text[:200]}")
        return JsonResponse([], safe=False)
    except Exception as e:
        print(f"Address search error: {e}")
        return JsonResponse([], safe=False)


@login_required
def copy_itinerary_idea(request, idea_pk):
    if request.method != 'POST':
        return redirect('tripapp:edit_map_markers', idea_pk=idea_pk)

    original = get_object_or_404(ItineraryIdea, pk=idea_pk)

    new_idea = ItineraryIdea.objects.create(
        name=f"{original.name} (copy)",
        created_by=request.user,
        updated_by=request.user,
    )

    for day in original.itineraryidea_days.all():
        new_day = ItineraryIdeaDay.objects.create(
            itineraryidea=new_idea,
            day_sequence=day.day_sequence,
            day_description=day.day_description,
            day_possible_date=day.day_possible_date,
        )
        for loc in day.day_locations.all():
            DayLocation.objects.create(
                day=new_day,
                sequence=loc.sequence,
                latitude=loc.latitude,
                longitude=loc.longitude,
                radius=loc.radius,
                description=loc.description,
            )
        for loc in day.overnightlocations.all():
            OvernightLocation.objects.create(
                day=new_day,
                latitude=loc.latitude,
                longitude=loc.longitude,
                radius=loc.radius,
                description=loc.description,
            )

    for draft in original.marker_drafts.all():
        MapMarkerDraft.objects.create(
            itinerary_idea=new_idea,
            icon=draft.icon,
            description=draft.description,
            latitude=draft.latitude,
            longitude=draft.longitude,
            sequence=draft.sequence,
        )

    return redirect('tripapp:edit_map_markers', idea_pk=new_idea.pk)


@login_required
def ollama_job_list(request):
    seven_days_ago = timezone.now() - timedelta(days=7)
    ollamajobs = OllamaJob.objects.filter(
        created_at__gte=seven_days_ago
    ).order_by('-created_at')
    if not ollamajobs.exists():
        ollamajobs = OllamaJob.objects.all().order_by('-created_at')[:10]

    return render(request, 'tripapp/ollama_job_list.html', {
        'ollamajobs': ollamajobs,
        })

@login_required
def ollama_job_detail(request,pk):
    ollamajob   = get_object_or_404(OllamaJob, pk=pk)

    return render(request, 'tripapp/ollama_job_detail.html', {
        'ollamajob': ollamajob,
        })

@is_in_tribe
def set_day_vibe(request, dayprogram_id):
    dayprogram = get_object_or_404(DayProgram, id=dayprogram_id)
    tripper    = get_object_or_404(Tripper, user=request.user)

    if request.method == 'POST':
        data = json.loads(request.body)
        vibe = data.get('vibe', '').strip()
        note = data.get('note', '').strip()

        if not vibe:
            return JsonResponse({'error': 'Vibe can not be empty'}, status=400)

        obj, _ = DayVibe.objects.update_or_create(
            dayprogram=dayprogram,
            tripper=tripper,
            defaults={'vibe': vibe, 'note': note},
        )
        return JsonResponse({
            'ok':      True,
            'vibe':    obj.vibe,
            'note':    obj.note,
            'tripper': tripper.name,
        })

    return JsonResponse({'error': 'POST only'}, status=405)


@login_required
def add_itinerary_note(request, pk):
    idea = get_object_or_404(ItineraryIdea, pk=pk)

    if not user_shares_tribe_with(request.user, idea.created_by):
        return JsonResponse({'error': 'Not allowed'}, status=403)

    if request.method == 'POST':
        data = json.loads(request.body)
        text = data.get('text', '').strip()
        if not text:
            return JsonResponse({'error': 'Text required'}, status=400)

        note = ItineraryNote.objects.create(
            itinerary=idea,
            text=text,
            author=request.user,
        )
        return JsonResponse({
            'id':         note.id,
            'text':       note.text,
            'author':     note.author.username,
            'created_at': note.created_at.strftime('%d %b, %H:%M'),
        })

    return JsonResponse({'error': 'POST only'}, status=405)


@login_required
def delete_itinerary_note(request, note_pk):
    note = get_object_or_404(ItineraryNote, pk=note_pk)

    if request.user != note.author and not user_shares_tribe_with(request.user, note.itinerary.created_by):
        return JsonResponse({'error': 'Not allowed'}, status=403)

    if request.method == 'POST':
        note.delete()
        return JsonResponse({'deleted': True})

    return JsonResponse({'error': 'POST only'}, status=405)

@login_required
def itinerary_notes_list(request, pk):
    idea  = get_object_or_404(ItineraryIdea, pk=pk)
    notes = idea.notes.select_related('author').all()
    return JsonResponse({
        'notes': [
            {
                'id':         n.id,
                'text':       n.text,
                'author':     n.author.username if n.author else '?',
                'created_at': n.created_at.strftime('%d %b, %H:%M'),
                'can_delete': request.user == n.author,
            }
            for n in notes
        ]
    })

@is_in_tribe
def create_poll(request, trip_id, dayprogram_id=None):
    trip = get_object_or_404(Trip, id=trip_id)
    dayprogram = get_object_or_404(DayProgram, id=dayprogram_id) if dayprogram_id else None

    if request.method == 'POST':
        data     = json.loads(request.body)
        question = data.get('question', '').strip()
        options  = [o.strip() for o in data.get('options', []) if o.strip()]

        if not question or len(options) < 2:
            return JsonResponse({'error': 'Need a question and at least 2 options'}, status=400)

        poll = Poll.objects.create(
            trip=trip,
            dayprogram=dayprogram,
            question=question,
            created_by=request.user,
        )
        for text in options:
            PollOption.objects.create(poll=poll, text=text)

        return JsonResponse({'id': poll.id, 'question': poll.question})

    return JsonResponse({'error': 'POST only'}, status=405)


@is_in_tribe
def vote_poll(request, poll_id):
    poll    = get_object_or_404(Poll, id=poll_id)
    tripper = get_object_or_404(Tripper, user=request.user)

    if not poll.is_open:
        return JsonResponse({'error': 'Poll is closed'}, status=400)

    if request.method == 'POST':
        data       = json.loads(request.body)
        option_ids = data.get('option_ids', [])

        PollVote.objects.filter(option__poll=poll, tripper=tripper).delete()

        for option_id in option_ids:
            option = get_object_or_404(PollOption, id=option_id, poll=poll)
            PollVote.objects.create(option=option, tripper=tripper)

        return JsonResponse(poll_results(poll, tripper))

    return JsonResponse({'error': 'POST only'}, status=405)


@is_in_tribe
def close_poll(request, poll_id):
    poll = get_object_or_404(Poll, id=poll_id)
    if request.user != poll.created_by:
        return JsonResponse({'error': 'Not allowed'}, status=403)
    poll.is_open = False
    poll.save(update_fields=['is_open'])
    return JsonResponse({'ok': True})


def poll_results(poll, tripper):
    total_voters = PollVote.objects.filter(
        option__poll=poll
    ).values('tripper').distinct().count()

    options = []
    my_votes = set(
        PollVote.objects.filter(option__poll=poll, tripper=tripper)
        .values_list('option_id', flat=True)
    )
    for option in poll.options.all():
        voters = list(option.votes.select_related('tripper').values_list('tripper__name', flat=True))
        options.append({
            'id':       option.id,
            'text':     option.text,
            'count':    len(voters),
            'voters':   voters,
            'voted':    option.id in my_votes,
        })
    return {
        'poll_id':      poll.id,
        'question':     poll.question,
        'is_open':      poll.is_open,
        'total_voters': total_voters,
        'options':      options,
        'is_creator':   poll.created_by_id is not None,
    }


@is_in_tribe
def get_poll(request, poll_id):
    poll    = get_object_or_404(Poll, id=poll_id)
    tripper = get_object_or_404(Tripper, user=request.user)
    return JsonResponse(poll_results(poll, tripper))


@login_required
def move_day_location(request, location_id):
    location = get_object_or_404(DayLocation, id=location_id)

    if not user_shares_tribe_with(request.user, location.day.itineraryidea.created_by):
        return JsonResponse({'error': 'Not allowed'}, status=403)

    if request.method == 'POST':
        data   = json.loads(request.body)
        day_pk = data.get('day_pk')
        day    = get_object_or_404(ItineraryIdeaDay, pk=day_pk,
                                   itineraryidea=location.day.itineraryidea)
        location.day = day
        location.save(update_fields=['day'])
        return JsonResponse({'ok': True})

    return JsonResponse({'error': 'POST only'}, status=405)

@is_in_tribe
def create_thing_to_do(request, trip_id, dayprogram_id=None):
    trip = get_object_or_404(Trip, id=trip_id)
    user_is_tripper = Tripper.objects.filter(name=request.user, trips=trip).exists()

    if not user_is_tripper:
        return redirect("tripapp:permission_denied")

    dayprogram = None
    if dayprogram_id:
        dayprogram = get_object_or_404(DayProgram, id=dayprogram_id, trip=trip)

    if request.method == 'POST':
        form = ThingToDoForm(request.POST, trip=trip, dayprogram=dayprogram)
        if form.is_valid():
            thing = form.save(commit=False)
            thing.trip = trip

            if form.cleaned_data.get('assign_to_this_day') and dayprogram:
                thing.assigned_date = dayprogram.tripdate

            thing.save()

            if thing.assigned_date and thing.has_coordinates:
                point = Point.objects.create(
                    name=thing.short_description,
                    latitude=thing.latitude,
                    longitude=thing.longitude,
                    trip=trip,
                    marker_type='default',
                )
                thing.point = point
                thing.save(update_fields=['point'])
                point.dayprograms.add(dayprogram)

            if dayprogram:
                return redirect("tripapp:dayprogram_detail", dayprogram_id=dayprogram.id)
            return redirect("tripapp:trip_detail", slug=trip.slug)
    else:
        initial = {}
        if dayprogram:
            initial['assign_to_this_day'] = True
            if dayprogram.overnight_location:
                initial['overnight_location'] = dayprogram.overnight_location
        form = ThingToDoForm(trip=trip, dayprogram=dayprogram, initial=initial)

    return render(request, 'tripapp/create_thing_to_do.html', {
        'trip': trip,
        'dayprogram': dayprogram,
        'form': form,
    })

@is_in_tribe
def assign_thing_to_do(request, thing_id, dayprogram_id):
    thing      = get_object_or_404(ThingToDo, id=thing_id)
    dayprogram = get_object_or_404(DayProgram, id=dayprogram_id, trip=thing.trip)

    if request.method == 'POST':
        thing.assigned_date = dayprogram.tripdate
        thing.save(update_fields=['assigned_date'])

        # create Point in case of coordinates
        if thing.has_coordinates and not thing.point:
            point = Point.objects.create(
                name=thing.short_description,
                latitude=thing.latitude,
                longitude=thing.longitude,
                trip=thing.trip,
                marker_type='default',
            )
            thing.point = point
            thing.save(update_fields=['point'])

        if thing.point:
            thing.point.dayprograms.add(dayprogram)

        return JsonResponse({'ok': True})

    return JsonResponse({'error': 'POST only'}, status=405)


@is_in_tribe
def unassign_thing_to_do(request, thing_id):
    thing = get_object_or_404(ThingToDo, id=thing_id)

    if request.method == 'POST':
        # Point delete
        if thing.point:
            thing.point.delete()
            thing.point = None

        thing.assigned_date = None
        thing.save(update_fields=['assigned_date', 'point'])

        return JsonResponse({'ok': True})

    return JsonResponse({'error': 'POST only'}, status=405)

from crispy_forms.utils import render_crispy_form

@is_in_tribe
def thing_to_do_list(request, trip_id):
    trip = get_object_or_404(Trip, id=trip_id)
    user_is_tripper = Tripper.objects.filter(name=request.user, trips=trip).exists()
    if not user_is_tripper:
        return redirect("tripapp:permission_denied")

    things = ThingToDo.objects.filter(trip=trip).order_by('assigned_date', 'short_description')

    return render(request, 'tripapp/thing_to_do_list.html', {
        'trip': trip,
        'things': things,
    })


@login_required
def edit_thing_to_do(request, thing_id):
    thing = get_object_or_404(ThingToDo, id=thing_id)
    trip  = thing.trip
    user_is_tripper = Tripper.objects.filter(name=request.user, trips=trip).exists()
    if not user_is_tripper:
        return JsonResponse({'error': 'Not allowed'}, status=403)

    if request.method == 'POST':
        form = ThingToDoForm(request.POST, instance=thing, trip=trip)
        if form.is_valid():
            form.save()
            return JsonResponse({'ok': True})
        return JsonResponse({'error': 'Invalid form', 'errors': form.errors}, status=400)

    form = ThingToDoForm(instance=thing, trip=trip)
    html = render_crispy_form(form)
    return JsonResponse({'html': html})


@login_required
def delete_thing_to_do(request, thing_id):
    thing = get_object_or_404(ThingToDo, id=thing_id)
    trip  = thing.trip
    user_is_tripper = Tripper.objects.filter(name=request.user, trips=trip).exists()
    if not user_is_tripper:
        return JsonResponse({'error': 'Not allowed'}, status=403)

    if request.method == 'POST':
        if thing.point:
            thing.point.delete()
        thing.delete()
        return JsonResponse({'ok': True})

    return JsonResponse({'error': 'POST only'}, status=405)

@is_in_tribe
def add_flight(request, dayprogram_id):
    if not getattr(settings, 'AIRLABS_API_KEY', None):
        return redirect('tripapp:dayprogram_detail', dayprogram_id=dayprogram_id)

    dayprogram = get_object_or_404(DayProgram, pk=dayprogram_id)

    if request.method == 'POST':
        form = ScheduledItemFlightForm(request.POST)
        if form.is_valid():
            scheduled_item = form.save(commit=False)
            scheduled_item.dayprogram = dayprogram
            scheduled_item.category = 'Transportation'
            scheduled_item.transportation_type = 'Airplane'
            scheduled_item.save()
            messages.success(request, "Flight added.")
            return redirect('tripapp:dayprogram_detail', dayprogram.id)
    else:
        form = ScheduledItemFlightForm()

    return render(request, 'tripapp/add_flight.html', {
        'dayprogram': dayprogram,
        'form': form,
    })

from datetime import datetime

def _parse_airlabs_time(value):
    """'2026-08-21 14:30' -> time(14, 30), or None."""
    if not value:
        return None
    try:
        return datetime.strptime(value, '%Y-%m-%d %H:%M').time()
    except ValueError:
        return None

def _lookup_flight(flight_iata):
    resp = requests.get(
        settings.AIRLABS_API_URL,
        params={'flight_iata': flight_iata, 'api_key': settings.AIRLABS_API_KEY},
        timeout=8,
    )
    resp.raise_for_status()
    data = resp.json()

    if 'error' in data:
        return None, JsonResponse({'error': data['error'].get('message', 'Flight not found.')}, status=404)

    flight = data.get('response')
    if not flight:
        return None, JsonResponse({'error': 'Flight not found.'}, status=404)

    return flight, None


@require_GET
def flight_lookup(request):
    flight_iata = request.GET.get('flight_iata', '').strip().upper()
    if not flight_iata:
        return JsonResponse({'error': 'No flightnumber entered.'}, status=400)

    try:
        flight, error_response = _lookup_flight(flight_iata)
    except requests.RequestException:
        return JsonResponse({'error': 'Flightnr API not reachable.'}, status=502)

    if error_response:
        return error_response

    result = {
        'flight_iata': flight.get('flight_iata'),
        'dep_iata': flight.get('dep_iata'),
        'dep_time': flight.get('dep_time'),
        'dep_terminal': flight.get('dep_terminal'),
        'dep_gate': flight.get('dep_gate'),
        'arr_iata': flight.get('arr_iata'),
        'arr_time': flight.get('arr_time'),
        'arr_terminal': flight.get('arr_terminal'),
        'arr_gate': flight.get('arr_gate'),
        'status': flight.get('status'),
        'dep_name': flight.get('dep_name'),
        'dep_city': flight.get('dep_city'),
        'dep_country': flight.get('dep_country'),
        'arr_name': flight.get('arr_name'),
        'arr_city': flight.get('arr_city'),
        'arr_country': flight.get('arr_country'),
        'airline_name': flight.get('airline_name'),
    }
    result.update(flight_timezones(flight))
    return JsonResponse(result)

@require_POST
def refresh_flight_status(request, scheduled_item_id):
    item = get_object_or_404(ScheduledItem, pk=scheduled_item_id)

    if item.category != 'Transportation' or item.transportation_type != 'Airplane' or not item.description:
        return JsonResponse({'error': 'Not a flight item.'}, status=400)

    flight_iata = item.description.strip().upper()

    try:
        flight, error_response = _lookup_flight(flight_iata)
    except requests.RequestException:
        return JsonResponse({'error': 'Flightnr API not reachable.'}, status=502)

    if error_response:
        return error_response

    flight_status = flight.get('status')
    flight_estimated_arrival = flight.get('arr_estimated')
    flight_estimated_departure = flight.get('dep_estimated')
    flight_arrival_delayed = flight.get('arr_delayed')
    flight_departure_delayed = flight.get('dep_delayed')


    changed_times = False

    new_dep_time = _parse_airlabs_time(flight.get('dep_time'))
    if new_dep_time and new_dep_time != item.start_time:
        item.start_time = new_dep_time
        changed_times = True

    new_arr_time = _parse_airlabs_time(flight.get('arr_time'))
    if new_arr_time and new_arr_time != item.end_time:
        item.end_time = new_arr_time
        changed_times = True

    dep_gate = flight.get('dep_gate')
    if dep_gate:
        base_dep = item.start_address.split(' — gate ')[0] if item.start_address else (flight.get('dep_name') or '')
        new_start_address = f"{base_dep} — gate {dep_gate}" if base_dep else f"gate {dep_gate}"
        if new_start_address != item.start_address:
            item.start_address = new_start_address
            changed_times = True

    arr_gate = flight.get('arr_gate')
    if arr_gate:
        base_arr = item.end_address.split(' — gate ')[0] if item.end_address else (flight.get('arr_name') or '')
        new_end_address = f"{base_arr} — gate {arr_gate}" if base_arr else f"gate {arr_gate}"
        if new_end_address != item.end_address:
            item.end_address = new_end_address
            changed_times = True

    item.save()

    return JsonResponse({
        'flight_status': flight_status,
        'flight_arrival_estimated': flight_estimated_arrival,
        'flight_departure_estimated': flight_estimated_departure,
        'flight_arrival_delayed': flight_arrival_delayed,
        'flight_departure_delayed': flight_departure_delayed,
        'changed': changed_times,
        'start_time': item.start_time.strftime('%H:%M') if item.start_time else None,
        'end_time': item.end_time.strftime('%H:%M') if item.end_time else None,
        'start_address': item.start_address,
        'end_address': item.end_address,
    })
from .forms import UserProfilePreferencesForm


@login_required
def update_preferences(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if request.method == 'POST':
        form = UserProfilePreferencesForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Preferences updated.")
            return redirect('tripapp:update_preferences')
    else:
        form = UserProfilePreferencesForm(instance=profile)

    return render(request, 'tripapp/update_preferences.html', {'form': form})

@is_in_tribe
def add_comment(request, logentry_id):
    logentry = get_object_or_404(LogEntry, pk=logentry_id)

    if request.method == "POST":
        text = request.POST.get("text", "").strip()
        if text:
            Comment.objects.create(
                logentry=logentry,
                user=request.user,
                text=text,
            )
        return redirect(request.META.get("HTTP_REFERER", "tripapp:home"))

    return redirect("tripapp:home")


def calendar_feed(request, token, slug=None):
    feed = get_object_or_404(CalendarFeedToken.objects.select_related("user"), token=token)
    if not feed.user.is_active:
        return HttpResponse(status=404)

    trips = Trip.objects.filter(trippers__user=feed.user)
    if slug:
        trips = trips.filter(slug=slug)

    items = (
        ScheduledItem.objects.filter(dayprogram__trip__in=trips)
        .select_related("dayprogram", "dayprogram__trip")
        .prefetch_related("links")
        .order_by("dayprogram__tripdate", "start_time")
    )
    name = trips.first().name if slug and trips.exists() else "Trippanion"
    body = build_calendar(items, host=request.get_host(), name=name)

    response = HttpResponse(body, content_type="text/calendar; charset=utf-8")
    response["Cache-Control"] = "private, max-age=300"
    return response

def active_and_upcoming_trips(user):
    today = timezone.localdate()
    return (
        Trip.objects.filter(trippers__user=user)
        .filter(
            Q(date_to__gte=today)
            | Q(date_to__isnull=True, date_from__gte=today)
            | Q(date_to__isnull=True, date_from__isnull=True)
        )
        .distinct()
        .order_by(F("date_from").asc(nulls_last=True), "name")
    )
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST


def calendar_context(request):
    feed = CalendarFeedToken.for_user(request.user)

    def absolute(name, *args):
        return request.build_absolute_uri(reverse(name, args=args))

    def webcal(url):
        return url.replace("https://", "webcal://").replace("http://", "webcal://")

    all_url = absolute("tripapp:calendar_feed", feed.token)
    trips = [
        {
            "name": t.name,
            "https_url": (u := absolute("tripapp:calendar_feed_trip", feed.token, t.slug)),
            "webcal_url": webcal(u),
        }
        for t in active_and_upcoming_trips(request.user)
    ]
    return {"https_url": all_url, "webcal_url": webcal(all_url), "calendar_trips": trips}


@login_required
@require_POST
def calendar_reset(request):
    CalendarFeedToken.for_user(request.user, reset=True)
    next_url = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = "/"
    return redirect(next_url)
