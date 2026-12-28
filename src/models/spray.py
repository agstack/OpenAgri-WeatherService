"""Spraying condition forecasts."""

from datetime import datetime
from enum import Enum
from typing import Dict

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, IndexModel

from src.models.point import GeoJSON


class SprayStatus(str, Enum):
    """How suitable the weather is for spraying."""
    OPTIMAL = "optimal"
    MARGINAL = "marginal"
    UNSUITABLE = "unsuitable"
    # An hour of the hourly forecast for which Open-Meteo sent no value; the detailed status says which one.
    UNKNOWN = "unknown"


class SprayForecast(Document):
    """The spraying conditions at a location and time, with the status of each measurement."""
    created_at: datetime = Field(default_factory=datetime.now)
    timestamp: datetime
    source: str
    location: GeoJSON
    spray_conditions: SprayStatus  # "optimal", "marginal", "unsuitable"
    detailed_status: Dict[str, str]  # Explanation for spray conditions

    class Settings:
        """The collection and its expiry index."""
        collection = "spray_forecasts"
        indexes = [
            # Forecasts are a cache (reused for a few hours, see the Dao); Mongo drops a document a day after it
            # was written, so the collection stops growing and the lookup by created_at has an index.
            IndexModel([("created_at", ASCENDING)], expireAfterSeconds=86400),
        ]
