from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.database import Base
from app.db.tables import NotificationOutboxRecordORM
from app.services.notifications import (
    NotificationDeliveryError,
    deliver_pending_notifications,
    notify_staff_of_referral,
)


def _settings(**overrides) -> Settings:
    values = {
        "enable_email_notifications": True,
        "resend_api_key": "re_test",
        "email_from_address": "Zenkai <care@example.org>",
        "staff_notification_email": "staff@example.org",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_referral_notification_is_queued_without_family_or_clinical_details() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    with Session(engine) as db:
        notify_staff_of_referral(
            db,
            settings=_settings(),
            referral_id="ref-123",
        )
        notification = db.query(NotificationOutboxRecordORM).one()

        assert notification.recipient == "staff@example.org"
        assert notification.status == "pending"
        assert notification.subject == "A consented referral needs staff coordination"
        assert "ref-123" in notification.text_body
        assert "asha" not in notification.text_body.lower()
        assert "411038" not in notification.text_body
        assert "clinical details" in notification.text_body


def test_outbox_marks_a_resend_delivery_as_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    def fake_post(url, **kwargs):
        assert url == "https://api.resend.com/emails"
        assert kwargs["headers"]["Authorization"] == "Bearer re_test"
        assert kwargs["json"]["to"] == ["staff@example.org"]
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.notifications.httpx.post", fake_post)
    with Session(engine) as db:
        notify_staff_of_referral(db, settings=_settings(), referral_id="ref-456")
        db.commit()
        now = datetime.now(UTC) + timedelta(seconds=1)
        delivered = deliver_pending_notifications(db, settings=_settings(), now=now)

        notification = db.query(NotificationOutboxRecordORM).one()
        assert delivered == 1
        assert notification.status == "sent"
        assert notification.sent_at.replace(tzinfo=UTC) == now


def test_outbox_retries_failed_delivery_without_storing_provider_error_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    def fail_post(url, **kwargs):
        request = httpx.Request("POST", url)
        raise httpx.ConnectError("private network diagnostic", request=request)

    monkeypatch.setattr("app.services.notifications.httpx.post", fail_post)
    with Session(engine) as db:
        notify_staff_of_referral(db, settings=_settings(), referral_id="ref-789")
        db.commit()
        now = datetime.now(UTC) + timedelta(seconds=1)
        assert deliver_pending_notifications(db, settings=_settings(), now=now) == 0

        notification = db.query(NotificationOutboxRecordORM).one()
        assert notification.status == "pending"
        assert notification.attempts == 1
        assert notification.last_error == "Resend delivery failed"
        assert "private network" not in (notification.last_error or "")
        assert notification.next_attempt_at.replace(tzinfo=UTC) > now


def test_notifications_can_be_disabled_for_local_development() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    with Session(engine) as db:
        notify_staff_of_referral(
            db,
            settings=_settings(enable_email_notifications=False),
            referral_id="ref-000",
        )
        assert db.query(NotificationOutboxRecordORM).count() == 0


def test_notification_configuration_failure_is_explicit() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    with Session(engine) as db, pytest.raises(NotificationDeliveryError):
        notify_staff_of_referral(
            db,
            settings=_settings(staff_notification_email=""),
            referral_id="ref-no-config",
        )
