"""The hourly spray forecast rates the wind in the unit Open-Meteo sends, km/h (AgStack Weather #114): a 10 km/h
hour is fine to spray in, not an hour of 36 km/h."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.schemas.history_data import HourlyObservationOut


def hour(n, wind_kmh):
    return HourlyObservationOut(timestamp=datetime(2026, 12, 28, n, tzinfo=timezone.utc), values={
        "temperature_2m": 20.0, "relative_humidity_2m": 55.0, "wind_speed_10m": wind_kmh, "precipitation": 0.0})


@pytest.mark.anyio
async def test_the_wind_is_taken_as_km_h(async_client, auth_headers):
    provider = MagicMock()
    provider.get_hourly_forecast = AsyncMock(return_value=[hour(9, 10.0), hour(10, 20.0), hour(11, 30.0)])
    with patch("src.api.api_v1.endpoints.forecast.WeatherClientFactory.get_provider", return_value=provider):
        response = await async_client.get("/api/v1/forecast/hourly/spray/?lat=38.25&lon=21.74", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert [h["detailed_status"]["wind_status"] for h in response.json()] == ["optimal", "marginal", "unsuitable"]
    assert response.json()[0]["spray_conditions"] != "unsuitable"
