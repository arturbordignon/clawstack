from typing import Any

from pydantic import BaseModel

from clawstack.tools.base import ToolRisk


class ToolOut(BaseModel):
    name: str
    description: str
    risk: ToolRisk
    timeout_seconds: float
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    config_schema: dict[str, Any]
