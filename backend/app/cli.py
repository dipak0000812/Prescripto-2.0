import argparse
import getpass
import uuid
from datetime import UTC, datetime

from app.config import clear_settings_cache
from app.db.database import get_session_factory, init_db
from app.db.tables import UserRecordORM
from app.security.auth import hash_password
from app.security.auth0 import ADMIN_ROLE, PATIENT_ROLE, PROVIDER_APPLICANT_ROLE, STAFF_ROLE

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


def main() -> None:
    parser = argparse.ArgumentParser(description="Zenkai management CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    user_cmd = subparsers.add_parser("create-user", help="Create a local user account")
    user_cmd.add_argument("--email", required=True)
    user_cmd.add_argument("--name", default="System Administrator")
    user_cmd.add_argument("--role", default=ADMIN_ROLE, choices=ALLOWED_CLI_ROLES)

    args = parser.parse_args()
    if args.command == "create-user":
        password = getpass.getpass("Password (min 8 characters): ")
        confirm = getpass.getpass("Confirm password: ")
        if password != confirm:
            raise SystemExit("Passwords do not match")
        print(create_user(email=args.email, full_name=args.name, role=args.role, password=password))


if __name__ == "__main__":
    main()
