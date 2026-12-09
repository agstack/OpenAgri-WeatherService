"""Cached locations and their weather history."""

from beanie import Document
from pydantic import BaseModel, Field
from typing import Dict, List, Optional, Union
from datetime import datetime, timezone, date

from pymongo import GEOSPHERE, IndexModel


def get_utc_now():
    """The current time in UTC."""
    return datetime.now(timezone.utc)


class CachedLocation(Document):
    """A location whose past month of weather is kept and refreshed daily."""
    name: Optional[str]
    location: dict = Field(..., description="GeoJSON Point: { type: 'Point', coordinates: [lon, lat] }")
    created_at: datetime = Field(default_factory=get_utc_now)

    class Settings:
        """The collection and its geographic index."""
        name = "cached_locations"
        indexes = [
            IndexModel([("location", GEOSPHERE)])
        ]

class HourlyObservation(BaseModel):
    """The values of one hour."""
    timestamp: datetime
    values: Dict[str, Union[float | None]]

class HourlyHistory(Document):
    """One day of hourly values at a location."""
    type: str = Field(default="historical")
    granularity: str = Field(default="hourly")
    location: Dict = Field(..., description="GeoJSON Point")
    date: date
    observations: List[HourlyObservation]
    fetched_at: datetime
    source: str = "open-meteo"

    class Settings:
        """The collection and its geographic index."""
        name = "weather_history_hourly"
        indexes = [
            IndexModel([("location", GEOSPHERE)])
        ]

class DailyObservation(BaseModel):
    """The values of one day."""
    date: date
    values: Dict[str, Union[float | None]]


class DailyHistory(Document):
    """The daily values of a location over a period."""
    type: str = Field(default="historical")
    granularity: str = Field(default="daily")
    location: Dict = Field(..., description="GeoJSON Point")
    date_range: Dict[str, date]
    observations: List[DailyObservation]
    fetched_at: datetime
    source: str = "open-meteo"

    class Settings:
        """The collection and its geographic index."""
        name = "weather_history_daily"
        indexes = [
            IndexModel([("location", GEOSPHERE)])
        ]
