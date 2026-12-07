from typing import Any

import pytest
from sqlalchemy import select

from clawstack.config.settings import ProvidersSettings
from clawstack.providers import service
from clawstack.providers.models import Provider
from clawstack.state import AppState
from tests.integration.conftest import Api

pytestmark = pytest.mark.anyio


async def test_provider_crud_never_returns_api_key(admin: Api, state: AppState) -> None:
    created = await admin.post(
        "/providers",
        {
            "name": "openai",
            "kind": "openai_compatible",
            "api_key": "sk-secret-value-123456",
            "pricing": {"gpt-x": {"input_per_million": "1.5", "output_per_million": "6"}},
        },
        expect=201,
    )
    assert created["has_api_key"] is True
    assert created["base_url"] == "https://api.openai.com/v1"
    assert "sk-secret" not in str(created)

    async with state.sessions() as session:
        record = await session.get_one(Provider, created["id"])
        assert record.encrypted_api_key and "sk-secret" not in record.encrypted_api_key
        assert state.cipher.decrypt(record.encrypted_api_key) == "sk-secret-value-123456"

    updated = await admin.patch(f"/providers/{created['id']}", {"api_key": "", "enabled": False})
    assert updated["has_api_key"] is False
    assert updated["enabled"] is False

    await admin.post("/providers", {"name": "openai", "kind": "ollama"}, expect=409)
    await admin.delete(f"/providers/{created['id']}")
    await admin.get(f"/providers/{created['id']}", expect=404)


async def test_scripted_provider_models_and_check(
    admin: Api, scripted_provider: dict[str, Any]
) -> None:
    models = await admin.get(f"/providers/{scripted_provider['id']}/models")
    assert models[0]["id"] == "scripted-echo"
    check = await admin.post(f"/providers/{scripted_provider['id']}/check")
    assert check == {"ok": True, "model_count": 2, "error": None}
    refreshed = await admin.get(f"/providers/{scripted_provider['id']}")
    assert refreshed["last_check_ok"] is True


async def test_unreachable_provider_check_reports_error(admin: Api) -> None:
    provider = await admin.post(
        "/providers",
        {"name": "down", "kind": "ollama", "base_url": "http://127.0.0.1:9"},
        expect=201,
    )
    check = await admin.post(f"/providers/{provider['id']}/check")
    assert check["ok"] is False
    assert check["error"]
    await admin.get(f"/providers/{provider['id']}/models", expect=422)


async def test_config_providers_sync_and_are_read_only(admin: Api, state: AppState) -> None:
    config = ProvidersSettings.model_validate(
        {"local": {"kind": "ollama", "base_url": "http://ollama:11434/"}}
    )
    async with state.sessions() as session:
        await service.sync_from_config(session, config)
    providers = await admin.get("/providers")
    local = next(p for p in providers if p["name"] == "local")
    assert local["managed_by_config"] is True
    assert local["base_url"] == "http://ollama:11434"
    await admin.patch(f"/providers/{local['id']}", {"base_url": "http://x:1"}, expect=409)
    await admin.delete(f"/providers/{local['id']}", expect=409)

    async with state.sessions() as session:
        await service.sync_from_config(session, ProvidersSettings())
        record = await session.scalar(select(Provider).where(Provider.name == "local"))
        assert record is not None and record.enabled is False
