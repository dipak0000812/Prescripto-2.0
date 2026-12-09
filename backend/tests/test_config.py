from app.config import Settings, clear_settings_cache
from app.db.database import normalize_database_url


def test_settings_loads_defaults(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("REDACT_LOGS", raising=False)
    clear_settings_cache()
    settings = Settings(_env_file=None)
    assert settings.ollama_base_url == "http://localhost:11434"
    assert settings.redact_logs is True
    assert "http://localhost:5173" in settings.cors_origins_list
    assert "http://127.0.0.1:5173" in settings.cors_origins_list


def test_settings_enable_ollama_defaults_true(monkeypatch) -> None:
    monkeypatch.delenv("ENABLE_OLLAMA", raising=False)
    settings = Settings(_env_file=None)
    assert settings.enable_ollama is True


def test_settings_inference_provider_defaults_ollama(monkeypatch) -> None:
    monkeypatch.delenv("INFERENCE_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    clear_settings_cache()
    settings = Settings(_env_file=None)
    assert settings.inference_provider == "ollama"


def test_settings_accepts_llm_provider_alias(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.delenv("INFERENCE_PROVIDER", raising=False)
    assert Settings(_env_file=None).inference_provider == "groq"


def test_database_url_uses_sync_psycopg_driver() -> None:
    assert normalize_database_url(
        "postgresql+asyncpg://user:pass@db.example/zenkai"
    ) == "postgresql+psycopg://user:pass@db.example/zenkai"
    assert normalize_database_url(
        "postgresql://user:pass@db.example/zenkai"
    ) == "postgresql+psycopg://user:pass@db.example/zenkai"
