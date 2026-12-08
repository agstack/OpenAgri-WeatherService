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
from src.schemas.weather_data import THIDataOut, WeatherDataOut


logger = logging.getLogger(__name__)

data_router = APIRouter()


# Fetches the 5-day weather forecast for a given latitude and longitude.
# If an error occurs, a 500 HTTP exception is raised.
# Returns the forecast data if successful.
@data_router.get("/api/data/forecast5/", dependencies=[Depends(authenticate_request)], response_model=List[PredictionOut])
async def get_weather_forecast5days(
    request: Request,
    lat: float,
    lon: float,
):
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


# Fetches the 5-day weather forecast in JSON-LD format for a given latitude and longitude.
# If an error occurs, a 500 HTTP exception is raised.
# Returns the forecast data in json-ld format if successful.
@data_router.get("/api/linkeddata/forecast5/", dependencies=[Depends(authenticate_request)])
async def get_weather_forecast5days_ld(
    request: Request,
    lat: float,
    lon: float,
):
    try:
        result = await request.app.weather_app.get_weather_forecast5days_ld(lat, lon)
    except Exception as e:
        logger.exception("The 5-day forecast as linked data for (%s, %s) failed", lat, lon)
        raise HTTPException(status_code=500, detail="Internal Server Error") from e
    else:
        return result


# Fetches the current weather data for a given latitude and longitude.
# If an error occurs, a 500 HTTP exception is raised.
# Returns the weather data if successful.
@data_router.get("/api/data/weather/", dependencies=[Depends(authenticate_request)], response_model=WeatherDataOut, response_model_include={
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
    try:
        result = await request.app.weather_app.get_weather(lat, lon)
    except Exception as e:
        logger.exception("The current weather for (%s, %s) failed", lat, lon)
        raise HTTPException(status_code=500, detail="Internal Server Error") from e
    else:
        return result


# Calculates the current Temperature-Humidity Index (THI) for a given latitude and longitude.
# If an error occurs, a 500 HTTP exception is raised.
# Returns the THI data if successful.
@data_router.get("/api/data/thi/", dependencies=[Depends(authenticate_request)], response_model=THIDataOut)
async def get_thi(
    request: Request,
    lat: float,
    lon: float,
):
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


# Calculates the current Temperature-Humidity Index (THI) for a given latitude and longitude.
# If an error occurs, a 500 HTTP exception is raised.
# Returns the THI data if successful.
@data_router.get("/api/linkeddata/thi/", dependencies=[Depends(authenticate_request)], response_model=JSONLDGraph)
async def get_thi_ld(
    request: Request,
    lat: float,
    lon: float,
):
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


# The drone models the flight forecast knows (the drone list), so forms can offer them
@data_router.get("/api/data/uav-models/", dependencies=[Depends(authenticate_request)], response_model=List[UAVModelOut])
async def get_uav_models():
    uavs = await UAVModel.find_all().to_list()
    return sorted(uavs, key=lambda uav: (uav.manufacturer.lower(), uav.model.lower()))


# Forecasts suitable UAV flight conditions for all drones
@data_router.get("/api/data/flight-forecast5/", dependencies=[Depends(authenticate_request)], response_model=List[FlightStatusForecastResponse])
async def get_flight_forecast_for_all_uavs(
    request: Request,
    lat: float,
    lon: float,
    uavmodels: Annotated[list[str] | None, Query()] = None,
    status_filter: Annotated[list[str] | None, Query()] = None,
):
    return await request.app.weather_app.get_flight_forecast_for_all_uavs(lat, lon, uavmodels, status_filter)

# Forecasts suitable UAV flight conditions for all drones
# Get results in OCSM
@data_router.get("/api/linkeddata/flight-forecast5/", dependencies=[Depends(authenticate_request)])
async def get_flight_forecast_for_all_uavs_ld(
    request: Request,
    lat: float,
    lon: float,
    uavmodels: Annotated[list[str] | None, Query()] = None,
    status_filter: Annotated[list[str] | None, Query()] = None,
):
    return await request.app.weather_app.get_flight_forecast_for_all_uavs(lat, lon, uavmodels, status_filter, ocsm=True)


# Get flight forecast for a specifiv UAV model
@data_router.get("/api/data/flight-forecast5/{uavmodel}/", dependencies=[Depends(authenticate_request)], response_model=List[FlightStatusForecastResponse])
async def get_flight_forecast_for_uav(request: Request, lat: float, lon: float, uavmodel: str):
    return await request.app.weather_app.get_flight_forecast_for_uav(lat, lon, uavmodel)


# Get flight forecast for a specifiv UAV model
# Get results in OCSM
@data_router.get("/api/linkeddata/flight-forecast5/{uavmodel}/", dependencies=[Depends(authenticate_request)])
async def get_flight_forecast_for_uav_ld(request: Request, lat: float, lon: float, uavmodel: str):
    return await request.app.weather_app.get_flight_forecast_for_uav(lat, lon, uavmodel, ocsm=True)


# Forecast suitability of spray conditions
@data_router.get("/api/data/spray-forecast/", dependencies=[Depends(authenticate_request)], response_model=List[SprayForecastResponse])
async def get_spray_forecast(request: Request, lat: float, lon: float):
    return await request.app.weather_app.get_spray_forecast(lat, lon)


# Forecast suitability of spray conditions
# Response in OCSM JSON-LD
@data_router.get("/api/linkeddata/spray_forecast/", dependencies=[Depends(authenticate_request)])
async def get_spray_forecast_ld(request: Request, lat: float, lon: float):
    return await request.app.weather_app.get_spray_forecast(lat, lon, ocsm=True)
