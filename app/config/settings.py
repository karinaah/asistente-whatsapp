import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    app_name: str = os.getenv("APP_NAME", "AURA")
    app_version: str = os.getenv("APP_VERSION", "1.3.0")
    environment: str = os.getenv("ENVIRONMENT", "development")
    public_origin: str = os.getenv(
        "AURA_PUBLIC_ORIGIN", ""
    ).strip().rstrip("/")
    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def public_registration_enabled(self) -> bool:
        return not self.is_production

    @property
    def experimental_api_enabled(self) -> bool:
        return not self.is_production
    @property
    def cookie_secure(self) -> bool:
        return self.environment.strip().lower() != "development"
    login_client_ip_source: str = os.getenv(
        "AURA_LOGIN_CLIENT_IP_SOURCE",
        "direct",
    ).strip().lower()

    login_rate_limit_enabled: bool = (
        os.getenv(
            "AURA_LOGIN_RATE_LIMIT_ENABLED",
            "true",
        ).lower() == "true"
    )

    login_max_attempts: int = int(
        os.getenv("AURA_LOGIN_MAX_ATTEMPTS", "5")
    )

    login_ip_max_attempts: int = int(
        os.getenv("AURA_LOGIN_IP_MAX_ATTEMPTS", "30")
    )

    login_window_minutes: int = int(
        os.getenv("AURA_LOGIN_WINDOW_MINUTES", "15")
    )

    login_block_minutes: int = int(
        os.getenv("AURA_LOGIN_BLOCK_MINUTES", "15")
    )
    login_cleanup_enabled: bool = (
        os.getenv(
            "AURA_LOGIN_CLEANUP_ENABLED",
            "true",
        ).lower() == "true"
    )

    login_cleanup_interval_minutes: int = int(
        os.getenv(
            "AURA_LOGIN_CLEANUP_INTERVAL_MINUTES",
            "60",
        )
    )

    login_retention_hours: int = int(
        os.getenv(
            "AURA_LOGIN_RETENTION_HOURS",
            "24",
        )
    )

    USE_MOCK_AI: bool = (
        os.getenv("USE_MOCK_AI", "true").lower() == "true"
    )

    OPENAI_API_KEY: str | None = os.getenv("OPENAI_API_KEY")
        # LLM configuration

    AURA_LLM_PROVIDER: str = os.getenv(
        "AURA_LLM_PROVIDER",
        "mock",
    ).strip().lower()

    AURA_LLM_MODEL: str = os.getenv(
        "AURA_LLM_MODEL",
        "openai/gpt-oss-120b",
    ).strip()

    AURA_LLM_TIMEOUT_SECONDS: float = float(
        os.getenv(
            "AURA_LLM_TIMEOUT_SECONDS",
            "30",
        )
    )

    AURA_LLM_MAX_OUTPUT_TOKENS: int = int(
        os.getenv(
            "AURA_LLM_MAX_OUTPUT_TOKENS",
            "1024",
        )
    )

    AURA_LLM_MAX_HISTORY_MESSAGES: int = int(
        os.getenv(
            "AURA_LLM_MAX_HISTORY_MESSAGES",
            "10",
        )
    )

    GROQ_API_KEY: str | None = os.getenv(
        "GROQ_API_KEY"
    )

    AURA_LLM_EXTERNAL_DATA_ENABLED: bool = (
        os.getenv(
            "AURA_LLM_EXTERNAL_DATA_ENABLED",
            "false",
        ).strip().lower() == "true"
    )
settings = Settings()
