import pytest

from app.config import clear_settings_cache


@pytest.fixture(autouse=True)
def _reset_settings_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USE_ALEMBIC", "false")
    monkeypatch.setenv("JWT_SECRET", "")
    monkeypatch.setenv("AUTH0_DOMAIN", "")
    monkeypatch.setenv("AUTH0_AUDIENCE", "")
    clear_settings_cache()
    yield
    clear_settings_cache()
