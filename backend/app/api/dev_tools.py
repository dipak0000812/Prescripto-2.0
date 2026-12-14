from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.database import get_db_session
from app.security.auth0 import (
    CredentialsDep,
    get_current_principal,
)

router = APIRouter(prefix="/dev", tags=["local development"])
DbSession = Annotated[Session, Depends(get_db_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


class DeveloperIdentity(BaseModel):
    subject: str
    roles: list[str]
    permissions: list[str]


@router.get("/whoami", response_model=DeveloperIdentity)
def read_developer_identity(
    request: Request,
    credentials: CredentialsDep,
    settings: SettingsDep,
    db: DbSession,
) -> DeveloperIdentity:
    if settings.zenkai_deployment_mode.strip().lower() != "local":
        raise HTTPException(status_code=404, detail="Not found")

    principal = get_current_principal(credentials, settings, request=request, db=db)
    return DeveloperIdentity(
        subject=principal.subject,
        roles=sorted(principal.roles),
        permissions=sorted(principal.permissions),
    )
