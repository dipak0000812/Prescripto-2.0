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


def test_startup_creates_schema_and_seeds_providers(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    database_path = tmp_path / "startup.sqlite"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+pysqlite:///{database_path.as_posix()}")
    monkeypatch.setenv("USE_ALEMBIC", "false")
    clear_settings_cache()
    get_session_factory.cache_clear()
    get_engine.cache_clear()

    from app.main import app

    try:
        with TestClient(app) as client:
            assert client.get("/health").json()["status"] == "ok"
            with get_session_factory()() as db:
                assert db.query(ProviderRecordORM).count() == 27
    finally:
        get_engine().dispose()
        get_session_factory.cache_clear()
        get_engine.cache_clear()
        clear_settings_cache()
