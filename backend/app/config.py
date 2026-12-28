from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"  # "development" -> localhost + auto-reload; anything else -> 0.0.0.0
    port: int = 8000
    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "tag"
    jwt_secret: str = ""  # required unless ENVIRONMENT=development (then a fixed insecure dev value is used)
    jwt_ttl_minutes: int = 480
    # AI extraction of job descriptions (JD text is sent to OpenRouter)
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "openai/gpt-oss-20b"
    # Single sign-on (optional; a provider's button only appears when both its id and secret are set)
    public_base_url: str = "http://localhost:5173"  # where users reach the app; builds the OAuth redirect URIs
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    # Mailbox tokens are encrypted with this Fernet key (connecting a mailbox is refused without it)
    mailbox_token_key: str = ""
    # Platform operator dashboard (off by default; see README "Platform dashboard")
    platform_enabled: bool = False
    platform_jwt_secret: str = ""  # its own signing secret, never the tenant JWT_SECRET
    platform_totp_key: str = ""  # Fernet key that encrypts operators' authenticator secrets at rest
    platform_allowed_cidrs: str = ""  # comma-separated, e.g. "10.0.0.0/8,203.0.113.7/32"; empty = any address
    platform_trust_proxy: bool = False  # only behind a proxy you control: then the client IP comes from X-Forwarded-For


settings = Settings()
