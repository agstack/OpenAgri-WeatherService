"""Drone models and their flight condition forecasts."""

from datetime import datetime
from enum import Enum
from typing import Dict

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, IndexModel

from src.models.point import GeoJSON


class FlightStatus(str, Enum):
    """Whether a drone can fly in the forecast weather."""
    OK = "OK"
    NOT_OK = "NOT OK"
    MARGINAL = "MARGINAL"

class FlyStatus(Document):
    """The flight conditions of a drone model at a location and time."""
    created_at: datetime = Field(default_factory=datetime.now)
    timestamp: datetime
    uav_model: str
    status: FlightStatus  # OK, NOT OK, MARGINAL
    weather_source: str
    location: GeoJSON
    weather_params: Dict[str, float]

    class Config:
        """Enums are stored by value; an example for the API description."""
        use_enum_values = True
        json_schema_extra = {
            "example": {
                "created_at": "2024-10-30T09:00:00+00:00",
                "timestamp": "2024-11-01T09:00:00+00:00",
                "uav_model": "DJI Mavic Air 2",
                "status": "good",
                "weather_source": "openweathermaps",
                "location": {
                    "type": "Point",
                    "coordinates": [66.33, 43.22]  # [lat, lon]
                },
                "weather_params": {
                    "temp": 13.39,
                    "pressure": 1014,
                    "humidity": 91,
                    "wind": 6,
                    "gusts": 6,
                    "precipitation": 0
                }
            }
        }

    class Settings:
        """The collection and its expiry index."""
        name = "fly_status"
        indexes = [
            # Forecasts are a cache (reused for a few hours, see the Dao); Mongo drops a document a day after it
            # was written, so the collection stops growing and the lookup by created_at has an index.
            IndexModel([("created_at", ASCENDING)], expireAfterSeconds=86400),
        ]


class UAVModel(Document):
    """A drone model with its operating limits (temperature, wind, rain)."""
    model: str
    manufacturer: str
    min_operating_temp: float
    max_operating_temp: float
    max_wind_speed: float
    precipitation_tolerance: float
    notes: str | None = None

    class Config:
        """Enums are stored by value."""
        use_enum_values = True

    class Settings:
        """The collection."""
        name = "uav_models"
