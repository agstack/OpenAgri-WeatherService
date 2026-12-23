"""#68: the flight forecast for one parcel's drones, so a page needs no machine list of its own."""
from unittest.mock import AsyncMock, patch

import pytest

from src.models.uav import UAVModel
from tests.core.test_uav_matching import owm_forecast


@pytest.fixture
async def known_drone(app):
    await UAVModel(model="Mavic Pro", manufacturer="DJI", min_operating_temp=0, max_operating_temp=40,
                   max_wind_speed=10, precipitation_tolerance=0).insert()
    app.weather_app.setup_dao(app.dao)


@pytest.mark.anyio
async def test_a_parcel_gets_its_own_known_drones_only(app, async_client, auth_headers, known_drone):
    app.state.uavmodels = {"p1": ["mavic pro", "Tractor X"], "p2": ["Mavic Pro"]}
    with patch("src.external_services.openweathermap.utils.http_get", AsyncMock(return_value=owm_forecast())):
        response = await async_client.get("/api/data/flight-forecast5/", params={"lat": 38.25, "lon": 21.74, "parcel_id": "p1"},
                                          headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json() and {row["uav_model"] for row in response.json()} == {"Mavic Pro"}


@pytest.mark.anyio
async def test_a_parcel_without_drones_or_an_unknown_parcel_gets_an_empty_list(app, async_client, auth_headers, known_drone):
    app.state.uavmodels = {"p1": ["Tractor X"]}
    for parcel in ("p1", "urn:farmcalendar:Parcel:nobody"):
        response = await async_client.get("/api/data/flight-forecast5/", params={"lat": 38.25, "lon": 21.74, "parcel_id": parcel},
                                          headers=auth_headers)
        assert response.status_code == 200, response.text
        assert response.json() == []
