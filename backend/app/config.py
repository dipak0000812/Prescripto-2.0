from functools import lru_cache

from cryptography.fernet import Fernet
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = "postgresql://zenkai:zenkai@localhost:5432/zenkai"
    inference_provider: str = Field(
        default="ollama",
        validation_alias=AliasChoices("LLM_PROVIDER", "INFERENCE_PROVIDER"),
    )
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:3b"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "llama-3.1-8b-instant"
    auth0_domain: str = ""
    auth0_audience: str = ""
    vite_auth0_domain: str = ""
    vite_auth0_client_id: str = ""
    vite_auth0_audience: str = ""
    jwt_secret: str = ""
    access_token_expire_minutes: int = Field(default=10080, gt=0)
    vite_contact_phone: str = ""
    vite_support_email: str = ""
    support_email: str = ""
    zenkai_deployment_mode: str = Field(
        default="development",
        validation_alias=AliasChoices("ZENKAI_DEPLOYMENT_MODE", "DEPLOYMENT_MODE"),
    )
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    redact_logs: bool = True
    enable_transcript_persistence: bool = True
    transcript_retention_days: int = Field(default=7, gt=0, le=365)
    session_access_ttl_hours: int = Field(default=168, gt=0, le=720)
    enable_ollama: bool = True
    ollama_max_retries: int = 2
    llm_max_retries: int = 2
    use_alembic: bool = False
    enable_telephony: bool = False
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    twilio_verify_service_sid: str = ""
    family_profile_encryption_key: str = ""
    enable_email_notifications: bool = False
    resend_api_key: str = ""
    email_from_address: str = ""
    staff_notification_email: str = ""
    public_base_url: str = ""
    public_websocket_url: str = ""
    piper_voice_id: str = "en_US-lessac-medium"
    whisper_model: str = "Systran/faster-distil-whisper-medium.en"
    telephony_scripted_replies: bool = True
    public_demo_mode: bool = False
    demo_max_messages_per_session: int = 50
    seed_demo_providers: bool = True
    enable_availability_checks: bool = True
    complaint_after_hours: int = Field(default=72, gt=0, le=720)

    @property
    def telephony_configured(self) -> bool:
        if self.public_demo_mode:
            return False
        return bool(
            self.enable_telephony
            and self.twilio_account_sid
            and self.twilio_auth_token
            and self.public_base_url.startswith("https://")
            and self.public_websocket_url.startswith("wss://")
        )

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def auth0_issuer(self) -> str:
        domain = self.auth0_domain.strip().rstrip("/")
        if domain.startswith("https://"):
            return f"{domain}/"
        return f"https://{domain}/"

    @property
    def auth0_configured(self) -> bool:
        return bool(self.auth0_domain.strip() and self.auth0_audience.strip())

    @property
    def local_auth_configured(self) -> bool:
        return bool(self.jwt_secret.strip())

    @property
    def auth_configured(self) -> bool:
        return self.local_auth_configured or self.auth0_configured

    @property
    def is_deployed(self) -> bool:
        return self.app_env.strip().lower() in {
            "production",
            "staging",
        } or self.zenkai_deployment_mode.strip().lower() in {
            "evaluation",
            "live",
            "staging",
            "production",
        }

    @property
    def is_real_deployment(self) -> bool:
        return (
            self.is_deployed
            and not self.public_demo_mode
            and self.zenkai_deployment_mode.strip().lower() != "evaluation"
        )

    @property
    def phone_verification_required(self) -> bool:
        return self.is_real_deployment and (
            self.zenkai_deployment_mode.strip().lower() != "live"
            or self.twilio_verification_configured
        )

    @property
    def secure_cookies(self) -> bool:
        return self.is_deployed

    @property
    def should_seed_demo_providers(self) -> bool:
        return self.seed_demo_providers and self.public_demo_mode and not self.is_real_deployment

    @property
    def twilio_verification_configured(self) -> bool:
        return bool(
            self.twilio_account_sid.strip()
            and self.twilio_auth_token.strip()
            and self.twilio_verify_service_sid.strip()
        )

    @property
    def family_profile_encryption_configured(self) -> bool:
        key = self.family_profile_encryption_key.strip().encode()
        if not key:
            return False
        try:
            Fernet(key)
        except (ValueError, TypeError):
            return False
        return True

    def validate_production_settings(self) -> None:
        deployment_mode = self.zenkai_deployment_mode.strip().lower()
        production_like = self.app_env.strip().lower() in {
            "production",
            "staging",
        } or deployment_mode in {"evaluation", "live", "staging", "production"}
        if not production_like:
            return
        missing: list[str] = []
        if deployment_mode not in {"evaluation", "live", "staging", "production"}:
            missing.append("ZENKAI_DEPLOYMENT_MODE=evaluation, live, staging, or production")
        elif deployment_mode == "evaluation" and not self.public_demo_mode:
            missing.append("PUBLIC_DEMO_MODE=true for evaluation deployments")
        elif deployment_mode in {"live", "staging", "production"} and self.public_demo_mode:
            missing.append("PUBLIC_DEMO_MODE=false outside the evaluation deployment")
        if not self.auth_configured:
            missing.append("JWT_SECRET or AUTH0_DOMAIN and AUTH0_AUDIENCE")
        if not self.use_alembic:
            missing.append("USE_ALEMBIC=true")
        if not self.database_url.startswith(("postgresql://", "postgresql+")):
            missing.append("PostgreSQL DATABASE_URL")
        if deployment_mode == "evaluation":
            if self.inference_provider.strip().lower() != "groq" or not self.groq_api_key.strip():
                missing.append("LLM_PROVIDER=groq and GROQ_API_KEY for evaluation demo mode")
            if not self.seed_demo_providers:
                missing.append("SEED_DEMO_PROVIDERS=true for evaluation demo mode")
        elif deployment_mode == "live":
            provider = self.inference_provider.strip().lower()
            has_groq = provider == "groq" and bool(self.groq_api_key.strip())
            has_ollama = provider == "ollama" and self.enable_ollama
            if not (has_groq or has_ollama):
                missing.append(
                    "LLM_PROVIDER=groq with GROQ_API_KEY, "
                    "or LLM_PROVIDER=ollama with ENABLE_OLLAMA=true"
                )
        elif self.inference_provider.strip().lower() != "ollama" or not self.enable_ollama:
            missing.append("LLM_PROVIDER=ollama and ENABLE_OLLAMA=true")
        if deployment_mode != "live":
            if not self.public_demo_mode and not self.twilio_verification_configured:
                missing.append("Twilio Verify credentials and TWILIO_VERIFY_SERVICE_SID")
            if not self.public_demo_mode and not self.family_profile_encryption_configured:
                missing.append("FAMILY_PROFILE_ENCRYPTION_KEY")
            if not self.public_demo_mode and not self.enable_email_notifications:
                missing.append("ENABLE_EMAIL_NOTIFICATIONS=true")
        if not self.public_demo_mode and self.enable_email_notifications:
            if not self.resend_api_key.strip():
                missing.append("RESEND_API_KEY")
            if not self.email_from_address.strip():
                missing.append("EMAIL_FROM_ADDRESS")
            if not self.staff_notification_email.strip():
                missing.append("STAFF_NOTIFICATION_EMAIL")
        if self.enable_telephony and not self.telephony_configured:
            missing.append(
                "ENABLE_TELEPHONY=true with Twilio credentials and HTTPS/WSS public endpoints"
            )
        if self.enable_telephony and not self.twilio_phone_number.strip():
            missing.append("TWILIO_PHONE_NUMBER for inbound voice service")
        if missing:
            raise ValueError("Production configuration is incomplete: " + "; ".join(missing))


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
