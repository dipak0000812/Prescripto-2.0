from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import PyJWKClientError, PyJWTError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.db.tables import ProviderApplicationRecordORM, UserRecordORM
from app.security.auth import AUTH_COOKIE_NAME, decode_access_token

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
    PROVIDER_APPLICANT_ROLE: frozenset({SUBMIT_PROVIDER_APPLICATION, READ_NOTIFICATIONS}),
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
    request: Request = None,  # type: ignore[assignment]
    db: Annotated[Session | None, Depends(get_db_session)] = None,
) -> AuthPrincipal | None:
    if settings.public_demo_mode:
        return None
    has_auth = credentials is not None or (
        request is not None and bool(request.cookies.get(AUTH_COOKIE_NAME))
    )
    if not has_auth:
        return None
    principal = get_current_principal(credentials, settings, request=request, db=db)
    if CREATE_CARE_REQUESTS not in principal.permissions:
        if credentials is not None:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return None
    return principal


@lru_cache(maxsize=8)
def _jwks_client(issuer: str) -> PyJWKClient:
    return PyJWKClient(f"{issuer}.well-known/jwks.json")


def _permissions_for_roles(roles: set[str]) -> frozenset[str]:
    permission_set: set[str] = set()
    for role in roles:
        if role in ROLE_PERMISSIONS:
            permission_set.update(ROLE_PERMISSIONS[role])
    return frozenset(permission_set)


def _principal_from_local_token(
    token: str,
    settings: Settings,
    db: Session | None,
) -> AuthPrincipal:
    claims = decode_access_token(token, settings)
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise HTTPException(status_code=401, detail="Access token has no subject")

    if db is not None:
        user = db.get(UserRecordORM, subject)
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=401,
                detail="Invalid or expired access token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        raw_roles = user.roles_json or []
    else:
        raw_roles = claims.get("roles", [])

    if not isinstance(raw_roles, list) or not all(
        isinstance(role, str) and role in ROLE_PERMISSIONS for role in raw_roles
    ):
        raise HTTPException(status_code=403, detail="Invalid role claims")

    base_principal = AuthPrincipal(
        subject=subject,
        permissions=_permissions_for_roles(set(raw_roles)),
        roles=frozenset(raw_roles),
    )
    if db is not None:
        roles = set(effective_roles(db, base_principal))
        return AuthPrincipal(
            subject=subject,
            permissions=_permissions_for_roles(roles),
            roles=frozenset(roles),
        )
    return base_principal


def _principal_from_auth0_token(token: str, settings: Settings) -> AuthPrincipal:
    try:
        signing_key = _jwks_client(settings.auth0_issuer).get_signing_key_from_jwt(token)
        claims: dict[str, Any] = jwt.decode(
            token,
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


def get_current_principal(
    credentials: CredentialsDep,
    settings: SettingsDep,
    request: Request = None,  # type: ignore[assignment]
    db: Annotated[Session | None, Depends(get_db_session)] = None,
) -> AuthPrincipal:
    token = credentials.credentials if credentials is not None else None
    if not token and request is not None:
        token = request.cookies.get(AUTH_COOKIE_NAME)

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not settings.auth_configured:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured",
        )

    try:
        algorithm = jwt.get_unverified_header(token).get("alg")
    except PyJWTError:
        algorithm = None

    if algorithm == "HS256" and settings.local_auth_configured:
        return _principal_from_local_token(token, settings, db)
    if settings.auth0_configured and algorithm != "HS256":
        return _principal_from_auth0_token(token, settings)
    if settings.local_auth_configured:
        return _principal_from_local_token(token, settings, db)
    raise HTTPException(
        status_code=503,
        detail="Authentication is not configured",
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
