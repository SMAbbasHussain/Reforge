"""Typed application settings (docs 3.1, 16.3)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Core
    env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    web_origin: str = "http://localhost:3000"
    api_base_url: str = "http://127.0.0.1:8000"

    # Persistence
    database_url: str = "postgresql+asyncpg://reforge:reforge@localhost:5432/reforge"
    redis_url: str = "redis://localhost:6379/0"

    # Object storage
    storage_backend: str = "local"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key_id: str = "reforge"
    s3_secret_access_key: str = "reforge123"
    s3_bucket: str = "reforge"
    s3_region: str = "us-east-1"

    # Repository provider
    repository_provider: str = "github"
    github_token: str = ""
    github_api_base: str = "https://api.github.com"

    # LLM provider
    llm_provider: str = "fake"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.aimlapi.com/v1"
    llm_model_planning: str = "openai/gpt-4o"
    llm_model_requirements: str = "openai/gpt-4o-mini"
    llm_model_decomposition: str = "openai/gpt-4o-mini"
    llm_model_analysis: str = "anthropic/claude-3-5-sonnet"
    llm_model_selection: str = "openai/gpt-4o"
    llm_model_integration: str = "anthropic/claude-3-5-sonnet"
    llm_model_repair: str = "anthropic/claude-3-5-sonnet"
    llm_model_embedding: str = "openai/text-embedding-3-small"
    llm_embedding_dim: int = 1536
    llm_timeout_seconds: float = 90.0

    # Execution
    sandbox_mode: str = "docker"
    sandbox_image: str = "reforge-sandbox:latest"
    sandbox_cpu_limit: str = "2"
    sandbox_memory_mb: int = 2048
    sandbox_timeout_seconds: int = 900
    sandbox_network: str = "reforge-sandbox-net"

    # Storage locations
    data_dir: Path = Path("./data")
    workspace_dir: Path = Path("./workspaces")
    fixture_repos_dir: Path = Path("tests/fixtures/repos")

    # Discovery budgets (docs 7.4)
    discovery_max_queries_per_module: int = 6
    discovery_max_candidates_per_module: int = 12
    discovery_max_files_per_candidate: int = 400
    discovery_max_bytes_per_candidate: int = 20_000_000
    discovery_max_candidates_retained: int = 60

    # Build orchestration
    build_max_repair_attempts: int = 2
    build_stage_max_attempts: int = 3

    # Sessions
    session_cookie_name: str = "reforge_session"
    session_ttl_hours: int = 24 * 14
    cookie_secure: bool = False

    # Limits
    max_repository_bytes: int = 80_000_000
    max_repository_files: int = 20_000
    max_blueprint_versions: int = 200
    log_json: bool = True
    log_level: str = "INFO"

    llm_models: dict[str, str] = Field(default_factory=dict)

    def model_for_task(self, task: str) -> str:
        mapping = {
            "planning": self.llm_model_planning,
            "requirements": self.llm_model_requirements,
            "decomposition": self.llm_model_decomposition,
            "analysis": self.llm_model_analysis,
            "selection": self.llm_model_selection,
            "integration": self.llm_model_integration,
            "repair": self.llm_model_repair,
            "embedding": self.llm_model_embedding,
        }
        return mapping.get(task, self.llm_model_planning)

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()


def settings_dict() -> dict[str, Any]:
    """Non-secret settings snapshot for diagnostics."""
    settings = get_settings()
    return {
        "env": settings.env,
        "database": settings.database_url.split("@")[-1],
        "storage_backend": settings.storage_backend,
        "repository_provider": settings.repository_provider,
        "llm_provider": settings.llm_provider,
        "sandbox_mode": settings.sandbox_mode,
    }
