"""The jobs that send THI, flight and spraying forecasts and THI alerts to Farm Calendar for each parcel,
the 5-minute refresh of the parcels and drones, and the daily history updates of cached locations.
"""

from datetime import datetime, timezone
import logging

from fastapi import FastAPI
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.core import config
from src.models.history_data import CachedLocation
from src.services.jobs import update_sliding_window

scheduler = AsyncIOScheduler()

# The jobs schedule_tasks keeps for each parcel. The refresh jobs, the history jobs and the jobs the locations API adds
# are left alone.
PARCEL_JOB_PREFIXES = ("thi_task_", "flight_forecast_task_", "spray_forecast_task_", "thi_alerts_task_")
REFRESH_JOB_ID = "refresh_farm_calendar"


def _details(args):
    """A parcel job's arguments without the app; lists (the drone models) in any order count as the same."""
    return [sorted(arg) if isinstance(arg, list) else arg for arg in list(args)[1:]]


def _add_or_keep(func, job_id, args, **interval):
    """Add a parcel job to run at once when it is new or its details changed; otherwise leave it, and its next run, as
    it is, so a refresh doesn't send everything again. True when the job was added."""
    job = scheduler.get_job(job_id)
    if job is not None and _details(job.args) == _details(args):
        return False
    if job is not None:
        scheduler.remove_job(job_id)
    scheduler.add_job(func, "interval", next_run_time=datetime.now(timezone.utc), id=job_id, args=args, **interval)
    return True


async def schedule_tasks(app: FastAPI):
    """Brings the per-parcel jobs in line with the parcels and drones last read from Farm Calendar (app.state,
    filled by fetch_and_cache_locations and fetch_and_cache_uavs) and the push settings: adds new or changed jobs,
    removes those no longer wanted, and schedules the daily history updates. Reads nothing from Farm Calendar itself.
    """
    wanted = set()
    for location_info in getattr(app.state, "locations", []):
        lat, lon = location_info["lat"], location_info["lon"]
        farm, parcel = location_info["farm_name"], location_info["identifier"]
        if config.PUSH_THI_TO_FARMCALENDAR:
            job_id = f"thi_task_{lat}_{lon}"
            wanted.add(job_id)
            if _add_or_keep(post_thi_task, job_id, [app, location_info], hours=config.INTERVAL_THI_TO_FARMCALENDAR):
                logging.debug(f"THI scheduling for farm: {farm}, parcel: {parcel}")
        drones = getattr(app.state, "uavmodels", {}).get(location_info.get("parcel_id", "").split(":")[-1], [])
        if config.PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR and not drones:
            logging.debug(f"No drones on farm: {farm}, parcel: {parcel}; no flight forecast")
        if config.PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR and drones:
            job_id = f"flight_forecast_task_{lat}_{lon}"
            wanted.add(job_id)
            if _add_or_keep(post_flight_forecast, job_id, [app, location_info, drones], days=1):
                logging.debug(f"Scheduled UAV forecast task for farm: {farm}, parcel: {parcel}")
        if config.PUSH_SPRAY_F_TO_FARMCALENDAR:
            job_id = f"spray_forecast_task_{lat}_{lon}"
            wanted.add(job_id)
            if _add_or_keep(post_spray_forecast, job_id, [app, location_info], days=1):
                logging.debug(f"Scheduled spray conditions forecast task for farm: {farm}, parcel: {parcel}")
        if config.PUSH_THI_ALERTS_TO_FARMCALENDAR:
            job_id = f"thi_alerts_task_{lat}_{lon}"
            wanted.add(job_id)
            if _add_or_keep(post_thi_alerts_task, job_id, [app, location_info],
                            hours=config.INTERVAL_THI_TO_FARMCALENDAR):
                logging.debug("Scheduled THI alert task for farm: %s, parcel: %s", farm, parcel)

    # Parcels that are gone, drones taken off a parcel, pushes switched off
    for job in scheduler.get_jobs():
        if job.id.startswith(PARCEL_JOB_PREFIXES) and job.id not in wanted:
            scheduler.remove_job(job.id)
            logging.debug("Removed job %s: its parcel, drones or setting is gone", job.id)

    locations = await CachedLocation.find_all().to_list()
    for loc in locations:
        lat, lon = loc.location["coordinates"][1], loc.location["coordinates"][0]
        if scheduler.get_job(f"update_sliding_{lat}_{lon}") is None:
            scheduler.add_job(
                update_sliding_window,
                trigger="cron",
                hour=23,
                args=[lat, lon, config.OM_CACHE_VARIABLES],
                id=f"update_sliding_{lat}_{lon}",
                replace_existing=True,
            )
            logging.debug("Scheduled sliding window update for %s, %s", lat, lon)


async def post_thi_task(app, location_info):
    """Sends the current THI of one parcel to Farm Calendar."""
    fc_client = app.state.fc_client
    farm, parcel = location_info["farm_name"], location_info["identifier"]
    logging.debug(f"Posting THI for {farm}, {parcel}")
    await fc_client.send_thi(location_info)

async def post_flight_forecast(app, location_info, uavmodels):
    """Sends the flight forecast of one parcel's drone models to Farm Calendar.

    Daily, so the five-day window slides: each run brings the coming days up to date (a day's forecast firms up as
    it gets nearer) and adds the day that has come into view; only the slots whose forecast changed are replaced.
    """
    fc_client = app.state.fc_client
    farm, parcel = location_info["farm_name"], location_info["identifier"]
    logging.debug(f"Posting Flight forecast for models: {uavmodels} at location: ({farm}, {parcel})")
    await fc_client.send_flight_forecast(location_info, uavmodels)

async def post_spray_forecast(app, location_info):
    """Sends the spraying forecast of one parcel to Farm Calendar; daily, as post_flight_forecast."""
    fc_client = app.state.fc_client
    farm, parcel = location_info["farm_name"], location_info["identifier"]
    logging.debug(f"Posting spray conditions forecast at location: ({farm}, {parcel})")
    await fc_client.send_spray_forecast(location_info)

async def post_thi_alerts_task(app, location_info):
    """Sends a THI alert for one parcel to Farm Calendar when its THI reaches an alert threshold."""
    fc_client = app.state.fc_client
    farm, parcel = location_info["farm_name"], location_info["identifier"]
    logging.debug("Checking THI alert for %s, %s", farm, parcel)
    await fc_client.send_thi_alert(location_info)


async def refresh_farm_calendar_and_schedule(app):
    """Re-reads Farm Calendar's parcels and drones (three calls) and brings the jobs in line (every 5 minutes)."""
    await app.state.fc_client.fetch_and_cache_locations()
    await app.state.fc_client.fetch_and_cache_uavs()
    await schedule_tasks(app)



async def schedule_cached_location_jobs():
    """Re-register update_sliding_window jobs for all cached locations.

    Called on startup regardless of GateKeeper configuration so that
    the daily history-window refresh survives application restarts.
    """
    locations = await CachedLocation.find_all().to_list()
    for loc in locations:
        lat, lon = loc.location["coordinates"][1], loc.location["coordinates"][0]
        scheduler.add_job(
            update_sliding_window,
            trigger="cron",
            hour=23,
            args=[lat, lon, config.OM_CACHE_VARIABLES],
            id=f"update_sliding_{lat}_{lon}",
            replace_existing=True,
        )
        logging.debug("Scheduled sliding window update for %s, %s", lat, lon)
    if not scheduler.running:
        scheduler.start()


def add_refresh_job(app: FastAPI):
    """Re-read Farm Calendar's parcels and drones every 5 minutes and bring the jobs in line.

    A fixed ID, which schedule_tasks never removes.
    """
    scheduler.add_job(refresh_farm_calendar_and_schedule, "interval", minutes=5, args=[app],
                      id=REFRESH_JOB_ID, replace_existing=True)


async def start_scheduler(app: FastAPI):

    """Prepares the THI alert types (when alerts are on), schedules the jobs and the 5-minute refreshes, and
    starts the scheduler.
    """
    if config.PUSH_THI_ALERTS_TO_FARMCALENDAR:
        await app.state.fc_client.fetch_or_create_thi_alert_activity_types()

    await schedule_tasks(app)
    add_refresh_job(app)

    if not scheduler.running:
        scheduler.start()
