"""Puts the endpoint routers together under their prefixes."""

from fastapi import APIRouter
from .endpoints import auth, locations, history, forecast


# The endpoint routers, their prefixes and tags. They build api_router, and the start-up registers their routes
# with GateKeeper from this list, because FastAPI 0.13x and later no longer copies included routes into a router.
ENDPOINT_ROUTERS = (
    ("/locations", locations.router, ["locations"]),
    ("/auth", auth.router, ["authentication"]),
    ("/history", history.router, ["history"]),
    ("/forecast", forecast.router, ["forecast-hourly"]),
)

api_router = APIRouter()
for prefix, router, tags in ENDPOINT_ROUTERS:
    api_router.include_router(router, prefix=prefix, tags=tags)

