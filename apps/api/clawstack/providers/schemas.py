import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from clawstack.providers.models import ProviderKind

_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _check_name(value: str) -> str:
    if not _NAME.fullmatch(value):
        raise ValueError("use lowercase letters, digits, '-' and '_' (max 64)")
    return value


def _check_url(value: str) -> str:
    if not re.match(r"^https?://", value):
        raise ValueError("must start with http:// or https://")
    return value.rstrip("/")


ProviderName = Annotated[str, AfterValidator(_check_name)]
BaseUrl = Annotated[str, Field(max_length=500), AfterValidator(_check_url)]


class ModelPrice(BaseModel):
    input_per_million: Decimal = Field(ge=0)
    output_per_million: Decimal = Field(ge=0)


class ProviderCreate(BaseModel):
    name: ProviderName
    kind: ProviderKind
    base_url: BaseUrl | None = None
    api_key: Annotated[str | None, Field(max_length=4096)] = None
    enabled: bool = True
    pricing: dict[str, ModelPrice] = Field(default_factory=dict)


class ProviderUpdate(BaseModel):
    base_url: BaseUrl | None = None
    api_key: Annotated[str | None, Field(max_length=4096)] = None
    """New API key. Send an empty string to remove the stored key."""
    enabled: bool | None = None
    pricing: dict[str, ModelPrice] | None = None


class ProviderOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    name: str
    kind: ProviderKind
    base_url: str
    has_api_key: bool
    managed_by_config: bool
    enabled: bool
    pricing: dict[str, ModelPrice]
    last_checked_at: datetime | None
    last_check_ok: bool | None
    last_error: str | None
    created_at: datetime


class ModelOut(BaseModel):
    id: str
    description: str | None = None


class ProviderCheck(BaseModel):
    ok: bool
    model_count: int
    error: str | None = None
