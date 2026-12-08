"""The OCSM building blocks shared by the linked-data answers."""

from pydantic import BaseModel, Field
from typing import List, Union, Optional
from datetime import datetime


class JSONLDGraph(BaseModel):
    """A JSON-LD document: its @context and @graph."""
    context: List[Union[str, dict]] = Field(..., alias="@context")
    graph: List[dict] = Field(..., alias="@graph")


class GeoJSON(BaseModel):
    """A GeoJSON point (longitude first)."""
    type: str = "Point"
    coordinates: List[float]  # [longitude, latitude]


class FeatureOfInterest(BaseModel):
    """The place an observation is about."""
    id: str = Field(..., alias="@id")
    type: List[str] = Field(["FeatureOfInterest", "Point"], alias="@type")
    lon: float
    lat: float


class Sensor(BaseModel):
    """What made an observation."""
    id: str = Field(..., alias="@id")
    type: List[str] = Field(["Sensor"], alias="@type")
    name: str


class Observation(BaseModel):
    """An observation: what was observed, where, by what, and its result."""
    id: str = Field(..., alias="@id")
    type: List[str] = Field(..., alias="@type")
    description: str
    hasFeatureOfInterest: str
    madeBySensor: Optional[str] = None
    weatherSource: str
    resultTime: datetime
    phenomenonTime: datetime


class Result(BaseModel):
    """The result of an observation."""
    id: str = Field(..., alias="@id")
    type: List[str] = Field(..., alias="@type")
