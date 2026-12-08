"""Schemas of drone models and their flight forecast."""

from datetime import datetime
from typing import Dict, List

from pydantic import BaseModel

from src.schemas.point import GeoJSONOut

class FlightStatusForecastResponse(BaseModel):
    """The flight status of a drone model at a location and time, with the weather it was decided from."""
    timestamp: datetime
    uav_model: str
    status: str
    weather_source: str
    location: GeoJSONOut
    weather_params: Dict[str, float]

class FlightForecastListResponse(BaseModel):
    """A list of flight forecasts."""
    forecasts: List[FlightStatusForecastResponse]


class UAVModelOut(BaseModel):
    """A drone model the flight forecast knows, with its flight limits."""
    manufacturer: str
    model: str
    min_operating_temp: float
    max_operating_temp: float
    max_wind_speed: float
    precipitation_tolerance: float
