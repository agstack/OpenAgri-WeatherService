"""Spraying condition forecasts."""

from datetime import datetime
from enum import Enum
from typing import Dict

from beanie import Document
from pydantic import Field

from src.models.point import GeoJSON


class SprayStatus(str, Enum):
    """How suitable the weather is for spraying."""
    OPTIMAL = "optimal"
    MARGINAL = "marginal"
    UNSUITABLE = "unsuitable"


class SprayForecast(Document):
    """The spraying conditions at a location and time, with the status of each measurement."""
    created_at: datetime = Field(default_factory=datetime.now)
    timestamp: datetime
    source: str
    location: GeoJSON
    spray_conditions: SprayStatus  # "optimal", "marginal", "unsuitable"
    detailed_status: Dict[str, str]  # Explanation for spray conditions

    class Settings:
        """The collection."""
        collection = "spray_forecasts"
