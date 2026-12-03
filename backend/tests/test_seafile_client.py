import httpx
import pytest
import respx

from app.services.seafile_client import LibraryInfo, SeafileClient, SeafileError

BASE = "https://sea.test"
API = f"{BASE}/api/v2.1/via-repo-token"
TOKEN = "tok-secret-123"


def _client():
    return SeafileClient(BASE, TOKEN)


@pytest.mark.asyncio
async def test_library_info_reads_name_and_permission():
    with respx.mock(assert_all_called=True) as m:
        info = m.get(f"{API}/repo-info/").respond(json={"repo_id": "r1", "repo_name": "Audio"})
        d = m.get(f"{API}/dir/", params={"path": "/"}).respond(json={"user_perm": "rw", "dirent_list": []})
        async with _client() as c:
            result = await c.library_info()
    assert result == LibraryInfo("r1", "Audio", "rw")
    assert info.calls.last.request.headers["Authorization"] == f"Token {TOKEN}"
    assert d.calls.last.request.headers["Authorization"] == f"Token {TOKEN}"


def _listing(*dirs):
    return {"user_perm": "rw", "dirent_list": [{"name": n, "type": "dir"} for n in dirs]}


@pytest.mark.asyncio
async def test_ensure_folder_never_mkdirs_an_existing_folder():
    with respx.mock(assert_all_called=True) as m:
        m.get(f"{API}/dir/", params={"path": "/"}).respond(json=_listing("transkribierBAR"))
        m.get(f"{API}/dir/", params={"path": "/transkribierBAR"}).respond(json=_listing("other"))
        mk = m.post(f"{API}/dir/").respond(json={})
        async with _client() as c:
            await c.ensure_folder("/transkribierBAR/2026-12-03 Talk")
    assert mk.call_count == 1
    req = mk.calls.last.request
    assert req.url.params["path"] == "/transkribierBAR/2026-12-03 Talk"
    assert b"operation=mkdir" in req.content


@pytest.mark.asyncio
async def test_ensure_folder_creates_every_missing_level():
    with respx.mock() as m:
        m.get(f"{API}/dir/", params={"path": "/"}).respond(json=_listing())
        m.get(f"{API}/dir/", params={"path": "/a"}).respond(json=_listing())
        mk = m.post(f"{API}/dir/").respond(json={})
        async with _client() as c:
            await c.ensure_folder("/a/b")
    assert [call.request.url.params["path"] for call in mk.calls] == ["/a", "/a/b"]


@pytest.mark.asyncio
async def test_list_names_returns_none_on_404():
    with respx.mock() as m:
        m.get(f"{API}/dir/", params={"path": "/x"}).respond(404)
        async with _client() as c:
            assert await c.list_names("/x") is None


@pytest.mark.asyncio
async def test_upload_sends_replace_and_no_auth_header():
    with respx.mock() as m:
        link = m.get(f"{API}/upload-link/").respond(json=f"{BASE}/seafhttp/upload-api/abc?replace=1")
        up = m.post(f"{BASE}/seafhttp/upload-api/abc").respond(json=[{"name": "a.txt"}])
        async with _client() as c:
            await c.upload_bytes("/f", "a.txt", b"hello")
    assert link.calls.last.request.url.params["path"] == "/f"
    assert link.calls.last.request.url.params["replace"] == "1"
    req = up.calls.last.request
    assert req.url.params["ret-json"] == "1"
    assert req.url.params["replace"] == "1"
    assert "Authorization" not in req.headers
    assert b'name="parent_dir"\r\n\r\n/f' in req.content
    assert b'name="replace"\r\n\r\n1' in req.content
    assert b'filename="a.txt"' in req.content
    assert b"hello" in req.content


@pytest.mark.asyncio
async def test_upload_link_on_another_host_is_refused():
    with respx.mock(assert_all_called=False) as m:
        m.get(f"{API}/upload-link/").respond(json="https://evil.example/upload-api/x")
        evil = m.post("https://evil.example/upload-api/x").respond(json=[])
        async with _client() as c:
            with pytest.raises(SeafileError) as e:
                await c.upload_bytes("/f", "a.txt", b"x")
    assert e.value.code == "failed"
    assert evil.call_count == 0


@pytest.mark.asyncio
async def test_redirect_is_not_followed():
    with respx.mock() as m:
        m.get(f"{API}/repo-info/").respond(302, headers={"Location": "https://evil.example/"})
        async with _client() as c:
            with pytest.raises(SeafileError) as e:
                await c.library_info()
    assert e.value.code == "failed"


@pytest.mark.parametrize(
    ("call", "status", "code"),
    [
        ("info", 401, "unauthorized"),
        ("info", 403, "unauthorized"),
        ("dir", 403, "unauthorized"),
        ("mkdir", 403, "read_only"),
        ("link", 403, "read_only"),
        ("info", 404, "not_found"),
        ("link", 443, "quota_exceeded"),
        ("upload", 413, "too_large"),
        # Seafile's file server refuses a file over max_upload_size with 442 (#364).
        ("upload", 442, "too_large"),
        # The upload link's own access token authorizes the POST, not the library
        # token: its refusal (an expired link) must not read as a revoked token.
        ("upload", 403, "failed"),
        ("upload", 401, "failed"),
        ("info", 500, "unreachable"),
        ("info", 503, "unreachable"),
        ("info", 400, "failed"),
        ("info", 301, "failed"),
        ("info", httpx.ConnectTimeout("t"), "unreachable"),
        ("info", httpx.ConnectError("c"), "unreachable"),
    ],
)
@pytest.mark.asyncio
async def test_error_mapping(call, status, code):
    def resp(route):
        if isinstance(status, Exception):
            route.mock(side_effect=status)
        else:
            route.respond(status)

    with respx.mock() as m:
        async with _client() as c:
            with pytest.raises(SeafileError) as e:
                if call == "info":
                    resp(m.get(f"{API}/repo-info/"))
                    await c.library_info()
                elif call == "dir":
                    m.get(f"{API}/repo-info/").respond(json={"repo_id": "r1", "repo_name": "A"})
                    resp(m.get(f"{API}/dir/", params={"path": "/"}))
                    await c.library_info()
                elif call == "mkdir":
                    m.get(f"{API}/dir/", params={"path": "/"}).respond(json=_listing())
                    resp(m.post(f"{API}/dir/"))
                    await c.ensure_folder("/a")
                elif call == "link":
                    resp(m.get(f"{API}/upload-link/"))
                    await c.upload_bytes("/f", "a.txt", b"x")
                else:
                    m.get(f"{API}/upload-link/").respond(json=f"{BASE}/up/abc")
                    resp(m.post(f"{BASE}/up/abc"))
                    await c.upload_bytes("/f", "a.txt", b"x")
    assert e.value.code == code
    assert TOKEN not in str(e.value)


@pytest.mark.asyncio
async def test_upload_file_streams_from_disk(tmp_path):
    p = tmp_path / "rec.bin"
    p.write_bytes(b"\x01\x02\x03")
    with respx.mock() as m:
        m.get(f"{API}/upload-link/").respond(json=f"{BASE}/up/abc")
        up = m.post(f"{BASE}/up/abc").respond(json=[])
        async with _client() as c:
            await c.upload_file("/f", "rec.bin", str(p))
    assert b'filename="rec.bin"' in up.calls.last.request.content
    assert b"\x01\x02\x03" in up.calls.last.request.content


@pytest.mark.asyncio
@pytest.mark.parametrize("token", ["tok\u200bsecret", "tök-secret"])
async def test_a_token_that_cannot_be_sent_fails_without_showing_it(token):
    with respx.mock(assert_all_called=False) as m:
        m.get(f"{API}/repo-info/").respond(json={"repo_id": "r1", "repo_name": "Audio"})
        async with SeafileClient(BASE, token) as c:
            with pytest.raises(SeafileError) as caught:
                await c.library_info()
    assert caught.value.code == "failed"
    assert "secret" not in str(caught.value)
    assert caught.value.__cause__ is None
