from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.security.auth0 import (
    CredentialsDep,
    get_current_principal,
)

router = APIRouter(prefix="/dev", tags=["local development"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


class DeveloperIdentity(BaseModel):
    subject: str
    roles: list[str]
    permissions: list[str]


@router.get("/whoami", response_model=DeveloperIdentity)
def read_developer_identity(
    credentials: CredentialsDep,
    settings: SettingsDep,
) -> DeveloperIdentity:
    if settings.zenkai_deployment_mode.strip().lower() != "local":
        raise HTTPException(status_code=404, detail="Not found")

    principal = get_current_principal(credentials, settings)
    return DeveloperIdentity(
        subject=principal.subject,
        roles=sorted(principal.roles),
        permissions=sorted(principal.permissions),
    )
