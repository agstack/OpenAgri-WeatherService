"""Data access: points, predictions, current weather and cached locations in MongoDB."""

from datetime import datetime, timedelta, timezone
import logging
from typing import List, Optional

from beanie.odm.operators.find.logical import And

from src.core import config
from src.models.point import Point, GeoJSON, PointTypeEnum, GeoJSONTypeEnum
from src.models.prediction import Prediction
from src.models.weather_data import WeatherData
from src.models.history_data import CachedLocation, DailyHistory


logger = logging.getLogger(__name__)

class Dao():

    """Queries and writes the service's documents."""
    def __init__(self, db_client):
        self.db = db_client

    async def find_point(self, lat: float, lon: float) -> Optional[Point]:
        """The point at these coordinates, or None."""
        return await Point.find_one(
            And(Point.location.coordinates == [lat, lon], Point.location.type == GeoJSONTypeEnum.POINT)
        )

    async def find_or_create_point(self, lat: float, lon: float) -> Point:
        """The point at these coordinates, created and saved when there is none."""
        point = await self.find_point(lat, lon)
        if point:
            return point
        return await Point(**{
            'type': PointTypeEnum.POI,
            'location': GeoJSON(**{'coordinates': [lat, lon], 'type': GeoJSONTypeEnum.POINT}),
        }).create()

    async def find_predictions_for_point(self, lat, lon) -> List[Prediction]:
        """The predictions for these coordinates made in the last 3 hours; an empty list when there are none."""
        point = await Point.find_one(
            And(Point.location.coordinates == [lat, lon], Point.location.type == GeoJSONTypeEnum.POINT)
        )
        if not point:
            return []

        logger.debug("Location was cached")
        three_hours_ago = datetime.utcnow() - timedelta(hours=3)
        return await Prediction.find(
            Prediction.spatial_entity == point, Prediction.created_at >= three_hours_ago
        ).to_list()


    async def find_weather_data_for_point(self, lat, lon) -> Optional[WeatherData]:
        """The current weather saved for these coordinates within CURRENT_WEATHER_DATA_CACHE_TIME hours, or None."""
        point = await Point.find_one(
            And(Point.location.coordinates == [lat, lon], Point.location.type == GeoJSONTypeEnum.POINT)
        )
        if not point:
            return None

        logger.debug("Location was cached")
        three_hours_ago = datetime.utcnow() - timedelta(hours=config.CURRENT_WEATHER_DATA_CACHE_TIME)
        return await WeatherData.find_one(
            WeatherData.spatial_entity == point, WeatherData.created_at >= three_hours_ago
        )

    async def save_weather_data_for_point(self, point: Point, **kwargs) -> WeatherData:
        """Saves the weather data and THI for the point and returns it."""
        return await WeatherData(spatial_entity=point, **kwargs).create()


async def find_location_nearby(lat: float, lon: float, radius_m: int):
    """The cached location within radius_m metres of these coordinates, or None."""
    point = {"type": "Point", "coordinates": [lon, lat]}
    return await CachedLocation.find_one({
        "location": {
            "$near": {
                "$geometry": point,
                "$maxDistance": radius_m
            }
        }
    })

async def update_sliding_window(lon, lat, oldest, yesterday, daily):
        """Moves a location's daily history one day on: drops `oldest` and adds yesterday's values.

        Yesterday's values replace any already stored for that day, so a day is never in the list twice.
        """
        # 1. Pull the old observation, and yesterday's when it is already there
        await DailyHistory.find(
            {
                "location.coordinates": [lon, lat],
                "observations.date": {"$in": [oldest, yesterday]}
            }
        ).update_many(
            {"$pull": {"observations": {"date": {"$in": [oldest, yesterday]}}}}
        )

        # 2. Push the new observation and update other fields
        await DailyHistory.find(
            {
                "location.coordinates": [lon, lat]
            }
        ).update_many(
            {
                "$push": {"observations": daily[0].model_dump()},
                "$set": {
                    "date_range.end": yesterday,
                    "fetched_at": datetime.now(timezone.utc)
                }
            }
        )
