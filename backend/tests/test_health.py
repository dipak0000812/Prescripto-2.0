import json

from fastapi.testclient import TestClient

from app.config import clear_settings_cache
from app.main import app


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
