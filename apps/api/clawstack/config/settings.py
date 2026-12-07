"""Typed server configuration.

Precedence, highest first: ``CLAWSTACK_*`` environment variables, the TOML file,
built-in defaults. Secrets never live here; see :mod:`clawstack.config.secrets`.
"""

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

CONFIG_ENV_VAR = "CLAWSTACK_CONFIG"
DEFAULT_CONFIG_FILE = Path("clawstack.toml")


class ConfigError(Exception):
    """Raised when configuration cannot be loaded or is invalid."""


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ServerSettings(_Section):
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    cors_origins: list[str] = Field(default_factory=list)
    web_dist_path: Path | None = None
    """Directory with the built web UI. When set, the API serves it at ``/``."""


class DatabaseSettings(_Section):
    url: str = "postgresql+psycopg://clawstack@localhost:5432/clawstack"
    password_secret: str | None = None
    """Name of a secret holding the database password, merged into ``url``."""
    pool_size: int = Field(default=10, ge=1, le=200)
    echo: bool = False


class AuthSettings(_Section):
    session_ttl_hours: int = Field(default=168, ge=1, le=24 * 90)
    allow_registration: bool = False
    secure_cookies: bool = False
    """Mark the session cookie ``Secure``. Enable when served over HTTPS."""
    login_attempts_per_minute: int = Field(default=10, ge=1, le=1000)


class AgentSettings(_Section):
    max_concurrent_runs: int = Field(default=5, ge=1, le=500)
    """Executions one worker process runs at the same time."""
    max_queued_runs_per_user: int = Field(default=20, ge=1, le=10_000)
    default_timeout_seconds: int = Field(default=300, ge=1)
    max_timeout_seconds: int = Field(default=3600, ge=1)
    default_max_iterations: int = Field(default=10, ge=1)
    max_iterations_limit: int = Field(default=50, ge=1, le=1000)

    @model_validator(mode="after")
    def _check_bounds(self) -> "AgentSettings":
        if self.default_timeout_seconds > self.max_timeout_seconds:
            raise ValueError("default_timeout_seconds exceeds max_timeout_seconds")
        if self.default_max_iterations > self.max_iterations_limit:
            raise ValueError("default_max_iterations exceeds max_iterations_limit")
        return self


class WorkerSettings(_Section):
    embedded: bool = True
    """Run the execution worker inside the API process. Disable when running
    ``clawstack worker`` as a separate process."""
    poll_interval_seconds: float = Field(default=2.0, gt=0, le=60)
    lease_seconds: int = Field(default=60, ge=10, le=3600)


class StorageSettings(_Section):
    path: Path = Path("./data")


class SecretsSettings(_Section):
    directories: list[Path] = Field(default_factory=lambda: [Path("/run/secrets")])
    """Directories searched for secret files named after the secret. The
    ``secrets`` directory under ``storage.path`` is always searched first."""
    keyring: bool = False
    """Look secrets up in the OS keyring (service ``clawstack``). Needs the
    ``keyring`` extra."""


class LoggingSettings(_Section):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    format: Literal["json", "text"] = "text"


class ProviderEntry(_Section):
    kind: Literal["ollama", "openai_compatible", "anthropic", "scripted"]
    base_url: str | None = None
    api_key_secret: str | None = None
    enabled: bool = True


class ProvidersSettings(_Section):
    """``[providers]`` holds ``default`` plus one ``[providers.<name>]`` table each."""

    default: str | None = None
    entries: dict[str, ProviderEntry] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _collect_entries(cls, data: Any) -> Any:
        if not isinstance(data, dict) or "entries" in data:
            return data
        default = data.get("default")
        entries = {key: value for key, value in data.items() if key != "default"}
        return {"default": default, "entries": entries}

    @model_validator(mode="after")
    def _check_default(self) -> "ProvidersSettings":
        if self.default is not None and self.default not in self.entries:
            raise ValueError(f"providers.default names unknown provider {self.default!r}")
        return self


class HttpToolSettings(_Section):
    timeout_seconds: float = Field(default=15, gt=0, le=120)
    max_response_bytes: int = Field(default=1_000_000, ge=1024, le=50_000_000)
    allow_private_networks: bool = False
    """Allow agents to reach loopback, private and link-local addresses. Unsafe
    outside isolated development setups."""


class ToolSettings(_Section):
    http: HttpToolSettings = Field(default_factory=HttpToolSettings)
    workspace_max_file_bytes: int = Field(default=5_000_000, ge=1024)


class SchedulingSettings(_Section):
    min_interval_seconds: int = Field(default=60, ge=1)
    max_schedules_per_user: int = Field(default=50, ge=1)
    disable_after_failures: int = Field(default=5, ge=1)
    """Disable a schedule after this many consecutive runs fail to start."""
    webhook_max_payload_bytes: int = Field(default=65_536, ge=1024, le=10_000_000)


class KnowledgeSettings(_Section):
    max_upload_bytes: int = Field(default=20_000_000, ge=1024, le=500_000_000)
    max_document_chars: int = Field(default=5_000_000, ge=1000)
    """Documents whose extracted text is longer than this are rejected."""
    max_chunks_per_document: int = Field(default=5000, ge=1)
    embed_batch_size: int = Field(default=32, ge=1, le=512)
    ingestion_concurrency: int = Field(default=2, ge=1, le=64)
    """Documents one worker process ingests at the same time."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CLAWSTACK_",
        env_nested_delimiter="__",
        extra="forbid",
    )

    server: ServerSettings = Field(default_factory=ServerSettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    agents: AgentSettings = Field(default_factory=AgentSettings)
    worker: WorkerSettings = Field(default_factory=WorkerSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    secrets: SecretsSettings = Field(default_factory=SecretsSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    providers: ProvidersSettings = Field(default_factory=ProvidersSettings)
    tools: ToolSettings = Field(default_factory=ToolSettings)
    knowledge: KnowledgeSettings = Field(default_factory=KnowledgeSettings)
    scheduling: SchedulingSettings = Field(default_factory=SchedulingSettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Environment variables override the TOML file, which arrives as init kwargs.
        return (env_settings, init_settings)

    @property
    def secrets_dir(self) -> Path:
        return self.storage.path / "secrets"

    @property
    def workspaces_dir(self) -> Path:
        return self.storage.path / "workspaces"


def resolve_config_path(explicit: Path | None = None) -> Path | None:
    """Return the config file to load, or ``None`` to run on defaults."""
    if explicit is not None:
        if not explicit.is_file():
            raise ConfigError(f"Config file not found: {explicit}")
        return explicit
    from_env = os.environ.get(CONFIG_ENV_VAR)
    if from_env:
        path = Path(from_env)
        if not path.is_file():
            raise ConfigError(f"{CONFIG_ENV_VAR} points to a missing file: {path}")
        return path
    return DEFAULT_CONFIG_FILE if DEFAULT_CONFIG_FILE.is_file() else None


def load_settings(config_path: Path | None = None) -> Settings:
    path = resolve_config_path(config_path)
    data: dict[str, Any] = {}
    if path is not None:
        try:
            with path.open("rb") as handle:
                data = tomllib.load(handle)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{path}: invalid TOML: {exc}") from exc
    try:
        return Settings(**data)
    except ValidationError as exc:
        source = str(path) if path else "defaults/environment"
        raise ConfigError(f"Invalid configuration ({source}):\n{_format_errors(exc)}") from exc


def _format_errors(exc: ValidationError) -> str:
    lines = []
    for error in exc.errors(include_url=False, include_input=False):
        location = ".".join(str(part) for part in error["loc"]) or "(root)"
        lines.append(f"  - {location}: {error['msg']}")
    return "\n".join(lines)
