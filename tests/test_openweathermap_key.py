"""The OpenWeatherMap key: saved in the dashboard (asked from the GateKeeper) or the setting, and never logged."""

import logging

import httpx
import pytest

from src.core import config
from src.external_services import openweathermap as owm_module
from src.external_services import openweathermap_key

SAVED = "0123456789abcdef0123456789abcdef"
SETTING = "setting-key-from-the-environment"
REAL_ASYNC_CLIENT = httpx.AsyncClient


class FakeGatekeeper:
    """Answers api/login/ and the service-keys endpoint; counts the calls."""

    def __init__(self, key=SAVED, status=200, expire_first_token=False):
        self.key, self.status, self.expire_first_token = key, status, expire_first_token
        self.logins = self.asks = 0
        self.down = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down", request=request)
        if request.url.path == "/api/login/":
            self.logins += 1
            return httpx.Response(200, json={"access": f"token-{self.logins}", "refresh": "r"})
        if request.url.path == openweathermap_key.SERVICE_KEYS_PATH:
            self.asks += 1
            if self.expire_first_token and request.headers["Authorization"] == "Bearer token-1":
                return httpx.Response(401, json={"detail": "expired"})
            if self.status != 200:
                return httpx.Response(self.status, json={"detail": "no"})
            return httpx.Response(200, json={"openweathermap_api_key": self.key})
        return httpx.Response(404)


@pytest.fixture
def gatekeeper(monkeypatch):
    fake = FakeGatekeeper()
    monkeypatch.setattr(config, "GATEKEEPER_URL", "http://gatekeeper:8001")
    monkeypatch.setattr(config, "WEATHER_SRV_GATEKEEPER_USER", "openagri_services")
    monkeypatch.setattr(config, "WEATHER_SRV_GATEKEEPER_PASSWORD", "not-a-real-password")
    monkeypatch.setattr(config, "OPENWEATHERMAP_API_KEY", SETTING)
    monkeypatch.setattr(openweathermap_key.httpx, "AsyncClient",
                        lambda **kwargs: REAL_ASYNC_CLIENT(transport=httpx.MockTransport(fake.handler), **kwargs))
    openweathermap_key.reset()
    yield fake
    openweathermap_key.reset()


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(openweathermap_key.time, "monotonic", lambda: now[0])
    return now


async def test_without_a_gatekeeper_the_setting_is_used(monkeypatch):
    monkeypatch.setattr(config, "GATEKEEPER_URL", "")
    monkeypatch.setattr(config, "OPENWEATHERMAP_API_KEY", SETTING)
    openweathermap_key.reset()
    assert await openweathermap_key.openweathermap_key() == SETTING


async def test_a_key_saved_in_the_dashboard_wins_and_is_asked_for_every_5_minutes(gatekeeper, clock):
    assert await openweathermap_key.openweathermap_key() == SAVED
    assert await openweathermap_key.openweathermap_key() == SAVED
    assert (gatekeeper.logins, gatekeeper.asks) == (1, 1)
    clock[0] += openweathermap_key.REFRESH_SECONDS
    gatekeeper.key = "a-newer-key-saved-in-the-dashboard"
    assert await openweathermap_key.openweathermap_key() == "a-newer-key-saved-in-the-dashboard"
    assert (gatekeeper.logins, gatekeeper.asks) == (1, 2), "the sign-in is kept between questions"


async def test_nothing_saved_means_the_setting(gatekeeper):
    gatekeeper.key = ""
    assert await openweathermap_key.openweathermap_key() == SETTING


@pytest.mark.parametrize("status", [403, 404, 500])
async def test_a_gatekeeper_that_gives_no_key_means_the_setting(gatekeeper, status):
    gatekeeper.status = status
    assert await openweathermap_key.openweathermap_key() == SETTING


async def test_when_the_gatekeeper_is_down_the_last_key_stays(gatekeeper, clock):
    assert await openweathermap_key.openweathermap_key() == SAVED
    gatekeeper.down = True
    clock[0] += openweathermap_key.REFRESH_SECONDS
    assert await openweathermap_key.openweathermap_key() == SAVED


async def test_an_expired_sign_in_is_renewed_once(gatekeeper):
    gatekeeper.expire_first_token = True
    assert await openweathermap_key.openweathermap_key() == SAVED
    assert gatekeeper.logins == 2


async def test_a_refused_key_is_asked_for_again_soon(gatekeeper, clock):
    assert await openweathermap_key.openweathermap_key() == SAVED
    openweathermap_key.key_refused()
    await openweathermap_key.openweathermap_key()
    assert gatekeeper.asks == 1, "not at once"
    clock[0] += openweathermap_key.RETRY_AFTER_REFUSAL_SECONDS
    await openweathermap_key.openweathermap_key()
    assert gatekeeper.asks == 2


async def test_a_refusal_by_openweathermap_triggers_the_new_question(gatekeeper, clock):
    await openweathermap_key.openweathermap_key()
    response = httpx.Response(401, request=httpx.Request("GET", "https://api.openweathermap.org/data/2.5/forecast"))
    message = owm_module._request_failed(httpx.HTTPStatusError("401", request=response.request, response=response),
                                         "forecast")
    assert "refused the API key (401)" in message and "Settings, Installation" in message
    clock[0] += openweathermap_key.RETRY_AFTER_REFUSAL_SECONDS
    await openweathermap_key.openweathermap_key()
    assert gatekeeper.asks == 2


async def test_no_key_anywhere_gives_the_clear_message(gatekeeper):
    gatekeeper.key = ""
    config.OPENWEATHERMAP_API_KEY = ""   # restored by the fixture's monkeypatch
    with pytest.raises(owm_module.SourceError) as error:
        await owm_module._api_key()
    assert str(error.value) == owm_module.NO_KEY_MESSAGE
    assert "Settings, Installation" in owm_module.NO_KEY_MESSAGE


async def test_the_key_never_reaches_the_log(gatekeeper, clock, caplog):
    caplog.set_level(logging.DEBUG)
    await openweathermap_key.openweathermap_key()
    gatekeeper.down = True
    clock[0] += openweathermap_key.REFRESH_SECONDS
    await openweathermap_key.openweathermap_key()
    assert "Could not ask the GateKeeper" in caplog.text
    assert SAVED not in caplog.text and "not-a-real-password" not in caplog.text
