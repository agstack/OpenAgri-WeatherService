"""The OpenWeatherMap API key to use: the one a platform admin saved in the User Dashboard (Settings, Installation),
kept by the GateKeeper, or else WEATHER_SRV_OPENWEATHERMAP_API_KEY.

The GateKeeper gives the saved key only to the services' account (the one this service signs in with,
WEATHER_SRV_GATEKEEPER_USER). It is asked at most every 5 minutes; a key saved in the dashboard is therefore used
within 5 minutes, or at once after OpenWeatherMap refuses the old one. When the GateKeeper can't answer (an older
GateKeeper without the endpoint, another account, a network problem), the last key it gave stays in use, or the
setting if it never gave one. The key is never logged.
"""

import asyncio
import logging
import time
from typing import Optional

import httpx

from src.core import config

logger = logging.getLogger(__name__)

REFRESH_SECONDS = 300
# After OpenWeatherMap refuses a key, ask the GateKeeper again, but not more often than this.
RETRY_AFTER_REFUSAL_SECONDS = 30
SERVICE_KEYS_PATH = "/api/installation-settings/service-keys/"

_saved_key: Optional[str] = None     # the GateKeeper's last answer ('' = none saved); None = no answer yet
_asked_at = float("-inf")             # when the GateKeeper was last asked (time.monotonic)
_access_token: Optional[str] = None  # kept between questions; signs in again when refused
_lock = asyncio.Lock()
_warned = False


def _gatekeeper_configured() -> bool:
    return bool(config.GATEKEEPER_URL and config.WEATHER_SRV_GATEKEEPER_USER
                and config.WEATHER_SRV_GATEKEEPER_PASSWORD)


async def _sign_in(client: httpx.AsyncClient) -> str:
    response = await client.post(f"{config.GATEKEEPER_URL}/api/login/", data={
        "username": config.WEATHER_SRV_GATEKEEPER_USER,
        "password": config.WEATHER_SRV_GATEKEEPER_PASSWORD,
    })
    response.raise_for_status()
    return response.json()["access"]


async def _ask_gatekeeper() -> Optional[str]:
    """The key saved in the GateKeeper ('' when none), or None when it can't say."""
    global _access_token, _warned
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            for attempt in range(2):
                if not _access_token:
                    _access_token = await _sign_in(client)
                response = await client.get(f"{config.GATEKEEPER_URL}{SERVICE_KEYS_PATH}",
                                            headers={"Authorization": f"Bearer {_access_token}"})
                if response.status_code == 401 and attempt == 0:
                    _access_token = None    # expired or signed out: sign in once more
                    continue
                break
        if response.status_code != 200:
            if not _warned:
                logger.info("The GateKeeper gives no saved OpenWeatherMap key (status %s); using "
                            "WEATHER_SRV_OPENWEATHERMAP_API_KEY.", response.status_code)
                _warned = True
            return None
        return str(response.json().get("openweathermap_api_key") or "")
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        logger.warning("Could not ask the GateKeeper for the saved OpenWeatherMap key (%s).", type(error).__name__)
        return None


async def openweathermap_key() -> str:
    """The key to send to OpenWeatherMap ('' when there is none at all)."""
    global _saved_key, _asked_at
    if _gatekeeper_configured() and time.monotonic() - _asked_at >= REFRESH_SECONDS:
        async with _lock:
            if time.monotonic() - _asked_at >= REFRESH_SECONDS:   # another request may have asked meanwhile
                answer = await _ask_gatekeeper()
                _asked_at = time.monotonic()
                if answer is not None:
                    _saved_key = answer
    return _saved_key or config.OPENWEATHERMAP_API_KEY


def key_refused() -> None:
    """OpenWeatherMap refused the key: ask the GateKeeper again soon, in case a new one was saved."""
    global _asked_at
    _asked_at = min(_asked_at, time.monotonic() - REFRESH_SECONDS + RETRY_AFTER_REFUSAL_SECONDS)


def reset() -> None:
    """Forgets everything (for tests)."""
    global _saved_key, _asked_at, _access_token, _warned, _lock
    _saved_key, _asked_at, _access_token, _warned = None, float("-inf"), None, False
    _lock = asyncio.Lock()
