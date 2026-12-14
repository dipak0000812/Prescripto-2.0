import logging
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import and_, event, or_
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.tables import (
    InAppNotificationRecordORM,
    NotificationOutboxRecordORM,
    UserRecordORM,
)
from app.services.events import event_broker

RESEND_API_URL = "https://api.resend.com/emails"
MAX_DELIVERY_ATTEMPTS = 5
logger = logging.getLogger(__name__)


class NotificationDeliveryError(Exception):
    pass


def create_in_app_notification(
    db: Session,
    *,
    recipient_subject: str,
    notification_type: str,
    title: str,
    body: str,
    resource_id: str | None = None,
    recipient_role: str | None = None,
) -> None:
    notif_id = str(uuid.uuid4())
    created_at = datetime.now(UTC)
    db.add(
        InAppNotificationRecordORM(
            id=notif_id,
            recipient_subject=recipient_subject,
            recipient_role=recipient_role,
            notification_type=notification_type,
            title=title,
            body=body,
            resource_id=resource_id,
            created_at=created_at,
        )
    )
    db.info.setdefault("_pending_live_notifications", []).append(
        (
            recipient_subject,
            {
                "id": notif_id,
                "type": notification_type,
                "title": title,
                "body": body,
                "resource_id": resource_id,
                "recipient_role": recipient_role,
                "read_at": None,
                "created_at": created_at.isoformat(),
            },
        )
    )


@event.listens_for(Session, "after_commit")
def _publish_committed_live_notifications(session: Session) -> None:
    pending = session.info.pop("_pending_live_notifications", None)
    if not pending:
        return
    for recipient_subject, payload in pending:
        event_broker.publish_sync(
            event_type="notification",
            data=payload,
            user_ids={recipient_subject},
        )


@event.listens_for(Session, "after_rollback")
def _clear_rolled_back_live_notifications(session: Session) -> None:
    session.info.pop("_pending_live_notifications", None)


def notify_users_with_roles(
    db: Session,
    *,
    roles: set[str],
    notification_type: str,
    title: str,
    body: str,
    resource_id: str | None = None,
) -> None:
    for user in db.query(UserRecordORM).all():
        matching = roles.intersection(user.roles_json or [])
        if matching:
            matched_role = (
                "admin"
                if "admin" in matching
                else ("staff" if "staff" in matching else sorted(matching)[0])
            )
            create_in_app_notification(
                db,
                recipient_subject=user.auth0_subject,
                recipient_role=matched_role,
                notification_type=notification_type,
                title=title,
                body=body,
                resource_id=resource_id,
            )


def enqueue_notification(
    db: Session,
    *,
    settings: Settings,
    recipient: str,
    subject: str,
    text: str,
) -> None:
    if settings.public_demo_mode or not settings.enable_email_notifications:
        return
    if (
        not settings.resend_api_key.strip()
        or not settings.email_from_address.strip()
        or not settings.staff_notification_email.strip()
        or not recipient.strip()
    ):
        raise NotificationDeliveryError("Email notification configuration is incomplete")
    db.add(
        NotificationOutboxRecordORM(
            recipient=recipient,
            subject=subject,
            text_body=text,
            status="pending",
            attempts=0,
            next_attempt_at=datetime.now(UTC),
        )
    )


def _send_notification(
    *,
    settings: Settings,
    recipient: str,
    subject: str,
    text: str,
) -> None:
    try:
        response = httpx.post(
            RESEND_API_URL,
            headers={
                "Authorization": f"Bearer {settings.resend_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "from": settings.email_from_address,
                "to": [recipient],
                "subject": subject,
                "text": text,
            },
            timeout=10,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise NotificationDeliveryError("Email notification could not be delivered") from exc


def deliver_pending_notifications(
    db: Session,
    *,
    settings: Settings,
    limit: int = 20,
    now: datetime | None = None,
) -> int:
    current_time = now or datetime.now(UTC)
    stale_claim = current_time - timedelta(minutes=2)
    pending = (
        db.query(NotificationOutboxRecordORM)
        .filter(
            or_(
                and_(
                    NotificationOutboxRecordORM.status == "pending",
                    or_(
                        NotificationOutboxRecordORM.next_attempt_at.is_(None),
                        NotificationOutboxRecordORM.next_attempt_at <= current_time,
                    ),
                ),
                and_(
                    NotificationOutboxRecordORM.status == "sending",
                    NotificationOutboxRecordORM.claimed_at <= stale_claim,
                ),
            )
        )
        .order_by(NotificationOutboxRecordORM.created_at.asc())
        .with_for_update(skip_locked=True)
        .limit(limit)
        .all()
    )
    delivered = 0
    for candidate in pending:
        notification = db.get(NotificationOutboxRecordORM, candidate.id)
        if notification is None:
            continue
        notification.status = "sending"
        notification.claimed_at = current_time
        db.commit()
        try:
            _send_notification(
                settings=settings,
                recipient=notification.recipient,
                subject=notification.subject,
                text=notification.text_body,
            )
        except NotificationDeliveryError:
            notification = db.get(NotificationOutboxRecordORM, candidate.id)
            if notification is None:
                continue
            notification.attempts += 1
            notification.last_error = "Resend delivery failed"
            notification.claimed_at = None
            if notification.attempts >= MAX_DELIVERY_ATTEMPTS:
                notification.status = "failed"
                notification.next_attempt_at = None
            else:
                notification.status = "pending"
                delay_seconds = min(3600, 30 * (2**notification.attempts))
                notification.next_attempt_at = current_time + timedelta(seconds=delay_seconds)
            db.commit()
            logger.warning(
                "Transactional email delivery failed",
                extra={
                    "notification_id": notification.id,
                    "attempt": notification.attempts,
                    "terminal": notification.status == "failed",
                },
            )
            continue
        notification = db.get(NotificationOutboxRecordORM, candidate.id)
        if notification is None:
            continue
        notification.status = "sent"
        notification.sent_at = current_time
        notification.claimed_at = None
        notification.last_error = None
        db.commit()
        delivered += 1
    return delivered


def notify_new_provider_application(
    db: Session,
    *,
    settings: Settings,
    applicant_email: str,
    organization_name: str,
    application_id: str,
) -> None:
    notify_users_with_roles(
        db,
        roles={"staff", "admin"},
        notification_type="provider_application_submitted",
        title="New provider application",
        body=f"{organization_name} submitted a provider application for review.",
        resource_id=application_id,
    )
    enqueue_notification(
        db,
        settings=settings,
        recipient=applicant_email,
        subject="Zenkai received your provider application",
        text=(
            f"Hello,\n\nZenkai received the provider application for {organization_name}. "
            "The listing is not active or verified while it is under review. "
            "We will email you when a decision is recorded.\n\n"
            f"Application reference: {application_id}\n"
        ),
    )
    enqueue_notification(
        db,
        settings=settings,
        recipient=settings.staff_notification_email,
        subject="New provider application for review",
        text=(
            "A provider application is waiting in the Zenkai staff portal.\n"
            f"Organization: {organization_name}\n"
            f"Application reference: {application_id}\n"
        ),
    )


def notify_provider_application_decision(
    db: Session,
    *,
    settings: Settings,
    applicant_subject: str,
    applicant_email: str,
    organization_name: str,
    approved: bool,
    reason: str | None = None,
) -> None:
    decision = "approved" if approved else "not approved"
    reason_suffix = f" Reason: {reason}" if reason and not approved else ""
    create_in_app_notification(
        db,
        recipient_subject=applicant_subject,
        recipient_role="provider" if approved else "provider_applicant",
        notification_type="provider_application_decision",
        title=f"Provider application {decision}",
        body=f"The review decision for {organization_name} is: {decision}.{reason_suffix}",
    )
    enqueue_notification(
        db,
        settings=settings,
        recipient=applicant_email,
        subject=f"Zenkai provider application {decision}",
        text=(
            f"Hello,\n\nThe review decision for {organization_name} is: {decision}.\n"
            + (
                "Your verified listing can now be considered by families."
                if approved
                else "Please contact the Zenkai team if you need clarification."
            )
            + "\n"
        ),
    )


def notify_staff_of_referral(
    db: Session,
    *,
    settings: Settings,
    referral_id: str,
) -> None:
    enqueue_notification(
        db,
        settings=settings,
        recipient=settings.staff_notification_email,
        subject="A consented referral needs staff coordination",
        text=(
            "A family submitted a consented, contact-verified referral request. "
            "Open the authenticated Zenkai staff portal to review it.\n"
            f"Referral reference: {referral_id}\n"
            "No family or clinical details are included in this email.\n"
        ),
    )


def notify_provider_of_new_request(
    db: Session,
    *,
    settings: Settings,
    provider_email: str,
    provider_name: str,
    referral_id: str,
    family_name: str | None,
    care_summary: str,
) -> None:
    enqueue_notification(
        db,
        settings=settings,
        recipient=provider_email,
        subject=f"New care request for {provider_name}",
        text=(
            f"Hello,\n\nA new care request has been submitted to {provider_name}.\n"
            f"Referral reference: {referral_id}\n"
            f"Family contact: {family_name or 'Not provided'}\n"
            f"Care summary: {care_summary}\n\n"
            "Please log into your Zenkai provider dashboard to review and respond.\n"
        ),
    )


def notify_family_of_provider_response(
    db: Session,
    *,
    settings: Settings,
    family_email: str,
    referral_id: str,
    provider_name: str,
    status: str,
    response: str | None,
) -> None:
    status_text = (
        "accepted"
        if status in {"accepted_by_provider", "provider_accepted", "accepted"}
        else "declined"
    )
    enqueue_notification(
        db,
        settings=settings,
        recipient=family_email,
        subject=f"Provider {status_text} your care request",
        text=(
            f"Hello,\n\nThe provider {provider_name} has {status_text} your care request.\n"
            f"Referral reference: {referral_id}\n"
            f"Provider response: {response or 'No response provided'}\n\n"
            "Please log into your Zenkai account to view the full details.\n"
        ),
    )
