import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import clear_settings_cache
from app.main import SPAStaticFiles, app


def test_health_returns_ok() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "zenkai"}


def test_runtime_config_exposes_only_public_frontend_settings(
    monkeypatch,
) -> None:
    monkeypatch.setenv("VITE_AUTH0_DOMAIN", "tenant.example.auth0.com")
    monkeypatch.setenv("VITE_AUTH0_CLIENT_ID", "public-client-id")
    monkeypatch.setenv("VITE_AUTH0_AUDIENCE", "https://api.example")
    monkeypatch.setenv("VITE_CONTACT_PHONE", "+912012345678")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
    monkeypatch.setenv("GROQ_API_KEY", "must-not-be-exposed")
    clear_settings_cache()

    try:
        response = TestClient(app).get("/runtime-config.js")
        assert response.status_code == 200
        config = json.loads(
            response.text.removeprefix("window.__ZENKAI_CONFIG__ = ").removesuffix(";")
        )
        assert config == {
            "apiBaseUrl": "",
            "auth0Domain": "tenant.example.auth0.com",
            "auth0ClientId": "public-client-id",
            "auth0Audience": "https://api.example",
            "contactPhone": "+912012345678",
            "publicDemo": True,
            "supportEmail": "",
        }
        assert "must-not-be-exposed" not in response.text
    finally:
        clear_settings_cache()


def test_spa_static_files_disables_index_cache_and_serves_spa_routes(tmp_path) -> None:
    (tmp_path / "index.html").write_text("<html><body>zenkai-new</body></html>", encoding="utf-8")
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir()
    (assets_dir / "index-abc123.js").write_text("console.log('ok');", encoding="utf-8")

    test_app = FastAPI()
    test_app.mount("/", SPAStaticFiles(directory=tmp_path, html=True), name="frontend")
    spa_client = TestClient(test_app)

    root = spa_client.get("/")
    assert root.status_code == 200
    assert "zenkai-new" in root.text
    assert "no-store" in root.headers.get("cache-control", "")
    assert "no-cache" in root.headers.get("cache-control", "")

    for route in ("/privacy", "/terms", "/contact"):
        spa_page = spa_client.get(route)
        assert spa_page.status_code == 200
        assert "zenkai-new" in spa_page.text
        assert "no-store" in spa_page.headers.get("cache-control", "")

    asset = spa_client.get("/assets/index-abc123.js")
    assert asset.status_code == 200
    assert "immutable" in asset.headers.get("cache-control", "")

    assert spa_client.get("/assets/missing.js").status_code == 404
    assert spa_client.get("/not-a-route").status_code == 404
