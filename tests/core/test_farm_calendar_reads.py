"""Reading Farm Calendar's parcels costs two calls, the parcels and the farms, whatever the number of parcels."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.openagri_services.farmcalendar_service import FarmCalendarServiceClient


def farm(uuid, name):
    return {"@id": f"urn:farmcalendar:Farm:{uuid}", "name": name}


def parcel(n, farm_uuid):
    return {"@id": f"urn:farmcalendar:FarmParcel:{n}", "identifier": f"P{n}", "farm": {"@id": f"urn:farmcalendar:Farm:{farm_uuid}"},
            "location": {"lat": 40.0 + n, "long": 20.0 + n}}


def client_answering(answers):
    client = FarmCalendarServiceClient.__new__(FarmCalendarServiceClient)
    client.app = SimpleNamespace(state=SimpleNamespace())
    client.get = AsyncMock(side_effect=lambda path, **kwargs: answers[path])
    return client


@pytest.mark.anyio
async def test_two_calls_for_any_number_of_parcels():
    client = client_answering({
        "/FarmParcels/": {"@graph": [parcel(n, "f1" if n % 2 else "f2") for n in range(50)]},
        "/Farm/": {"@graph": [farm("f1", "Olive grove"), farm("f2", "Vineyard")]},
    })
    locations = await client.fetch_locations()
    assert [call.args[0] for call in client.get.await_args_list] == ["/FarmParcels/", "/Farm/"]
    assert len(locations) == 50
    assert locations[1]["farm_name"] == "Olive grove"
    assert locations[2]["farm_name"] == "Vineyard"
    assert locations[2] == {"lat": 42.0, "lon": 22.0, "identifier": "P2",
                            "parcel_id": "urn:farmcalendar:FarmParcel:2", "farm_name": "Vineyard"}


@pytest.mark.anyio
async def test_a_parcel_whose_farm_is_unknown_keeps_a_placeholder_name():
    client = client_answering({
        "/FarmParcels/": {"@graph": [parcel(1, "gone")]},
        "/Farm/": {"@graph": [farm("f1", "Olive grove")]},
    })
    locations = await client.fetch_locations()
    assert locations[0]["farm_name"] == "Unknown Farm"
