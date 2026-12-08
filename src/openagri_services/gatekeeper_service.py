"""GateKeeper: signing in and out, and registering the service's endpoints."""

from fastapi import FastAPI
import httpx

from src.core import config
from src.openagri_services.base import MicroserviceClient

class GatekeeperServiceClient(MicroserviceClient):

    """The GateKeeper client of the start-up registration."""
    def __init__(self, app: FastAPI):
        super().__init__(base_url=config.GATEKEEPER_URL, service_name="Gatekeeper", app=app)


    @staticmethod
    async def gk_get_jwt_token() -> str:
        """Signs in with the service's GateKeeper account; returns the access and refresh tokens."""
        login_credentials = {
            'username': config.WEATHER_SRV_GATEKEEPER_USER,
            'password': config.WEATHER_SRV_GATEKEEPER_PASSWORD
        }

        async with httpx.AsyncClient() as client:
            url = f'{config.GATEKEEPER_URL}/api/login/'
            r = await client.post(url, data=login_credentials)
            r.raise_for_status()
            return (r.json()['access'], r.json()['refresh'])


    async def gk_logout(self, refresh_token):
        """Signs out with the refresh token."""
        return await self.post('/api/logout/', json={"refresh": refresh_token})


    async def gk_service_directory(self) -> dict:
        """The endpoints registered with GateKeeper."""
        return await self.get('/api/service_directory/')


    async def gk_service_register(self, service_data: dict) -> dict:
        """Registers one endpoint and its methods with GateKeeper."""
        return await self.post('/api/register_service/', json=service_data)
