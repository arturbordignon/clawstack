from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field

from clawstack.tools.base import NoConfig, Tool, ToolContext, ToolError


class ClockInput(BaseModel):
    timezone: Annotated[str, Field(max_length=64)] = "UTC"
    """IANA time zone name, for example ``Europe/Berlin``."""


class ClockOutput(BaseModel):
    iso: str
    timezone: str
    weekday: str
    unix: int


class Clock(Tool[ClockInput, ClockOutput, NoConfig]):
    name = "current_time"
    description = "Return the current date and time in a given IANA time zone."
    input_model = ClockInput
    output_model = ClockOutput
    config_model = NoConfig
    timeout_seconds = 5.0

    async def run(
        self, arguments: ClockInput, config: NoConfig, context: ToolContext
    ) -> ClockOutput:
        try:
            zone = ZoneInfo(arguments.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ToolError(f"Unknown time zone: {arguments.timezone}") from exc
        now = datetime.now(zone)
        return ClockOutput(
            iso=now.isoformat(timespec="seconds"),
            timezone=arguments.timezone,
            weekday=now.strftime("%A"),
            unix=int(now.timestamp()),
        )
