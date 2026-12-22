"""
The forecast, flight, spray and current-weather documents are a cache: nothing read them after a few hours, and
nothing deleted them either, so the collections grew for ever and every lookup scanned them. Each now has an
expiry index: Mongo drops a document a day after it was written.
"""
import pytest

from src.models.prediction import Prediction
from src.models.spray import SprayForecast
from src.models.uav import FlyStatus
from src.models.weather_data import WeatherData

ONE_DAY = 86400


@pytest.mark.parametrize("model", [Prediction, FlyStatus, SprayForecast, WeatherData])
def test_cached_documents_expire_a_day_after_they_were_written(model):
    expiring = [index.document for index in model.Settings.indexes if "expireAfterSeconds" in index.document]
    assert len(expiring) == 1, f"{model.__name__} needs exactly one expiry index"
    assert list(expiring[0]["key"].items()) == [("created_at", 1)]
    assert expiring[0]["expireAfterSeconds"] == ONE_DAY
