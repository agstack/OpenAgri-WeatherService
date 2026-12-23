"""#47: Farm Calendar is reached through the GateKeeper's proxy when there is a GateKeeper, unless an address is set."""
import importlib

from src.core import config


def reloaded(monkeypatch, **env):
    for name in ("GATEKEEPER_URL", "GATEKEEPER_FARM_CALENDAR_API"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    try:
        return importlib.reload(config).GATEKEEPER_FARM_CALENDAR_API
    finally:
        monkeypatch.undo()
        importlib.reload(config)


def test_with_a_gatekeeper_the_proxy_is_used(monkeypatch):
    assert reloaded(monkeypatch, GATEKEEPER_URL="http://gatekeeper:8001/") == "http://gatekeeper:8001/api/proxy/farmcalendar/api/v1"
    assert reloaded(monkeypatch, GATEKEEPER_URL="http://gatekeeper:8001/", GATEKEEPER_FARM_CALENDAR_API="") == \
        "http://gatekeeper:8001/api/proxy/farmcalendar/api/v1"


def test_without_a_gatekeeper_farm_calendar_itself(monkeypatch):
    assert reloaded(monkeypatch) == "http://farmcalendar:8002/api/v1"


def test_an_address_set_wins(monkeypatch):
    assert reloaded(monkeypatch, GATEKEEPER_URL="http://gatekeeper:8001/", GATEKEEPER_FARM_CALENDAR_API="http://farmcalendar:8002/api/v1/") == \
        "http://farmcalendar:8002/api/v1"
