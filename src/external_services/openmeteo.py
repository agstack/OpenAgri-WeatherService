"""The Open-Meteo client: past weather (archive API) and forecasts, as the service's observation schemas."""

import logging
from fastapi import HTTPException
import httpx
from datetime import date, datetime
from typing import Dict, List, Optional, Protocol, Union

from src.core import config
from src.schemas.history_data import DailyObservationOut, HourlyObservationOut


logger = logging.getLogger(__name__)

class WeatherProvider(Protocol):
    """What a weather provider offers; Open-Meteo is the one in use."""
    async def get_hourly_history(
            self, lat: float, lon: float, start: date, end: date, variables: List[str]
    ) -> List[HourlyObservationOut]:
        """Hourly past values of the variables for a period."""
        ...

    async def get_daily_history(
            self, lat: float, lon: float, start: date, end: date, variables: List[str]
    ) -> List[DailyObservationOut]:
        """Daily past values of the variables for a period."""
        ...

    async def get_hourly_forecast(
            self, lat: float, lon: float, days: int = 5
    ) -> List[HourlyObservationOut]:
        """The hourly forecast for `days` days."""
        ...

    async def get_daily_forecast(
            self, lat: float, lon: float, days: int = 16
    ) -> List[DailyObservationOut]:
        """The daily forecast for `days` days."""
        ...


def _upstream_reason(response: httpx.Response) -> str:
    """Open-Meteo explains a refused request as {"error": true, "reason": "..."}; keep it short."""
    try:
        reason = response.json().get("reason")
    except (ValueError, AttributeError):  # not JSON, or not an object
        reason = None
    if not reason:
        return f"HTTP {response.status_code}"
    reason = " ".join(str(reason).split())
    return reason if len(reason) <= 200 else reason[:199] + "…"


class OpenMeteoClient:
    """Open-Meteo's archive and forecast APIs (no API key needed)."""
    BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
    FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

    async def _fetch_data(self, params: dict, url: Optional[str] = None) -> dict:
        """Fetch data from the Open-Meteo API.

        Upstream problems become clear HTTP errors instead of a 500:
        400 when Open-Meteo refuses the request itself (e.g. a date outside its range),
        502 when Open-Meteo fails, is rate-limited, can't be reached or sends something unreadable
        (other 4xx answers, such as 404 or 429, aren't the caller's fault either).
        """
        target_url = url or self.BASE_URL
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(target_url, params=params, timeout=10.0)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            reason = _upstream_reason(e.response)
            logger.warning("Open-Meteo answered HTTP %s for %s: %s", status, target_url, reason)
            if status in (400, 422):
                # Open-Meteo found the parameters invalid: the caller's request is at fault.
                raise HTTPException(
                    status_code=400,
                    detail=f"Open-Meteo refused the request: {reason}",
                ) from e
            raise HTTPException(
                status_code=502,
                detail=f"Open-Meteo is not available right now (HTTP {status}). Please try again later.",
            ) from e
        except httpx.HTTPError as e:
            # Connection refused, DNS failure, timeout, protocol error, ...
            logger.warning("Could not reach Open-Meteo at %s: %r", target_url, e)
            raise HTTPException(
                status_code=502,
                detail="Could not reach Open-Meteo. Check the internet connection, "
                       "or cache data for this location.",
            ) from e
        except ValueError as e:
            # A 2xx answer that isn't JSON.
            logger.warning("Open-Meteo sent a response that isn't JSON: %s", e)
            raise HTTPException(
                status_code=502,
                detail="Open-Meteo sent a response that could not be read.",
            ) from e

    async def get_hourly_history(
        self, lat: float, lon: float, start: date, end: date, variables: List[str]
    ) -> List[HourlyObservationOut]:
        """Hourly past values of the variables from the archive, for the days from `start` to `end`."""
        params = {
            "latitude": lat,
            "longitude": lon,
            "hourly": ",".join(variables),
            "timezone": "auto",
            "start_date": start.isoformat(),
            "end_date": end.isoformat()
        }

        data = await self._fetch_data(params)
        timestamps = data["hourly"]["time"]
        results = []

        for i, t in enumerate(timestamps):
            values = {v: data["hourly"][v][i] for v in variables if v in data["hourly"]}
            results.append(HourlyObservationOut(timestamp=datetime.fromisoformat(t), values=values))

        return results

    async def get_daily_history(
        self, lat: float, lon: float, start: date, end: date, variables: List[str]
    ) -> List[DailyObservationOut]:
        """Daily past values of the variables from the archive, for the days from `start` to `end`."""
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": ",".join(variables),
            "timezone": "auto",
            "start_date": start.isoformat(),
            "end_date": end.isoformat()
        }

        data = await self._fetch_data(params)
        timestamps = data["daily"]["time"]
        results = []

        for i, t in enumerate(timestamps):
            values = {v: data["daily"][v][i] for v in variables if v in data["daily"]}
            results.append(DailyObservationOut(date=date.fromisoformat(t), values=values))

        return results

    async def get_single_day_history(
        self, lat: float, lon: float, day: date, variables: dict[str, List[str]]
    ) -> tuple[List[HourlyObservationOut], List[DailyObservationOut]]:
        """The hourly and the daily values of one day."""
        hourly = await self.get_hourly_history(lat, lon, day, day, variables.get("hourly", []))
        daily = await self.get_daily_history(lat, lon, day, day, variables.get("daily", []))
        return hourly, daily

    # ---- Hourly forecast (Open-Meteo Forecast API) ----

    # The list of hourly variables requested from the Open-Meteo Forecast API.
    HOURLY_FORECAST_VARIABLES = [
        "temperature_2m",
        "relative_humidity_2m",
        "dew_point_2m",
        "apparent_temperature",
        "precipitation",
        "rain",
        "snowfall",
        "snow_depth",
        "pressure_msl",
        "surface_pressure",
        "cloud_cover",
        "wind_speed_10m",
        "wind_direction_10m",
        "wind_gusts_10m",
        "visibility",
        "uv_index",
    ]

    async def get_hourly_forecast(
        self, lat: float, lon: float, days: int = 5
    ) -> List[HourlyObservationOut]:
        """
        Fetch hourly weather data for today (all 24 h, past + future) plus
        the next ``days−1`` days from the Open-Meteo **Forecast** API.

        Returns one :class:`HourlyObservationOut` per hour (up to ``days * 24``
        entries).  Past hours of the current day are **never** filtered out so
        the caller always gets a complete day timeline.
        """
        params = {
            "latitude": lat,
            "longitude": lon,
            "hourly": ",".join(self.HOURLY_FORECAST_VARIABLES),
            "timezone": "auto",
            "past_days": 0,
            "forecast_days": days,
        }

        data = await self._fetch_data(params, url=self.FORECAST_URL)

        if "hourly" not in data:
            logger.warning("Open-Meteo returned no hourly forecast data")
            return []

        timestamps = data["hourly"]["time"]
        results: List[HourlyObservationOut] = []

        for i, t in enumerate(timestamps):
            values: Dict[str, Union[float, None]] = {}
            for var in self.HOURLY_FORECAST_VARIABLES:
                if var in data["hourly"]:
                    values[var] = data["hourly"][var][i]
            results.append(
                HourlyObservationOut(
                    timestamp=datetime.fromisoformat(t),
                    values=values,
                )
            )

        logger.info(
            "Open-Meteo hourly forecast: %d hours for (%s, %s), %d days",
            len(results), lat, lon, days,
        )
        return results


# ---- Daily forecast (Open-Meteo Forecast API) ----
    # Variables for smart irrigation: precipitation, probability, temp range, ET0
    DAILY_FORECAST_VARIABLES = [
        "precipitation_sum",
        "precipitation_probability_max",
        "temperature_2m_min",
        "temperature_2m_max",
        "et0_fao_evapotranspiration",
    ]

    async def get_daily_forecast(
        self, lat: float, lon: float, days: int = 16
    ) -> List[DailyObservationOut]:
        """Fetch daily weather forecast for irrigation planning from the Open-Meteo **Forecast** API.

        Returns one :class:`DailyObservationOut` per day with:
        - precipitation_sum (mm)
        - precipitation_probability_max (%)
        - temperature_2m_min (°C)
        - temperature_2m_max (°C)
        - et0_fao_evapotranspiration (mm)

        Parameters
        ----------
        lat, lon : float
            Location coordinates.
        days : int
            Number of forecast days (1–16, default 16).
        """
        params = {
            "latitude": lat,
            "longitude": lon,
            "daily": ",".join(self.DAILY_FORECAST_VARIABLES),
            "timezone": "auto",
            "forecast_days": days,
        }

        data = await self._fetch_data(params, url=self.FORECAST_URL)

        if "daily" not in data:
            logger.warning("Open-Meteo returned no daily forecast data")
            return []

        timestamps = data["daily"]["time"]
        results: List[DailyObservationOut] = []

        for i, t in enumerate(timestamps):
            values: Dict[str, Union[float, None]] = {}
            for var in self.DAILY_FORECAST_VARIABLES:
                if var in data["daily"]:
                    values[var] = data["daily"][var][i]
            results.append(
                DailyObservationOut(
                    date=date.fromisoformat(t),
                    values=values,
                )
            )

        logger.info(
            "Open-Meteo daily forecast: %d days for (%s, %s)",
            len(results), lat, lon,
        )
        return results


class WeatherClientFactory:
    """Chooses the weather provider by the HISTORY_WEATHER_PROVIDER setting (only openmeteo is supported)."""
    _provider: Optional[WeatherProvider] = None

    @classmethod
    def get_provider(cls) -> WeatherProvider:
        """The weather provider to use, made once; ValueError for an unsupported one."""
        if cls._provider is None:
            provider_name = config.HISTORY_WEATHER_PROVIDER
            if provider_name == "openmeteo":
                cls._provider = OpenMeteoClient()
            else:
                raise ValueError(f"Unsupported weather provider: {provider_name}")
        return cls._provider
