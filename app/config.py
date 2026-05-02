from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """應用程式設定：優先讀環境變數與 .env。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "mysql+pymysql://app:appsecret@127.0.0.1:3306/payment_engine"
    redis_url: str = "redis://127.0.0.1:6379/0"


settings = Settings()
