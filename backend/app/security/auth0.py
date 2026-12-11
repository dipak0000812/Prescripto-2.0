from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientError, PyJWTError

from app.config import Settings, get_settings

_bearer_scheme = HTTPBearer(auto_error=False)
SettingsDep = Annotated[Settings, Depends(get_settings)]
CredentialsDep = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)]


@dataclass(frozen=True)
class AuthPrincipal:
    subject: str
    permissions: frozenset[str]


@lru_cache(maxsize=8)
def _jwks_client(issuer: str) -> PyJWKClient:
    return PyJWKClient(f"{issuer}.well-known/jwks.json")


def get_current_principal(
    credentials: CredentialsDep,
    settings: SettingsDep,
) -> AuthPrincipal:
    if not settings.auth0_configured:
        if settings.app_env in {"development", "test"}:
            return AuthPrincipal(
                subject="local-development",
                permissions=frozenset(
                    {
                        "read:operator",
                        "manage:providers",
                        "submit:provider_application",
                        "manage:referrals",
                    }
                ),
            )
        raise HTTPException(
            status_code=503,
            detail="Staff authentication is not configured",
        )
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        signing_key = _jwks_client(settings.auth0_issuer).get_signing_key_from_jwt(
            credentials.credentials
        )
        claims: dict[str, Any] = jwt.decode(
            credentials.credentials,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.auth0_audience,
            issuer=settings.auth0_issuer,
        )
    except (PyJWKClientError, PyJWTError) as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    subject = claims.get("sub")
    permissions = claims.get("permissions", [])
    if not isinstance(subject, str) or not subject:
        raise HTTPException(status_code=401, detail="Access token has no subject")
    if not isinstance(permissions, list) or not all(
        isinstance(permission, str) for permission in permissions
    ):
        raise HTTPException(status_code=403, detail="Invalid permission claims")
    return AuthPrincipal(subject=subject, permissions=frozenset(permissions))


def require_permission(permission: str) -> Callable[..., AuthPrincipal]:
    def check_permission(principal: Annotated[AuthPrincipal, Depends(get_current_principal)]):
        if permission not in principal.permissions:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return principal

    return check_permission


require_operator = require_permission("read:operator")
