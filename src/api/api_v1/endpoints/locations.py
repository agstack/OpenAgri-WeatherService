"""Locations whose past month of weather is kept (cached) and refreshed daily."""

import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.deps import authenticate_request
from src.scheduler import scheduler
from src.core import config
from src.core import dao
from src.models.history_data import CachedLocation, DailyHistory, HourlyHistory
from src.schemas.history_data import CachedLocationOut, CachedLocationsIn
from src.services.cache_loader import fetch_and_cache_last_month
from src.services.jobs import update_sliding_window


logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/locations/", dependencies=[Depends(authenticate_request)], response_model=List[CachedLocationOut])
async def list_locations():
    """Every cached location."""
    docs = await CachedLocation.find_all().to_list()
    return [
        CachedLocationOut(
            id=str(doc.id),
            name=doc.name,
            lat=doc.location["coordinates"][1],
            lon=doc.location["coordinates"][0],
            created_at=str(doc.created_at)
        ) for doc in docs
    ]

@router.get(
    "/locations/by-coordinates/", dependencies=[Depends(authenticate_request)], response_model=CachedLocationOut
)
async def get_location_by_coordinates(
    lat: float = Query(..., description="Latitude"),
    lon: float = Query(..., description="Longitude"),
):
    """The cached location at exactly these coordinates; 404 when there is none."""
    point = {"type": "Point", "coordinates": [lon, lat]}
    location = await CachedLocation.find_one(CachedLocation.location == point)

    if not location:
        raise HTTPException(status_code=404, detail="Location not found")

    return CachedLocationOut(
        id=str(location.id),
        name=location.name,
        lat=location.location["coordinates"][1],
        lon=location.location["coordinates"][0],
        created_at=str(location.created_at)
    )

@router.get("/locations/exists-in-radius/", dependencies=[Depends(authenticate_request)])
async def check_location_exists(
    lat: float,
    lon: float,
    radius: int = Depends(lambda: config.LOCATION_RADIUS_METERS),
):
    """The cached location within the radius of these coordinates; 404 when there is none."""
    nearby = await dao.find_location_nearby(lat, lon, radius)
    if not nearby:
        raise HTTPException(status_code=404, detail="Location not found")

    return CachedLocationOut(
        id=str(nearby.id),
        name=nearby.name,
        lat=nearby.location["coordinates"][1],
        lon=nearby.location["coordinates"][0],
        created_at=str(nearby.created_at)
    )


@router.post("/locations/", dependencies=[Depends(authenticate_request)], response_model=List[CachedLocationOut])
async def add_locations(data: CachedLocationsIn):
    """Adds the locations not cached yet and caches their past month of weather.

    A location whose weather can't be fetched is taken out again and left out of the answer.
    """
    result = []

    for loc in data.locations:
        geo = {"type": "Point", "coordinates": [loc.lon, loc.lat]}
        existing = await CachedLocation.find_one(CachedLocation.location == geo)
        if not existing:
            doc = CachedLocation(name=loc.name, location=geo)
            await doc.insert()

            try:
                # Fetch & cache
                await fetch_and_cache_last_month(loc.lat, loc.lon, config.OM_CACHE_VARIABLES)
            except Exception:  # logged; the location is taken out again and left out of the answer
                await doc.delete()  # Rollback location insert
                logger.exception("Failed to cache location %s,%s; it was not added", loc.lat, loc.lon)
            else:
                result.append(doc)

    return [
        CachedLocationOut(
            id=str(loc.id),
            name=loc.name,
            lat=loc.location["coordinates"][1],
            lon=loc.location["coordinates"][0],
            created_at=str(loc.created_at)
        ) for loc in result
    ]

@router.post("/locations/unique/", dependencies=[Depends(authenticate_request)], response_model=List[CachedLocationOut])
async def add_unique_locations(data: CachedLocationsIn):
    """Adds the locations with no cached location nearby, caches their past month of weather and schedules the
    daily update. A location whose weather can't be fetched is taken out again; 409 when none was added.
    """
    added = []

    for loc in data.locations:
        existing = await dao.find_location_nearby(loc.lat, loc.lon, config.LOCATION_RADIUS_METERS)
        if existing:
            continue  # Skip nearby duplicates

        geo = {"type": "Point", "coordinates": [loc.lon, loc.lat]}
        doc = CachedLocation(name=loc.name, location=geo)
        await doc.insert()

        try:
            # Fetch & cache
            await fetch_and_cache_last_month(loc.lat, loc.lon, config.OM_CACHE_VARIABLES)

            # 👉 schedule daily update task
            scheduler.add_job(
                update_sliding_window,
                trigger="cron",
                hour=23,
                args=[loc.lat, loc.lon, config.OM_CACHE_VARIABLES],
                id=f"update_sliding_{loc.lat}_{loc.lon}",
                replace_existing=True,
            )
            logging.debug("Scheduled sliding window update for %s, %s", loc.lat, loc.lon)

            added.append(doc)

        except Exception:  # logged; the location and its history are taken out again
            # Rollback location insert
            await doc.delete()
            # Delete related history documents if they exist
            await HourlyHistory.find(HourlyHistory.location == geo).delete()
            await DailyHistory.find(DailyHistory.location == geo).delete()
            logger.exception("Failed to cache location %s,%s; it was not added", loc.lat, loc.lon)

    if not added:
        raise HTTPException(status_code=409, detail="All locations already exist nearby")

    return [
        CachedLocationOut(
            id=str(d.id),
            name=d.name,
            lat=d.location["coordinates"][1],
            lon=d.location["coordinates"][0],
            created_at=str(d.created_at)
        ) for d in added
    ]

@router.delete("/locations/{location_id}/", dependencies=[Depends(authenticate_request)])
async def delete_location(location_id: str):
    """Deletes a cached location, its weather history and its daily update; 404 when there is none."""
    loc = await CachedLocation.get(location_id)
    if not loc:
        raise HTTPException(status_code=404, detail="Location not found")

    lon, lat = loc.location["coordinates"]
    geo = loc.location

    # Delete related history documents
    await HourlyHistory.find(HourlyHistory.location == geo).delete()
    await DailyHistory.find(DailyHistory.location == geo).delete()

    # Remove the location's daily history update
    job_id = f"update_sliding_{lat}_{lon}"
    try:
        if scheduler.get_job(job_id):
            scheduler.remove_job(job_id)
    except Exception:  # logged; the location is removed all the same
        logger.exception("Couldn't remove the scheduled update %s", job_id)

    await loc.delete()
    return {"detail": "Location and history removed"}
