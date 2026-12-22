"""The cached history keeps each day once and serves a period's end day whole (22 December audit)."""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from src.api.api_v1.endpoints.history import day_bounds
from src.models.history_data import DailyHistory, DailyObservation, HourlyHistory, HourlyObservation
from src.schemas.history_data import DailyObservationOut, HourlyObservationOut
from src.services import cache_loader, jobs

LAT, LON = 40.5, 22.9
VARIABLES = {"daily": ["temperature_2m_max"], "hourly": ["temperature_2m"]}


def test_a_period_runs_to_the_end_of_its_last_day():
    start, end = day_bounds(date(2026, 6, 1), date(2026, 6, 3))
    assert start == datetime(2026, 6, 1)
    assert end == datetime(2026, 6, 4)
    assert datetime(2026, 6, 3, 23) < end  # 23:00 of the end day is inside


def provider(day):
    daily = [DailyObservationOut(date=day, values={"temperature_2m_max": 30.0})]
    hourly = [HourlyObservationOut(timestamp=datetime.combine(day, datetime.min.time()) + timedelta(hours=h),
                                   values={"temperature_2m": 20.0 + h}) for h in range(24)]
    return SimpleNamespace(get_daily_history=AsyncMock(return_value=daily), get_hourly_history=AsyncMock(return_value=hourly))


@pytest.mark.anyio
async def test_the_nightly_update_replaces_yesterday_and_drops_the_oldest_day(app):
    today = date.today()
    yesterday, oldest = today - timedelta(days=1), today - timedelta(days=32)
    days = [oldest + timedelta(days=n) for n in range(32)]  # oldest .. yesterday, as the first load leaves them
    await DailyHistory(location={"type": "Point", "coordinates": [LON, LAT]},
                       date_range={"start": oldest, "end": yesterday},
                       observations=[DailyObservation(date=d, values={"temperature_2m_max": 1.0}) for d in days],
                       fetched_at=datetime.now(timezone.utc)).insert()
    for d in days:
        await HourlyHistory(location={"type": "Point", "coordinates": [LON, LAT]}, date=d,
                            observations=[HourlyObservation(timestamp=datetime.combine(d, datetime.min.time()),
                                                            values={"temperature_2m": 1.0})],
                            fetched_at=datetime.now(timezone.utc)).insert()

    with patch("src.services.jobs.WeatherClientFactory.get_provider", return_value=provider(yesterday)):
        await jobs.update_sliding_window(LAT, LON, VARIABLES)

    daily = await DailyHistory.find_one({"location.coordinates": [LON, LAT]})
    dates = [obs.date for obs in daily.observations]
    assert dates.count(yesterday) == 1
    assert oldest not in dates
    assert len(dates) == 31
    assert [obs.values for obs in daily.observations if obs.date == yesterday] == [{"temperature_2m_max": 30.0}]
    hourly_days = [doc.date for doc in await HourlyHistory.find({"location.coordinates": [LON, LAT]}).to_list()]
    assert hourly_days.count(yesterday) == 1
    assert oldest not in hourly_days
    assert len(hourly_days) == 31


@pytest.mark.anyio
async def test_the_first_load_asks_up_to_yesterday(app):
    today = date.today()
    with patch("src.services.cache_loader.WeatherClientFactory.get_provider", return_value=provider(today - timedelta(days=1))) as p:
        await cache_loader.fetch_and_cache_last_month(LAT, LON, VARIABLES)
    start, end = p.return_value.get_daily_history.await_args.args[2:4]
    assert end == today - timedelta(days=1)
    assert start == end - timedelta(days=31)
    assert p.return_value.get_hourly_history.await_args.args[2:4] == (start, end)
