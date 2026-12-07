from fastapi import APIRouter

from clawstack.api.deps import CurrentUser, State
from clawstack.tools.schemas import ToolOut

router = APIRouter(prefix="/tools", tags=["tools"])


@router.get("", response_model=list[ToolOut])
async def list_tools(user: CurrentUser, state: State) -> list[ToolOut]:
    return [
        ToolOut(
            name=tool.name,
            description=tool.description,
            risk=tool.risk,
            timeout_seconds=tool.timeout_seconds,
            input_schema=tool.input_schema(),
            output_schema=tool.output_schema(),
            config_schema=tool.config_schema(),
        )
        for tool in state.tools.all()
    ]
