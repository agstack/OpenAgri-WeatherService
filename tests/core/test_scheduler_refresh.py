"""The 5-minute refresh from Farm Calendar keeps running, and it brings the per-parcel jobs in line without sending
everything again: new or changed parcels run at once, unchanged ones keep their next run, gone ones are removed."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import src.scheduler as scheduler_module
from src.core import config

PARCEL_A = "urn:farmcalendar:Parcel:aaaaaaaa-0000-0000-0000-000000000001"
PARCEL_B = "urn:farmcalendar:Parcel:bbbbbbbb-0000-0000-0000-000000000002"
LOCATION_A = {"lat": 1.0, "lon": 2.0, "identifier": "A", "farm_name": "F", "parcel_id": PARCEL_A}
LOCATION_B = {"lat": 3.0, "lon": 4.0, "identifier": "B", "farm_name": "F", "parcel_id": PARCEL_B}
scheduler = scheduler_module.scheduler


@pytest.fixture
def pushes(monkeypatch):
    """Switch the pushes on or off; every job is removed again after the test."""
    def switch(thi=False, flight=False, spray=False, alerts=False):
        monkeypatch.setattr(config, "PUSH_THI_TO_FARMCALENDAR", thi)
        monkeypatch.setattr(config, "PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR", flight)
        monkeypatch.setattr(config, "PUSH_SPRAY_F_TO_FARMCALENDAR", spray)
        monkeypatch.setattr(config, "PUSH_THI_ALERTS_TO_FARMCALENDAR", alerts)
    switch()
    yield switch
    scheduler.remove_all_jobs()


def farm_calendar(app, *locations):
    """Farm Calendar's parcels as the refresh leaves them in app.state; the client is only asked to refresh."""
    async def cache_locations():
        app.state.locations = list(locations)
    app.state.locations = list(locations)
    app.state.fc_client = SimpleNamespace(fetch_locations=AsyncMock(return_value=list(locations)),
                                          fetch_and_cache_locations=AsyncMock(side_effect=cache_locations),
                                          fetch_and_cache_uavs=AsyncMock())


def has_run_and_waits(job_id):
    """As if the job ran: its next run is hours away."""
    later = datetime.now(timezone.utc) + timedelta(hours=8)
    scheduler.modify_job(job_id, next_run_time=later)
    return scheduler.get_job(job_id).next_run_time


def runs_at_once(job_id):
    return scheduler.get_job(job_id).next_run_time <= datetime.now(timezone.utc) + timedelta(seconds=5)


class TestRefreshKeepsRunning:

    @pytest.mark.anyio
    async def test_the_refresh_job_survives_a_refresh(self, app, pushes):
        pushes(thi=True)
        farm_calendar(app, LOCATION_A)
        scheduler_module.add_refresh_job(app)
        await scheduler_module.refresh_farm_calendar_and_schedule(app)
        ids = [job.id for job in scheduler.get_jobs()]
        assert ids.count("refresh_farm_calendar") == 1
        assert "thi_task_1.0_2.0" in ids

    @pytest.mark.anyio
    async def test_one_refresh_reads_the_parcels_and_the_drones_once_and_schedules_from_the_cache(self, app, pushes):
        pushes(thi=True)
        farm_calendar(app, LOCATION_A)
        await scheduler_module.refresh_farm_calendar_and_schedule(app)
        client = app.state.fc_client
        assert client.fetch_and_cache_locations.await_count == 1
        assert client.fetch_and_cache_uavs.await_count == 1
        # schedule_tasks works from app.state: no second read of the parcels
        assert client.fetch_locations.await_count == 0
        assert scheduler.get_job("thi_task_1.0_2.0") is not None


class TestRefreshDoesNotSendEverythingAgain:

    @pytest.mark.anyio
    async def test_an_unchanged_parcel_keeps_its_next_run(self, app, pushes):
        pushes(thi=True, spray=True, alerts=True)
        farm_calendar(app, LOCATION_A)
        await scheduler_module.schedule_tasks(app)
        waits = {job_id: has_run_and_waits(job_id)
                 for job_id in ("thi_task_1.0_2.0", "spray_forecast_task_1.0_2.0", "thi_alerts_task_1.0_2.0")}
        farm_calendar(app, dict(LOCATION_A))
        await scheduler_module.schedule_tasks(app)
        assert {job_id: scheduler.get_job(job_id).next_run_time for job_id in waits} == waits

    @pytest.mark.anyio
    async def test_a_new_parcel_runs_at_once_and_a_gone_parcel_is_removed(self, app, pushes):
        pushes(thi=True)
        farm_calendar(app, LOCATION_A)
        await scheduler_module.schedule_tasks(app)
        assert runs_at_once("thi_task_1.0_2.0")
        farm_calendar(app, LOCATION_B)
        await scheduler_module.schedule_tasks(app)
        assert scheduler.get_job("thi_task_1.0_2.0") is None
        assert runs_at_once("thi_task_3.0_4.0")

    @pytest.mark.anyio
    async def test_a_renamed_parcel_runs_again_with_its_new_name(self, app, pushes):
        pushes(thi=True)
        farm_calendar(app, LOCATION_A)
        await scheduler_module.schedule_tasks(app)
        has_run_and_waits("thi_task_1.0_2.0")
        farm_calendar(app, dict(LOCATION_A, identifier="A, renamed"))
        await scheduler_module.schedule_tasks(app)
        assert runs_at_once("thi_task_1.0_2.0")
        assert scheduler.get_job("thi_task_1.0_2.0").args[1]["identifier"] == "A, renamed"


class TestDronesOnAParcel:

    @pytest.mark.anyio
    async def test_the_same_drones_in_another_order_are_no_change(self, app, pushes):
        pushes(flight=True)
        farm_calendar(app, LOCATION_A)
        app.state.uavmodels = {PARCEL_A.split(":")[-1]: ["Mavic Pro", "Anafi"]}
        await scheduler_module.schedule_tasks(app)
        waits = has_run_and_waits("flight_forecast_task_1.0_2.0")
        app.state.uavmodels = {PARCEL_A.split(":")[-1]: ["Anafi", "Mavic Pro"]}
        await scheduler_module.schedule_tasks(app)
        assert scheduler.get_job("flight_forecast_task_1.0_2.0").next_run_time == waits

    @pytest.mark.anyio
    async def test_a_drone_added_runs_the_forecast_at_once_and_drones_taken_off_remove_it(self, app, pushes):
        pushes(flight=True)
        farm_calendar(app, LOCATION_A)
        app.state.uavmodels = {PARCEL_A.split(":")[-1]: ["Mavic Pro"]}
        await scheduler_module.schedule_tasks(app)
        has_run_and_waits("flight_forecast_task_1.0_2.0")
        app.state.uavmodels = {PARCEL_A.split(":")[-1]: ["Mavic Pro", "Anafi"]}
        await scheduler_module.schedule_tasks(app)
        assert runs_at_once("flight_forecast_task_1.0_2.0")
        assert scheduler.get_job("flight_forecast_task_1.0_2.0").args[2] == ["Mavic Pro", "Anafi"]
        app.state.uavmodels = {}
        await scheduler_module.schedule_tasks(app)
        assert scheduler.get_job("flight_forecast_task_1.0_2.0") is None


class TestOtherJobsAreLeftAlone:

    @pytest.mark.anyio
    async def test_history_and_refresh_jobs_stay_when_a_push_is_switched_off(self, app, pushes):
        pushes(thi=True)
        farm_calendar(app, LOCATION_A)
        scheduler_module.add_refresh_job(app)
        # As the locations API adds it for a location it caches
        scheduler.add_job(print, trigger="cron", hour=23, id="update_sliding_9.0_9.0")
        await scheduler_module.schedule_tasks(app)
        pushes(thi=False)
        await scheduler_module.schedule_tasks(app)
        ids = {job.id for job in scheduler.get_jobs()}
        assert "thi_task_1.0_2.0" not in ids
        assert {"refresh_farm_calendar", "update_sliding_9.0_9.0"} <= ids
