"""
Open-Meteo errors must reach the caller as clear HTTP errors, never as a 500:
400 when Open-Meteo refuses the request (e.g. a date outside its range),
502 when Open-Meteo fails, is rate-limited, can't be reached or answers with something unreadable.
"""

from datetime import date
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import HTTPException

from src.external_services.openmeteo import OpenMeteoClient

RealAsyncClient = httpx.AsyncClient

OUT_OF_RANGE = {
    "error": True,
    "reason": "Parameter 'start_date' is out of allowed range from 1940-01-01 to 2026-12-03",
}

DAILY_QUERY = {
    "lat": 38.31,
    "lon": 23.73,
    "start": "2030-01-01",
    "end": "2030-01-02",
    "variables": ["temperature_2m_max"],
    "radius_km": 10.0,
}


def upstream(handler):
    """Makes Open-Meteo calls go to `handler` instead of the internet."""
    return patch(
        "src.external_services.openmeteo.httpx.AsyncClient",
        lambda *args, **kwargs: RealAsyncClient(transport=httpx.MockTransport(handler)),
    )


def answer(status, **kwargs):
    return lambda request: httpx.Response(status, **kwargs)


def fail_with(exc_class):
    def handler(request):
        raise exc_class("simulated", request=request)
    return handler


async def fetch_daily():
    return await OpenMeteoClient().get_daily_history(
        lat=38.31, lon=23.73, start=date(2030, 1, 1), end=date(2030, 1, 2),
        variables=["temperature_2m_max"],
    )


class TestOpenMeteoUpstreamErrors:

    @pytest.mark.anyio
    async def test_refused_request_is_400_with_open_meteo_reason(self):
        with upstream(answer(400, json=OUT_OF_RANGE)):
            with pytest.raises(HTTPException) as exc:
                await fetch_daily()
        assert exc.value.status_code == 400
        assert "start_date' is out of allowed range" in exc.value.detail

    @pytest.mark.anyio
    async def test_refused_request_without_reason_mentions_status(self):
        with upstream(answer(422, text="unprocessable")):
            with pytest.raises(HTTPException) as exc:
                await fetch_daily()
        assert exc.value.status_code == 400
        assert "HTTP 422" in exc.value.detail

    @pytest.mark.anyio
    @pytest.mark.parametrize("status", [500, 503, 429, 404])
    async def test_upstream_failure_or_rate_limit_is_502(self, status):
        with upstream(answer(status, text="upstream trouble")):
            with pytest.raises(HTTPException) as exc:
                await fetch_daily()
        assert exc.value.status_code == 502
        assert f"HTTP {status}" in exc.value.detail

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        "exc_class", [httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError]
    )
    async def test_unreachable_upstream_is_502(self, exc_class):
        with upstream(fail_with(exc_class)):
            with pytest.raises(HTTPException) as exc:
                await fetch_daily()
        assert exc.value.status_code == 502
        assert "Could not reach Open-Meteo" in exc.value.detail

    @pytest.mark.anyio
    async def test_unreadable_answer_is_502(self):
        with upstream(answer(200, text="<html>maintenance</html>")):
            with pytest.raises(HTTPException) as exc:
                await fetch_daily()
        assert exc.value.status_code == 502

    @pytest.mark.anyio
    async def test_success_still_parses(self):
        body = {"daily": {"time": ["2030-01-01"], "temperature_2m_max": [12.5]}}
        with upstream(answer(200, json=body)):
            result = await fetch_daily()
        assert result[0].values["temperature_2m_max"] == 12.5


class TestRoutesPassUpstreamErrorsOn:

    @pytest.mark.anyio
    async def test_daily_history_out_of_range_date_is_400_not_500(self, async_client, auth_headers):
        with patch(
            "src.api.api_v1.endpoints.history.DailyHistory.find_one",
            new_callable=AsyncMock,
            return_value=None,  # not cached: asks Open-Meteo
        ), upstream(answer(400, json=OUT_OF_RANGE)):
            response = await async_client.post(
                "/api/v1/history/daily/", json=DAILY_QUERY, headers=auth_headers
            )
        assert response.status_code == 400
        assert "out of allowed range" in response.json()["detail"]

    @pytest.mark.anyio
    async def test_hourly_history_upstream_down_is_502(self, async_client, auth_headers):
        with patch(
            "src.api.api_v1.endpoints.history.HourlyHistory.find_one",
            new_callable=AsyncMock,
            return_value=None,
        ), upstream(answer(500, text="oops")):
            response = await async_client.post(
                "/api/v1/history/hourly/",
                json={**DAILY_QUERY, "variables": ["temperature_2m"]},
                headers=auth_headers,
            )
        assert response.status_code == 502

    @pytest.mark.anyio
    async def test_irrigation_forecast_keeps_400_from_open_meteo(self, async_client):
        refused = {"error": True, "reason": "Latitude must be in range of -90 to 90°. Given: 123.0."}
        with upstream(answer(400, json=refused)):
            response = await async_client.get(
                "/api/v1/forecast/daily/irrigation/", params={"lat": 123, "lon": 23.73}
            )
        assert response.status_code == 400
        assert "Latitude must be in range" in response.json()["detail"]

    @pytest.mark.anyio
    async def test_hourly_forecast_unreachable_is_502(self, async_client):
        with upstream(fail_with(httpx.ConnectError)):
            response = await async_client.get(
                "/api/v1/forecast/hourly/", params={"lat": 38.31, "lon": 23.73}
            )
        assert response.status_code == 502
