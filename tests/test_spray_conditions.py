import pytest

from src.utils import SprayStatus, evaluate_spray_conditions

# Good values for everything except the temperature, so the temperature decides the verdict.
GOOD = dict(wind=5, precipitation=0, humidity=70, delta_t=4)


@pytest.mark.parametrize(
    "temp, expected",
    [
        (-3, SprayStatus.UNSUITABLE),   # frost
        (3.9, SprayStatus.UNSUITABLE),
        (4, SprayStatus.MARGINAL),
        (7.9, SprayStatus.MARGINAL),
        (8, SprayStatus.OPTIMAL),
        (17.9, SprayStatus.OPTIMAL),
        (18, SprayStatus.MARGINAL),
        (25, SprayStatus.MARGINAL),
        (25.1, SprayStatus.UNSUITABLE),
    ],
)
def test_temperature_limits(temp, expected):
    condition, status = evaluate_spray_conditions(temp=temp, **GOOD)
    assert status["temperature_status"] == expected
    assert condition == expected


def test_verdict_is_the_worst_check():
    condition, status = evaluate_spray_conditions(temp=12, wind=20, precipitation=0, humidity=70, delta_t=4)
    assert status["temperature_status"] == SprayStatus.OPTIMAL
    assert status["wind_status"] == SprayStatus.MARGINAL
    assert condition == SprayStatus.MARGINAL

    condition, _ = evaluate_spray_conditions(temp=2, wind=20, precipitation=0, humidity=70, delta_t=4)
    assert condition == SprayStatus.UNSUITABLE
