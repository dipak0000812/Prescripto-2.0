from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from jwt.exceptions import PyJWKClientError

from app.config import Settings
from app.security.auth0 import (
    ROLE_PERMISSIONS,
    ROLES_CLAIM,
    AuthPrincipal,
    get_current_principal,
    get_family_request_principal,
    require_operator,
)
from app.security.session_access import set_session_access_cookie


def _credentials() -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials="header.payload.signature",
    )


@pytest.mark.parametrize("app_env", ["development", "test", "production"])
def test_missing_auth0_configuration_rejects_unauthenticated_access(app_env: str) -> None:
    with pytest.raises(HTTPException) as error:
        get_current_principal(None, Settings(app_env=app_env))

    assert error.value.status_code == 401


def test_bearer_token_cannot_be_validated_without_auth0_configuration() -> None:
    with pytest.raises(HTTPException) as error:
        get_current_principal(_credentials(), Settings(app_env="development"))

    assert error.value.status_code == 503


def test_family_request_creation_requires_explicit_permission() -> None:
    settings = Settings(
        app_env="production",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
    )
    with (
        patch(
            "app.security.auth0.get_current_principal",
            return_value=AuthPrincipal(subject="auth0|family", permissions=frozenset()),
        ),
        pytest.raises(HTTPException) as error,
    ):
        get_family_request_principal(_credentials(), settings)

    assert error.value.status_code == 403


def test_staging_family_request_requires_an_authenticated_principal() -> None:
    settings = Settings(
        app_env="staging",
        zenkai_deployment_mode="staging",
        public_demo_mode=False,
    )
    expected = AuthPrincipal(
        subject="auth0|family",
        permissions=frozenset({"create:care_requests"}),
    )

    with patch("app.security.auth0.get_current_principal", return_value=expected):
        principal = get_family_request_principal(_credentials(), settings)

    assert principal == expected


def test_demo_family_request_does_not_require_auth0_identity() -> None:
    principal = get_family_request_principal(
        None,
        Settings(app_env="production", public_demo_mode=True),
    )

    assert principal is None


def test_auth0_token_is_verified_for_expected_issuer_and_audience() -> None:
    settings = Settings(
        app_env="production",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
    )

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, token: str):
            assert token == _credentials().credentials
            return type("SigningKey", (), {"key": "public-key"})()

    def decode(token, key, *, algorithms, audience, issuer):
        assert token == _credentials().credentials
        assert key == "public-key"
        assert algorithms == ["RS256"]
        assert audience == settings.auth0_audience
        assert issuer == "https://tenant.example.auth0.com/"
        return {"sub": "auth0|staff-1", "permissions": ["read:operator"]}

    with (
        patch("app.security.auth0._jwks_client", return_value=FakeJwksClient()),
        patch("app.security.auth0.jwt.decode", side_effect=decode),
    ):
        principal = get_current_principal(_credentials(), settings)

    assert principal == AuthPrincipal(
        subject="auth0|staff-1",
        permissions=frozenset({"read:operator", "read:notifications"}),
        roles=frozenset({"staff"}),
    )


@pytest.mark.parametrize(
    ("role", "expected_permission"),
    [
        ("patient", "create:care_requests"),
        ("provider_applicant", "submit:provider_application"),
    ],
)
def test_safe_auth0_roles_map_to_backend_permissions(
    role: str,
    expected_permission: str,
) -> None:
    settings = Settings(
        app_env="production",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
    )

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, _token: str):
            return type("SigningKey", (), {"key": "public-key"})()

    with (
        patch("app.security.auth0._jwks_client", return_value=FakeJwksClient()),
        patch(
            "app.security.auth0.jwt.decode",
            return_value={
                "sub": "auth0|safe-role",
                "permissions": [],
                "https://zenkai.care/roles": [role],
            },
        ),
    ):
        principal = get_current_principal(_credentials(), settings)

    assert role in principal.roles
    assert expected_permission in principal.permissions
    assert "manage:providers" not in principal.permissions
    assert "view:admin_dashboard" not in principal.permissions


def test_backend_permissions_and_role_claim_match_auth0_setup_docs() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    setup_document = (repository_root / "docs" / "AUTH0_SETUP.md").read_text(
        encoding="utf-8"
    )
    action_source = (repository_root / "docs" / "auth0-action.js").read_text(
        encoding="utf-8"
    )
    documented_scopes = set(
        setup_document.split("```text\n", 1)[1].split("```", 1)[0].split()
    )
    backend_permissions = set().union(*ROLE_PERMISSIONS.values())

    assert backend_permissions == documented_scopes
    assert ROLES_CLAIM == "https://zenkai.care/roles"
    assert ROLES_CLAIM in action_source


def test_unknown_auth0_role_claim_is_rejected() -> None:
    settings = Settings(
        app_env="production",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
    )

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, _token: str):
            return type("SigningKey", (), {"key": "public-key"})()

    with (
        patch("app.security.auth0._jwks_client", return_value=FakeJwksClient()),
        patch(
            "app.security.auth0.jwt.decode",
            return_value={
                "sub": "auth0|unsafe-role",
                "permissions": [],
                "https://zenkai.care/roles": ["admin"],
            },
        ),
        pytest.raises(HTTPException) as error,
    ):
        get_current_principal(_credentials(), settings)

    assert error.value.status_code == 403


def test_invalid_auth0_token_is_rejected() -> None:
    settings = Settings(
        app_env="production",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
    )

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, token: str):
            raise PyJWKClientError("unknown signing key")

    with (
        patch("app.security.auth0._jwks_client", return_value=FakeJwksClient()),
        pytest.raises(HTTPException) as error,
    ):
        get_current_principal(_credentials(), settings)

    assert error.value.status_code == 401


def test_operator_permission_is_required() -> None:
    with pytest.raises(HTTPException) as error:
        require_operator(AuthPrincipal(subject="auth0|family", permissions=frozenset()))

    assert error.value.status_code == 403


def test_operator_permission_allows_authorized_staff() -> None:
    principal = AuthPrincipal(
        subject="auth0|staff-1",
        permissions=frozenset({"read:operator"}),
    )

    assert require_operator(principal) == principal


@pytest.mark.parametrize(
    ("app_env", "deployment_mode"),
    [
        ("production", "production"),
        ("Production", "production"),
        (" production ", "production"),
        ("staging", "staging"),
    ],
)
def test_production_session_cookie_is_secure_for_normalized_environment(
    app_env: str,
    deployment_mode: str,
) -> None:
    response = Response()
    set_session_access_cookie(
        response,
        session_id="session-1",
        token="session-token",
        settings=Settings(app_env=app_env, zenkai_deployment_mode=deployment_mode),
    )

    assert "secure" in response.headers["set-cookie"].lower()
