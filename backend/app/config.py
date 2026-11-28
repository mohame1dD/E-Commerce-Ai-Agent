"""Application settings, loaded from environment variables (.env supported)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "NovaShip"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://novaship:novaship@localhost:5432/novaship"
    jwt_secret: str = "change-me-in-production"
    jwt_expire_minutes: int = 60 * 12
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # LLM
    llm_provider: str = "anthropic"  # anthropic | openai | google
    llm_model: str = ""  # empty -> provider default
    # Comma-separated models tried in order when the main model is overloaded (503) or rate limited (429).
    llm_fallback_models: str = ""
    llm_temperature: float = 0.3
    llm_max_output_tokens: int = 1500
    llm_timeout_seconds: float = 45.0
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    google_api_key: str = ""

    # Agent limits
    agent_max_iterations: int = 8
    agent_max_tool_calls: int = 16
    agent_turn_timeout_seconds: float = 90.0
    agent_tool_timeout_seconds: float = 10.0
    agent_recent_messages: int = 16
    agent_compact_after_messages: int = 24

    # Multimodal input
    llm_supports_vision: bool = True
    upload_dir: str = "./data/uploads"
    max_image_mb: float = 8.0
    max_images_per_message: int = 4
    image_max_side: int = 1568
    agent_image_history_turns: int = 2  # earlier images are replaced with a text placeholder to save tokens

    # Embeddings: local | openai | google
    embedding_provider: str = "local"
    embedding_dim: int = 384

    # Business
    free_shipping_threshold: float = 49.0
    currency: str = "USD"

    rate_limit_chat_per_minute: int = 20
    rate_limit_login_per_minute: int = 10


@lru_cache
def get_settings() -> Settings:
    return Settings()
