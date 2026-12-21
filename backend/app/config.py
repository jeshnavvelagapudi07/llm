from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Ruri"
    data_dir: Path = Path("data")

    llm_base_url: str = "http://127.0.0.1:8080/v1"
    llm_model: str = "qwen2.5-3b-instruct"
    llm_api_key: str | None = None
    llm_timeout_seconds: float = 180.0
    llm_max_output_tokens: int = 1400
    llm_temperature: float = 0.6
    max_context_messages: int = 12
    history_char_budget: int = 6000
    agent_max_steps: int = 5

    embedding_model_id: str = "mochiya98/ruri-v3-130m-onnx"
    embedding_model_file: str = "onnx/model_quantized.onnx"
    embedding_cache_dir: Path | None = None
    embedding_model_path: Path | None = None
    embedding_tokenizer_path: Path | None = None
    embedding_dim: int = 512
    embedding_max_length: int = 512
    rag_top_k: int = 4
    rag_candidate_k: int = 12
    rag_min_score: float = 0.80

    searxng_url: str | None = None
    web_search_timeout_seconds: float = 12.0
    web_max_results: int = 5
    web_fetch_pages: int = 3
    web_fetch_timeout_seconds: float = 8.0
    web_fetch_max_bytes: int = 1_500_000
    web_fetch_allow_private: bool = False

    image_backend: str = "local"
    image_model_id: str = "stabilityai/sd-turbo"
    image_service_url: str | None = None
    image_service_token: str | None = None
    image_steps: int = 2
    image_max_side: int = 768
    image_timeout_seconds: float = 240.0

    max_upload_bytes: int = 20 * 1024 * 1024
    max_message_chars: int = 8000
    cors_origins: str = ""
    rate_limit_per_minute: int = 60
    rate_limit_chat_per_minute: int = 12
    rate_limit_upload_per_minute: int = 6
    rate_limit_image_per_minute: int = 4

    @property
    def db_path(self) -> Path:
        return self.data_dir / "ruri.sqlite3"

    @property
    def images_dir(self) -> Path:
        return self.data_dir / "images"

    @property
    def resolved_embedding_cache_dir(self) -> Path:
        return self.embedding_cache_dir or (self.data_dir / "models" / "ruri-v3-130m")

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.images_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
