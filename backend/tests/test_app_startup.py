import pytest
from fastapi.testclient import TestClient

from app.config import clear_settings_cache
from app.db.database import get_engine, get_session_factory
from app.db.tables import ProviderRecordORM


def test_app_imports_without_telephony_extras(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
    monkeypatch.setenv("ENABLE_TELEPHONY", "false")
    clear_settings_cache()

    from app.main import app

    assert app.title == "Zenkai"


def test_startup_creates_schema_and_respects_demo_seeding_mode(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    database_path = tmp_path / "startup.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+pysqlite:///{database_path.as_posix()}")
    monkeypatch.setenv("USE_ALEMBIC", "false")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "local")
    clear_settings_cache()
    get_session_factory.cache_clear()
    get_engine.cache_clear()

    from app.main import app

    try:
        with TestClient(app) as client:
            assert client.get("/health").json()["status"] == "ok"
            with get_session_factory()() as db:
                assert db.query(ProviderRecordORM).count() == 0

        monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
        monkeypatch.setenv("ZENKAI_DEPLOYMENT_MODE", "evaluation")
        monkeypatch.setenv("LLM_PROVIDER", "groq")
        monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
        monkeypatch.setenv("USE_ALEMBIC", "false")
        clear_settings_cache()
        assert client is not None

        with get_session_factory()() as db:
            from app.config import get_settings
            from app.services.provider_loader import load_providers_from_seed

            assert get_settings().should_seed_demo_providers
            load_providers_from_seed(db)
            db.commit()
            assert db.query(ProviderRecordORM).count() == 27
    finally:
        get_engine().dispose()
        get_session_factory.cache_clear()
        get_engine.cache_clear()
        clear_settings_cache()
