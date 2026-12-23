"""The flight and spraying pushes to Farm Calendar run daily as a sliding window (AgStack Weather #42): each run
compares the current five-day forecast with what Farm Calendar holds and replaces only the slots that changed."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import src.scheduler as scheduler_module
from src.core import config
from src.openagri_services.farmcalendar_service import FarmCalendarServiceClient, _slot

PARCEL = "urn:farmcalendar:FarmParcel:aaaaaaaa-0000-0000-0000-000000000001"
FLIGHT_TYPE = "urn:farmcalendar:FarmActivityType:ffffffff-0000-0000-0000-000000000001"
SPRAY_TYPE = "urn:farmcalendar:FarmActivityType:55555555-0000-0000-0000-000000000001"
LOCATION = {"lat": 38.25, "lon": 21.74, "identifier": "North field", "farm_name": "Farm", "parcel_id": PARCEL}
T0 = datetime(2026, 12, 24, 0, 0, tzinfo=timezone.utc)


def slot_time(n):
    return T0 + timedelta(hours=3 * n)


def fly(n, model="DJI Mavic 3", status="OK"):
    return SimpleNamespace(timestamp=slot_time(n), uav_model=model, status=status, weather_params={"wind": 3.0})


def spray(n, conditions="optimal"):
    return SimpleNamespace(timestamp=slot_time(n), spray_conditions=conditions, detailed_status={"wind": "ok"})


def posted(n, value, sensor=None, record_id=None):
    """A forecast observation as Farm Calendar lists it."""
    record = {
        "@id": f"urn:farmcalendar:Observation:{record_id or f'{n:08d}-0000-0000-0000-000000000000'}",
        "phenomenonTime": slot_time(n).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hasResult": {"@id": "urn:farmcalendar:QuantityValue:x", "hasValue": value},
        "madeBySensor": {"name": sensor} if sensor else {},
    }
    return record


def client(flight=(), spray_forecasts=(), in_calendar=()):
    """A client whose Farm Calendar answers with `in_calendar` and whose weather app forecasts the given slots."""
    c = FarmCalendarServiceClient.__new__(FarmCalendarServiceClient)
    c.app = SimpleNamespace(
        weather_app=SimpleNamespace(
            ensure_forecast_for_uavs_and_location=AsyncMock(return_value=list(flight)),
            ensure_spray_forecast_for_location=AsyncMock(return_value=list(spray_forecasts)),
        ),
        setup_authentication_tokens=AsyncMock(),
    )
    c.ff_activity_type = FLIGHT_TYPE
    c.sp_activity_type = SPRAY_TYPE
    c.get = AsyncMock(return_value={"@graph": list(in_calendar)})
    c.post = AsyncMock(return_value={})
    c.delete = AsyncMock(return_value={})
    return c


def deleted_ids(c):
    return [call.args[0] for call in c.delete.call_args_list]


def posted_times(c):
    return [call.kwargs["json"]["phenomenonTime"] for call in c.post.call_args_list]


class TestTheSlotKey:

    def test_farm_calendars_time_and_ours_match(self):
        assert _slot("2026-12-24T03:00:00Z", "DJI Mavic 3") == _slot(slot_time(1), "DJI Mavic 3")
        assert _slot("2026-12-24T05:00:00+02:00", None) == _slot(slot_time(1), "")


class TestFirstRun:

    @pytest.mark.anyio
    async def test_everything_is_posted_when_the_calendar_has_nothing(self):
        c = client(spray_forecasts=[spray(0), spray(1), spray(2)])
        await c.send_spray_forecast(LOCATION)
        assert len(posted_times(c)) == 3 and deleted_ids(c) == []
        params = c.get.call_args.kwargs["params"]
        assert params["activity_type"] == "55555555-0000-0000-0000-000000000001"
        assert params["parcel"] == "aaaaaaaa-0000-0000-0000-000000000001"
        assert "fromDate" in params
        c.app.weather_app.ensure_spray_forecast_for_location.assert_awaited_once_with(38.25, 21.74, return_existing=True)


class TestTheNextDay:

    @pytest.mark.anyio
    async def test_unchanged_slots_are_left_alone_and_the_new_day_is_added(self):
        c = client(spray_forecasts=[spray(1), spray(2), spray(9)],
                   in_calendar=[posted(1, "optimal"), posted(2, "optimal")])
        await c.send_spray_forecast(LOCATION)
        assert deleted_ids(c) == []
        assert posted_times(c) == [slot_time(9).isoformat()]

    @pytest.mark.anyio
    async def test_a_changed_forecast_replaces_that_slot_only(self):
        c = client(spray_forecasts=[spray(1, "optimal"), spray(2, "unsuitable")],
                   in_calendar=[posted(1, "optimal"), posted(2, "optimal", record_id="cccccccc-0000-0000-0000-000000000002")])
        await c.send_spray_forecast(LOCATION)
        assert deleted_ids(c) == ["/Observations/cccccccc-0000-0000-0000-000000000002/"]
        assert posted_times(c) == [slot_time(2).isoformat()]

    @pytest.mark.anyio
    async def test_drones_are_matched_by_model(self):
        c = client(flight=[fly(1, "DJI Mavic 3", "OK"), fly(1, "DJI Matrice 30", "NOT OK")],
                   in_calendar=[posted(1, "OK", sensor="DJI Mavic 3"), posted(1, "OK", sensor="DJI Matrice 30", record_id="dddddddd-0000-0000-0000-000000000003")])
        await c.send_flight_forecast(LOCATION, ["DJI Mavic 3", "DJI Matrice 30"])
        assert deleted_ids(c) == ["/Observations/dddddddd-0000-0000-0000-000000000003/"]
        assert [call.kwargs["json"]["madeBySensor"]["name"] for call in c.post.call_args_list] == ["DJI Matrice 30"]
        c.app.weather_app.ensure_forecast_for_uavs_and_location.assert_awaited_once_with(
            38.25, 21.74, ["DJI Mavic 3", "DJI Matrice 30"], return_existing=True)


class TestTheJobsRunDaily:

    @pytest.mark.anyio
    async def test_flight_and_spray_jobs_repeat_every_day(self, app, monkeypatch):
        monkeypatch.setattr(config, "PUSH_THI_TO_FARMCALENDAR", False)
        monkeypatch.setattr(config, "PUSH_THI_ALERTS_TO_FARMCALENDAR", False)
        monkeypatch.setattr(config, "PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR", True)
        monkeypatch.setattr(config, "PUSH_SPRAY_F_TO_FARMCALENDAR", True)
        app.state.locations = [LOCATION]
        app.state.uavmodels = {"aaaaaaaa-0000-0000-0000-000000000001": ["DJI Mavic 3"]}
        try:
            await scheduler_module.schedule_tasks(app)
            for prefix in ("flight_forecast_task_", "spray_forecast_task_"):
                job = scheduler_module.scheduler.get_job(f"{prefix}38.25_21.74")
                assert job is not None and job.trigger.interval == timedelta(days=1)
        finally:
            scheduler_module.scheduler.remove_all_jobs()
