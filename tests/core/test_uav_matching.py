from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

import src.scheduler as scheduler_module
from src.core import config
from src.core.exceptions import UAVModelNotFoundError
from src.models.uav import FlyStatus, UAVModel
from src.utils import drone_models_by_parcel, match_uav_models

PARCEL_A = "urn:farmcalendar:Parcel:aaaaaaaa-0000-0000-0000-000000000001"
PARCEL_B = "urn:farmcalendar:Parcel:bbbbbbbb-0000-0000-0000-000000000002"


def machine(model, machine_type="uav", parcel=PARCEL_A):
    m = {"model": model, "hasAgriParcel": {"@type": "Parcel", "@id": parcel} if parcel else None}
    if machine_type is not None:
        m["machine_type"] = machine_type
    return m


class TestDroneModelsByParcel:

    def test_only_drones_per_parcel(self):
        machines = [
            machine("Mavic Pro"),
            machine("John Deere 6R", machine_type="tractor"),
            machine("Matrice 300", parcel=PARCEL_B),
        ]
        assert drone_models_by_parcel(machines, []) == {
            PARCEL_A.split(":")[-1]: ["Mavic Pro"],
            PARCEL_B.split(":")[-1]: ["Matrice 300"],
        }

    def test_unspecified_counts_only_when_its_model_is_a_known_drone(self):
        machines = [machine("mavic  pro", machine_type="unspecified"), machine("Old tractor", machine_type="unspecified")]
        assert drone_models_by_parcel(machines, ["Mavic Pro"]) == {PARCEL_A.split(":")[-1]: ["mavic  pro"]}

    def test_without_machine_types_every_machine_counts(self):
        machines = [machine("Mavic Pro", machine_type=None), machine("Old tractor", machine_type=None)]
        assert drone_models_by_parcel(machines, []) == {PARCEL_A.split(":")[-1]: ["Mavic Pro", "Old tractor"]}

    def test_machines_without_a_parcel_or_model_are_left_out(self):
        machines = [machine("Mavic Pro", parcel=None), machine(""), machine("Mavic Pro"), machine("Mavic Pro")]
        assert drone_models_by_parcel(machines, []) == {PARCEL_A.split(":")[-1]: ["Mavic Pro"]}


class TestMatchUavModels:

    def test_matches_ignoring_case_and_spaces_and_reports_unknown(self):
        known = [SimpleNamespace(model="Mavic Pro"), SimpleNamespace(model="Matrice 300")]
        found, missing = match_uav_models(["mavic  pro", "MAVIC PRO", "Tractor X"], known)
        assert [uav.model for uav in found] == ["Mavic Pro"]
        assert missing == ["Tractor X"]


def owm_forecast():
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=3)
    return {"list": [
        {"dt_txt": (start + timedelta(hours=3 * i)).strftime("%Y-%m-%d %H:%M:%S"),
         "main": {"temp": 18.0}, "wind": {"speed": 3.0}, "pop": 0.0}
        for i in range(2)
    ]}


class TestFlightForecastSkipsUnknownModels:

    @pytest.mark.anyio
    async def test_known_model_gets_a_forecast_and_unknown_is_skipped(self, app):
        await UAVModel(model="Mavic Pro", manufacturer="DJI", min_operating_temp=0, max_operating_temp=40,
                       max_wind_speed=10, precipitation_tolerance=0).insert()
        app.weather_app.setup_dao(app.dao)
        with patch("src.external_services.openweathermap.utils.http_get", AsyncMock(return_value=owm_forecast())):
            statuses = await app.weather_app.ensure_forecast_for_uavs_and_location(
                38.25, 21.74, ["mavic pro", "Tractor X"], return_existing=False)
        assert statuses and {s.uav_model for s in statuses} == {"Mavic Pro"}
        assert await FlyStatus.find(FlyStatus.uav_model == "Tractor X").count() == 0

    @pytest.mark.anyio
    async def test_only_unknown_models_is_still_an_error(self, app):
        app.weather_app.setup_dao(app.dao)
        with pytest.raises(UAVModelNotFoundError):
            await app.weather_app.ensure_forecast_for_uavs_and_location(38.25, 21.74, ["Tractor X"])


class TestSchedulerGivesEachParcelItsOwnDrones:

    @pytest.mark.anyio
    async def test_flight_forecast_only_for_parcels_with_drones(self, app, monkeypatch):
        monkeypatch.setattr(config, "PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR", True)
        monkeypatch.setattr(config, "PUSH_THI_TO_FARMCALENDAR", False)
        monkeypatch.setattr(config, "PUSH_SPRAY_F_TO_FARMCALENDAR", False)
        monkeypatch.setattr(config, "PUSH_THI_ALERTS_TO_FARMCALENDAR", False)
        app.state.fc_client = SimpleNamespace(fetch_locations=AsyncMock(return_value=[
            {"lat": 1.0, "lon": 2.0, "identifier": "A", "farm_name": "F", "parcel_id": PARCEL_A},
            {"lat": 3.0, "lon": 4.0, "identifier": "B", "farm_name": "F", "parcel_id": PARCEL_B},
        ]))
        app.state.uavmodels = {PARCEL_A.split(":")[-1]: ["Mavic Pro"]}
        try:
            await scheduler_module.schedule_tasks(app)
            flight_jobs = [j for j in scheduler_module.scheduler.get_jobs() if j.id.startswith("flight_forecast_task_")]
            assert [(j.id, j.args[2]) for j in flight_jobs] == [("flight_forecast_task_1.0_2.0", ["Mavic Pro"])]
        finally:
            scheduler_module.scheduler.remove_all_jobs()


class TestUavModelsRoute:

    @pytest.mark.anyio
    async def test_lists_known_drone_models_sorted(self, app, async_client, auth_headers):
        for maker, model in [("Parrot", "Anafi"), ("DJI", "Mavic Pro"), ("DJI", "M350 RTK")]:
            await UAVModel(model=model, manufacturer=maker, min_operating_temp=0, max_operating_temp=40,
                           max_wind_speed=10, precipitation_tolerance=0).insert()
        response = await async_client.get("/api/data/uav-models/", headers=auth_headers)
        assert response.status_code == 200
        assert [(u["manufacturer"], u["model"]) for u in response.json()] == [
            ("DJI", "M350 RTK"), ("DJI", "Mavic Pro"), ("Parrot", "Anafi")]

    @pytest.mark.anyio
    async def test_needs_sign_in(self, async_client):
        response = await async_client.get("/api/data/uav-models/")
        assert response.status_code in (401, 403)
