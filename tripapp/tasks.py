# tasks.py

from django.utils import timezone
from django.db import models
from django_q.models import Schedule, Task
from .models import Trip,Badge, Tripper, BadgeAssignment, Location, ImmichPhotos, BingoCard, BingoAnswer, LogEntry, DayProgram, OllamaJob
from .models import User, ItineraryIdea, ItineraryIdeaDay, DayLocation, OvernightLocation, Checklist
import requests
from datetime import datetime, timedelta
from django.core.files.base import ContentFile
from django.utils.timezone import make_aware
import pytz
import time
from .utils import generate_static_map
from .utils import generate_static_map_post
from django.conf import settings
from django.utils.translation import gettext as _
from collections import Counter
from statistics import mean
import httpx
import json
from django.core.cache import cache
import logging
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

def assign_badges():
    logs = []

    #assign badges on date
    today = timezone.now().date()
    logs.append(f"Check Assigning Badges on date\n")
    badges = Badge.objects.filter(assignment_date=today)
    active_trips = Trip.objects.filter(date_from__lte=today, date_to__gte=today)

    if badges.exists():
        for badge in badges:
            for trip in active_trips:
                trippers = trip.trippers.all()
                tripper_count = trippers.count()
                logs.append(f"Found {tripper_count} trippers for trip: {trip.name}")

                assignments = []
                for tripper in trippers:

                    if not BadgeAssignment.objects.filter(tripper=tripper, badge=badge).exists():
                        tripper.badges.add(badge)
                        tripper.save()
                        BadgeAssignment.objects.create(tripper=tripper, badge=badge)
                        logs.append(f"Badge '{badge.name}' assigned to Tripper {tripper.name} due to date.")

    else:
        logs.append("No Badges on this date to be assigned\n")


    #assign badges for bingo answer uploads
    logs.append(f"Check assign Badges for BingoAnswer Uploads\n")
    bingoanswerbadges = Badge.objects.filter(
        level='global',
        achievement_method='threshold',
        threshold_type='bingo_answer_uploads'
    ).exclude(threshold_value__isnull=True)

    if bingoanswerbadges.exists():
        for badge in bingoanswerbadges:
            for trip in active_trips:
                trippers = trip.trippers.all()
                logs.append(f"Found {trippers.count()} trippers for trip: {trip.name}")

                for tripper in trippers:
                    logs.append(f"Checking for Badge {badge.name} for {tripper.name}.")
                    answer_count = BingoAnswer.objects.filter(tripper=tripper).count()

                    if answer_count >= badge.threshold_value:
                        if not tripper.badges.filter(pk=badge.pk).exists():
                            tripper.badges.add(badge)
                            tripper.save()
                            BadgeAssignment.objects.create(tripper=tripper, badge=badge)
                            logs.append(f"Badge '{badge.name}' assigned to Tripper {tripper.name} due to {answer_count} bingo answers.")
                    else:
                        logs.append(f"Not enough answers yet")
    else:
        logs.append("No Badges for bingoanswers to be assigned")

    #assign badges for log entries
    logs.append(f"\n")
    logs.append(f"Check assign Badges for adding Logs")
    logentrybadges = Badge.objects.filter(
        level='global',
        achievement_method='threshold',
        threshold_type='log_entries'
    ).exclude(threshold_value__isnull=True)

    if active_trips:
        for trip in active_trips:
            trippers = trip.trippers.all()
            logs.append(f"Found {trippers.count()} trippers for trip: {trip.name}")
            for badge in logentrybadges:
                for tripper in trippers:
                    logs.append(f"Checking for Badge {badge.name} for {tripper.name}.")
                    logentry_count = LogEntry.objects.filter(tripper=tripper).count()

                    if logentry_count >= badge.threshold_value:
                        if not BadgeAssignment.objects.filter(tripper=tripper, badge=badge).exists():
                            tripper.badges.add(badge)
                            tripper.save()
                            BadgeAssignment.objects.create(tripper=tripper, badge=badge)
                            logs.append(f"Badge '{badge.name}' assigned to Tripper {tripper.name} due to writing {logentry_count} log entries.")
                    else:
                        logs.append(f"Not enough logs yet")
    else:
        logs.append(f"No Badges for logentries")


    #assign badges for log likes
    logs.append(f"\n")
    logs.append(f"Check assign Badges for Log Likes")
    loglikebadges = Badge.objects.filter(
        level='global',
        achievement_method='threshold',
        threshold_type='log_likes'
    ).exclude(threshold_value__isnull=True)

    if active_trips:
        for trip in active_trips:
            logs.append(f"Checking for trip: {trip.name}")
            logentries = LogEntry.objects.filter(dayprogram__trip=trip)
            for logentry in logentries:
                logs.append(f"..for {logentry.dayprogram.tripdate} with {logentry.like_count()} likes")
                for badge in loglikebadges:
                    logs.append(f"..for Badge {badge.name} with threshold {badge.threshold_value}")
                    if logentry.like_count() >= badge.threshold_value:
                        tripper = logentry.tripper
                        if not BadgeAssignment.objects.filter(tripper=tripper, badge=badge).exists():
                            tripper.badges.add(badge)
                            tripper.save()
                            BadgeAssignment.objects.create(tripper=tripper, badge=badge)
                            logs.append(f"Badge '{badge.name}' assigned to Tripper {tripper.name} due to getting {logentry.like_count()} log likes.")
                        else:
                            logs.append(f"already has it")
                    else:
                        logs.append(f"not enough likes yet")
    else:
        logs.append(f"No Badges for loglikes")



    # Assign badges for having an API key
    # to be replaced by for having locations or photos
    logs.append(f"\n")
    logs.append(f"Check assign Badges for Trippers with API key")
    api_key_badges = Badge.objects.filter(
        level='global',
        achievement_method='threshold',
        threshold_type='tripper_has_api_key'
    ).exclude(threshold_value__isnull=True)
    if active_trips:
        for api_key_badge in api_key_badges:
            for trip in active_trips:
                trippers = trip.trippers.all()
                logs.append(f"Checking API keys for {trippers.count()} trippers in trip: {trip.name}")

                for tripper in trippers:
                    logs.append(f"Checking for {tripper.name} ")
                    if tripper.dawarich_api_key or tripper.immich_api_key:
                        _, created = BadgeAssignment.objects.get_or_create(
                            tripper=tripper,
                            badge=api_key_badge
                        )
                        if created:
                            logs.append(f"Badge '{api_key_badge.name}' assigned to Tripper {tripper.name} for having an API key.")
                        else:
                            logs.append(f"Badge was already assigned earlier.")
                    else:
                        logs.append(f"None found, no badge")


    else:
        logs.append(f"No active trip. No badges for trippers with api keys")

    # Assign badges for being in multiple trips
    logs.append("\nCheck assign Badges for Trippers that went on multiple trips")

    multiple_trips_badges = Badge.objects.filter(
        level="global",
        achievement_method="threshold",
        threshold_type="trip_count"
    ).exclude(threshold_value__isnull=True)

    if multiple_trips_badges.exists():
        trippers = Tripper.objects.annotate(trip_count=models.Count("trips"))

        assignments = []

        for tripper in trippers:
            for multiple_trips_badge in multiple_trips_badges:
                if tripper.trip_count >= multiple_trips_badge.threshold_value:
                    if not BadgeAssignment.objects.filter(tripper=tripper, badge=multiple_trips_badge).exists():
                        tripper.badges.add(multiple_trips_badge)
                        assignments.append(BadgeAssignment(tripper=tripper, badge=multiple_trips_badge))
                        logs.append(f"Badge '{multiple_trips_badge.name}' assigned to Tripper {tripper.name} for participating in {tripper.trip_count} trips.")

        if assignments:
            BadgeAssignment.objects.bulk_create(assignments)
    else:
        logs.append("No badges for multiple trips")

    logs.append(f"\nTask end")
    return "\n".join(logs)


if not Schedule.objects.filter(func='tripapp.tasks.assign_badges').exists():
    Schedule.objects.create(
        func='tripapp.tasks.assign_badges',
        schedule_type=Schedule.HOURLY,
        repeats=-1
    )



def fetch_locations_for_tripper():
    logs = []
    today = timezone.now()
    logs.append(f"Task start: {today}")
    active_trips = Trip.objects.filter(date_from__lte=today, date_to__gte=today)

    if not active_trips:
       logs.append(f"No active trips")

    for trip in active_trips:
        logs.append(f"Trip: {trip.name}")
        for tripper in trip.trippers.all():
            last_location = Location.objects.filter(tripper=tripper).order_by('-timestamp').first()

            max_lookback = today - timedelta(days=7)
            start_date = max(last_location.timestamp if last_location else today - timedelta(days=1), max_lookback)
            #start_date = last_location.timestamp if last_location else today - timedelta(days=1)
            logs.append(f"last location for {tripper.name} stored at: {start_date}")
            end_date = start_date + timedelta(hours=1)
            if tripper.dawarich_url:
                while start_date < today:
                    url = (
                        f"{tripper.dawarich_url}?api_key={tripper.dawarich_api_key}"
                        f"&start_at={start_date.isoformat()}"
                        f"&end_at={end_date.isoformat()}"
                        f"&per_page=100000&order=asc"
                    )

                    try:
                        response = requests.get(url)
                        response.raise_for_status()
                        data = response.json()
                    except requests.RequestException as e:
                        logs.append(f"HTTP error for tripper {tripper.id}: {e}")
                        break
                    except ValueError:
                        logs.append(f"Invalid JSON response for tripper {tripper.id}")
                        break

                    if not data:
                        logs.append(f"No data returned for interval {start_date} to {end_date}")
                        start_date = end_date
                        end_date += timedelta(hours=1)
                        continue

                    tolerance = 0.0001
                    previous_lat, previous_long = None, None
                    location_count = 0

                    for point in data:

                        # 1. Directe velden
                        current_lat = point.get('latitude')
                        current_long = point.get('longitude')

                        # 2. Fallback: geodata
                        if current_lat is None or current_long is None:
                            coords = (point.get('geodata') or {}).get('geometry', {}).get('coordinates', [])
                            if len(coords) == 2:
                                current_long, current_lat = coords[0], coords[1]

                        # 3. Fallback: lonlat string
                        if current_lat is None or current_long is None:
                            lonlat = point.get('lonlat')
                            if lonlat:
                                try:
                                    lng_str, lat_str = lonlat.replace('POINT (', '').replace(')', '').split()
                                    current_long, current_lat = float(lng_str), float(lat_str)
                                except (ValueError, AttributeError):
                                    pass
                        timestamp = point.get('timestamp')

                        if current_lat is None or current_long is None or timestamp is None:
                            logs.append(f"Invalid point data; skipping. lat={current_lat}, long={current_long}, ts={timestamp}")
                            continue

                        try:
                            current_lat = float(current_lat)
                            current_long = float(current_long)
                            aware_timestamp = make_aware(datetime.fromtimestamp(timestamp))
                        except (TypeError, ValueError) as e:
                            logs.append(f"Error processing point data: {e}")
                            continue

                        if (
                            previous_lat is None
                            or previous_long is None
                            or abs(current_lat - previous_lat) >= tolerance
                            or abs(current_long - previous_long) >= tolerance
                        ):
                            Location.objects.create(
                                tripper=tripper,
                                latitude=current_lat,
                                longitude=current_long,
                                timestamp=aware_timestamp,
                            )
                            previous_lat, previous_long = current_lat, current_long
                            location_count += 1
                    logs.append(f"Processed {len(data)} points for interval {start_date} to {end_date}, added {location_count}")
                    start_date = end_date
                    end_date += timedelta(hours=1)

                    time.sleep(1)
    logs.append(f"Task end")

    return "\n".join(logs)

if not Schedule.objects.filter(func='tripapp.tasks.fetch_locations_for_tripper').exists():
    Schedule.objects.create(
        func='tripapp.tasks.fetch_locations_for_tripper',
        schedule_type=Schedule.HOURLY,
        repeats=-1
    )


def fetch_ha_locations_for_tripper():
    logs = []
    today = timezone.now()
    logs.append(f"Task start: {today}")
    active_trips = Trip.objects.filter(date_from__lte=today, date_to__gte=today)

    if not active_trips:
        logs.append("No active trips")

    for trip in active_trips:
        logs.append(f"Trip: {trip.name}")
        for tripper in trip.trippers.all():
            if not (tripper.ha_url and tripper.ha_token and tripper.ha_entity_id):
                logs.append("No homeassistant url, token, entity")
                continue
            if tripper.dawarich_url:
                logs.append(f"{tripper.name} uses Dawarich; skipping Home Assistant")
                continue

            last_location = Location.objects.filter(tripper=tripper).order_by('-timestamp').first()
            max_lookback = today - timedelta(days=7)
            start_date = max(
                last_location.timestamp if last_location else today - timedelta(days=1),
                max_lookback,
            )
            logs.append(f"Fetching {tripper.name} from {start_date}")

            try:
                response = requests.get(
                    f"{tripper.ha_url.rstrip('/')}/api/history/period/{start_date.isoformat()}",
                    headers={"Authorization": f"Bearer {tripper.ha_token}"},
                    params={
                        "filter_entity_id": tripper.ha_entity_id,
                        "end_time": today.isoformat(),
                        "significant_changes_only": "0",
                    },
                    timeout=30,
                )
                response.raise_for_status()
                data = response.json()
            except requests.RequestException as e:
                logs.append(f"HTTP error for tripper {tripper.id}: {e}")
                continue
            except ValueError:
                logs.append(f"Invalid JSON response for tripper {tripper.id}")
                continue

            if not data:
                logs.append(f"No data returned for {tripper.name}")
                continue

            tolerance = 0.0001
            previous_lat = last_location.latitude if last_location else None
            previous_long = last_location.longitude if last_location else None
            location_count = 0

            for state in data[0]:  # one list per entity
                attrs = state.get('attributes') or {}
                try:
                    current_lat = float(attrs['latitude'])
                    current_long = float(attrs['longitude'])
                    timestamp = parse_datetime(state['last_updated'])
                    accuracy = float(attrs.get('gps_accuracy') or 0)
                except (KeyError, TypeError, ValueError):
                    continue

                # HA also returns the state as it was at start_date: skip it
                if timestamp is None or timestamp <= start_date:
                    continue
                if accuracy > 100:  # meters
                    continue

                if (
                    previous_lat is None
                    or previous_long is None
                    or abs(current_lat - float(previous_lat)) >= tolerance
                    or abs(current_long - float(previous_long)) >= tolerance
                ):
                    Location.objects.create(
                        tripper=tripper,
                        latitude=current_lat,
                        longitude=current_long,
                        timestamp=timestamp,
                    )
                    previous_lat, previous_long = current_lat, current_long
                    location_count += 1

            logs.append(f"Processed {len(data[0])} states, added {location_count}")

    logs.append("Task end")
    return "\n".join(logs)


if not Schedule.objects.filter(func='tripapp.tasks.fetch_ha_locations_for_tripper').exists():
    Schedule.objects.create(
        func='tripapp.tasks.fetch_ha_locations_for_tripper',
        schedule_type=Schedule.HOURLY,
        repeats=-1
    )


def fetch_and_store_immich_photos():
    logs = []
    today = timezone.now()
    logs.append(f"Task start: {today}")
    active_trips = Trip.objects.filter(date_from__lte=today, date_to__gte=today)

    if not active_trips:
        logs.append("No active trips")

    for trip in active_trips:
        logs.append(f"Trip: {trip.name}")
        for tripper in trip.trippers.all():
            last_photolocation = ImmichPhotos.objects.filter(tripper=tripper).order_by('-timestamp').first()
            start_date = (
                last_photolocation.timestamp
                if last_photolocation
                else timezone.make_aware(datetime.combine(today, datetime.min.time()))
            )
            immich_start_date = start_date + timedelta(milliseconds=1)
            logs.append(f"Start date for {tripper.name}: {immich_start_date.isoformat()}")

            if tripper.immich_url:
                url = f"{tripper.immich_url.rstrip('/')}/api/search/metadata"
                headers = {"x-api-key": tripper.immich_api_key}
                payload = {
                    "takenAfter": immich_start_date.isoformat(),
                    "withExif": True,
                    "type": "IMAGE",
                }

                try:
                    response = requests.post(url, headers=headers, json=payload, timeout=10)
                    response.raise_for_status()
                except Exception as e:
                    logs.append(f"Failed to fetch data for {tripper.name}: {e}")
                    continue

                try:
                    data = response.json()
                except Exception as e:
                    logs.append(f"Invalid JSON for {tripper.name}: {e}")
                    continue

                assets = data.get("assets", {}).get("items", [])
                for item in assets:
                    exif_info = item.get("exifInfo", {})
                    logs.append(f"Photo {item.get('id', 'Unknown ID')} lat={exif_info.get('latitude')}")

                    try:
                        lat = float(exif_info["latitude"]) if exif_info.get("latitude") else None
                        long = float(exif_info["longitude"]) if exif_info.get("longitude") else None
                    except (TypeError, ValueError) as e:
                        logs.append(f"Invalid coordinates for {item.get('id')}: {e}")
                        continue

                    if lat is None or long is None:
                        logs.append(f"Skipping {item.get('id')} (missing coords)")
                        continue

                    thumbnail_url = f"{tripper.immich_url.rstrip('/')}/api/assets/{item['id']}/thumbnail"
                    thumb_headers = {
                        "x-api-key": tripper.immich_api_key,
                        "Accept": "application/octet-stream",
                    }

                    try:
                        thumb_resp = requests.get(thumbnail_url, headers=thumb_headers, timeout=10)
                        thumb_resp.raise_for_status()
                        if thumb_resp.content:
                            file_name = f"{item['id']}_thumbnail.jpg"
                            local_datetime = datetime.fromisoformat(item['localDateTime'].replace("Z", "+00:00"))
                            ImmichPhotos.objects.create(
                                tripper=tripper,
                                immich_photo_id=item["id"],
                                latitude=lat,
                                longitude=long,
                                city=exif_info.get("city"),
                                timestamp=local_datetime,
                                thumbnail=ContentFile(thumb_resp.content, file_name),
                            )
                            logs.append(
                                f"Saved {item['id']} ({lat}, {long}) at {local_datetime.isoformat()}"
                            )
                        else:
                            logs.append(f"No thumbnail content for {item['id']}")
                    except Exception as e:
                        logs.append(f"Error retrieving thumbnail for {item['id']}: {e}")

    logs.append("Task end")
    return "\n".join(logs)






if not Schedule.objects.filter(func='tripapp.tasks.fetch_and_store_immich_photos').exists():
    Schedule.objects.create(
        func='tripapp.tasks.fetch_and_store_immich_photos',
        schedule_type=Schedule.HOURLY,
        repeats=-1
    )


def get_last_successful_run(func_name):
    last_task = Task.objects.filter(func=func_name, success=True).order_by('-started').first()
    return last_task.started if last_task else None


if not Schedule.objects.filter(func='tripapp.tasks.update_dayprogram_maps').exists():
    Schedule.objects.create(
        func='tripapp.tasks.update_dayprogram_maps',
        schedule_type=Schedule.DAILY,
        repeats=-1
    )


WEATHER_CODE_TO_EMOJI = {
    0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️",
    45: "🌫️", 48: "🌫️", 51: "🌦️", 53: "🌦️", 55: "🌧️",
    61: "🌧️", 63: "🌧️", 65: "🌧️", 66: "🌧️", 67: "🌧️",
    71: "🌨️", 73: "🌨️", 75: "🌨️", 77: "🌨️",
    80: "🌧️", 81: "🌧️", 82: "🌧️",
    95: "⛈️", 96: "⛈️", 99: "⛈️"
}


def fetch_and_store_yesterdays_weather():
    logs = []
    yesterday = (datetime.today() - timedelta(days=1)).date()
    dayprograms = DayProgram.objects.filter(tripdate=yesterday)

    for dp in dayprograms:
        points = dp.points.all()
        if not points:
            continue

        avg_lat = sum(p.latitude for p in points) / len(points)
        avg_lon = sum(p.longitude for p in points) / len(points)

        temp_unit = settings.TEMPERATURE_UNIT.upper()
        temp_param = "&temperature_unit=fahrenheit" if temp_unit == 'F' else ""
        temp_symbol = "°F" if temp_unit == 'F' else "°C"

        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={avg_lat}&longitude={avg_lon}"
            f"&daily=precipitation_sum,temperature_2m_max,temperature_2m_min,sunrise,sunset"
            f"&hourly=weather_code"
            f"{temp_param}"
            f"&&timezone=auto"
            f"&start_date={yesterday}&end_date={yesterday}"
        )

        try:
            response = requests.get(url, timeout=10)
            data = response.json()

            daily = data.get("daily", {})
            hourly = data.get("hourly", {})

            if not daily or "weather_code" not in hourly:
                continue

            weather_codes = hourly["weather_code"]
            if not weather_codes:
                continue

            avg_code = round(mean(weather_codes))
            max_code = max(weather_codes)
            mode_code = Counter(weather_codes).most_common(1)[0][0]

            emoji_avg = WEATHER_CODE_TO_EMOJI.get(avg_code, "")
            emoji_mode = WEATHER_CODE_TO_EMOJI.get(mode_code, "")

            t_max = daily["temperature_2m_max"][0]
            t_min = daily["temperature_2m_min"][0]
            rain = daily["precipitation_sum"][0]
            sunrise = daily["sunrise"][0][-5:]
            sunset = daily["sunset"][0][-5:]

            description = _(
                "On %(date)s we had this weather:%(emoji_avg)s%(emoji_mode)s \n"
                "Max: %(t_max)s%(temp_symbol)s, Min: %(t_min)s%(temp_symbol)s\n"
                "💧 %(rain)s mm\n"
                "Sunrise: %(sunrise)s – Sunset: %(sunset)s"
            ) % {
                "date": yesterday.strftime('%-d %B'),
                "emoji_avg": emoji_avg,
                "emoji_mode": emoji_mode,
                "t_max": t_max,
                "temp_symbol": temp_symbol,
                "t_min": t_min,
                "rain": rain,
                "sunrise": sunrise,
                "sunset": sunset,
            }

            dp.recorded_weather = data
            dp.recorded_weather_text = description
            dp.save()
            logs.append(f"Weather recorded for {dp.tripdate}")
        except Exception as e:
            logs.append(f"Error retrieving weather for {dp.tripdate}: {e}")

    return logs


if not Schedule.objects.filter(func='tripapp.tasks.fetch_and_store_yesterdays_weather').exists():
    Schedule.objects.create(
        func='tripapp.tasks.fetch_and_store_yesterdays_weather',
        schedule_type=Schedule.DAILY,
        repeats=-1
    )


def run_ollama(job_id: str, trip_id: str) -> str:
    ollama_api_url = settings.OLLAMA_URL
    logger.error(f"DEBUG OLLAMA_URL: '{ollama_api_url}'")
    logger.error(f"DEBUG OLLAMA_API_KEY aanwezig: {bool(getattr(settings, 'OLLAMA_API_KEY', None))}")
    job = OllamaJob.objects.get(id=job_id)
    job.status = "running"
    job.save(update_fields=["status"])

    headers = {}
    api_key = getattr(settings, 'OLLAMA_API_KEY', None)
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        response = httpx.post(
            ollama_api_url,
            headers=headers,
            json={"model": job.model, "prompt": job.prompt, "stream": False},
            timeout=600,
        )
        response.raise_for_status()
        job.answer = response.json().get("response", "").strip()
        job.status = "done"

    except Exception as e:
        job.error  = str(e)
        job.status = "error"

    finally:
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "answer", "error", "finished_at"])

    return trip_id


def process_bingocard_response(task):
    job_id  = task.args[0]
    trip_id = task.result

    job  = OllamaJob.objects.get(id=job_id)
    trip = Trip.objects.get(id=trip_id)

    if job.status != "done":
        return

    # Strip  ```json and ```
    answer = job.answer.strip()
    if answer.startswith('```json'):
        answer = answer[7:].strip()
    if answer.endswith('```'):
        answer = answer[:-3].strip()

    try:
        descriptions = json.loads(answer)
    except json.JSONDecodeError:
        job.error = "Ollama did not return valid JSON"
        job.save(update_fields=["error"])
        return

    for description in descriptions[:6]:
        BingoCard.objects.create(trip=trip, description=description)

def process_dayprogram_suggestions(task):
    job_id       = task.args[0]
    dayprogram_id = task.result

    job        = OllamaJob.objects.get(id=job_id)
    dayprogram = DayProgram.objects.get(id=dayprogram_id)

    if job.status != "done":
        return

    dayprogram.possible_activities = job.answer.strip()
    dayprogram.save(update_fields=["possible_activities"])

def process_generated_itinerary(task):
    job_id, user_id = task.args

    job = OllamaJob.objects.get(id=job_id)
    user = User.objects.get(id=user_id)

    if job.status != "done":
        return

    try:
        data = json.loads(job.answer)

        itinerary = ItineraryIdea.objects.create(
            name=data.get("name", f"Itinerary {timezone.now().strftime('%Y-%m-%d %H:%M')}"),
            created_by=user,
        )

        for day_data in data.get("days", []):
            day = ItineraryIdeaDay.objects.create(
                itineraryidea=itinerary,
                day_sequence=day_data.get("day_sequence"),
                day_description=day_data.get("day_description", ""),
                day_possible_date=day_data.get("day_possible_date"),
            )

            for loc in day_data.get("day_locations", []):
                DayLocation.objects.create(
                    day=day,
                    sequence=loc.get("sequence"),
                    latitude=loc.get("lat"),
                    longitude=loc.get("long"),
                    radius=loc.get("radius", 100),
                    description=loc.get("description", ""),
                )

            overnight_data = day_data.get("overnightlocation")
            if overnight_data:
                OvernightLocation.objects.create(
                    day=day,
                    latitude=overnight_data.get("lat"),
                    longitude=overnight_data.get("long"),
                    radius=overnight_data.get("radius", 100),
                    description=overnight_data.get("description", ""),
                )


    except (json.JSONDecodeError, Exception) as e:
        job.error = str(e)
        job.status = "error"
        job.save(update_fields=["error", "status"])


def process_checklist_suggestions(task):
    job_id       = task.args[0]
    checklist_id = task.args[1]

    job       = OllamaJob.objects.get(id=job_id)
    checklist = Checklist.objects.get(id=checklist_id)

    if job.status != "done":
        return

    try:
        raw   = job.answer
        start = raw.find("[")
        end   = raw.rfind("]") + 1
        items = json.loads(raw[start:end]) if start != -1 else []
        job.answer = json.dumps(items)
        job.save(update_fields=["answer"])
    except json.JSONDecodeError:
        job.error  = "Ollama did not return valid JSON"
        job.status = "error"
        job.save(update_fields=["error", "status"])
