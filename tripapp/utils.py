import requests
import os
from django.conf import settings
from django.core.files.base import ContentFile
import logging
from rdp import rdp
import gpxpy

import datetime
from datetime import timedelta
import time
from django.utils import timezone

from django.utils.text import slugify
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut

from tripapp.models import Trip, DayProgram, Point, Tripper, Location, TripDocument
from django.db import models

from requests.exceptions import RequestException
from django.core.cache import cache
from urllib.parse import urlencode, quote


from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import airportsdata

_FMT = "%Y-%m-%d %H:%M"
_AIRPORTS = airportsdata.load("IATA")     # dict: IATA-code -> {..., "tz": "Asia/Kuala_Lumpur"}


from timezonefinder import TimezoneFinder

_TZFINDER = TimezoneFinder()

geolocator = Nominatim(user_agent="Trippanion")

logger = logging.getLogger(__name__)


def get_random_unsplash_image(category):

    cached_url = cache.get(settings.UNSPLASH_CACHE_KEY)
    if cached_url:
        return cached_url

    url = settings.UNSPLASH_API_URL
    params = {
        'client_id': settings.UNSPLASH_ACCESS_KEY,
        'query': category,
        'orientation': 'landscape',
    }

    try:
        response = requests.get(url, params=params, timeout=5)
        response.raise_for_status()
        data = response.json()
        photo_url = data.get("urls", {}).get("regular")
        if photo_url:
            cache.set(settings.UNSPLASH_CACHE_KEY, photo_url, settings.UNSPLASH_CACHE_TIMEOUT)
            return photo_url
    except RequestException:
        pass

    return "/static/default_roadtrip.jpg"


def simplify_locations(locations, epsilon=0.0005):
    coords = [(loc.latitude, loc.longitude) for loc in locations]
    return rdp(coords, epsilon=epsilon)


def dayprogram_has_new_mapdata(dayprogram, since=None):
    if since is None:
        since = timezone.now() - timedelta(days=1)

    if dayprogram.points.filter(updated_at__gt=since).exists():
        return True

    if Location.objects.filter(
        timestamp__date=dayprogram.tripdate,
        created_at__gt=since,
    ).exists():
        return True

    if dayprogram.routes.filter(updated_at__gt=since).exists():
        return True

    return False



def generate_static_map(dayprogram, since=None):
    #cant get strokeDasharray to work

    if since is None:
        since = timezone.now() - timedelta(days=1)

    if not dayprogram_has_new_mapdata(dayprogram, since):
        logger.info("No new data since last run (%s), skipping map generation.", since)
        return

    staticmaps_url = settings.STATICMAPS_URL
    staticmaps_api_key = settings.STATICMAPS_API_KEY

    if not staticmaps_url:
        logger.info("No staticmaps url configured.")
        return

    markers = []
    marker_values = []
    polyline_values = []

    if dayprogram.points.exists():
        logger.info("Processing points for markers.")
        for point in dayprogram.points.all():
            markers.append(f"{point.latitude},{point.longitude}")

    marker_values = f"width:20|height:20|{'|'.join(markers)}" if markers else None

    tripdate = dayprogram.tripdate
    logger.info("Processing dayprogram for date: %s", tripdate)

    locations = list(
        Location.objects.filter(timestamp__date=tripdate).values_list("latitude", "longitude").order_by("timestamp")
    )
    if locations:
        logger.info("Found %d locations for polyline.", len(locations))

        if len(locations) > 150:
            simplified = rdp(locations, epsilon=0.0005)
            if len(simplified) > 400:
                step = len(simplified) // 400
                simplified = simplified[::step]
                simplified = rdp(simplified, epsilon=0.1)

            logger.info("Reduced from %d to %d points using RDP.", len(locations), len(simplified))
        else:
            simplified = locations


        polyline_str = "|".join([f"{lat},{lon}" for lat, lon in simplified])
        polyline_values.append(f"weight:1|color:blue|{polyline_str}")

    for route in dayprogram.routes.all():
        if route.gpx_file:
            with route.gpx_file.open("r") as f:
                gpx = gpxpy.parse(f)
                gpx_points = []
                for track in gpx.tracks:
                    for segment in track.segments:
                        for point in segment.points:
                            gpx_points.append([point.latitude, point.longitude])

                if gpx_points:

                    if len(gpx_points) > 150:
                        simplified = rdp(gpx_points, epsilon=0.0005)
                        if len(simplified) > 400:
                            step = len(simplified) // 400
                            simplified = simplified[::step]
                            simplified = rdp(simplified, epsilon=0.1)
                    else:
                        simplified = gpx_points

                    polyline_str = "|".join(f"{lat},{lon}" for lat, lon in simplified)
                    polyline_values.append(f"weight:1|color:red|{polyline_str}")

    params = [("polyline", v) for v in polyline_values]
    if marker_values:
        params.append(("markers", marker_values))
    if staticmaps_api_key:
        params.append(("api_key", staticmaps_api_key))
    params.append(("basemap","otm"))

    request_url = f"{staticmaps_url}?{urlencode(params)}"

    response = requests.get(request_url, timeout=30)
    if response.status_code == 200:
        filename = f"map_dayprogram_{dayprogram.id}.png"
        if dayprogram.map_image:
            old_path = dayprogram.map_image.path
            old_name = dayprogram.map_image.name
            logger.info("Deleting old map image: %s (exists: %s)", old_path, os.path.exists(old_path))
            dayprogram.map_image.delete(save=False)
            logger.info("After delete, still exists: %s", os.path.exists(old_path))
        else:
            logger.info("map_image is falsy, skipping delete — huidige waarde: %r", dayprogram.map_image)
        dayprogram.map_image.save(filename, ContentFile(response.content), save=True)
    else:
        logger.warning("Static map request failed with status %d", response.status_code)


def generate_static_map_post(dayprogram, since=None):

    if since is None:
        since = timezone.now() - timedelta(days=2)

    if not dayprogram_has_new_mapdata(dayprogram, since):
        logger.info("[POST] No new data since last run (%s), skipping map generation.", since)
        return

    staticmaps_url = settings.STATICMAPS_URL
    staticmaps_api_key = settings.STATICMAPS_API_KEY

    if not staticmaps_url:
        logger.info("[POST] No staticmaps url configured.")
        return

    markers = []
    marker_values = None
    polyline_values = []

    if dayprogram.points.exists():
        logger.info("[POST] Processing points for markers.")
        for point in dayprogram.points.all():
            markers.append(f"{point.latitude},{point.longitude}")

    if markers:
        marker_values = f"width:20|height:20|{'|'.join(markers)}"

    tripdate = dayprogram.tripdate
    logger.info("[POST] Processing dayprogram for date: %s", tripdate)

    locations = list(
        Location.objects.filter(timestamp__date=tripdate).values_list("latitude", "longitude").order_by("timestamp")
    )
    if locations:
        logger.info("[POST] Found %d locations for polyline.", len(locations))
        if len(locations) > 1000:
            simplified = rdp(locations, epsilon=0.0005)
            if len(simplified) > 400:
                step = len(simplified) // 400
                simplified = simplified[::step]
                simplified = rdp(simplified, epsilon=0.1)

            logger.info("Reduced from %d to %d points using RDP.", len(locations), len(simplified))
        else:
            simplified = locations

        polyline_str = "|".join([f"{lat},{lon}" for lat, lon in simplified])
        polyline_values.append(f"weight:4|color:blue|{polyline_str}")

    for route in dayprogram.routes.all():
        if route.gpx_file:
            with route.gpx_file.open("r") as f:
                gpx = gpxpy.parse(f)
                gpx_points = []
                for track in gpx.tracks:
                    for segment in track.segments:
                        for point in segment.points:
                            gpx_points.append([point.latitude, point.longitude])

                if gpx_points:
                    if len(gpx_points) > 1000:
                        simplified = rdp(gpx_points, epsilon=0.0005)
                        if len(simplified) > 400:
                            step = len(simplified) // 400
                            simplified = simplified[::step]
                            simplified = rdp(simplified, epsilon=0.1)
                    else:
                        simplified = gpx_points

                    polyline_str = "|".join(f"{lat},{lon}" for lat, lon in simplified)
                    polyline_values.append(f"weight:4|color:red|{polyline_str}")

    payload = {
        "basemap": "otm",
    }
    if polyline_values:
        payload["polyline"] = polyline_values
    if marker_values:
        payload["markers"] = [marker_values]

    headers = {"Content-Type": "application/json"}
    if staticmaps_api_key:
        headers["api_key"] = staticmaps_api_key

    logger.info("[POST] StaticMap payload keys: %s", list(payload.keys()))

    response = requests.post(staticmaps_url, headers=headers, json=payload, timeout=30)
    if response.status_code == 200:
        filename = f"map_dayprogram_{dayprogram.id}.png"
        if dayprogram.map_image:
            old_path = dayprogram.map_image.path
            old_name = dayprogram.map_image.name
            logger.info("[POST] Deleting old map image: %s (exists: %s)", old_path, os.path.exists(old_path))
            dayprogram.map_image.delete(save=False)
            logger.info("[POST] After delete, still exists: %s", os.path.exists(old_path))
        else:
            logger.info("[POST] map_image is falsy, skipping delete — huidige waarde: %r", dayprogram.map_image)
        dayprogram.map_image.save(filename, ContentFile(response.content), save=True)
        logger.info("[POST] Static map request succeeded")
    else:
        logger.warning("[POST] Static map request failed with status %d", response.status_code)
        logger.warning("[POST] Response body: %s", response.text[:2000])

def generate_static_map_for_trip(trip):
    staticmaps_url = settings.STATICMAPS_URL
    staticmaps_api_key = settings.STATICMAPS_API_KEY

    if not staticmaps_url:
        logger.info("Staticmaps not configured.")
        return None

    map_dir = os.path.join(settings.MEDIA_ROOT, "trip_maps")
    os.makedirs(map_dir, exist_ok=True)

    markers = []
    dayprograms = trip.dayprograms.all().order_by('dayprogramnumber')
    for dp in dayprograms:
        for point in dp.points.all():
            markers.append(f"{point.latitude},{point.longitude}")

    params = {
        "width": 1000,
        "height": 700,
        "format": "png",
    }

    query_parts = []
    if markers:
        query_parts.append(f"markers=width:20|height:20|{'|'.join(markers)}")

    base_url = f"{staticmaps_url}?{'&'.join(query_parts)}"
    logger.info(f"StaticTripMap query_parts: {query_parts}")

    if staticmaps_api_key:
        request_url = f"{base_url}&api_key={staticmaps_api_key}&basemap=otm"
    else:
        request_url = base_url

    response = requests.get(request_url, timeout=30)
    if response.status_code != 200:
        logger.warning(f"Staticmap request failed with status {response.status_code}")
        return None

    filename = f"{trip.slug}.png"
    filepath = os.path.join(map_dir, filename)
    with open(filepath, "wb") as f:
        f.write(response.content)

    return filepath

def get_unique_slug(model, name_field, slug_field='slug'):
    slug = slugify(name_field)
    unique_slug = slug
    num = 1
    while model.objects.filter(slug=unique_slug).exists():
        unique_slug = f"{slug}-{num}"
        num += 1
    return unique_slug

def create_trip_from_itinerary(itinerary, tribe, start_date, user,
                                excluded_pins=None, excluded_beds=None):
    excluded_pins = set(int(pk) for pk in (excluded_pins or []))
    excluded_beds = set(int(pk) for pk in (excluded_beds or []))

    all_locations = []
    for day in itinerary.itineraryidea_days.all():
        for loc in day.day_locations.all():
            if loc.pk not in excluded_pins:
                all_locations.append((loc.latitude, loc.longitude))
        overnight = day.overnightlocations.first()
        if overnight and overnight.pk not in excluded_beds:
            all_locations.append((overnight.latitude, overnight.longitude))

    countries = set()
    for lat, lon in all_locations:
        try:
            location = geolocator.reverse((lat, lon), exactly_one=True, language="en")
            if location and "country_code" in location.raw["address"]:
                countries.add(location.raw["address"]["country_code"].upper())
        except Exception as e:
            logger.warning("Error when geocoding")

    country_codes = ",".join(sorted(countries))

    max_day = itinerary.itineraryidea_days.all().aggregate(models.Max("day_sequence"))["day_sequence__max"] or 1
    date_to = start_date + timedelta(days=max_day - 1)

    timezone_name = ""
    if all_locations:
        timezone_name = timezone_for_coords(*all_locations[0]) or ""


    trip = Trip.objects.create(
        tribe=tribe,
        name=itinerary.name,
        description=itinerary.name,
        slug=get_unique_slug(Trip, itinerary.name),
        date_from=start_date,
        date_to=date_to,
        country_codes=country_codes,
        timezone_name=timezone_name,
      )

    tripper, created = Tripper.objects.get_or_create(user=user, defaults={'name': user.username})
    tripper.trips.add(trip)
    tripper.is_trip_admin = True
    tripper.save()

    for day in itinerary.itineraryidea_days.all().order_by("day_sequence"):
        tripdate = start_date + timedelta(days=day.day_sequence - 1)
        overnight = day.overnightlocations.first()
        overnight_excluded = overnight and overnight.pk in excluded_beds

        dayprogram = DayProgram.objects.create(
            trip=trip,
            description=day.day_description or f"Day {day.day_sequence}",
            tripdate=tripdate,
            dayprogramnumber=day.day_sequence,
            overnight_location=overnight.description if overnight and not overnight_excluded else None,
        )

        for loc in day.day_locations.all().order_by("sequence"):
            if loc.pk in excluded_pins:
                continue
            point = Point.objects.create(
                name=loc.description or f"Point {loc.sequence}",
                latitude=loc.latitude,
                longitude=loc.longitude,
                trip=trip,
            )
            point.dayprograms.add(dayprogram)

        if overnight and not overnight_excluded:
            point = Point.objects.create(
                name=overnight.description or "Overnight location",
                latitude=overnight.latitude,
                longitude=overnight.longitude,
                trip=trip,
                marker_type="bed",
            )
            point.dayprograms.add(dayprogram)

    notes = itinerary.notes.select_related('author').all()
    if notes.exists():
        lines = []
        for note in notes.order_by('created_at'):
            author = note.author.username if note.author else '?'
            date   = note.created_at.strftime('%d %b %Y, %H:%M')
            lines.append(f"{author} ({date}):\n{note.text}")

            # Create a ThingToDo for each note
            short_desc = note.text.strip().splitlines()[0][:200] if note.text.strip() else f"Note van {author}"
            ThingToDo.objects.create(
                trip=trip,
                short_description=short_desc,
                more_info=note.text,
            )

        content = "\n\n".join(lines)

        # Create a TripDocument for the combined notes
        TripDocument.objects.create(
            trip=trip,
            title=f"Notes from brainstorm: {itinerary.name}",
            content=content,
            created_by=user,
        )

    return trip

def get_country_coords(country_code):
    cache_key = f"country_coords_{country_code}"
    coords = cache.get(cache_key)
    if coords:
        return coords

    location = geolocator.geocode({"country": country_code}, language="en", timeout=5)
    if location:
        coords = (location.latitude, location.longitude)
        cache.set(cache_key, coords, timeout=86400)
        return coords

    return None


from django_select2.forms import Select2MultipleWidget
import pycountry

def country_choices():
    return sorted(
        [(c.alpha_2, c.name) for c in pycountry.countries],
        key=lambda x: x[1]
    )

def country_code_to_name(code: str):
    if not isinstance(code, str) or not code.strip():
        return []

    countrylist = []
    countries = code.split(",")

    for countrycode in countries:
        countrycode = countrycode.strip().upper()

        if len(countrycode) == 2:
            country = pycountry.countries.get(alpha_2=countrycode)
            if country:
                countrylist.append(country.name)

    return countrylist

def reverse_geocode_area(latitude, longitude) -> str:
    try:
        location   = geolocator.reverse((latitude, longitude), language="en", timeout=5)
        if not location:
            return f"{latitude:.2f}, {longitude:.2f}"

        address = location.raw.get("address", {})
        area = (
            address.get("village") or
            address.get("town") or
            address.get("city") or
            address.get("county") or
            address.get("state") or
            address.get("country") or
            location.address
        )
        return area
    except GeocoderTimedOut:
        return f"{latitude:.2f}, {longitude:.2f}"

def reverse_geocode_country_code(latitude, longitude):
    cache_key = f"geocode_country_{round(latitude, 3)}_{round(longitude, 3)}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached if cached != "NONE" else None

    try:
        location = geolocator.reverse((latitude, longitude), language="en", timeout=5)
        if not location:
            cache.set(cache_key, "NONE", 60 * 60 * 24 * 30)  # 30 dagen
            return None
        address = location.raw.get("address", {})
        country_code = address.get("country_code")
        result = country_code.upper() if country_code else None
        cache.set(cache_key, result if result else "NONE", 60 * 60 * 24 * 30)  # 30 dagen
        return result
    except GeocoderTimedOut:
        return None

from math import radians, sin, cos, sqrt, atan2
from django.db.models import Q
from datetime import date

def haversine(lat1, lon1, lat2, lon2):
    R = 6371

    lat1, lon1, lat2, lon2 = map(radians, [float(lat1), float(lon1), float(lat2), float(lon2)])
    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
    return R * 2 * atan2(sqrt(a), sqrt(1 - a))


def distance_per_day(tripper, day: date) -> float:
    locations = (
        Location.objects
        .filter(tripper=tripper, timestamp__date=day)
        .order_by('timestamp')
        .values_list('latitude', 'longitude')
    )

    total_km = 0.0
    points = list(locations)

    for i in range(len(points) - 1):
        lat1, lon1 = points[i]
        lat2, lon2 = points[i + 1]
        total_km += haversine(lat1, lon1, lat2, lon2)

    return round(total_km, 2)

def distance_per_tripper(tripper, tripstartdate, tripenddate) -> float:
    points = list(
        Location.objects
        .filter(
            tripper=tripper,
            timestamp__date__gte=tripstartdate,
            timestamp__date__lte=tripenddate,
        )
        .order_by('timestamp')
        .values_list('latitude', 'longitude')
    )

    if not points:
        return 0.0

    # 0.0 is a valid coordinate, so check for None explicitly
    if tripper.home_location_lat is not None and tripper.home_location_lon is not None:
        home = (tripper.home_location_lat, tripper.home_location_lon)
        points = [home, *points]
        if tripenddate < timezone.localdate():
            points.append(home)

    total_km = sum(
        haversine(lat1, lon1, lat2, lon2)
        for (lat1, lon1), (lat2, lon2) in zip(points, points[1:])
    )

    return round(total_km, 2)

def get_latest_github_version(repo="thekampany/tripproject"):
    cache_key = "github_latest_version"
    cached = cache.get(cache_key)
    if cached:
        return cached

    try:
        response = requests.get(
            f"https://api.github.com/repos/{repo}/releases/latest",
            timeout=3,
            headers={"Accept": "application/vnd.github+json"}
        )
        response.raise_for_status()
        tag = response.json().get("tag_name", "").lstrip("v")
        cache.set(cache_key, tag, timeout=3600)
        return tag
    except Exception:
        return None

def is_update_available(current_version, latest_version):
    if not latest_version:
        return False
    try:
        current = tuple(int(x) for x in current_version.lstrip("v").split("."))
        latest = tuple(int(x) for x in latest_version.lstrip("v").split("."))
        return latest > current
    except (ValueError, AttributeError):
        return False


LANGUAGE_NAMES = {
    'en': 'English',
    'nl': 'Dutch',
    'de': 'German',
}

def get_response_language():
    code = getattr(settings, 'LANGUAGE_CODE', 'en')
    return LANGUAGE_NAMES.get(code, 'English')



def get_travel_risk_alerts(country_iso, severity="High"):
    cache_key = f"travel_risk_{country_iso}_{severity}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    url = settings.TRAVEL_RISK_API_URL

    params = {
        'country_iso': country_iso,
        'severity': severity,
    }

    headers = {
        'x-api-key': settings.TRAVEL_RISK_API_KEY,
    }

    response = requests.get(
        url,
        params=params,
        headers=headers,
        timeout=10
    )
    print(url)
    try:
        response = requests.get(url, headers=headers, timeout=5)
        #print(response)
        if response.status_code == 200:
            data = response.json()
            cache.set(cache_key, data, 1800)
            return data
    except Exception as e:
        print(f"Error retrieving travel risk alerts: {e}")
    return None

def alpha2_to_alpha3(alpha2_code):
    if not alpha2_code:
        return None
    try:
        country = pycountry.countries.get(alpha_2=alpha2_code.strip().upper())
        return country.alpha_3 if country else None
    except (KeyError, AttributeError):
        return None


def _timezone_for(iata, local_str, utc_str):
    if not (local_str and utc_str):
        return ""

    local = datetime.datetime.strptime(local_str, _FMT)
    utc = datetime.datetime.strptime(utc_str, _FMT)
    offset_min = int((local - utc).total_seconds() // 60)   # bijv. +480 voor UTC+8

    tz_name = (_AIRPORTS.get((iata or "").upper()) or {}).get("tz")
    if tz_name:
        try:
            at_moment = utc.replace(tzinfo=datetime.timezone.utc).astimezone(ZoneInfo(tz_name))
            if int(at_moment.utcoffset().total_seconds() // 60) == offset_min:
                return tz_name
        except ZoneInfoNotFoundError:
            pass

    if offset_min % 60 == 0:
        hours = offset_min // 60
        if hours == 0:
            return "UTC"
        if -12 <= hours <= 14:
            return f"Etc/GMT{-hours:+d}"
    return ""

def flight_timezones(flight):
    return {
        "dep_timezone": _timezone_for(flight.get("dep_iata"),
                                      flight.get("dep_time"), flight.get("dep_time_utc")),
        "arr_timezone": _timezone_for(flight.get("arr_iata"),
                                      flight.get("arr_time"), flight.get("arr_time_utc")),
    }

def timezone_for_coords(latitude, longitude):
    try:
        return _TZFINDER.timezone_at(lat=float(latitude), lng=float(longitude))
    except Exception:
        logger.warning("Could not determine timezone for %s, %s", latitude, longitude)
        return None
