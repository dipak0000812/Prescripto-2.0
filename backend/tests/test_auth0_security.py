from unittest.mock import patch

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from jwt.exceptions import PyJWKClientError

from app.config import Settings
from app.security.auth0 import (
    AuthPrincipal,
    get_current_principal,
    require_operator,
)


def _credentials() -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials="header.payload.signature",
    )


def test_production_fails_closed_without_auth0_configuration() -> None:
    with pytest.raises(HTTPException) as error:
        get_current_principal(None, Settings(app_env="production"))

    assert error.value.status_code == 503


def test_development_without_auth0_keeps_local_operator_workflow() -> None:
    principal = get_current_principal(None, Settings(app_env="development"))

    assert principal.subject == "local-development"
    assert "read:operator" in principal.permissions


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
        permissions=frozenset({"read:operator"}),
    )


def test_invalid_auth0_token_is_rejected() -> None:
    settings = Settings(
        app_env="production",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
    )

    class FakeJwksClient:
        def get_signing_key_from_jwt(self, token: str):
            raise PyJWKClientError("unknown signing key")

    with patch("app.security.auth0._jwks_client", return_value=FakeJwksClient()):
        with pytest.raises(HTTPException) as error:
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
