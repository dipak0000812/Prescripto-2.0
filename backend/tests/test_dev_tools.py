from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app
from app.security.auth0 import AuthPrincipal


def test_local_whoami_returns_validated_identity_without_a_token(
    monkeypatch,
) -> None:
    settings = Settings(
        _env_file=None,
        zenkai_deployment_mode="local",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
    )
    principal = AuthPrincipal(
        subject="auth0|local-user",
        permissions=frozenset({"create:care_requests", "read:notifications"}),
        roles=frozenset({"patient"}),
    )
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)

    with patch("app.api.dev_tools.get_current_principal", return_value=principal):
        response = TestClient(app).get(
            "/dev/whoami",
            headers={"Authorization": "Bearer test-token-never-returned"},
        )

    assert response.status_code == 200
    assert response.json() == {
        "subject": "auth0|local-user",
        "roles": ["patient"],
        "permissions": ["create:care_requests", "read:notifications"],
    }
    assert "test-token-never-returned" not in response.text


def test_local_whoami_is_not_available_outside_local_mode(monkeypatch) -> None:
    settings = Settings(
        _env_file=None,
        zenkai_deployment_mode="production",
    )
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)

    with patch("app.api.dev_tools.get_current_principal") as get_principal:
        response = TestClient(app).get("/dev/whoami")

    assert response.status_code == 404
    get_principal.assert_not_called()
