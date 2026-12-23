"""The /api/data/ and /api/linkeddata/ endpoints: the 5-day forecast, current weather, THI, drone flight and
spraying conditions, as plain JSON or as OCSM linked data.
"""

import logging
from typing import Annotated, List

from src.external_services.openweathermap import SourceError
from fastapi import APIRouter, Depends, Query, Request, HTTPException

from src.api.deps import authenticate_request

from src.ocsm.base import JSONLDGraph
from src.schemas.prediction import PredictionOut
from src.schemas.spray import SprayForecastResponse
from src.schemas.uav import FlightStatusForecastResponse, UAVModelOut
from src.models.uav import UAVModel
from src.utils import match_uav_models
from src.schemas.weather_data import THIDataOut, WeatherDataOut


logger = logging.getLogger(__name__)

data_router = APIRouter()


@data_router.get(
    "/api/data/forecast5/",
    dependencies=[Depends(authenticate_request)],
    response_model=List[PredictionOut],
)
async def get_weather_forecast5days(
    request: Request,
    lat: float,
    lon: float,
):
    """The 5-day forecast for a location (from OpenWeatherMap, kept for 3 hours).

    503 when OpenWeatherMap can't provide it (no API key, refused key, provider down).
    """
    try:
        result = await request.app.weather_app.get_weather_forecast5days(lat, lon)
    except SourceError as e:
        # A clear reason (no API key, provider down): tell the caller instead of a bare 500.
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        logger.exception("The 5-day forecast for (%s, %s) failed", lat, lon)
        raise HTTPException(status_code=500) from e
    else:
        return result


@data_router.get("/api/linkeddata/forecast5/", dependencies=[Depends(authenticate_request)])
async def get_weather_forecast5days_ld(
    request: Request,
    lat: float,
    lon: float,
):
    """The 5-day forecast for a location as OCSM linked data."""
    try:
        result = await request.app.weather_app.get_weather_forecast5days_ld(lat, lon)
    except Exception as e:
        logger.exception("The 5-day forecast as linked data for (%s, %s) failed", lat, lon)
        raise HTTPException(status_code=500, detail="Internal Server Error") from e
    else:
        return result


@data_router.get("/api/data/weather/", dependencies=[Depends(authenticate_request)], response_model=WeatherDataOut,
                 response_model_include={
                                    'id': True,
                                    'spatial_entity': True,
                                    'data': {
                                        'weather': {0: 'description'},
                                        'main': {'temp', 'humidity', 'pressure'},
                                        'wind': {'speed'}, 'dt': True
                                    }
                                })
async def get_weather(
    request: Request,
    lat: float,
    lon: float,
):
    """The current weather for a location (from OpenWeatherMap)."""
    try:
        result = await request.app.weather_app.get_weather(lat, lon)
    except Exception as e:
        logger.exception("The current weather for (%s, %s) failed", lat, lon)
        raise HTTPException(status_code=500, detail="Internal Server Error") from e
    else:
        return result


@data_router.get("/api/data/thi/", dependencies=[Depends(authenticate_request)], response_model=THIDataOut)
async def get_thi(
    request: Request,
    lat: float,
    lon: float,
):
    """The current Temperature-Humidity Index (THI) for a location.

    503 when OpenWeatherMap can't provide the weather.
    """
    try:
        result = await request.app.weather_app.get_thi(lat, lon)
    except SourceError as e:
        # A clear reason (no API key, provider down): tell the caller instead of a bare 500.
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        logger.exception("The THI for (%s, %s) failed", lat, lon)
        raise HTTPException(status_code=500) from e
    else:
        return result


@data_router.get("/api/linkeddata/thi/", dependencies=[Depends(authenticate_request)], response_model=JSONLDGraph)
async def get_thi_ld(
    request: Request,
    lat: float,
    lon: float,
):
    """The current THI for a location as OCSM linked data; 503 when OpenWeatherMap can't provide the weather."""
    try:
        result = await request.app.weather_app.get_thi(lat, lon, ocsm=True)
    except SourceError as e:
        # A clear reason (no API key, provider down): tell the caller instead of a bare 500.
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        logger.exception("The THI as linked data for (%s, %s) failed", lat, lon)
        raise HTTPException(status_code=500) from e
    else:
        return result


@data_router.get(
    "/api/data/uav-models/",
    dependencies=[Depends(authenticate_request)],
    response_model=List[UAVModelOut],
)
async def get_uav_models():
    """The drone models the flight forecast knows, by manufacturer and model, so forms can offer them."""
    uavs = await UAVModel.find_all().to_list()
    return sorted(uavs, key=lambda uav: (uav.manufacturer.lower(), uav.model.lower()))


async def parcel_drones(app, parcel_id: str) -> list[str]:
    """The drone models Farm Calendar lists on a parcel that this service knows, from the five-minute refresh
    (app.state.uavmodels); a parcel it has no drones for gives an empty list. Only the known models, so one
    unknown machine on the parcel doesn't fail the whole request."""
    listed = getattr(app.state, "uavmodels", {}).get(parcel_id.split(":")[-1], [])
    if not listed:
        return []
    known, _ = match_uav_models(listed, await UAVModel.find_all().to_list())
    return [uav.model for uav in known]


@data_router.get(
    "/api/data/flight-forecast5/",
    dependencies=[Depends(authenticate_request)],
    response_model=List[FlightStatusForecastResponse],
)
async def get_flight_forecast_for_all_uavs(
    request: Request,
    lat: float,
    lon: float,
    uavmodels: Annotated[list[str] | None, Query()] = None,
    status_filter: Annotated[list[str] | None, Query()] = None,
    parcel_id: str | None = None,
):
    """Flight conditions (OK, MARGINAL, NOT OK) every 3 hours for 5 days, for every drone model or those
    asked for, optionally only some statuses.

    With `parcel_id`, for the drones Farm Calendar lists on that parcel (as this service last read them,
    every five minutes), so a page needs no machine list of its own; an empty list when it has none.
    """
    if parcel_id:
        uavmodels = await parcel_drones(request.app, parcel_id)
        if not uavmodels:
            return []
    return await request.app.weather_app.get_flight_forecast_for_all_uavs(lat, lon, uavmodels, status_filter)

@data_router.get("/api/linkeddata/flight-forecast5/", dependencies=[Depends(authenticate_request)])
async def get_flight_forecast_for_all_uavs_ld(
    request: Request,
    lat: float,
    lon: float,
    uavmodels: Annotated[list[str] | None, Query()] = None,
    status_filter: Annotated[list[str] | None, Query()] = None,
    parcel_id: str | None = None,
):
    """The same flight conditions as OCSM linked data."""
    if parcel_id:
        uavmodels = await parcel_drones(request.app, parcel_id)
        if not uavmodels:
            return []
    return await request.app.weather_app.get_flight_forecast_for_all_uavs(lat, lon, uavmodels, status_filter, ocsm=True)


@data_router.get(
    "/api/data/flight-forecast5/{uavmodel}/",
    dependencies=[Depends(authenticate_request)],
    response_model=List[FlightStatusForecastResponse],
)
async def get_flight_forecast_for_uav(request: Request, lat: float, lon: float, uavmodel: str):
    """Flight conditions every 3 hours for 5 days for one drone model; 404 for a model it doesn't know."""
    return await request.app.weather_app.get_flight_forecast_for_uav(lat, lon, uavmodel)


@data_router.get("/api/linkeddata/flight-forecast5/{uavmodel}/", dependencies=[Depends(authenticate_request)])
async def get_flight_forecast_for_uav_ld(request: Request, lat: float, lon: float, uavmodel: str):
    """The same for one drone model as OCSM linked data."""
    return await request.app.weather_app.get_flight_forecast_for_uav(lat, lon, uavmodel, ocsm=True)


@data_router.get(
    "/api/data/spray-forecast/",
    dependencies=[Depends(authenticate_request)],
    response_model=List[SprayForecastResponse],
)
async def get_spray_forecast(request: Request, lat: float, lon: float):
    """Spraying conditions (optimal, marginal, unsuitable) every 3 hours for 5 days, with the status of each
    measurement.
    """
    return await request.app.weather_app.get_spray_forecast(lat, lon)


@data_router.get("/api/linkeddata/spray_forecast/", dependencies=[Depends(authenticate_request)])
async def get_spray_forecast_ld(request: Request, lat: float, lon: float):
    """The same spraying conditions as OCSM linked data."""
    return await request.app.weather_app.get_spray_forecast(lat, lon, ocsm=True)
