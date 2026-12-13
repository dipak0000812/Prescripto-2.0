from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientError, PyJWTError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import ProviderApplicationRecordORM

_bearer_scheme = HTTPBearer(auto_error=False)
SettingsDep = Annotated[Settings, Depends(get_settings)]
CredentialsDep = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)]

ROLES_CLAIM = "https://zenkai.care/roles"
PATIENT_ROLE = "patient"
PROVIDER_APPLICANT_ROLE = "provider_applicant"
PROVIDER_ROLE = "provider"
STAFF_ROLE = "staff"
ADMIN_ROLE = "admin"

@dataclass(frozen=True)
class AuthPrincipal:
    subject: str
    permissions: frozenset[str]
    roles: frozenset[str] = frozenset()

CREATE_CARE_REQUESTS = "create:care_requests"
READ_OWN_CARE_REQUESTS = "read:own_care_requests"
WITHDRAW_OWN_CARE_REQUESTS = "withdraw:own_care_requests"
READ_PROVIDER_REFERRALS = "read:provider_referrals"
RESPOND_TO_PROVIDER_REFERRALS = "respond:provider_referrals"
SUBMIT_PROVIDER_APPLICATION = "submit:provider_application"
VIEW_ADMIN_DASHBOARD = "view:admin_dashboard"
READ_NOTIFICATIONS = "read:notifications"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    PATIENT_ROLE: frozenset(
        {
            CREATE_CARE_REQUESTS,
            READ_OWN_CARE_REQUESTS,
            WITHDRAW_OWN_CARE_REQUESTS,
            READ_NOTIFICATIONS,
        }
    ),
    PROVIDER_APPLICANT_ROLE: frozenset(
        {SUBMIT_PROVIDER_APPLICATION, READ_NOTIFICATIONS}
    ),
    PROVIDER_ROLE: frozenset(
        {READ_PROVIDER_REFERRALS, RESPOND_TO_PROVIDER_REFERRALS, READ_NOTIFICATIONS}
    ),
    STAFF_ROLE: frozenset({"read:operator", READ_NOTIFICATIONS}),
    ADMIN_ROLE: frozenset(
        {
            "read:operator",
            "manage:providers",
            "manage:referrals",
            VIEW_ADMIN_DASHBOARD,
            READ_NOTIFICATIONS,
        }
    ),
}
SAFE_TOKEN_ROLES = frozenset({PATIENT_ROLE, PROVIDER_APPLICANT_ROLE})
PROVIDER_PERMISSIONS = ROLE_PERMISSIONS[PROVIDER_ROLE]
STAFF_PERMISSIONS = frozenset({"read:operator", "manage:providers", "manage:referrals"})


def get_family_request_principal(
    credentials: CredentialsDep,
    settings: SettingsDep,
) -> AuthPrincipal | None:
    if not settings.is_real_deployment:
        return None
    principal = get_current_principal(credentials, settings)
    if CREATE_CARE_REQUESTS not in principal.permissions:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return principal


@lru_cache(maxsize=8)
def _jwks_client(issuer: str) -> PyJWKClient:
    return PyJWKClient(f"{issuer}.well-known/jwks.json")


def get_current_principal(
    credentials: CredentialsDep,
    settings: SettingsDep,
) -> AuthPrincipal:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not settings.auth0_configured:
        raise HTTPException(
            status_code=503,
            detail="Auth0 authentication is not configured",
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
    claimed_roles = claims.get(ROLES_CLAIM, [])
    if not isinstance(claimed_roles, list) or not all(
        isinstance(role, str) and role in SAFE_TOKEN_ROLES for role in claimed_roles
    ):
        raise HTTPException(status_code=403, detail="Invalid role claims")

    role_set = set(claimed_roles)
    permission_set = set(permissions)
    if permission_set.intersection(STAFF_PERMISSIONS):
        role_set.add(STAFF_ROLE)
    if VIEW_ADMIN_DASHBOARD in permission_set:
        role_set.add(ADMIN_ROLE)
    for role in role_set:
        permission_set.update(ROLE_PERMISSIONS[role])
    return AuthPrincipal(
        subject=subject,
        permissions=frozenset(permission_set),
        roles=frozenset(role_set),
    )


def effective_roles(db: Session, principal: AuthPrincipal) -> frozenset[str]:
    roles = set(principal.roles)
    if PROVIDER_APPLICANT_ROLE in roles:
        approved_application = (
            db.query(ProviderApplicationRecordORM.id)
            .filter_by(auth0_subject=principal.subject, status="approved")
            .first()
        )
        if approved_application is not None:
            roles.add(PROVIDER_ROLE)
    return frozenset(roles)


def require_permission(permission: str) -> Callable[..., AuthPrincipal]:
    def check_permission(
        principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
        db: Annotated[Session | None, Depends(get_db_session)] = None,
    ) -> AuthPrincipal:
        if permission in principal.permissions:
            return principal
        if (
            db is not None
            and permission in PROVIDER_PERMISSIONS
            and PROVIDER_APPLICANT_ROLE in principal.roles
        ):
            roles = effective_roles(db, principal)
            if PROVIDER_ROLE in roles:
                return AuthPrincipal(
                    subject=principal.subject,
                    permissions=principal.permissions.union(PROVIDER_PERMISSIONS),
                    roles=roles,
                )
        if permission not in principal.permissions:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return principal

    return check_permission


require_operator = require_permission("read:operator")
