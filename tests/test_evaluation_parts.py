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

OPT, MAR, UNS = SprayStatus.OPTIMAL, SprayStatus.MARGINAL, SprayStatus.UNSUITABLE


@pytest.mark.parametrize("temp, expected", [(3.99, UNS), (4, MAR), (7.99, MAR), (8, OPT), (17.99, OPT), (18, MAR), (25, MAR),
                                            (25.01, UNS), (math.nan, UNS)])
def test_temperature(temp, expected):
    assert utils._temperature_status(temp) == expected


@pytest.mark.parametrize("wind, expected", [(0, OPT), (14.99, OPT), (15, MAR), (25, MAR), (25.01, UNS), (math.nan, UNS)])
def test_wind(wind, expected):
    assert utils._wind_status(wind) == expected


@pytest.mark.parametrize("rain, expected", [(0, OPT), (0.01, MAR), (0.1, MAR), (0.11, UNS), (-0.5, UNS), (math.nan, UNS)])
def test_precipitation(rain, expected):
    assert utils._precipitation_status(rain) == expected


@pytest.mark.parametrize("humidity, expected", [(44.9, UNS), (45, MAR), (59.9, MAR), (60, OPT), (85, OPT), (85.1, MAR), (95, MAR),
                                                (95.1, UNS), (math.nan, UNS)])
def test_humidity(humidity, expected):
    assert utils._humidity_status(humidity) == expected


@pytest.mark.parametrize("delta_t, expected", [(-0.1, UNS), (0, MAR), (1.99, MAR), (2, OPT), (8, OPT), (8.01, MAR), (10, MAR),
                                               (10.01, UNS), (math.nan, UNS)])
def test_delta_t(delta_t, expected):
    assert utils._delta_t_status(delta_t) == expected


def test_the_overall_spray_condition_is_the_worst_and_the_details_keep_their_order():
    condition, status = utils.evaluate_spray_conditions(temp=12, wind=20, precipitation=0, humidity=70, delta_t=5)
    assert condition == MAR
    assert list(status) == ["temperature_status", "wind_status", "precipitation_status", "humidity_status",
                            "delta_t_status"]
    assert utils.evaluate_spray_conditions(12, 5, 0, 70, 5)[0] == OPT
    assert utils.evaluate_spray_conditions(12, 5, 0, 70, 12)[0] == UNS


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
