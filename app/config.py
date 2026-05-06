from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    port: int = 8080
    redis_addr: str = "localhost:6379"
    jwt_secret: str = "a-very-secret-key"
    debug_api_key: str = ""
    chaos_api_key: str = ""
    chaos_enabled: bool = False
    rate_limit_enabled: bool = False
    chaos_window_seconds: int = 90
    chaos_interval_seconds: int = 240
    log_level: str = "warn"
    gcp_project_id: str = "verificationguesswho"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
