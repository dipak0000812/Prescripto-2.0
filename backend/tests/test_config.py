import pytest
from cryptography.fernet import Fernet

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
    assert (
        normalize_database_url("postgresql+asyncpg://user:pass@db.example/zenkai")
        == "postgresql+psycopg://user:pass@db.example/zenkai"
    )
    assert (
        normalize_database_url("postgresql://user:pass@db.example/zenkai")
        == "postgresql+psycopg://user:pass@db.example/zenkai"
    )


def test_telephony_requires_credentials_and_public_endpoints() -> None:
    configured = Settings(
        _env_file=None,
        enable_telephony=True,
        twilio_account_sid="AC-test",
        twilio_auth_token="test-token",
        public_base_url="https://example.ngrok.app",
        public_websocket_url="wss://example.ngrok.app/twilio/media",
    )
    assert configured.telephony_configured

    missing_token = Settings(
        _env_file=None,
        enable_telephony=True,
        twilio_account_sid="AC-test",
        public_base_url="https://example.ngrok.app",
        public_websocket_url="wss://example.ngrok.app/twilio/media",
    )
    assert not missing_token.telephony_configured

    public_demo = Settings(
        _env_file=None,
        enable_telephony=True,
        twilio_account_sid="AC-test",
        twilio_auth_token="test-token",
        public_base_url="https://example.ngrok.app",
        public_websocket_url="wss://example.ngrok.app/twilio/media",
        public_demo_mode=True,
    )
    assert not public_demo.telephony_configured


def test_production_settings_require_private_llm_auth_and_verify() -> None:
    incomplete = Settings(_env_file=None, app_env="production")
    try:
        incomplete.validate_production_settings()
    except ValueError as exc:
        assert "AUTH0_DOMAIN and AUTH0_AUDIENCE" in str(exc)
        assert "TWILIO_VERIFY_SERVICE_SID" in str(exc)
        assert "FAMILY_PROFILE_ENCRYPTION_KEY" in str(exc)
        assert "ENABLE_EMAIL_NOTIFICATIONS=true" in str(exc)
    else:
        raise AssertionError("Incomplete production settings were accepted")

    ready = Settings(
        _env_file=None,
        app_env="production",
        zenkai_deployment_mode="production",
        database_url="postgresql+asyncpg://zenkai:secret@postgres:5432/zenkai",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
        use_alembic=True,
        enable_ollama=True,
        twilio_account_sid="AC-test",
        twilio_auth_token="verify-token",
        twilio_verify_service_sid="VA-test",
        family_profile_encryption_key=Fernet.generate_key().decode(),
        enable_email_notifications=True,
        resend_api_key="re_test",
        email_from_address="Zenkai <care@example.org>",
        staff_notification_email="staff@example.org",
        public_demo_mode=False,
    )
    ready.validate_production_settings()
    assert not ready.should_seed_demo_providers


def test_family_profile_encryption_key_must_be_a_fernet_key() -> None:
    settings = Settings(
        _env_file=None,
        family_profile_encryption_key="not-a-valid-fernet-key",
    )
    assert not settings.family_profile_encryption_configured


def test_production_voice_requires_credentials_endpoints_and_number() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        zenkai_deployment_mode="production",
        database_url="postgresql+asyncpg://zenkai:secret@postgres:5432/zenkai",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
        use_alembic=True,
        inference_provider="ollama",
        enable_ollama=True,
        twilio_account_sid="AC-test",
        twilio_auth_token="voice-token",
        twilio_verify_service_sid="VA-test",
        family_profile_encryption_key=Fernet.generate_key().decode(),
        enable_email_notifications=True,
        resend_api_key="re_test",
        email_from_address="Zenkai <care@example.org>",
        staff_notification_email="staff@example.org",
        enable_telephony=True,
        public_base_url="https://zenkai.example",
        public_websocket_url="wss://zenkai.example/twilio/media",
    )
    try:
        settings.validate_production_settings()
    except ValueError as exc:
        assert "TWILIO_PHONE_NUMBER" in str(exc)
    else:
        raise AssertionError("Voice configuration without an inbound number was accepted")

    settings.twilio_phone_number = "+919876543210"
    settings.validate_production_settings()


def test_production_evaluation_demo_allows_groq_and_seeded_demo_catalogue() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        zenkai_deployment_mode="evaluation",
        database_url="postgresql+psycopg://zenkai:secret@db.example/zenkai",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
        inference_provider="groq",
        groq_api_key="test-key",
        enable_ollama=False,
        use_alembic=True,
        public_demo_mode=True,
        seed_demo_providers=True,
    )

    settings.validate_production_settings()
    assert settings.should_seed_demo_providers


def test_production_without_demo_still_requires_ollama_and_verify() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        zenkai_deployment_mode="production",
        database_url="postgresql+psycopg://zenkai:secret@db.example/zenkai",
        auth0_domain="tenant.example.auth0.com",
        auth0_audience="https://api.zenkai.example",
        inference_provider="groq",
        groq_api_key="test-key",
        enable_ollama=False,
        use_alembic=True,
    )

    with pytest.raises(ValueError) as error:
        settings.validate_production_settings()
    assert "LLM_PROVIDER=ollama" in str(error.value)
    assert "TWILIO_VERIFY_SERVICE_SID" in str(error.value)
    assert not settings.should_seed_demo_providers


def test_staging_and_production_cannot_enable_public_demo_mode() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        zenkai_deployment_mode="staging",
        public_demo_mode=True,
    )

    with pytest.raises(ValueError) as error:
        settings.validate_production_settings()

    assert "PUBLIC_DEMO_MODE=false outside the evaluation deployment" in str(error.value)


def test_staging_mode_uses_real_persistence_and_does_not_seed_demo_providers() -> None:
    settings = Settings(
        _env_file=None,
        app_env="staging",
        zenkai_deployment_mode="staging",
        public_demo_mode=False,
        seed_demo_providers=True,
    )

    assert settings.is_deployed
    assert settings.is_real_deployment
    assert settings.secure_cookies
    assert not settings.should_seed_demo_providers


def test_live_deployment_mode_allows_groq_without_demo_data() -> None:
    ready = Settings(
        _env_file=None,
        app_env="production",
        zenkai_deployment_mode="live",
        database_url="postgresql+psycopg://zenkai:secret@db.example/zenkai",
        jwt_secret="local-live-secret-key",
        inference_provider="groq",
        groq_api_key="test-groq-key",
        enable_ollama=False,
        use_alembic=True,
        public_demo_mode=False,
        seed_demo_providers=False,
    )
    ready.validate_production_settings()
    assert ready.is_deployed
    assert ready.is_real_deployment
    assert ready.secure_cookies
    assert not ready.should_seed_demo_providers
    assert not ready.phone_verification_required


def test_live_deployment_mode_rejects_public_demo_mode() -> None:
    invalid = Settings(
        _env_file=None,
        app_env="production",
        zenkai_deployment_mode="live",
        public_demo_mode=True,
    )
    with pytest.raises(ValueError) as error:
        invalid.validate_production_settings()
    assert "PUBLIC_DEMO_MODE=false outside the evaluation deployment" in str(error.value)


def test_live_deployment_mode_requires_phone_verification_only_when_twilio_configured() -> None:
    with_twilio = Settings(
        _env_file=None,
        app_env="production",
        zenkai_deployment_mode="live",
        public_demo_mode=False,
        twilio_account_sid="AC-test",
        twilio_auth_token="test-token",
        twilio_verify_service_sid="VA-test",
    )
    assert with_twilio.phone_verification_required
