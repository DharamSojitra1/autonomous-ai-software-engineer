from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Software Engineer"
    app_version: str = "0.1.0"
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"

    workspace_root: Path = (
        Path(__file__).resolve().parents[2] / "data" / "workspaces"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    max_upload_size_mb: int = 50
    max_archive_files: int = 2_000
    max_extracted_size_mb: int = 200
    max_compression_ratio: int = 100
    max_read_file_size_kb: int = 512
    max_search_results: int = 100
    max_search_file_size_kb: int = 512
    workspace_ttl_hours: int = 24
    # How often expired workspaces are removed while the server runs (0 disables the timer).
    workspace_cleanup_interval_minutes: int = 60

    # Logging: "json" (one object per line) or "text".
    log_level: str = "INFO"
    log_format: str = "json"

    # Per-client API rate limits, requests per minute (0 disables). Writes (POST/PUT/PATCH/
    # DELETE) are limited more strictly because they start runs, uploads and sandbox containers.
    rate_limit_per_minute: int = 300
    rate_limit_write_per_minute: int = 30

    # Optional authentication: "name:key,name2:key2" (keys >= 16 chars). Unset = no auth
    # (local single-user use). Names become the actor in the patch audit trail.
    auth_api_keys: SecretStr | None = None
    auth_session_hours: int = 12

    # Optional GitHub pull requests (Phase 5). Off unless a token is set. Use a fine-grained token
    # for ONE repository with only Contents + Pull requests read/write. Never logged or returned.
    github_token: SecretStr | None = None
    github_api_url: str = "https://api.github.com"
    github_branch_prefix: str = "ai-swe/"

    # Persistence (run history). SQLite file; created on first use.
    database_path: Path = Path(__file__).resolve().parents[2] / "data" / "app.db"

    # LLM provider. The key is read from the GROQ_API_KEY environment variable
    # (or backend/.env) and is never logged or returned by the API.
    llm_provider: str = "groq"
    llm_model: str = "openai/gpt-oss-120b"
    llm_temperature: float = 0.0
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 2
    groq_api_key: SecretStr | None = None

    # Agent limits (enforced in code, not by the prompt).
    agent_max_iterations: int = 12
    agent_max_tool_calls: int = 20
    agent_timeout_seconds: float = 300.0
    agent_max_tool_output_chars: int = 6_000
    agent_max_parallel_runs: int = 2
    agent_max_task_chars: int = 4_000

    # Patch proposals (Phase 3).
    max_patch_files: int = 10
    max_patch_edits: int = 20
    max_patch_diff_chars: int = 60_000
    agent_max_patch_attempts: int = 3
    agent_max_patch_iterations: int = 8

    # Sandboxed test execution (Phase 4). Tests only ever run inside this container.
    # When true, a fix-mode run tests its validated patch (before and after) in the sandbox.
    sandbox_run_patch_tests: bool = True
    sandbox_image: str = "ai-swe-sandbox:py3.12"
    sandbox_timeout_seconds: int = 120
    sandbox_memory_mb: int = 512
    sandbox_cpus: float = 1.0
    sandbox_pids_limit: int = 128
    sandbox_tmpfs_mb: int = 64
    sandbox_max_output_kb: int = 64


@lru_cache
def get_settings() -> Settings:
    return Settings()
