import argparse
import getpass
import uuid
from datetime import UTC, datetime, timedelta

from app.config import clear_settings_cache, get_settings
from app.db.database import get_session_factory, init_db
from app.db.tables import (
    AuditLogRecordORM,
    CareRecommendationRecordORM,
    IntakeRecordORM,
    ProviderApplicationRecordORM,
    ProviderRecordORM,
    ProviderWaitlistRecordORM,
    ReferralEventRecordORM,
    ReferralRecordORM,
    RequestCodeSequenceORM,
    RequestComplaintRecordORM,
    SessionRecord,
    UserRecordORM,
)
from app.security.auth import hash_password
from app.security.auth0 import (
    ADMIN_ROLE,
    PATIENT_ROLE,
    PROVIDER_APPLICANT_ROLE,
    PROVIDER_ROLE,
    STAFF_ROLE,
)

ALLOWED_CLI_ROLES = (ADMIN_ROLE, STAFF_ROLE, PATIENT_ROLE, PROVIDER_APPLICANT_ROLE)


def create_user(
    *,
    email: str,
    full_name: str,
    role: str,
    password: str,
) -> str:
    """Create or promote a local Zenkai user from the CLI."""
    if role not in ALLOWED_CLI_ROLES:
        raise ValueError(f"Unsupported role: {role}")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")

    clear_settings_cache()
    init_db()
    normalized_email = email.strip().lower()
    with get_session_factory()() as db:
        existing = db.query(UserRecordORM).filter(UserRecordORM.email == normalized_email).first()
        if existing is not None:
            roles = list(existing.roles_json or [])
            if role not in roles:
                roles.append(role)
                existing.roles_json = roles
            existing.password_hash = hash_password(password)
            existing.display_name = full_name.strip() or existing.display_name
            existing.is_active = True
            existing.updated_at = datetime.now(UTC)
            db.commit()
            return f"Updated user {normalized_email} with roles={existing.roles_json}"

        user = UserRecordORM(
            auth0_subject=f"local|{uuid.uuid4()}",
            email=normalized_email,
            display_name=full_name.strip() or normalized_email,
            roles_json=[role],
            password_hash=hash_password(password),
            is_active=True,
        )
        db.add(user)
        db.commit()
        return f"Created user {normalized_email} with role={role}"


def create_admin(
    *,
    email: str,
    full_name: str = "System Administrator",
    password: str,
) -> str:
    """Create or promote a local Zenkai admin user."""
    return create_user(
        email=email,
        full_name=full_name,
        role=ADMIN_ROLE,
        password=password,
    )


def _ensure_seed_user(
    db,
    *,
    subject: str,
    email: str,
    display_name: str,
    roles: list[str],
    password_hash: str,
    created_at: datetime,
) -> UserRecordORM:
    existing = db.query(UserRecordORM).filter(UserRecordORM.email == email).first()
    if existing is None:
        user = UserRecordORM(
            auth0_subject=subject,
            email=email,
            display_name=display_name,
            roles_json=roles,
            password_hash=password_hash,
            is_active=True,
            created_at=created_at,
            updated_at=created_at,
        )
        db.add(user)
        db.flush()
        return user
    existing.roles_json = roles
    existing.display_name = display_name
    existing.is_active = True
    return existing


def _build_seed_profile(
    *,
    city: str,
    state: str,
    postal_code: str,
    provider_type: str,
    monthly_min: int,
    monthly_max: int,
    languages: list[str],
) -> dict:
    return {
        "provider_type": provider_type,
        "address": {
            "street": "Karve Road",
            "city": city,
            "state": state,
            "postal_code": postal_code,
        },
        "service_area_km": 20.0,
        "care_levels": ["post_stroke", "dementia_support", "home_nursing"],
        "supports": {
            "bathing": True,
            "dressing": True,
            "toileting": True,
            "mobility": True,
            "medication_management": True,
            "memory_support": True,
            "two_person_transfer": False,
            "overnight_supervision": True,
        },
        "pricing": {"monthly_min": monthly_min, "monthly_max": monthly_max, "entrance_fee": 0},
        "payment_options": ["monthly", "upi", "bank_transfer"],
        "languages": languages,
        "amenities": ["nurse_on_call", "family_updates"],
        "availability": {"status": "accepting_referrals"},
        "notes": "Local development seed organization.",
    }


def seed_dev(*, admin_password: str = "LocalAdmin#2026", session_factory=None) -> str:
    """Seed realistic local development providers, applications, referrals, and an admin user."""
    clear_settings_cache()
    settings = get_settings()
    if settings.zenkai_deployment_mode.strip().lower() != "local":
        raise RuntimeError(
            "Refusing to run seed-dev: ZENKAI_DEPLOYMENT_MODE must be set to 'local'."
        )

    if session_factory is None:
        init_db()
        session_factory = get_session_factory()

    now = datetime.now(UTC)
    admin_subject = "local|seed-admin-01"
    approved_provider_id = "seed-local-provider-approved"

    with session_factory() as db:
        admin_user = _ensure_seed_user(
            db,
            subject=admin_subject,
            email="admin@zenkai.local",
            display_name="Zenkai Local Admin",
            roles=[ADMIN_ROLE],
            password_hash=hash_password(admin_password),
            created_at=now - timedelta(days=29),
        )
        admin_subject = admin_user.auth0_subject

        approved_user = _ensure_seed_user(
            db,
            subject="local|seed-provider-approved",
            email="approved@provider.local",
            display_name="Sahyadri Elder Care",
            roles=[PROVIDER_APPLICANT_ROLE, PROVIDER_ROLE],
            password_hash=hash_password("ProviderSeed#2026"),
            created_at=now - timedelta(days=24),
        )
        pending_user = _ensure_seed_user(
            db,
            subject="local|seed-provider-pending",
            email="pending@provider.local",
            display_name="Deccan Memory Support",
            roles=[PROVIDER_APPLICANT_ROLE],
            password_hash=hash_password("ProviderSeed#2026"),
            created_at=now - timedelta(days=6),
        )
        rejected_user = _ensure_seed_user(
            db,
            subject="local|seed-provider-rejected",
            email="rejected@provider.local",
            display_name="Konkan Senior Home",
            roles=[PROVIDER_APPLICANT_ROLE],
            password_hash=hash_password("ProviderSeed#2026"),
            created_at=now - timedelta(days=14),
        )
        patient_one = _ensure_seed_user(
            db,
            subject="local|seed-patient-01",
            email="patient@zenkai.local",
            display_name="Asha Deshmukh",
            roles=[PATIENT_ROLE],
            password_hash=hash_password("PatientSeed#2026"),
            created_at=now - timedelta(days=28),
        )
        patient_two = _ensure_seed_user(
            db,
            subject="local|seed-patient-02",
            email="patient2@zenkai.local",
            display_name="Vikram Kulkarni",
            roles=[PATIENT_ROLE],
            password_hash=hash_password("PatientSeed#2026"),
            created_at=now - timedelta(days=21),
        )

        approved_profile = _build_seed_profile(
            city="Pune",
            state="MH",
            postal_code="411038",
            provider_type="home_care",
            monthly_min=22000,
            monthly_max=36000,
            languages=["Marathi", "Hindi", "English"],
        )
        pending_profile = _build_seed_profile(
            city="Pune",
            state="MH",
            postal_code="411004",
            provider_type="memory_care",
            monthly_min=28000,
            monthly_max=45000,
            languages=["Marathi", "English"],
        )
        rejected_profile = _build_seed_profile(
            city="Thane",
            state="MH",
            postal_code="400601",
            provider_type="assisted_living",
            monthly_min=30000,
            monthly_max=48000,
            languages=["Marathi", "Hindi"],
        )

        existing_approved_provider = db.get(ProviderRecordORM, approved_provider_id)
        if existing_approved_provider is None:
            payload = {
                "id": approved_provider_id,
                "name": "Sahyadri Elder Care",
                "provider_type": "home_care",
                **approved_profile,
                "referral": {"eligible": True, "estimated_bounty": 0, "requirements": None},
                "quality": {
                    "rating": 4.7,
                    "review_count": 12,
                    "license_status": "manually_verified",
                },
            }
            db.add(
                ProviderRecordORM(
                    id=approved_provider_id,
                    name="Sahyadri Elder Care",
                    provider_type="home_care",
                    bio=(
                        "24x7 home nursing, physiotherapy, and geriatric recovery care across Pune."
                    ),
                    service_areas_json=["Kothrud", "Karve Nagar", "Deccan"],
                    capacity=1,
                    payload_json=payload,
                    verification_status="verified",
                    is_active=True,
                    user_id=approved_user.auth0_subject,
                    application_id="seed-app-approved",
                    contact_json={
                        "name": "Dr. Anjali Joshi",
                        "email": "approved@provider.local",
                        "phone": "+919822000101",
                        "website": "https://sahyadri.example.local",
                    },
                    verified_at=now - timedelta(days=20),
                    verified_by=admin_subject,
                    created_at=now - timedelta(days=20),
                )
            )
        else:
            existing_approved_provider.bio = (
                existing_approved_provider.bio
                or "24x7 home nursing, physiotherapy, and geriatric recovery care across Pune."
            )
            existing_approved_provider.service_areas_json = (
                existing_approved_provider.service_areas_json
                or ["Kothrud", "Karve Nagar", "Deccan"]
            )
            existing_approved_provider.capacity = max(1, existing_approved_provider.capacity or 1)

        app_specs = [
            (
                "seed-app-approved",
                approved_user.auth0_subject,
                "Sahyadri Elder Care",
                "Dr. Anjali Joshi",
                "approved@provider.local",
                "+919822000101",
                "MH-SEED-001",
                "Maharashtra Nursing Council",
                approved_profile,
                "approved",
                "Verified state nursing certificate.",
                admin_subject,
                now - timedelta(days=20),
                approved_provider_id,
                now - timedelta(days=23),
            ),
            (
                "seed-app-pending",
                pending_user.auth0_subject,
                "Deccan Memory Support",
                "Rohan Kulkarni",
                "pending@provider.local",
                "+919822000102",
                "MH-SEED-002",
                "Maharashtra Social Welfare",
                pending_profile,
                "pending_review",
                None,
                None,
                None,
                None,
                now - timedelta(days=5),
            ),
            (
                "seed-app-rejected",
                rejected_user.auth0_subject,
                "Konkan Senior Home",
                "Meera Sawant",
                "rejected@provider.local",
                "+919822000103",
                "MH-SEED-003",
                "Maharashtra Health Registry",
                rejected_profile,
                "rejected",
                "Submitted registration number could not be matched with the issuing authority.",
                admin_subject,
                now - timedelta(days=11),
                None,
                now - timedelta(days=13),
            ),
        ]

        for (
            app_id,
            subject,
            org_name,
            contact_name,
            contact_email,
            contact_phone,
            lic_num,
            lic_auth,
            profile_json,
            status,
            review_notes,
            reviewed_by,
            reviewed_at,
            prov_id,
            created_at,
        ) in app_specs:
            if db.get(ProviderApplicationRecordORM, app_id) is None:
                db.add(
                    ProviderApplicationRecordORM(
                        id=app_id,
                        auth0_subject=subject,
                        organization_name=org_name,
                        contact_name=contact_name,
                        contact_email=contact_email,
                        contact_phone=contact_phone,
                        license_number=lic_num,
                        license_authority=lic_auth,
                        profile_json=profile_json,
                        status=status,
                        review_notes=review_notes,
                        reviewed_by=reviewed_by,
                        reviewed_at=reviewed_at,
                        provider_id=prov_id,
                        created_at=created_at,
                        updated_at=reviewed_at or created_at,
                    )
                )

        if db.get(AuditLogRecordORM, "seed-audit-approve") is None:
            db.add(
                AuditLogRecordORM(
                    id="seed-audit-approve",
                    actor_id=admin_subject,
                    action="application_approved",
                    target_type="provider_application",
                    target_id="seed-app-approved",
                    metadata_json={"provider_id": approved_provider_id},
                    created_at=now - timedelta(days=20),
                )
            )
        if db.get(AuditLogRecordORM, "seed-audit-reject") is None:
            db.add(
                AuditLogRecordORM(
                    id="seed-audit-reject",
                    actor_id=admin_subject,
                    action="application_rejected",
                    target_type="provider_application",
                    target_id="seed-app-rejected",
                    metadata_json={"reason": "Submitted registration number could not be matched."},
                    created_at=now - timedelta(days=11),
                )
            )

        referral_plan = [
            (28, "accepted_by_provider"),
            (25, "accepted_by_provider"),
            (22, "rejected_by_provider"),
            (19, "accepted_by_provider"),
            (16, "accepted_by_provider"),
            (13, "rejected_by_provider"),
            (9, "accepted_by_provider"),
            (5, "complaint_raised"),
            (2, "sent_to_provider"),
            (0, "submitted"),
        ]
        seq_row = db.get(RequestCodeSequenceORM, now.year)
        if seq_row is None:
            db.add(RequestCodeSequenceORM(year=now.year, last_value=10))
        elif seq_row.last_value < 10:
            seq_row.last_value = 10

        for idx, (days_ago, ref_status) in enumerate(referral_plan, start=1):
            ref_id = f"seed-ref-{idx:02d}"
            existing_ref = db.get(ReferralRecordORM, ref_id)
            created_at = now - timedelta(days=days_ago, hours=idx % 5)
            request_code = f"ZK-{now.year}-{idx:06d}"
            owner = patient_one if idx % 2 == 1 else patient_two
            care_start = (now + timedelta(days=idx + 1)).date()
            care_end = care_start + timedelta(days=3)
            if existing_ref is not None:
                if existing_ref.contact_verified_at is None:
                    existing_ref.contact_verified_at = existing_ref.created_at
                if not existing_ref.request_code:
                    existing_ref.request_code = request_code
                continue
            responded_at = (
                created_at + timedelta(hours=3)
                if ref_status in {"accepted_by_provider", "rejected_by_provider"}
                else None
            )
            admin_seen_at = (
                created_at + timedelta(minutes=20) if ref_status != "submitted" else None
            )
            admin_decided_at = (
                created_at + timedelta(minutes=30)
                if ref_status
                in {"accepted_by_provider", "rejected_by_provider", "sent_to_provider"}
                else None
            )
            provider_seen_at = (
                created_at + timedelta(hours=1)
                if ref_status in {"accepted_by_provider", "rejected_by_provider"}
                else None
            )
            sess_id = f"seed-sess-{idx:02d}"
            db.add(
                SessionRecord(
                    id=sess_id,
                    status="closed" if responded_at else "active",
                    current_state="REFERRAL_CONFIRMATION",
                    created_at=created_at,
                    updated_at=responded_at or created_at,
                )
            )
            db.add(
                IntakeRecordORM(
                    id=f"seed-intake-{idx:02d}",
                    session_id=sess_id,
                    completion_percent=100,
                    current_state="REFERRAL_CONFIRMATION",
                    structured_json={
                        "caller": {
                            "name": owner.display_name or f"Family Member {idx}",
                            "phone": f"+9198221100{idx:02d}",
                            "relationship_to_care_recipient": "Child",
                        },
                        "care_recipient": {"age": 74 + (idx % 9)},
                        "location_preferences": {"city": "Pune", "postal_code": "411038"},
                        "care_needs": {
                            "care_types": ["home_care"],
                            "conditions": ["post_stroke"] if idx % 2 == 0 else ["mobility"],
                        },
                        "timing": {"urgency": "immediate"},
                        "financial": {"monthly_budget_max": 35000},
                        "preferences": {"languages": ["Marathi", "English"]},
                        "consent": {"consent_to_share_with_provider": True},
                    },
                    created_at=created_at,
                    updated_at=created_at,
                )
            )
            db.add(
                CareRecommendationRecordORM(
                    id=f"seed-rec-{idx:02d}",
                    session_id=sess_id,
                    primary_care_type="home_care",
                    alternatives_json=["respite"],
                    rationale="Matched for post-discharge home care in Pune.",
                    created_at=created_at,
                )
            )
            db.add(
                ReferralRecordORM(
                    id=ref_id,
                    session_id=sess_id,
                    provider_id=approved_provider_id,
                    family_auth0_subject=owner.auth0_subject,
                    tracking_code=f"ZNK-SEED{idx:04d}",
                    request_code=request_code,
                    care_start_date=care_start,
                    care_end_date=care_end,
                    care_summary=f"Post-discharge recovery support plan #{idx}.",
                    patient_name=owner.display_name,
                    patient_phone=f"+9198221100{idx:02d}",
                    patient_email=owner.email,
                    status=ref_status,
                    contact_verified_at=created_at,
                    share_consent_at=created_at,
                    seen_by_admin_at=admin_seen_at,
                    admin_decided_at=admin_decided_at,
                    seen_by_provider_at=provider_seen_at,
                    flagged_overdue_at=(created_at + timedelta(hours=73))
                    if ref_status == "complaint_raised"
                    else None,
                    responded_at=responded_at,
                    created_at=created_at,
                    updated_at=responded_at or created_at,
                )
            )
            db.add(
                ReferralEventRecordORM(
                    id=f"seed-ref-ev-{idx:02d}",
                    referral_id=ref_id,
                    event="submitted",
                    from_status=None,
                    to_status="submitted",
                    actor_type="patient",
                    actor_role="patient",
                    actor_id=owner.auth0_subject,
                    notes="Local seed care request submitted",
                    created_at=created_at,
                )
            )
            if ref_status != "submitted":
                db.add(
                    ReferralEventRecordORM(
                        id=f"seed-ref-ev-{idx:02d}-adm",
                        referral_id=ref_id,
                        event=ref_status,
                        from_status="submitted",
                        to_status=ref_status,
                        actor_type="provider"
                        if ref_status in {"accepted_by_provider", "rejected_by_provider"}
                        else ("patient" if ref_status == "complaint_raised" else "admin"),
                        actor_role="provider"
                        if ref_status in {"accepted_by_provider", "rejected_by_provider"}
                        else ("patient" if ref_status == "complaint_raised" else "admin"),
                        actor_id=approved_user.auth0_subject
                        if ref_status in {"accepted_by_provider", "rejected_by_provider"}
                        else admin_subject,
                        notes=f"Seed progression to {ref_status}",
                        created_at=responded_at or (created_at + timedelta(minutes=30)),
                    )
                )

        if db.get(RequestComplaintRecordORM, "seed-complaint-01") is None:
            db.add(
                RequestComplaintRecordORM(
                    id="seed-complaint-01",
                    referral_id="seed-ref-08",
                    user_subject=patient_two.auth0_subject,
                    reason="No coordinator update after 72 hours from submission.",
                    status="open",
                    created_at=now - timedelta(days=1),
                    updated_at=now - timedelta(days=1),
                )
            )
        if db.get(ProviderWaitlistRecordORM, "seed-waitlist-01") is None:
            db.add(
                ProviderWaitlistRecordORM(
                    id="seed-waitlist-01",
                    provider_id=approved_provider_id,
                    user_subject=patient_two.auth0_subject,
                    care_start_date=(now + timedelta(days=2)).date(),
                    care_end_date=(now + timedelta(days=5)).date(),
                    status="waiting",
                    created_at=now - timedelta(hours=12),
                    updated_at=now - timedelta(hours=12),
                )
            )

        db.commit()
    return (
        "Seeded local dev data: 1 admin (admin@zenkai.local), 2 patient accounts, "
        "3 provider applications (approved/pending/rejected), 10 referrals across 30 days, "
        "plus sample complaint and waitlist."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Zenkai management CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    user_cmd = subparsers.add_parser("create-user", help="Create a local user account")
    user_cmd.add_argument("--email", required=True)
    user_cmd.add_argument("--name", default="System Administrator")
    user_cmd.add_argument("--role", default=ADMIN_ROLE, choices=ALLOWED_CLI_ROLES)

    admin_cmd = subparsers.add_parser("create-admin", help="Create a local admin account")
    admin_cmd.add_argument("--email", required=True)
    admin_cmd.add_argument("--name", default="System Administrator")
    admin_cmd.add_argument("--password", default=None)

    seed_cmd = subparsers.add_parser(
        "seed-dev",
        help="Seed sample local providers and referrals (requires ZENKAI_DEPLOYMENT_MODE=local)",
    )
    seed_cmd.add_argument("--admin-password", default="LocalAdmin#2026")

    args = parser.parse_args()
    if args.command == "create-user":
        password = getpass.getpass("Password (min 8 characters): ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            raise SystemExit("Passwords do not match")
        print(create_user(email=args.email, full_name=args.name, role=args.role, password=password))
    elif args.command == "create-admin":
        password = args.password
        if not password:
            password = getpass.getpass("Password (min 8 characters): ")
            confirm = getpass.getpass("Confirm password: ")
            if password != confirm:
                raise SystemExit("Passwords do not match")
        print(create_admin(email=args.email, full_name=args.name, password=password))
    elif args.command == "seed-dev":
        try:
            print(seed_dev(admin_password=args.admin_password))
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
