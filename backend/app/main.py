import asyncio
import json
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from app.api.accounts import auth_router
from app.api.accounts import router as accounts_router
from app.api.admin_complaints import router as admin_complaints_router
from app.api.admin_dashboard import router as admin_dashboard_router
from app.api.admin_requests import router as admin_requests_router
from app.api.demo import router as demo_router
from app.api.dev_tools import router as dev_tools_router
from app.api.events import router as events_router
from app.api.family_profiles import router as family_profiles_router
from app.api.family_profiles import session_router as saved_profile_session_router
from app.api.family_requests import router as family_requests_router
from app.api.notifications import router as notifications_router
from app.api.operator import router as operator_router
from app.api.provider_referrals import router as provider_referrals_router
from app.api.provider_requests import router as provider_requests_router
from app.api.providers import admin_router as provider_admin_router
from app.api.providers import providers_router
from app.api.providers import router as provider_applications_router
from app.api.referrals import router as referral_admin_router
from app.api.requests import router as requests_router
from app.api.requests_status import router as requests_status_router
from app.api.sessions import router as sessions_router
from app.api.staff_access import router as staff_access_router
from app.api.twilio import router as twilio_router
from app.api.waitlists import router as waitlists_router
from app.config import get_settings
from app.db.database import get_session_factory, init_db
from app.services.complaints import flag_overdue_requests
from app.services.notifications import deliver_pending_notifications
from app.services.provider_loader import load_providers_from_seed
from app.services.session_retention import (
    delete_expired_family_profiles,
    delete_expired_sessions,
)

settings = get_settings()
logger = logging.getLogger(__name__)


def _delete_expired_sessions() -> int:
    runtime_settings = get_settings()
    with get_session_factory()() as db:
        deleted_count = delete_expired_sessions(
            db,
            retention_days=runtime_settings.transcript_retention_days,
        )
        deleted_profiles = delete_expired_family_profiles(db)
        db.commit()
        if deleted_count or deleted_profiles:
            logger.info(
                "Deleted expired family data",
                extra={
                    "session_count": deleted_count,
                    "saved_profile_count": deleted_profiles,
                },
            )
        return deleted_count


async def _session_retention_worker() -> None:
    while True:
        await asyncio.sleep(24 * 60 * 60)
        try:
            await asyncio.to_thread(_delete_expired_sessions)
        except Exception:
            logger.exception("Session retention cleanup failed")


def _deliver_notifications() -> int:
    runtime_settings = get_settings()
    with get_session_factory()() as db:
        return deliver_pending_notifications(db, settings=runtime_settings)


async def _notification_worker() -> None:
    while True:
        try:
            delivered_count = await asyncio.to_thread(_deliver_notifications)
            if delivered_count:
                logger.info(
                    "Delivered transactional notifications",
                    extra={"notification_count": delivered_count},
                )
        except Exception:
            logger.exception("Transactional notification delivery failed")
        await asyncio.sleep(15)


def _flag_overdue_requests() -> int:
    runtime_settings = get_settings()
    with get_session_factory()() as db:
        return flag_overdue_requests(db, settings=runtime_settings)


async def _overdue_request_worker() -> None:
    while True:
        try:
            flagged_count = await asyncio.to_thread(_flag_overdue_requests)
            if flagged_count:
                logger.info(
                    "Flagged overdue care requests",
                    extra={"flagged_count": flagged_count},
                )
        except Exception:
            logger.exception("Overdue request monitoring failed")
        await asyncio.sleep(300)


@asynccontextmanager
async def lifespan(app: FastAPI):
    runtime_settings = get_settings()
    runtime_settings.validate_production_settings()
    if runtime_settings.is_real_deployment and runtime_settings.enable_telephony:
        from app.voice.availability import telephony_pipeline_available

        if not telephony_pipeline_available():
            raise RuntimeError(
                "Telephony is enabled but optional dependencies are missing; "
                "build with INSTALL_TELEPHONY=true"
            )
    init_db()
    with get_session_factory()() as db:
        if runtime_settings.should_seed_demo_providers:
            load_providers_from_seed(db)
        db.commit()
    retention_task = None
    notification_task = None
    overdue_task = None
    if runtime_settings.is_deployed:
        _delete_expired_sessions()
        retention_task = asyncio.create_task(_session_retention_worker())
    if (
        runtime_settings.enable_email_notifications
        and runtime_settings.app_env.strip().lower() != "test"
        and ":memory:" not in runtime_settings.database_url
        and not app.dependency_overrides
    ):
        notification_task = asyncio.create_task(_notification_worker())
    if (
        runtime_settings.app_env.strip().lower() != "test"
        and not runtime_settings.public_demo_mode
        and ":memory:" not in runtime_settings.database_url
        and not app.dependency_overrides
    ):
        overdue_task = asyncio.create_task(_overdue_request_worker())
    try:
        yield
    finally:
        if retention_task is not None:
            retention_task.cancel()
            with suppress(asyncio.CancelledError):
                await retention_task
        if notification_task is not None:
            notification_task.cancel()
            with suppress(asyncio.CancelledError):
                await notification_task
        if overdue_task is not None:
            overdue_task.cancel()
            with suppress(asyncio.CancelledError):
                await overdue_task


app = FastAPI(title="Zenkai", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(sessions_router)
app.include_router(family_requests_router)
app.include_router(accounts_router)
app.include_router(auth_router)
app.include_router(notifications_router)
app.include_router(admin_dashboard_router)
app.include_router(admin_complaints_router)
app.include_router(admin_requests_router)
app.include_router(family_profiles_router)
app.include_router(saved_profile_session_router)
app.include_router(demo_router)
app.include_router(operator_router)
app.include_router(provider_referrals_router)
app.include_router(provider_requests_router)
app.include_router(provider_applications_router)
app.include_router(providers_router)
app.include_router(provider_admin_router)
app.include_router(referral_admin_router)
app.include_router(requests_status_router)
app.include_router(requests_router)
app.include_router(events_router)
app.include_router(staff_access_router)
app.include_router(twilio_router)
app.include_router(waitlists_router)
app.include_router(dev_tools_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "zenkai"}


@app.get("/runtime-config.js", include_in_schema=False)
def runtime_config() -> Response:
    runtime_settings = get_settings()
    config = {
        "apiBaseUrl": "",
        "auth0Domain": runtime_settings.vite_auth0_domain or runtime_settings.auth0_domain,
        "auth0ClientId": runtime_settings.vite_auth0_client_id,
        "auth0Audience": runtime_settings.vite_auth0_audience or runtime_settings.auth0_audience,
        "contactPhone": runtime_settings.vite_contact_phone,
        "supportEmail": runtime_settings.vite_support_email or runtime_settings.support_email,
        "publicDemo": runtime_settings.public_demo_mode,
    }
    script = "window.__ZENKAI_CONFIG__ = " + json.dumps(config).replace("<", "\\u003c") + ";"
    return Response(
        content=script,
        media_type="application/javascript",
        headers={"Cache-Control": "no-store"},
    )


_SPA_FALLBACK_ROUTES = frozenset(
    {"care", "track", "provider", "staff", "admin", "privacy", "terms", "contact"}
)


def _apply_no_store_headers(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    return response


class SPAStaticFiles(StaticFiles):
    """Serve built SPA assets with non-cached HTML entrypoints and SPA route fallback."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        normalized = path.replace("\\", "/").strip("/")
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or normalized not in _SPA_FALLBACK_ROUTES:
                raise
            response = await super().get_response("index.html", scope)
            return _apply_no_store_headers(response)

        if normalized in {"", ".", "index.html"}:
            return _apply_no_store_headers(response)
        if normalized.startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend_dist.is_dir():
    app.mount("/", SPAStaticFiles(directory=frontend_dist, html=True), name="frontend")
