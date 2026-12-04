"""Gateway settings — all from environment variables / ConfigMaps (never hard-coded)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", env_file=".env", extra="ignore")

    app_name: str = "Idea Validator API Gateway"
    environment: str = "dev"
    database_url: str = "postgresql+asyncpg://app:app@postgres:5432/app"
    redis_url: str = "redis://redis:6379/0"
    orchestrator_url: str = "http://orchestrator:8000"
    verdict_url: str = "http://verdict:8000"
    critic_url: str = ""  # M12 input rail; empty → rail skipped (local dev / tests)
    analyst_url: str = ""  # M7 niches/trends for the niche explorer; empty → explorer shows its offline state
    self_url: str = "http://gateway:8000"  # how internal services call back into the gateway

    # Versions that must be part of every verdict cache key (shared ConfigMap with M11)
    rubric_set_version: str = "r1"
    engine_version: str = "m11@v1"

    jwt_secret: str = "change-me-in-a-secret"  # overridden by a K8s Secret
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    internal_token: str = "change-me-internal"  # service-to-service token (K8s Secret)

    cors_origins: str = "http://localhost:5173,http://localhost:8080"
    rate_limit_per_minute: int = 60
    auth_rate_limit_per_minute: int = 10
    default_budget_usd: float = 0.05
    cookie_secure: bool = False
    cookie_path: str = "/"  # "/" so the cookie also works behind the ingress prefix (/api/auth/...)

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
