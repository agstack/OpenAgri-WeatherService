import pytest

from src.models.uav import UAVModel
from src.utils import load_uavs_from_csv

HEADER = "Model,Manufacturer,Min. operating temp,Max. operating temp,Max. wind speed resistance,Precipitation tolerance\n"


def _write_csv(path, row):
    path.write_text(HEADER + row + "\n", encoding="utf-8")
    return str(path)


class TestLoadUavsFromCsv:

    # Changed limits in the CSV must update each limit of an existing drone model,
    # not all of them into the minimum operating temperature.
    @pytest.mark.anyio
    async def test_changed_limits_update_every_field(self, app, tmp_path):
        csv_path = tmp_path / "drone_registrations.csv"
        await load_uavs_from_csv(_write_csv(csv_path, "Test Drone,Maker,-10,40,12,0"))

        await load_uavs_from_csv(_write_csv(csv_path, "Test Drone,Maker,-5,35,10,2"))

        saved = await UAVModel.find_one(UAVModel.model == "Test Drone")
        assert saved.min_operating_temp == -5
        assert saved.max_operating_temp == 35
        assert saved.max_wind_speed == 10
        assert saved.precipitation_tolerance == 2
