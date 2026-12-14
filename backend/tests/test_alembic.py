import sqlite3
from pathlib import Path

from app.config import clear_settings_cache
from app.db.migrate import upgrade_database


def test_initial_alembic_migration_creates_core_tables() -> None:
    versions = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    migration_files = list(versions.glob("*.py"))
    assert migration_files
    contents = "\n".join(path.read_text() for path in migration_files)
    assert "op.create_table(" in contents
    assert '"sessions"' in contents or "'sessions'" in contents
    assert '"calls"' in contents or "'calls'" in contents
    assert '"provider_applications"' in contents or "'provider_applications'" in contents
    assert '"referral_events"' in contents or "'referral_events'" in contents
    assert '"provider_audit_events"' in contents or "'provider_audit_events'" in contents


def test_all_alembic_migrations_upgrade_clean_sqlite_database(tmp_path, monkeypatch) -> None:
    database_path = tmp_path / "pilot-migrations.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+pysqlite:///{database_path.as_posix()}")
    monkeypatch.setenv("USE_ALEMBIC", "true")
    clear_settings_cache()

    try:
        upgrade_database()
        with sqlite3.connect(database_path) as connection:
            tables = {
                row[0]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            referral_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(referrals)")
            }
            user_columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
            provider_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(providers)")
            }

        assert {
            "provider_applications",
            "referral_events",
            "provider_audit_events",
            "providers",
            "sessions",
            "saved_family_profiles",
            "family_profile_verifications",
            "family_profile_resume_tokens",
            "notification_outbox",
            "users",
            "patient_profiles",
            "in_app_notifications",
            "audit_log",
            "request_code_sequences",
            "complaints",
            "waitlists",
        } <= tables
        assert {"family_auth0_subject", "tracking_code", "request_code", "responded_at"} <= (
            referral_columns
        )
        assert {"password_hash", "is_active"} <= user_columns
        assert {"user_id", "application_id", "capacity", "created_at"} <= provider_columns
        assert revision == "b2c3d4e5f6a7"
    finally:
        clear_settings_cache()
