from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "sqlite:///./fertility_dual_sync_dev.db"
    invitation_ttl_hours: int = 72
    token_pepper: str = "dev-secret-pepper-change-in-prod"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
