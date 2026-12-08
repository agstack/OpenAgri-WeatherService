"""
What the service does when something fails: errors are logged with a clear message and passed on instead of being
swallowed, the logs never show the OpenWeatherMap key or GateKeeper's token, and the locations API lists only the
locations it really added.

Nothing leaves the test: the HTTP calls, the database and GateKeeper are replaced by fakes.
"""
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi import HTTPException

import src.core.app as core_app
from src.core import config
from src.external_services import openweathermap as owm_module
from src.external_services.interoperability import InteroperabilitySchema
from src.external_services.openmeteo import _upstream_reason
from src.external_services.openweathermap import SourceError
from src.openagri_services.base import MicroserviceClient

KEY = "test-key-not-a-secret"  # the key tests/conftest.py sets


def _status_error(status: int, url: str) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", url)
    return httpx.HTTPStatusError("failed", request=request, response=httpx.Response(status, request=request))


def _owm_error(status: int = 401) -> httpx.HTTPStatusError:
    url = f"http://api.openweathermap.org/data/2.5/forecast?lat=1&lon=2&appid={KEY}"
    error = _status_error(status, url)
    error.args = (f"Client error '{status}' for url '{url}'",)  # httpx's own message names the address
    return error


# ─── OpenWeatherMap: clear errors, and the key stays out of the log ──────────

@pytest.mark.anyio
@pytest.mark.parametrize("method", ["get_weather_forecast5days", "get_weather"])
async def test_a_refused_key_is_explained_and_not_logged(openweathermap_srv, caplog, method):
    openweathermap_srv.dao.find_predictions_for_point.return_value = []
    openweathermap_srv.dao.find_weather_data_for_point.return_value = None
    with patch.object(owm_module.config, "OPENWEATHERMAP_API_KEY", KEY), \
            patch("src.external_services.openweathermap.utils.http_get", AsyncMock(side_effect=_owm_error(401))), \
            caplog.at_level(logging.DEBUG), pytest.raises(SourceError) as error:
        await getattr(openweathermap_srv, method)(1.0, 2.0)
    assert "refused the API key (401)" in str(error.value)
    assert "OpenWeatherMap request failed" in caplog.text
    assert KEY not in caplog.text  # httpx's message, with the address and the key, used to be logged


@pytest.mark.anyio
async def test_the_flight_forecast_keeps_the_key_out_of_the_log_too(openweathermap_srv, caplog):
    openweathermap_srv.ensure_forecast_for_uavs_and_location = AsyncMock(side_effect=_owm_error(500))
    with caplog.at_level(logging.DEBUG), pytest.raises(HTTPException) as error:
        await openweathermap_srv.get_flight_forecast_for_uav(1.0, 2.0, "Mavic 3")
    assert error.value.status_code == 502
    assert KEY not in caplog.text


@pytest.mark.anyio
async def test_an_unreadable_forecast_is_reported_instead_of_returning_none(openweathermap_srv, caplog):
    point = SimpleNamespace(id="point-1")
    with caplog.at_level(logging.ERROR), pytest.raises(KeyError):
        await openweathermap_srv.parseForecast5dayResponse(point, {"no list": []})
    assert "couldn't be read" in caplog.text


def test_a_failed_linked_data_conversion_is_reported_instead_of_returning_none(caplog):
    broken = [SimpleNamespace(timestamp=None, measurement_type="ambient_temperature", value=1.0, id="p1")]
    with caplog.at_level(logging.ERROR), pytest.raises(Exception):
        InteroperabilitySchema.predictions_to_jsonld(broken, spatial_entity=None)
    assert "couldn't be converted to linked data" in caplog.text


# ─── endpoints ───────────────────────────────────────────────────────────────

@pytest.mark.anyio
async def test_an_unknown_drone_model_is_a_404_without_an_error_in_the_log(async_client, jwt_token, caplog):
    with caplog.at_level(logging.ERROR):
        r = await async_client.get("/api/data/flight-forecast5/Nope/?lat=1&lon=2",
                                   headers={"Authorization": f"Bearer {jwt_token}"})
    assert r.status_code == 404
    assert not [rec for rec in caplog.records if rec.levelno >= logging.ERROR]  # it used to be logged with a traceback


@pytest.mark.anyio
async def test_each_new_location_is_listed_once_and_one_that_failed_is_left_out(async_client, jwt_token):
    calls = []

    async def fetch(lat, lon, variables):
        calls.append((lat, lon))
        if lat == 45.5:
            raise HTTPException(status_code=502, detail="Could not reach Open-Meteo.")

    body = {"locations": [{"name": "Kouter", "lat": 50.95, "lon": 3.03}, {"name": "Alps", "lat": 45.5, "lon": 7.7},
                          {"name": "Vine", "lat": 40.65, "lon": 22.95}]}
    with patch("src.api.api_v1.endpoints.locations.fetch_and_cache_last_month", fetch):
        r = await async_client.post("/api/v1/locations/locations/", json=body,
                                    headers={"Authorization": f"Bearer {jwt_token}"})
    assert r.status_code == 200
    assert [loc["name"] for loc in r.json()] == ["Kouter", "Vine"]  # was Kouter, Kouter, Alps, Vine, Vine
    stored = await async_client.get("/api/v1/locations/locations/", headers={"Authorization": f"Bearer {jwt_token}"})
    assert sorted(loc["name"] for loc in stored.json()) == ["Kouter", "Vine"]
    assert len(calls) == 3


@pytest.mark.anyio
async def test_deleting_a_location_logs_a_scheduler_problem_and_still_deletes(async_client, jwt_token, caplog):
    headers = {"Authorization": f"Bearer {jwt_token}"}
    with patch("src.api.api_v1.endpoints.locations.fetch_and_cache_last_month", AsyncMock()):
        added = await async_client.post("/api/v1/locations/locations/", headers=headers,
                                        json={"locations": [{"name": "Kouter", "lat": 50.95, "lon": 3.03}]})
    location_id = added.json()[0]["id"]
    with patch("src.api.api_v1.endpoints.locations.scheduler.get_job", side_effect=RuntimeError("scheduler gone")), \
            caplog.at_level(logging.ERROR):
        r = await async_client.delete(f"/api/v1/locations/locations/{location_id}/", headers=headers)
    assert r.status_code == 200
    assert "Couldn't remove the scheduled update update_sliding_50.95_3.03" in caplog.text  # it was silently ignored
    assert (await async_client.get("/api/v1/locations/locations/", headers=headers)).json() == []


# ─── start-up and the other services ─────────────────────────────────────────

@pytest.mark.anyio
async def test_the_gatekeeper_token_is_not_logged_at_start_up(monkeypatch, caplog):
    monkeypatch.setattr(config, "GATEKEEPER_URL", "http://gatekeeper:8001/")
    app = core_app.Application()
    handler = next(h for h in app.router.on_startup if getattr(h, "func", None).__name__ == "register_routes")
    monkeypatch.setattr(core_app, "create_gk_jwt_tokens", AsyncMock(return_value=("the-access-token", "refresh")))
    gatekeeper = MagicMock(gk_service_directory=AsyncMock(return_value=[]), gk_service_register=AsyncMock(),
                           gk_logout=AsyncMock())
    monkeypatch.setattr(core_app, "GatekeeperServiceClient", lambda _app: gatekeeper)
    with caplog.at_level(logging.DEBUG):
        await handler()
    assert "Signed in to GateKeeper" in caplog.text
    assert "the-access-token" not in caplog.text  # it used to be logged at DEBUG level, which FMIS runs at
    assert gatekeeper.gk_service_register.await_count > 20


@pytest.mark.anyio
async def test_a_service_error_without_json_keeps_its_cause():
    app = SimpleNamespace(state=SimpleNamespace(access_token="token"))
    client = MicroserviceClient("http://farmcalendar", "farmcalendar", app)
    error_response = httpx.Response(500, text="<html>oops</html>", request=httpx.Request("GET", "http://x"))
    client.client = MagicMock(request=AsyncMock(return_value=error_response))
    with pytest.raises(HTTPException) as error:
        await client.get("/api/v1/Farm/")
    assert error.value.status_code == 500
    assert isinstance(error.value.__cause__, httpx.HTTPStatusError)

    client.client = MagicMock(request=AsyncMock(side_effect=httpx.ConnectError("refused")))
    with pytest.raises(HTTPException) as error:
        await client.get("/api/v1/Farm/")
    assert error.value.status_code == 503
    assert isinstance(error.value.__cause__, httpx.ConnectError)


def test_open_meteo_reasons_that_are_not_json_are_shown_as_the_status():
    request = httpx.Request("GET", "https://api.open-meteo.com/v1/forecast")
    assert _upstream_reason(httpx.Response(502, text="Bad gateway", request=request)) == "HTTP 502"
    assert _upstream_reason(httpx.Response(400, json=["not", "an object"], request=request)) == "HTTP 400"
    assert _upstream_reason(httpx.Response(400, json={"reason": "Bad date"}, request=request)) == "Bad date"
