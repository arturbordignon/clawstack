import uuid
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clawstack.scheduling.cron import CronError, parse
from clawstack.scheduling.models import ConversationMode, ScheduleKind

Name = Annotated[str, Field(min_length=1, max_length=120)]
Input = Annotated[str, Field(min_length=1, max_length=20_000)]


def _check_zone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown time zone {value!r}") from exc
    return value


def _check_cron(value: str | None) -> str | None:
    if value is not None:
        try:
            parse(value)
        except CronError as exc:
            raise ValueError(str(exc)) from exc
    return value


class ScheduleFields(BaseModel):
    run_at: datetime | None = None
    """``once``: when to run. ``interval``: optional first run; defaults to one interval
    from now."""
    interval_seconds: Annotated[int | None, Field(ge=1, le=366 * 86400)] = None
    cron: Annotated[str | None, Field(max_length=120)] = None
    timezone: Annotated[str, Field(max_length=64)] = "UTC"
    """IANA time zone for ``cron`` expressions."""

    @field_validator("timezone")
    @classmethod
    def _valid_zone(cls, value: str | None) -> str | None:
        return value if value is None else _check_zone(value)

    @field_validator("cron")
    @classmethod
    def _valid_cron(cls, value: str | None) -> str | None:
        return _check_cron(value)


class ScheduleCreate(ScheduleFields):
    agent_id: uuid.UUID
    name: Name
    input: Input
    kind: ScheduleKind
    conversation_mode: ConversationMode = ConversationMode.NEW
    enabled: bool = True

    @model_validator(mode="after")
    def _fields_for_kind(self) -> "ScheduleCreate":
        required = {
            ScheduleKind.ONCE: "run_at",
            ScheduleKind.INTERVAL: "interval_seconds",
            ScheduleKind.CRON: "cron",
        }.get(self.kind)
        if required and getattr(self, required) is None:
            raise ValueError(f"{required} is required for {self.kind.value} schedules")
        return self


class ScheduleUpdate(ScheduleFields):
    name: Name | None = None
    input: Input | None = None
    conversation_mode: ConversationMode | None = None
    enabled: bool | None = None
    timezone: Annotated[str | None, Field(max_length=64)] = None  # type: ignore[assignment]


class ScheduleOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    agent_id: uuid.UUID
    name: str
    input: str
    kind: ScheduleKind
    run_at: datetime | None
    interval_seconds: int | None
    cron: str | None
    timezone: str
    conversation_mode: ConversationMode
    conversation_id: uuid.UUID | None
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_execution_id: uuid.UUID | None
    last_error: str | None
    run_count: int
    consecutive_failures: int
    created_at: datetime
    updated_at: datetime


class ScheduleCreated(ScheduleOut):
    webhook_path: str | None
    """For ``webhook`` schedules: the secret path to POST events to. Shown once."""


class WebhookToken(BaseModel):
    webhook_path: str


class TriggerResult(BaseModel):
    execution_id: uuid.UUID
