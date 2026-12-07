import httpx
import pytest

from tests.integration.conftest import PASSWORD, Api, login_api, make_member

pytestmark = pytest.mark.anyio


async def test_setup_creates_admin_once(app_client: httpx.AsyncClient) -> None:
    status = await app_client.get("/api/v1/auth/setup")
    assert status.json() == {"needs_setup": True, "registration_open": False}

    body = {"email": "Owner@Example.com", "display_name": "Owner", "password": PASSWORD}
    first = await app_client.post("/api/v1/auth/setup", json=body)
    assert first.status_code == 201
    assert first.json()["user"]["role"] == "admin"
    assert first.json()["user"]["email"] == "owner@example.com"
    cookie = first.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie

    second = await app_client.post("/api/v1/auth/setup", json={**body, "email": "x@example.com"})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conflict"


async def test_login_rejects_bad_credentials(admin: Api) -> None:
    client = admin.client
    wrong = await client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": "nope-nope-nope"}
    )
    assert wrong.status_code == 401
    unknown = await client.post(
        "/api/v1/auth/login", json={"email": "ghost@example.com", "password": PASSWORD}
    )
    assert unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


async def test_requests_without_credentials_are_rejected(app_client: httpx.AsyncClient) -> None:
    response = await app_client.get("/api/v1/agents")
    assert response.status_code == 401
    bogus = await app_client.get(
        "/api/v1/agents", headers={"Authorization": "Bearer cs_not_a_real_token"}
    )
    assert bogus.status_code == 401


async def test_cookie_writes_need_csrf_header(admin: Api) -> None:
    client = admin.client
    login = await client.post(
        "/api/v1/auth/login", json={"email": "admin@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    body = {"name": "t"}
    blocked = await client.post("/api/v1/auth/tokens", json=body)
    assert blocked.status_code == 403
    allowed = await client.post(
        "/api/v1/auth/tokens", json=body, headers={"X-Clawstack-Client": "web"}
    )
    assert allowed.status_code == 201
    client.cookies.clear()


async def test_api_token_lifecycle(admin: Api) -> None:
    created = await admin.post("/auth/tokens", {"name": "ci", "expires_in_days": 30}, expect=201)
    token = created["token"]
    assert token.startswith("cs_")
    tokens = await admin.get("/auth/tokens")
    assert [t["name"] for t in tokens] == ["ci"]
    assert "token" not in tokens[0]

    with_token = Api(admin.client, token, admin.user)
    assert (await with_token.get("/auth/me"))["email"] == "admin@example.com"

    await admin.delete(f"/auth/tokens/{created['id']}")
    await with_token.get("/auth/me", expect=401)


async def test_logout_revokes_session(admin: Api) -> None:
    await admin.post("/auth/logout", expect=204)
    await admin.get("/auth/me", expect=401)


async def test_member_cannot_use_admin_endpoints(member: Api) -> None:
    await member.post("/providers", {"name": "x", "kind": "ollama"}, expect=403)
    await member.get("/users", expect=403)


async def test_admin_cannot_demote_self(admin: Api) -> None:
    await admin.patch(f"/users/{admin.user['id']}", {"role": "member"}, expect=409)


async def test_deactivated_user_loses_access(admin: Api) -> None:
    member = await make_member(admin, "temp@example.com")
    await admin.patch(f"/users/{member.user['id']}", {"is_active": False})
    await member.get("/auth/me", expect=401)
    response = await admin.client.post(
        "/api/v1/auth/login", json={"email": "temp@example.com", "password": PASSWORD}
    )
    assert response.status_code == 401


async def test_password_change_revokes_other_sessions(admin: Api) -> None:
    other = await login_api(admin.client, "admin@example.com")
    await admin.post(
        "/auth/password",
        {"current_password": PASSWORD, "new_password": "another-long-password"},
        expect=204,
    )
    await other.get("/auth/me", expect=401)


async def test_registration_disabled_by_default(app_client: httpx.AsyncClient, admin: Api) -> None:
    response = await app_client.post(
        "/api/v1/auth/register",
        json={"email": "new@example.com", "display_name": "N", "password": PASSWORD},
    )
    assert response.status_code == 403


async def test_validation_errors_use_error_envelope(app_client: httpx.AsyncClient) -> None:
    response = await app_client.post(
        "/api/v1/auth/setup", json={"email": "bad", "display_name": "", "password": "short"}
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    fields = {tuple(d["loc"])[-1] for d in error["details"]}
    assert {"email", "display_name", "password"} <= fields


async def test_audit_log_records_login(admin: Api, state: object) -> None:
    from sqlalchemy import select

    from clawstack.audit.models import AuditEvent
    from clawstack.state import AppState

    assert isinstance(state, AppState)
    async with state.sessions() as session:
        actions = list(await session.scalars(select(AuditEvent.action)))
    assert "auth.setup" in actions
    assert "auth.login" in actions
