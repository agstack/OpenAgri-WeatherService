"""The hourly spray forecast answers the location in GeoJSON order, longitude first:
a farm at lat 38.25, lon 21.74 is at coordinates [21.74, 38.25], not [38.25, 21.74]."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.schemas.history_data import HourlyObservationOut


def hour(n):
    return HourlyObservationOut(timestamp=datetime(2026, 12, 28, n, tzinfo=timezone.utc), values={
        "temperature_2m": 20.0, "relative_humidity_2m": 55.0, "wind_speed_10m": 10.0, "precipitation": 0.0})


def forecast(*hours):
    provider = MagicMock()
    provider.get_hourly_forecast = AsyncMock(return_value=list(hours))
    return patch("src.api.api_v1.endpoints.forecast.WeatherClientFactory.get_provider", return_value=provider)


@pytest.mark.anyio
async def test_the_location_is_longitude_first(async_client, auth_headers):
    with forecast(hour(9)):
        response = await async_client.get("/api/v1/forecast/hourly/spray/?lat=38.25&lon=21.74", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json()[0]["location"]["coordinates"] == [21.74, 38.25]
