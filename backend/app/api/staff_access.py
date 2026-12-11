from typing import Annotated

from fastapi import APIRouter, Depends

from app.security.auth0 import AuthPrincipal, get_current_principal

router = APIRouter(prefix="/admin", tags=["staff access"])


@router.get("/access")
def read_staff_access(
    principal: Annotated[AuthPrincipal, Depends(get_current_principal)],
) -> dict[str, list[str]]:
    return {"permissions": sorted(principal.permissions)}
