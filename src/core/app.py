"""The FastAPI application and what it does at start-up: the database, routes, GateKeeper registration, the
drone list, and the jobs that send forecasts to Farm Calendar.
"""

from functools import partial
import logging
import os


import fastapi
from fastapi.openapi.utils import get_openapi
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.routing import APIRoute
from motor.motor_asyncio import AsyncIOMotorClient
from beanie import init_beanie, Document

from src.core import config
from src.core.security import create_gk_jwt_tokens
from src import utils
from src.core.dao import Dao
from src.api.api import data_router
from src.api.api_v1.api import ENDPOINT_ROUTERS, api_router
from src.external_services.openweathermap import OpenWeatherMap
from src.openagri_services.gatekeeper_service import GatekeeperServiceClient
from src.openagri_services.farmcalendar_service import FarmCalendarServiceClient
import src.scheduler as scheduler


logger = logging.getLogger(__name__)

API_V1_PREFIX = "/api/v1"


def routes_to_register() -> list[tuple[str, set]]:
    """
    (path, methods) of every route the service serves, read from its routers; FastAPI 0.13x and later no longer
    copies included routes into app.routes.
    """
    routes = [(route.path, route.methods) for route in data_router.routes if isinstance(route, APIRoute)]
    routes += [
        (API_V1_PREFIX + prefix + route.path, route.methods)
        for prefix, router, _ in ENDPOINT_ROUTERS
        for route in router.routes
        if isinstance(route, APIRoute)
    ]
    return routes


class Application(fastapi.FastAPI):

    """The Weather service application; each setup_ method adds its part of the start-up work."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.dao = self.setup_dao()
        self.weather_app = self.setup_weather_app()
        self.setup_uavs()
        self.setup_routes()
        self.setup_version()
        self.setup_openapi()
        self.setup_middlewares()
        self.setup_fc_jobs()


    def setup_dao(self):

        """Connects to MongoDB at start-up (and closes it at shut-down); returns the data access object."""
        async def db_up(app: Application):
            await app.dao.db.admin.command('ping')
            logger.debug("You successfully connected to MongoDB!")
            # Init beanie with the Product document class
            await init_beanie(
                database=app.dao.db.get_database(config.DATABASE_NAME),
                document_models=utils.load_classes('**/models/**.py', (Document,))
            )

        async def db_down(app: Application):
            app.dao.db.close()
            logger.debug("Database closed!")

        self.router.add_event_handler(event_type="startup", func=partial(db_up, app=self))
        self.router.add_event_handler(event_type='shutdown', func=partial(db_down, app=self))
        return Dao(AsyncIOMotorClient(config.DATABASE_URI))

    def setup_routes(self):

        """Adds the routes at start-up and, with GateKeeper, registers those not registered yet."""
        async def add_router(app: Application):
            logger.debug("Setup routes")
            app.include_router(data_router)
            app.include_router(api_router, prefix=API_V1_PREFIX)
            logger.debug("Routes added!")

        async def register_routes(app: Application):
            logger.debug("Registering routes to Gatekeeper")

            await app.setup_authentication_tokens()
            gk_client = GatekeeperServiceClient(app)
            logging.debug("Signed in to GateKeeper")  # not the token: anyone who reads the log could use it

            service_directory = await gk_client.gk_service_directory()
            logging.debug("Fetched service directory: %s", service_directory)

            app_routes = routes_to_register()
            logging.debug("App routes: %s", app_routes)

            existing_endpoints = {entry["endpoint"]: entry for entry in service_directory}
            for path, methods in app_routes:
                relative_path = path.lstrip("/")
                if relative_path not in existing_endpoints:
                    service_data = {
                        "base_url": f"http://{config.WEATHER_SRV_HOSTNAME}:{config.WEATHER_SRV_PORT}/",
                        "service_name": "weather_data",
                        "endpoint": relative_path,
                        "methods": list(methods),
                    }
                    response = await gk_client.gk_service_register(service_data)
                    logging.info("Registered new service: %s", response)
            # The sign-in stays: the jobs use its token right after this. A sign-out here left a token the
            # GateKeeper refuses, so the first Farm Calendar call through its proxy failed and had to sign in again.


        self.router.add_event_handler(event_type="startup", func=partial(add_router, app=self))
        if config.GATEKEEPER_URL:
            self.router.add_event_handler(event_type="startup", func=partial(register_routes, app=self))
        return


    def setup_weather_app(self):
        """The OpenWeatherMap service, given the data access object at start-up."""
        logger.debug("Setup connection with external weather service")

        async def add_dao(app: Application):
            app.weather_app.setup_dao(app.dao)

        self.router.add_event_handler(event_type="startup", func=partial(add_dao, app=self))
        return OpenWeatherMap()

    def setup_uavs(self):
        """Loads the drone models from /data/drone_registrations.csv at start-up, when the file is there."""
        logger.debug("Load the drone models at start-up")

        async def load_uavs_from_csv():
            csv_path = '/data/drone_registrations.csv'
            if os.path.isfile(csv_path):
                await utils.load_uavs_from_csv(csv_path)

        self.router.add_event_handler(event_type="startup", func=partial(load_uavs_from_csv))

    def setup_openapi(self):

        """Builds the API description once, at start-up."""
        async def add_openapi_schema(app: Application):
            if app.openapi_schema:
                return
            openapi_schema = get_openapi(
                title="OpenAgri Weather service",
                version="2.5.0",
                summary="This is OpenAPI for OpenAgri Weather service",
                description="",
                routes=app.routes,
            )
            app.openapi_schema = openapi_schema

        self.router.add_event_handler(event_type="startup", func=partial(add_openapi_schema, app=self))
        return

    def setup_version(self):

        """GET /version: the commit this image was built from (OPENAGRI_COMMIT), for the GateKeeper's version check.
        Not in the API documentation and not registered with the GateKeeper (it is asked at the internal address)."""
        async def version():
            return {"service": "weather", "commit": config.OPENAGRI_COMMIT}

        self.add_api_route("/version", version, methods=["GET"], include_in_schema=False)
        return

    def setup_middlewares(self):

        """Accepts requests only for the allowed host names (EXTRA_ALLOWED_HOSTS)."""
        self.add_middleware(TrustedHostMiddleware, allowed_hosts=config.EXTRA_ALLOWED_HOSTS)
        return

    def setup_fc_jobs(self):

        """With GateKeeper: reads Farm Calendar's parcels and drones and starts the jobs that send THI, flight
        and spraying forecasts. Without: only restarts the daily history updates of the cached locations.
        """
        async def start_scheduler(app: Application):
            if config.GATEKEEPER_URL:
                app.state.fc_client = FarmCalendarServiceClient(app)
                await app.state.fc_client.fetch_and_cache_locations()
                await app.state.fc_client.fetch_and_cache_uavs()
                if config.PUSH_THI_TO_FARMCALENDAR or config.PUSH_THI_ALERTS_TO_FARMCALENDAR:
                    await app.state.fc_client.fetch_or_create_thi_activity_type()
                if config.PUSH_FLIGHT_FORECAST_TO_FARMCALENDAR:
                    await app.state.fc_client.fetch_or_create_flight_forecast_activity_type()
                if config.PUSH_SPRAY_F_TO_FARMCALENDAR:
                    await app.state.fc_client.fetch_or_create_spray_forecast_activity_type()

                await scheduler.start_scheduler(app)
            else:
                # No GateKeeper configured: still restart sliding window refresh
                # jobs for any locations that were cached before this restart.
                await scheduler.schedule_cached_location_jobs()

        self.router.add_event_handler(event_type="startup", func=partial(start_scheduler, app=self))
        return

    async def setup_authentication_tokens(self):
        """Signs in to GateKeeper and keeps the service's tokens in app.state."""
        self.state.access_token, self.state.refresh_token = await create_gk_jwt_tokens()
