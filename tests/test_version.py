"""GET /version: the commit this image was built from, for the GateKeeper's version check."""

from src.core import config
from src.core.app import routes_to_register


async def test_version_reports_the_commit_without_a_sign_in(async_client, monkeypatch):
    monkeypatch.setattr(config, "OPENAGRI_COMMIT", "0a1b2c3d4e5f")
    response = await async_client.get("/version")   # no Authorization header
    assert response.status_code == 200
    assert response.json() == {"service": "weather", "commit": "0a1b2c3d4e5f"}


async def test_an_image_built_without_a_commit_says_so(async_client, monkeypatch):
    monkeypatch.setattr(config, "OPENAGRI_COMMIT", "")
    assert (await async_client.get("/version")).json() == {"service": "weather", "commit": ""}


def test_version_is_neither_registered_with_the_gatekeeper_nor_documented(app):
    assert all("version" not in path for path, _ in routes_to_register())
    assert "/version" not in app.openapi().get("paths", {})
