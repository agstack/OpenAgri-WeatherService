"""The hourly spray forecast rates the wind in the unit Open-Meteo sends, km/h (AgStack Weather #114): a 10 km/h
hour is fine to spray in, not an hour of 36 km/h. An hour without a value is answered as "unknown", not with a 500."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.schemas.history_data import HourlyObservationOut


def hour(n, wind_kmh):
    return HourlyObservationOut(timestamp=datetime(2026, 12, 28, n, tzinfo=timezone.utc), values={
        "temperature_2m": 20.0, "relative_humidity_2m": 55.0, "wind_speed_10m": wind_kmh, "precipitation": 0.0})


def forecast(*hours):
    provider = MagicMock()
    provider.get_hourly_forecast = AsyncMock(return_value=list(hours))
    return patch("src.api.api_v1.endpoints.forecast.WeatherClientFactory.get_provider", return_value=provider)


@pytest.mark.anyio
async def test_the_wind_is_taken_as_km_h(async_client, auth_headers):
    with forecast(hour(9, 10.0), hour(10, 20.0), hour(11, 30.0)):
        response = await async_client.get("/api/v1/forecast/hourly/spray/?lat=38.25&lon=21.74", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert [h["detailed_status"]["wind_status"] for h in response.json()] == ["optimal", "marginal", "unsuitable"]
    assert response.json()[0]["spray_conditions"] != "unsuitable"


@pytest.mark.anyio
@pytest.mark.parametrize("wind, expected", [(14.9, "optimal"), (15, "marginal"), (25, "marginal"), (25.1, "unsuitable")])
async def test_the_limits_of_the_readme_apply_to_the_real_wind(async_client, auth_headers, wind, expected):
    with forecast(hour(9, wind)):
        response = await async_client.get("/api/v1/forecast/hourly/spray/?lat=38.25&lon=21.74", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json()[0]["detailed_status"]["wind_status"] == expected


@pytest.mark.anyio
async def test_an_hour_without_a_value_is_unknown_and_the_others_still_come(async_client, auth_headers):
    missing = HourlyObservationOut(timestamp=datetime(2026, 12, 28, 10, tzinfo=timezone.utc), values={
        "temperature_2m": 20.0, "relative_humidity_2m": None, "wind_speed_10m": 5.0, "precipitation": 0.0})
    with forecast(hour(9, 5.0), missing, hour(11, 5.0)):
        response = await async_client.get("/api/v1/forecast/hourly/spray/?lat=38.25&lon=21.74", headers=auth_headers)
    assert response.status_code == 200, response.text
    statuses = [h["spray_conditions"] for h in response.json()]
    assert statuses[1] == "unknown" and statuses[0] != "unknown" and statuses[2] != "unknown"
    assert response.json()[1]["detailed_status"]["humidity"] == "missing"
