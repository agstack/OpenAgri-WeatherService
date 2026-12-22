"""Current weather readings."""

from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from beanie import Document
from pydantic import Field
from pymongo import ASCENDING, IndexModel

from src.models.point import Point


class WeatherData(Document):
    """The current weather at a point (OpenWeatherMap's answer) and its THI."""
    id: UUID = Field(default_factory=uuid4)
    created_at: datetime = Field(default_factory=datetime.now) # type: ignore
    spatial_entity: Point
    data: dict
    thi: Optional[float] = None

    class Config:
        """Enums are stored by value; an example for the API description."""
        use_enum_values = True
        json_schema_extra = {
            "example": {
                "id": "bad6cd67-638f-42d8-82b8-d4d191174dd6",
                "spatial_entity": {
                    "id": "0b1b7964-8f89-465c-a8b2-3d50a53459e0",
                    "type": "Point",
                    "location": {
                        "coordinates": [39.14367, 45.3123]
                    }
                },
                "data": {},
                "thi": 42.0
            }
        }

    class Settings:
        """The collection and its expiry index."""
        name = "weather_data"
        indexes = [
            # Forecasts are a cache (reused for a few hours, see the Dao); Mongo drops a document a day after it
            # was written, so the collection stops growing and the lookup by created_at has an index.
            IndexModel([("created_at", ASCENDING)], expireAfterSeconds=86400),
        ]
