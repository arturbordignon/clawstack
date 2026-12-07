import enum
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from clawstack.database.base import Base, IdMixin, TimestampMixin
from clawstack.database.types import str_enum


class ProviderKind(enum.StrEnum):
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"
    ANTHROPIC = "anthropic"
    SCRIPTED = "scripted"


class Provider(IdMixin, TimestampMixin, Base):
    """A configured model endpoint, shared by all users of the instance."""

    __tablename__ = "providers"

    name: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[ProviderKind] = mapped_column(str_enum(ProviderKind, "provider_kind"))
    base_url: Mapped[str] = mapped_column(String(500))
    encrypted_api_key: Mapped[str | None] = mapped_column(Text)
    """API key entered through the API, encrypted with the instance key."""
    api_key_secret: Mapped[str | None] = mapped_column(String(128))
    """Name of a secret in the secret store, used by config-managed providers."""
    managed_by_config: Mapped[bool] = mapped_column(default=False)
    enabled: Mapped[bool] = mapped_column(default=True)
    pricing: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    """Optional per-model prices in USD per million tokens, entered by an admin."""
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_check_ok: Mapped[bool | None]
    last_error: Mapped[str | None] = mapped_column(Text)
