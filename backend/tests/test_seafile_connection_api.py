import httpx
import pytest
import pytest_asyncio
import respx
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient

from app.database import get_db
from app.main import app
from app.routers import seafile as seafile_router
from app.services import seafile_store
from app.services.api_tokens import create_token

BASE = "https://seafile.test"
API = f"{BASE}/api/v2.1/via-repo-token"
TOKEN = "lib-token-secret-xyz"
ALICE = {"X-Auth-Request-User": "alice", "X-Auth-Request-Email": "alice@example.com"}
BOB = {"X-Auth-Request-User": "bob", "X-Auth-Request-Email": "bob@example.com"}


@pytest.fixture(autouse=True)
def seafile_on(monkeypatch):
    for mod in (seafile_router, seafile_store):
        monkeypatch.setattr(mod.settings, "ENABLE_SEAFILE", True)
        monkeypatch.setattr(mod.settings, "SEAFILE_URL", BASE)
    monkeypatch.setattr(seafile_store.settings, "SEAFILE_TOKEN_KEY", Fernet.generate_key().decode())


@pytest_asyncio.fixture(autouse=True)
async def users():
    async with get_db() as db:
        for uid in ("alice", "bob"):
            await db.execute("INSERT INTO users (id, email) VALUES (?, ?)", (uid, f"{uid}@example.com"))
        await db.commit()


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _mock_library(m, perm="rw", existing=()):
    m.get(f"{API}/repo-info/").respond(json={"repo_id": "r1", "repo_name": "Audio"})
    listing = {"user_perm": perm, "dirent_list": [{"name": n, "type": "dir"} for n in existing]}
    m.get(f"{API}/dir/").respond(json=listing)
    return m.post(f"{API}/dir/").respond(json={})


async def _connect(c, headers=ALICE, **extra):
    return await c.put("/api/seafile/connection", json={"token": TOKEN, **extra}, headers=headers)


@pytest.mark.asyncio
async def test_routes_404_when_disabled(monkeypatch):
    monkeypatch.setattr(seafile_router.settings, "ENABLE_SEAFILE", False)
    async with _client() as c:
        assert (await c.get("/api/seafile/connection", headers=ALICE)).status_code == 404
        assert (await _connect(c)).status_code == 404
        assert (await c.delete("/api/seafile/connection", headers=ALICE)).status_code == 404


@pytest.mark.asyncio
async def test_connect_stores_library_and_creates_folder():
    with respx.mock() as m:
        mk = _mock_library(m)
        async with _client() as c:
            r = await _connect(c)
            got = await c.get("/api/seafile/connection", headers=ALICE)
    assert r.status_code == 200
    body = r.json()
    assert body["connected"] is True
    assert body["repo_name"] == "Audio"
    assert body["folder"] == "/transkribierBAR"
    assert body["formats"] == ["txt", "srt"]
    assert body["folder_url"] == "https://seafile.test/library/r1/Audio/transkribierBAR"
    assert mk.call_count == 1
    assert got.json() == body


@pytest.mark.asyncio
async def test_get_without_connection():
    async with _client() as c:
        r = await c.get("/api/seafile/connection", headers=ALICE)
    assert r.json()["connected"] is False


@pytest.mark.asyncio
async def test_read_only_token_is_refused():
    with respx.mock(assert_all_called=False) as m:
        mk = _mock_library(m, perm="r")
        async with _client() as c:
            r = await _connect(c)
            got = await c.get("/api/seafile/connection", headers=ALICE)
    assert r.status_code == 422
    assert r.json()["code"] == "seafile_read_only"
    assert mk.call_count == 0
    assert got.json()["connected"] is False


@pytest.mark.asyncio
async def test_invalid_token_is_422_not_401():
    with respx.mock() as m:
        m.get(f"{API}/repo-info/").respond(401)
        async with _client() as c:
            r = await _connect(c)
    assert r.status_code == 422
    assert r.json()["code"] == "seafile_unauthorized"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "token",
    ["tok\u200bsecret", "tok\nsecret", "tok secret", "tök-secret", "tok\x00secret", "   "],
)
async def test_token_with_a_stray_character_is_refused_without_calling_seafile(token, caplog):
    with respx.mock(assert_all_called=False) as m:
        library = _mock_library(m)
        async with _client() as c:
            r = await _connect(c, token=token)
            got = await c.get("/api/seafile/connection", headers=ALICE)
        assert not m.calls
    assert r.status_code == 422
    assert r.json()["code"] == "seafile_unauthorized"
    # Only the local check refused it: the detail must not say Seafile did.
    assert r.json()["detail"] == "The library token contains characters a Seafile token cannot have."
    assert "secret" not in r.text
    assert "secret" not in caplog.text
    assert library.call_count == 0
    assert got.json()["connected"] is False


@pytest.mark.asyncio
async def test_token_is_trimmed():
    with respx.mock() as m:
        _mock_library(m)
        async with _client() as c:
            r = await _connect(c, token=f"  {TOKEN}\n")
        assert m.calls.last.request.headers["Authorization"] == f"Token {TOKEN}"
    assert r.status_code == 200
    async with get_db() as db:
        assert (await seafile_store.get_connection(db, "alice")).token == TOKEN


@pytest.mark.asyncio
async def test_seafile_down_is_502():
    with respx.mock() as m:
        m.get(f"{API}/repo-info/").mock(side_effect=httpx.ConnectError("boom"))
        async with _client() as c:
            r = await _connect(c)
    assert r.status_code == 502
    assert r.json()["code"] == "seafile_unreachable"
    assert TOKEN not in r.text


@pytest.mark.asyncio
async def test_invalid_folder_is_422():
    async with _client() as c:
        r = await _connect(c, folder="/a/../b")
    assert r.status_code == 422
    assert r.json()["code"] == "seafile_invalid_folder"


@pytest.mark.asyncio
async def test_connection_response_never_contains_token():
    with respx.mock() as m:
        _mock_library(m)
        async with _client() as c:
            put = await _connect(c)
            got = await c.get("/api/seafile/connection", headers=ALICE)
    assert TOKEN not in put.text
    assert TOKEN not in got.text


@pytest.mark.asyncio
async def test_update_options_without_token():
    with respx.mock() as m:
        _mock_library(m)
        async with _client() as c:
            await _connect(c)
            r = await c.put(
                "/api/seafile/connection",
                json={"formats": ["vtt", "vtt", "json"], "include_audio": False, "auto_save": False},
                headers=ALICE,
            )
    assert r.status_code == 200
    body = r.json()
    assert body["formats"] == ["vtt", "json"]
    assert body["include_audio"] is False
    assert body["auto_save"] is False


@pytest.mark.asyncio
async def test_update_with_new_folder_creates_it_with_stored_token():
    with respx.mock() as m:
        mk = _mock_library(m)
        async with _client() as c:
            await _connect(c)
            r = await c.put("/api/seafile/connection", json={"folder": "/Other"}, headers=ALICE)
    assert r.status_code == 200
    assert r.json()["folder"] == "/Other"
    assert mk.call_count == 2
    assert mk.calls.last.request.headers["Authorization"] == f"Token {TOKEN}"


@pytest.mark.asyncio
async def test_update_without_connection_is_409():
    async with _client() as c:
        r = await c.put("/api/seafile/connection", json={"auto_save": False}, headers=ALICE)
    assert r.status_code == 409
    assert r.json()["code"] == "seafile_not_connected"


@pytest.mark.asyncio
async def test_empty_formats_is_422():
    async with _client() as c:
        r = await c.put("/api/seafile/connection", json={"formats": []}, headers=ALICE)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_delete_connection():
    with respx.mock() as m:
        _mock_library(m)
        async with _client() as c:
            await _connect(c)
            assert (await c.delete("/api/seafile/connection", headers=ALICE)).status_code == 204
            assert (await c.delete("/api/seafile/connection", headers=ALICE)).status_code == 404
            got = await c.get("/api/seafile/connection", headers=ALICE)
    assert got.json()["connected"] is False


@pytest.mark.asyncio
async def test_api_token_cannot_manage_connection():
    async with get_db() as db:
        created = await create_token(db, user_id="alice", name="t", expires_in_days=30)
    headers = {"Authorization": f"Bearer {created['token']}"}
    async with _client() as c:
        put = await c.put("/api/seafile/connection", json={"token": TOKEN}, headers=headers)
        delete = await c.delete("/api/seafile/connection", headers=headers)
    assert put.status_code == 403
    assert delete.status_code == 403
    assert put.json()["detail"] == "API tokens can't be used to manage credentials."


@pytest.mark.asyncio
async def test_connection_with_undecryptable_token_reports_unauthorized(monkeypatch):
    with respx.mock() as m:
        _mock_library(m)
        async with _client() as c:
            await _connect(c)
            monkeypatch.setattr(seafile_store.settings, "SEAFILE_TOKEN_KEY", Fernet.generate_key().decode())
            got = await c.get("/api/seafile/connection", headers=ALICE)
            assert got.json()["connected"] is True
            assert got.json()["error_code"] == "seafile_unauthorized"
            fixed = await _connect(c)
            again = await c.get("/api/seafile/connection", headers=ALICE)
    assert fixed.status_code == 200
    assert again.json()["error_code"] is None


@pytest.mark.asyncio
async def test_users_do_not_see_each_others_connection():
    with respx.mock() as m:
        _mock_library(m)
        async with _client() as c:
            await _connect(c, headers=ALICE)
            bob_get = await c.get("/api/seafile/connection", headers=BOB)
            bob_delete = await c.delete("/api/seafile/connection", headers=BOB)
            bob_update = await c.put("/api/seafile/connection", json={"auto_save": False}, headers=BOB)
            alice_get = await c.get("/api/seafile/connection", headers=ALICE)
    assert bob_get.json()["connected"] is False
    assert bob_delete.status_code == 404
    assert bob_update.status_code == 409
    assert alice_get.json()["connected"] is True


@pytest.mark.asyncio
async def test_connect_works_for_a_user_without_a_users_row():
    carol = {"X-Auth-Request-User": "carol", "X-Auth-Request-Email": "carol@example.com"}
    with respx.mock() as m:
        _mock_library(m)
        async with _client() as c:
            r = await _connect(c, headers=carol)
    assert r.status_code == 200
    assert r.json()["connected"] is True
