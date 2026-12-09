"""Schemas of points."""

from pydantic import BaseModel

from src.models.point import GeoJSONTypeEnum


class GeoJSONOut(BaseModel):
    """A GeoJSON geometry."""
    type: GeoJSONTypeEnum
    coordinates: list


class PointOut(BaseModel):
    """A point's location."""
    location: GeoJSONOut
