"""Schemas of current weather and THI."""

from uuid import UUID
from pydantic import BaseModel

from src.schemas.point import PointOut


class WeatherDataOut(BaseModel):
    """The current weather at a point."""
    id: UUID
    spatial_entity: PointOut
    data: dict


class THIDataOut(BaseModel):
    """The current THI at a point."""
    id: UUID
    spatial_entity: PointOut
    thi: float
