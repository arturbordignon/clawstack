import asyncio
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import update

from clawstack.agents.models import Agent
from clawstack.auth.models import User
from clawstack.chat.models import Conversation
from clawstack.database.base import utcnow
from clawstack.executions.models import Execution, ExecutionStatus
from clawstack.providers.models import Provider, ProviderKind
from clawstack.state import AppState
from clawstack.worker.worker import Worker
from tests.integration.conftest import Api, make_agent, run

pytestmark = pytest.mark.anyio


async def seed_queued_runs(state: AppState, count: int) -> set[uuid.UUID]:
    """Insert queued executions directly, with no worker running."""
    async with state.sessions() as session:
        user = User(email="w@example.com", display_name="W", password_hash="x")
        provider = Provider(
            name="p", kind=ProviderKind.SCRIPTED, base_url="scripted://local", pricing={}
        )
        session.add_all([user, provider])
        await session.flush()
        agent = Agent(owner_id=user.id, name="a", provider_id=provider.id, model="m")
        session.add(agent)
        await session.flush()
        conversation = Conversation(owner_id=user.id, agent_id=agent.id, title="")
        session.add(conversation)
        await session.flush()
        executions = [
            Execution(
                owner_id=user.id,
                agent_id=agent.id,
                conversation_id=conversation.id,
                input=f"run {i}",
                agent_snapshot={},
                provider_name="p",
                model="m",
                queued_at=utcnow(),
            )
            for i in range(count)
        ]
        session.add_all(executions)
        await session.commit()
        return {e.id for e in executions}


async def test_concurrent_workers_never_claim_the_same_run(state: AppState) -> None:
    queued = await seed_queued_runs(state, 40)
    workers = [Worker(state, worker_id=f"w{i}") for i in range(4)]

    async def drain(worker: Worker) -> list[uuid.UUID]:
        claimed = []
        while (execution_id := await worker._claim()) is not None:
            claimed.append(execution_id)
        return claimed

    results = await asyncio.gather(*(drain(w) for w in workers))
    claimed = [execution_id for batch in results for execution_id in batch]
    assert len(claimed) == len(set(claimed)), "a run was claimed twice"
    assert set(claimed) == queued


async def test_reaper_fails_runs_with_expired_leases(
    member: Api, scripted_provider: dict[str, Any], state: AppState
) -> None:
    agent = await make_agent(member, scripted_provider)
    execution_id = (await run(member, agent, "hello"))["id"]
    await member.wait(execution_id)
    async with state.sessions() as session:
        await session.execute(
            update(Execution)
            .where(Execution.id == uuid.UUID(execution_id))
            .values(
                status=ExecutionStatus.RUNNING,
                worker_id="dead-worker",
                lease_expires_at=utcnow() - timedelta(seconds=1),
                finished_at=None,
            )
        )
        await session.commit()
    await Worker(state, worker_id="reaper")._reap_expired()
    done = await member.get(f"/executions/{execution_id}")
    assert done["status"] == "failed"
    assert done["error_code"] == "worker_lost"
    assert (await member.events(execution_id))[-1]["payload"]["error_code"] == "worker_lost"
