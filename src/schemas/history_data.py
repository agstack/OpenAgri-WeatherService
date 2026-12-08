"""Schemas of cached locations and weather history."""

from datetime import date, datetime
from pydantic import BaseModel
from typing import Dict, List, Optional, Union


class CachedLocationIn(BaseModel):
    """A location to cache: a name and its coordinates."""
    name: Optional[str]
    lat: float
    lon: float


class CachedLocationsIn(BaseModel):
    """Locations to cache."""
    locations: List[CachedLocationIn]


class CachedLocationOut(BaseModel):
    """A cached location."""
    id: str
    name: Optional[str]
    lat: float
    lon: float
    created_at: str

class HourlyQuery(BaseModel):
    """A period, a location, the variables and the radius (km) within which a cached location is used."""
    lat: float
    lon: float
    start: date
    end: date
    variables: List[str]
    radius_km: float = 10.0


class HourlyObservationOut(BaseModel):
    """The values of one hour."""
    timestamp: datetime
    values: Dict[str, Union[float | None]]

class HourlyResponse(BaseModel):
    """Hourly values for a location, and where they came from."""
    location: Dict[str, float]
    data: List[HourlyObservationOut]
    source: str

class DailyQuery(BaseModel):
    """A period, a location, the variables and the radius (km) within which a cached location is used."""
    lat: float
    lon: float
    start: date
    end: date
    variables: List[str]
    radius_km: float = 10.0


class DailyObservationOut(BaseModel):
    """The values of one day."""
    date: date
    values: Dict[str, Union[float | None]]


class DailyResponse(BaseModel):
    """Daily values for a location, and where they came from."""
    location: Dict[str, float]
    data: List[DailyObservationOut]
    source: str
