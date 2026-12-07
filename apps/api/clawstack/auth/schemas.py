import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from clawstack.auth.models import Role
from clawstack.auth.passwords import MIN_PASSWORD_LENGTH

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(value: str) -> str:
    value = value.strip().lower()
    if not _EMAIL.fullmatch(value):
        raise ValueError("not a valid email address")
    return value


Email = Annotated[str, Field(max_length=320), AfterValidator(_normalize_email)]
Password = Annotated[str, Field(min_length=MIN_PASSWORD_LENGTH, max_length=256)]
DisplayName = Annotated[str, Field(min_length=1, max_length=120)]


class SetupStatus(BaseModel):
    needs_setup: bool
    registration_open: bool


class SetupRequest(BaseModel):
    email: Email
    display_name: DisplayName
    password: Password


class RegisterRequest(SetupRequest):
    pass


class LoginRequest(BaseModel):
    email: Email
    password: Annotated[str, Field(max_length=256)]


class UserOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    email: str
    display_name: str
    role: Role
    is_active: bool
    created_at: datetime


class SessionOut(BaseModel):
    user: UserOut
    expires_at: datetime


class UserCreate(SetupRequest):
    role: Role = Role.MEMBER


class UserUpdate(BaseModel):
    display_name: DisplayName | None = None
    role: Role | None = None
    is_active: bool | None = None


class PasswordChange(BaseModel):
    current_password: Annotated[str, Field(max_length=256)]
    new_password: Password


class ApiTokenCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    expires_in_days: Annotated[int | None, Field(ge=1, le=3650)] = None


class ApiTokenOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, json_schema_serialization_defaults_required=True
    )

    id: uuid.UUID
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None


class ApiTokenCreated(ApiTokenOut):
    token: str
    """Shown once. Store it securely; only its hash is kept on the server."""
