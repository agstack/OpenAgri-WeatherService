"""
The spray evaluation, one measurement at a time, and the flight evaluation's rules.

evaluate_spray_conditions now asks one function per measurement; evaluate_flight_conditions lost checks that
repeated earlier ones and could never decide anything. Both give the same answers as before (compared over
70 million spray and 1.3 million flight cases); these tests pin down the thresholds.
"""
import math
from types import SimpleNamespace

import pytest

from src import utils
from src.utils import FlightStatus, SprayStatus

O, M, U = SprayStatus.OPTIMAL, SprayStatus.MARGINAL, SprayStatus.UNSUITABLE


@pytest.mark.parametrize("temp, expected", [(3.99, U), (4, M), (7.99, M), (8, O), (17.99, O), (18, M), (25, M),
                                            (25.01, U), (math.nan, U)])
def test_temperature(temp, expected):
    assert utils._temperature_status(temp) == expected


@pytest.mark.parametrize("wind, expected", [(0, O), (14.99, O), (15, M), (25, M), (25.01, U), (math.nan, U)])
def test_wind(wind, expected):
    assert utils._wind_status(wind) == expected


@pytest.mark.parametrize("rain, expected", [(0, O), (0.01, M), (0.1, M), (0.11, U), (-0.5, U), (math.nan, U)])
def test_precipitation(rain, expected):
    assert utils._precipitation_status(rain) == expected


@pytest.mark.parametrize("humidity, expected", [(44.9, U), (45, M), (59.9, M), (60, O), (85, O), (85.1, M), (95, M),
                                                (95.1, U), (math.nan, U)])
def test_humidity(humidity, expected):
    assert utils._humidity_status(humidity) == expected


@pytest.mark.parametrize("delta_t, expected", [(-0.1, U), (0, M), (1.99, M), (2, O), (8, O), (8.01, M), (10, M),
                                               (10.01, U), (math.nan, U)])
def test_delta_t(delta_t, expected):
    assert utils._delta_t_status(delta_t) == expected


def test_the_overall_spray_condition_is_the_worst_and_the_details_keep_their_order():
    condition, status = utils.evaluate_spray_conditions(temp=12, wind=20, precipitation=0, humidity=70, delta_t=5)
    assert condition == M
    assert list(status) == ["temperature_status", "wind_status", "precipitation_status", "humidity_status",
                            "delta_t_status"]
    assert utils.evaluate_spray_conditions(12, 5, 0, 70, 5)[0] == O
    assert utils.evaluate_spray_conditions(12, 5, 0, 70, 12)[0] == U


DRONE = SimpleNamespace(min_operating_temp=0, max_operating_temp=40, max_wind_speed=10, precipitation_tolerance=0)
RAIN_PROOF = SimpleNamespace(min_operating_temp=0, max_operating_temp=40, max_wind_speed=10, precipitation_tolerance=2)


@pytest.mark.anyio
@pytest.mark.parametrize("drone, weather, expected", [
    (DRONE, {"temp": -1, "wind": 1, "rain": 0, "precipitation": 0}, FlightStatus.NOT_OK),     # too cold
    (DRONE, {"temp": 41, "wind": 1, "rain": 0, "precipitation": 0}, FlightStatus.NOT_OK),     # too hot
    (DRONE, {"temp": 20, "wind": 10.1, "rain": 0, "precipitation": 0}, FlightStatus.NOT_OK),  # too windy
    (DRONE, {"temp": 20, "wind": 1, "rain": 0.1, "precipitation": 0}, FlightStatus.NOT_OK),   # rain it can't take
    (DRONE, {"temp": 20, "wind": 8, "rain": 0, "precipitation": 0}, FlightStatus.MARGINAL),   # 80% of its wind limit
    (RAIN_PROOF, {"temp": 20, "wind": 1, "rain": 0.5, "precipitation": 0}, FlightStatus.MARGINAL),  # some rain
    (DRONE, {"temp": 20, "wind": 1, "rain": 0, "precipitation": 0.71}, FlightStatus.MARGINAL),  # likely rain
    (RAIN_PROOF, {"temp": 20, "wind": 1, "rain": 0, "precipitation": 0.71}, FlightStatus.OK),
    (DRONE, {"temp": 20, "wind": 7.9, "rain": 0, "precipitation": 0.7}, FlightStatus.OK),
])
async def test_flight_conditions(drone, weather, expected):
    assert await utils.evaluate_flight_conditions(drone, weather) == expected
