import re
from typing import Any
from urllib.parse import quote

import httpx

from app.config import Settings


class ContactVerificationUnavailable(Exception):
    pass


def normalize_indian_phone(value: str) -> str | None:
    normalized = re.sub(r"[\s().-]", "", value)
    if normalized.startswith("+91"):
        normalized = normalized[3:]
    elif normalized.startswith("91") and len(normalized) == 12:
        normalized = normalized[2:]
    if not re.fullmatch(r"[6-9][0-9]{9}", normalized):
        return None
    return f"+91{normalized}"


def _request_verify_api(
    *,
    settings: Settings,
    resource: str,
    form: dict[str, str],
) -> dict[str, Any]:
    if not settings.twilio_verification_configured:
        raise ContactVerificationUnavailable

    service_sid = quote(settings.twilio_verify_service_sid.strip(), safe="")
    url = f"https://verify.twilio.com/v2/Services/{service_sid}/{resource}"
    try:
        response = httpx.post(
            url,
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
            data=form,
            timeout=10,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ContactVerificationUnavailable from exc

    if not isinstance(payload, dict):
        raise ContactVerificationUnavailable
    return payload


def send_verification_code(phone: str, *, settings: Settings) -> str:
    result = _request_verify_api(
        settings=settings,
        resource="Verifications",
        form={"To": phone, "Channel": "sms"},
    )
    return str(result.get("status", "pending"))


def check_verification_code(phone: str, code: str, *, settings: Settings) -> bool:
    result = _request_verify_api(
        settings=settings,
        resource="VerificationCheck",
        form={"To": phone, "Code": code},
    )
    return result.get("status") == "approved"
