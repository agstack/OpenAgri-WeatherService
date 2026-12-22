"""Past weather from Open-Meteo, served from the cache of a nearby location when there is one."""

import logging
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends

from src.api.deps import authenticate_request
from src.models.history_data import DailyHistory, HourlyHistory
from src.schemas.history_data import DailyObservationOut, DailyQuery, \
    DailyResponse, HourlyObservationOut, HourlyQuery, HourlyResponse
from src.external_services.openmeteo import WeatherClientFactory


logger = logging.getLogger(__name__)

router = APIRouter()


def day_bounds(start, end):
    """The moments an hourly period from day `start` to day `end` runs between: the start of `start` up to, not
    including, the start of the day after `end`, so the end day is served whole."""
    return datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())

@router.post("/hourly/", dependencies=[Depends(authenticate_request)], response_model=HourlyResponse)
async def get_hourly_history(q: HourlyQuery):
    """Hourly values of the variables asked for, for a period.

    From the cached location within radius_km when there is one, else straight from Open-Meteo (not cached).
    """
    point = {"type": "Point", "coordinates": [q.lon, q.lat]}

    # Find the nearest location first
    nearest_doc = await HourlyHistory.find_one(
        HourlyHistory.location == {
            "$near": {
                "$geometry": point,
                "$maxDistance": q.radius_km * 1000
            }
        }
    )

    if not nearest_doc:
        # Fetch data from Open Meteo
        provider = WeatherClientFactory.get_provider()
        data = await provider.get_hourly_history(q.lat, q.lon, q.start, q.end, q.variables)
        logger.debug("Fetching data from Open-Meteo...")
        return HourlyResponse(
            location={"lat": q.lat, "lon": q.lon},
            data=data,
            source="openmeteo"
        )

    # Then get all docs for that exact location in the date range
    docs = await HourlyHistory.find_many(
        HourlyHistory.location == nearest_doc.location,
        HourlyHistory.date >= q.start,
        HourlyHistory.date <= q.end
    ).to_list()

    observations = []
    dt_start, dt_end = day_bounds(q.start, q.end)
    for doc in docs:
        for obs in doc.observations:
            if dt_start <= obs.timestamp < dt_end:
                observations.append(
                    HourlyObservationOut(
                        timestamp=obs.timestamp,
                        values={v: obs.values.get(v) for v in q.variables}
                    )
                )

    observations.sort(key=lambda o: o.timestamp)

    return HourlyResponse(
        location={
            "lat": nearest_doc.location["coordinates"][1],
            "lon": nearest_doc.location["coordinates"][0]
        },
        data=observations,
        source=nearest_doc.source
    )


@router.post("/daily/", dependencies=[Depends(authenticate_request)], response_model=DailyResponse)
async def get_daily_history(q: DailyQuery):
    """Daily values of the variables asked for, for a period.

    From the cached location within radius_km when there is one, else straight from Open-Meteo (not cached).
    """
    point = {"type": "Point", "coordinates": [q.lon, q.lat]}

    # Find the nearest location first
    nearest_doc = await DailyHistory.find_one(
        DailyHistory.location == {
            "$near": {
                "$geometry": point,
                "$maxDistance": q.radius_km * 1000
            }
        }
    )

    if not nearest_doc:
        # Fetch data from Open Meteo
        provider = WeatherClientFactory.get_provider()
        data = await provider.get_daily_history(q.lat, q.lon, q.start, q.end, q.variables)
        logger.debug("Fetching data from Open-Meteo...")
        return DailyResponse(
            location={"lat": q.lat, "lon": q.lon},
            data=data,
            source="openmeteo"
        )

    # Then get all docs for that exact location in the date range
    docs = await DailyHistory.find_many(
        DailyHistory.location == nearest_doc.location,
        DailyHistory.date_range["start"] <= q.end,
        DailyHistory.date_range["end"] >= q.start
    ).to_list()

    observations = []
    for doc in docs:
        for obs in doc.observations:
            if q.start <= obs.date <= q.end:
                observations.append(
                    DailyObservationOut(
                        date=obs.date,
                        values={v: obs.values.get(v) for v in q.variables}
                    )
                )

    observations.sort(key=lambda o: o.date)

    return DailyResponse(
        location={
            "lat": nearest_doc.location["coordinates"][1],
            "lon": nearest_doc.location["coordinates"][0]
        },
        data=observations,
        source=nearest_doc.source
    )
