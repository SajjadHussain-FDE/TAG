from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"  # "development" -> localhost + auto-reload; anything else -> 0.0.0.0
    port: int = 8000
    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "tag"
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "openai/gpt-oss-20b"


settings = Settings()
