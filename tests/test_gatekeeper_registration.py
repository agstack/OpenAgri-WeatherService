"""
The routes registered with GateKeeper at start-up, and the start-up handlers.

FastAPI 0.13x and later no longer copies included routes into app.routes and no longer has
FastAPI.add_event_handler, which would have stopped the service at start-up or registered nothing. The
registration therefore reads the routes from the routers, and the handlers are added to the application's router.
"""
from fastapi.routing import APIRoute

from src.api.api import data_router
from src.api.api_v1.api import ENDPOINT_ROUTERS
from src.core.app import API_V1_PREFIX, routes_to_register


def test_every_route_of_the_routers_is_registered_with_its_full_path():
    registered = {(path, tuple(sorted(methods))) for path, methods in routes_to_register()}
    expected = {(route.path, tuple(sorted(route.methods))) for route in data_router.routes if isinstance(route, APIRoute)}
    expected |= {
        (API_V1_PREFIX + prefix + route.path, tuple(sorted(route.methods)))
        for prefix, router, _ in ENDPOINT_ROUTERS
        for route in router.routes
        if isinstance(route, APIRoute)
    }
    assert registered == expected
    assert ("/api/data/forecast5/", ("GET",)) in registered
    assert any(path.startswith("/api/v1/locations/") for path, _ in registered)


def test_start_up_work_is_added_to_the_router(app):
    assert len(app.router.on_startup) >= 6
    assert len(app.router.on_shutdown) >= 1
