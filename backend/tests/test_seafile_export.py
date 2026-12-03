import asyncio
import json
import logging
import sqlite3
from contextlib import asynccontextmanager
from email.parser import BytesParser
from email.policy import default as default_policy
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import pytest_asyncio
import respx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from prometheus_client import REGISTRY

import app.main as main_module
import app.routers.transcription as transcription_module
from app import database
from app.database import get_db
from app.main import app
from app.models import TranscriptionResult, TranscriptionStatus, Utterance
from app.models import TranscriptionSettings as TranscriptionSettingsModel
from app.routers import seafile as seafile_router
from app.services import seafile_export, seafile_store
from app.services.seafile_export import (
    MAX_FILES,
    MAX_NAME_BYTES,
    TextFile,
    check_manual_files,
    mark_interrupted_saves,
    safe_name,
    schedule_auto_save,
    transcription_folder,
)

BASE = "https://seafile.test"
API = f"{BASE}/api/v2.1/via-repo-token"
UPLOAD = f"{BASE}/seafhttp/upload-api/up-1"
TOKEN = "lib-token-secret-xyz"
ALICE = {"X-Auth-Request-User": "alice", "X-Auth-Request-Email": "alice@example.com"}
BOB = {"X-Auth-Request-User": "bob", "X-Auth-Request-Email": "bob@example.com"}
FOLDER = "/transkribierBAR/2026-12-03 Title"
UTTERANCES = [
    {"start": 0, "end": 1500, "text": "Hello", "speaker": "SPEAKER_00"},
    {"start": 1500, "end": 3000, "text": "Hi", "speaker": "SPEAKER_01"},
]


@pytest.fixture(autouse=True)
def seafile_on(monkeypatch):
    for mod in (seafile_router, seafile_store, seafile_export):
        monkeypatch.setattr(mod.settings, "ENABLE_SEAFILE", True)
        monkeypatch.setattr(mod.settings, "SEAFILE_URL", BASE)
    monkeypatch.setattr(seafile_store.settings, "SEAFILE_TOKEN_KEY", Fernet.generate_key().decode())


@pytest.fixture(autouse=True)
def fresh_locks(monkeypatch):
    """A module-level asyncio lock binds to the first loop that waits on it; every test has its own loop."""
    monkeypatch.setattr(seafile_export, "_start_lock", asyncio.Lock())
    monkeypatch.setattr(seafile_export, "_save_slots", asyncio.Semaphore(2))
    monkeypatch.setattr(seafile_export, "_folder_lock", asyncio.Lock())


@pytest_asyncio.fixture(autouse=True)
async def users():
    async with get_db() as db:
        for uid in ("alice", "bob"):
            await db.execute("INSERT INTO users (id, email) VALUES (?, ?)", (uid, f"{uid}@example.com"))
        await db.commit()


@pytest.fixture
def recording(tmp_path):
    path = tmp_path / "upload-talk.mp3"
    path.write_bytes(b"ID3-recording")
    return str(path)


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _seed(
    txn_id="t1", *, user_id="alice", title="Title", filename="talk.mp3", file_path=None, status="completed"
):
    async with get_db() as db:
        await db.execute(
            "INSERT INTO files (id, user_id, original_filename, file_path, media_type, file_size, expires_at) "
            "VALUES (?, ?, ?, ?, 'mp3', 1, '2999-01-01 00:00:00')",
            (f"file-{txn_id}", user_id, filename, file_path),
        )
        await db.execute(
            "INSERT INTO transcriptions (id, user_id, file_id, asr_backend, status, language, result_json, title, "
            "created_at, completed_at) VALUES (?, ?, ?, 'murmurai', ?, 'en', ?, ?, '2026-12-03 10:11:12', ?)",
            (
                txn_id,
                user_id,
                f"file-{txn_id}",
                status,
                json.dumps(UTTERANCES) if status == "completed" else None,
                title,
                "2026-12-03T10:20:00+00:00" if status == "completed" else None,
            ),
        )
        await db.execute(
            "INSERT INTO speaker_mappings (transcription_id, original_label, custom_name) "
            "VALUES (?, 'SPEAKER_00', 'Ada')",
            (txn_id,),
        )
        await db.commit()


async def _connect(user_id="alice", *, formats=("txt", "srt"), include_audio=True, auto_save=True):
    async with get_db() as db:
        await seafile_store.save_connection(
            db,
            user_id,
            token=TOKEN,
            repo_id="r1",
            repo_name="Audio",
            folder="/transkribierBAR",
            formats=formats,
            include_audio=include_audio,
            auto_save=auto_save,
        )


async def _export(txn_id="t1"):
    async with get_db() as db:
        cursor = await db.execute("SELECT * FROM seafile_exports WHERE transcription_id = ?", (txn_id,))
        return await cursor.fetchone()


async def _connection_error(user_id="alice"):
    async with get_db() as db:
        cursor = await db.execute("SELECT error_code FROM seafile_connections WHERE user_id = ?", (user_id,))
        return (await cursor.fetchone())["error_code"]


async def _drain():
    """Wait for every scheduled auto-save and every running save."""
    while seafile_export._scheduled or seafile_export._running_saves:
        await asyncio.gather(*seafile_export._scheduled, *seafile_export._running_saves.values())
        await asyncio.sleep(0)


def _saves(trigger, result):
    return REGISTRY.get_sample_value("transcription_seafile_saves_total", {"trigger": trigger, "result": result}) or 0.0


def _multipart(request: httpx.Request) -> tuple[str, str, bytes]:
    raw = b"Content-Type: " + request.headers["content-type"].encode() + b"\r\n\r\n" + request.content
    fields = {}
    for part in BytesParser(policy=default_policy).parsebytes(raw).iter_parts():
        fields[part.get_param("name", header="content-disposition")] = (
            part.get_filename(),
            part.get_payload(decode=True),
        )
    return fields["parent_dir"][1].decode(), fields["file"][0], fields["file"][1]


class FakeSeafile:
    """One library behind the via-repo-token API, renaming on mkdir of an existing name like Seahub."""

    def __init__(self):
        self.dirs = {"/", "/transkribierBAR"}
        self.files: dict[str, bytes] = {}
        self.uploads: list[str] = []
        self.gate: asyncio.Event | None = None

    def install(self, m):
        m.get(f"{API}/dir/").mock(side_effect=self._list)
        m.post(f"{API}/dir/").mock(side_effect=self._mkdir)
        m.get(f"{API}/upload-link/").mock(side_effect=self._link)
        m.post(UPLOAD).mock(side_effect=self._upload)
        return self

    def _children(self, path):
        prefix = path.rstrip("/") + "/"
        return {
            p[len(prefix) :]
            for p in (*self.dirs, *self.files)
            if p != path and p.startswith(prefix) and "/" not in p[len(prefix) :]
        }

    async def _list(self, request):
        assert request.headers["authorization"] == f"Token {TOKEN}"
        path = request.url.params["path"]
        if path not in self.dirs:
            response = httpx.Response(404, json={"error_msg": "Folder not found."})
        else:
            names = sorted(self._children(path))
            response = httpx.Response(200, json={"user_perm": "rw", "dirent_list": [{"name": n} for n in names]})
        # The listing shows the library when the request came; the gate only holds back the answer.
        if self.gate is not None:
            await self.gate.wait()
        return response

    async def _mkdir(self, request):
        path = request.url.params["path"]
        if (path.rsplit("/", 1)[0] or "/") not in self.dirs:
            return httpx.Response(404)
        if path in self.dirs:
            path += " (1)"
        self.dirs.add(path)
        return httpx.Response(201, json={})

    async def _link(self, request):
        return httpx.Response(200, json=f"{UPLOAD}?replace=1")

    async def _upload(self, request):
        assert "authorization" not in request.headers
        parent, name, data = _multipart(request)
        path = f"{parent.rstrip('/')}/{name}"
        self.files[path] = data
        self.uploads.append(path)
        return httpx.Response(200, json=[{"name": name}])


# --- names -----------------------------------------------------------------


def test_safe_name_replaces_slashes_and_control_characters():
    assert safe_name('a/b\\c:d*e?f"g<h>i|j') == "a_b_c_d_e_f_g_h_i_j"
    assert safe_name("line\nbreak\x00\x7f\x9f") == "line_break___"
    assert safe_name("many   spaces  here") == "many spaces here"


def test_safe_name_drops_emoji_and_dots():
    assert safe_name("🎙 Interview 🎉 ...") == "Interview"
    assert safe_name("..hidden..") == "hidden"
    assert safe_name("a..b.txt") == "a..b.txt"


def _fits(name: str) -> bool:
    return len(name.encode()) <= MAX_NAME_BYTES


def test_safe_name_cuts_long_names():
    assert MAX_NAME_BYTES == 200  # Seafile refuses names over 255 bytes
    assert safe_name("x" * 300) == "x" * 200
    assert safe_name("y" * 199 + " z") == "y" * 199
    assert safe_name("short.mp3", keep_extension=True) == "short.mp3"


@pytest.mark.parametrize("extension", [".md", ".refined.json", ".mp3"])
def test_safe_name_keeps_the_extension_and_the_end_of_a_long_file_name(extension):
    stem = "Interview " + "x" * 290
    name = safe_name(stem + extension, keep_extension=True)
    assert _fits(name)
    assert name.startswith("Interview xxx")
    assert name.endswith("xxx" + extension)
    assert "…" in name


def test_safe_name_counts_bytes_not_characters():
    for title in ("會議記錄" * 75, "Встреча " * 40, "ü" * 300):
        assert _fits(safe_name(title))
        name = safe_name(title + ".txt", keep_extension=True)
        assert _fits(name)
        assert name.endswith(".txt")
        name.encode()  # a cut never splits a character
    folder = transcription_folder("/b", "2026-12-03 10:11:12", "會議" * 150, "t.mp3")
    assert len(folder.rsplit("/", 1)[1].encode()) < 255


def test_shortened_names_of_one_save_stay_apart():
    """The browser's names share the file name and differ at its end: shortening must not merge them."""
    base = "Lecture recording " + "z" * 282
    names = [
        f"{base}.txt",
        f"{base}.refined.txt",
        f"{base}.de.txt",
        f"{base}_analysis_summary.md",
        f"{base}_analysis_summary_2.md",
        f"{base}_analysis_protocol.md",
    ]
    checked = [f.name for f in check_manual_files([TextFile(n, "x") for n in names])]
    assert len(set(checked)) == len(names)
    assert all(_fits(n) for n in checked)
    for name, kept in zip(names, checked, strict=True):
        assert kept.startswith("Lecture recording zzz")
        assert kept.endswith(name[-30:])


def test_names_that_become_the_same_are_refused():
    with pytest.raises(ValueError, match="seafile_invalid_file"):
        check_manual_files([TextFile("a/b.txt", "1"), TextFile("a_b.txt", "2")])
    long = "a" * 170 + "{}" + "b" * 100 + ".txt"  # they differ only where the cut takes characters out
    with pytest.raises(ValueError, match="seafile_invalid_file"):
        check_manual_files([TextFile(long.format("1"), "1"), TextFile(long.format("2"), "2")])


def test_safe_name_falls_back():
    for name in ("..", "///", "🎙", "", "  . "):
        assert safe_name(name) == "transcription"
    assert safe_name("..", fallback="recording") == "recording"


def test_transcription_folder_uses_title_then_file_stem():
    created = "2026-12-03 10:11:12"
    assert (
        transcription_folder("/base", created, "Weekly: sync/plan", "talk.mp3") == "/base/2026-12-03 Weekly_ sync_plan"
    )
    assert transcription_folder("/base", created, None, "talk.mp3") == "/base/2026-12-03 talk"
    assert transcription_folder("/base", created, "", "my.talk.final.m4a") == "/base/2026-12-03 my.talk.final"
    assert transcription_folder("/base", created, "🎙", "talk.mp3") == "/base/2026-12-03 transcription"


def test_check_manual_files_sanitizes_names():
    files = check_manual_files([TextFile("a/b.TXT", "x"), TextFile("talk_analysis_summary.md", "# S")])
    assert [f.name for f in files] == ["a_b.TXT", "talk_analysis_summary.md"]
    # A file name with nothing left before its extension gets the name the automatic copy uses.
    assert [f.name for f in check_manual_files([TextFile("🎙.txt", "")])] == ["transcription.txt"]


@pytest.mark.parametrize(
    ("files", "code"),
    [
        ([TextFile("x.exe", "")], "seafile_invalid_file"),
        ([TextFile("noextension", "")], "seafile_invalid_file"),
        ([TextFile("🎙", "")], "seafile_invalid_file"),
        # Lone surrogates: JS strings can hold them, JSON.stringify escapes them and pydantic accepts them.
        ([TextFile("talk\ud800.txt", "")], "seafile_invalid_file"),
        ([TextFile("talk.txt", "split emoji \ud83c")], "seafile_invalid_file"),
        ([TextFile(f"f{i}.txt", "") for i in range(MAX_FILES + 1)], "seafile_too_large"),
        (
            [TextFile("a.txt", "x" * (11 * 1024 * 1024)), TextFile("b.txt", "x" * (10 * 1024 * 1024))],
            "seafile_too_large",
        ),
    ],
)
def test_check_manual_files_refuses(files, code):
    with pytest.raises(ValueError, match=code):
        check_manual_files(files)


# --- automatic save --------------------------------------------------------


@pytest.mark.asyncio
async def test_auto_save_uploads_formats_and_recording(recording):
    await _seed(file_path=recording)
    await _connect()
    async with get_db() as db:
        blob = (await seafile_store.get_connection(db, "alice")).token_encrypted
        await seafile_store.set_connection_error(db, "alice", "seafile_unauthorized", token_encrypted=blob)
    before = _saves("auto", "ok")
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        schedule_auto_save("t1")
        await _drain()

    assert fake.uploads == [f"{FOLDER}/talk.txt", f"{FOLDER}/talk.srt", f"{FOLDER}/talk.mp3"]
    assert fake.files[f"{FOLDER}/talk.txt"].decode() == "[Ada]: Hello\n[SPEAKER_01]: Hi"
    assert fake.files[f"{FOLDER}/talk.srt"].decode().startswith("1\n00:00:00,000 --> 00:00:01,500\n[Ada]: Hello\n")
    assert fake.files[f"{FOLDER}/talk.mp3"] == b"ID3-recording"
    row = await _export()
    assert row["status"] == "saved"
    assert row["trigger"] == "auto"
    assert row["folder"] == FOLDER
    assert row["saved_at"] is not None
    assert row["error_code"] is None
    assert await _connection_error() is None
    assert _saves("auto", "ok") == before + 1


@pytest.mark.asyncio
async def test_auto_save_json_and_vtt_match_the_exports(recording):
    await _seed(file_path=recording)
    await _connect(formats=("vtt", "json"), include_audio=False)
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        schedule_auto_save("t1")
        await _drain()
        async with _client() as c:
            exported = {
                fmt: (await c.get(f"/api/transcription/t1/export/{fmt}", headers=ALICE)).content
                for fmt in ("vtt", "json")
            }

    assert fake.uploads == [f"{FOLDER}/talk.vtt", f"{FOLDER}/talk.json"]
    assert fake.files[f"{FOLDER}/talk.vtt"] == exported["vtt"]
    assert fake.files[f"{FOLDER}/talk.json"] == exported["json"]
    assert json.loads(exported["json"])[0]["speaker"] == "Ada"


@pytest.mark.asyncio
async def test_auto_save_skips_without_connection_or_when_off(monkeypatch):
    await _seed("t-none")
    await _seed("t-off", user_id="bob")
    await _connect("bob", auto_save=False)
    with respx.mock(assert_all_called=False) as m:
        fake = FakeSeafile().install(m)
        schedule_auto_save("t-none")
        schedule_auto_save("t-off")
        schedule_auto_save("t-missing")
        await _drain()

        monkeypatch.setattr(seafile_store.settings, "SEAFILE_TOKEN_KEY", Fernet.generate_key().decode())
        async with get_db() as db:
            await seafile_store.update_options(
                db, "bob", folder="/transkribierBAR", formats=("txt",), include_audio=True, auto_save=True
            )
        schedule_auto_save("t-off")  # the token can no longer be decrypted
        await _drain()

        monkeypatch.setattr(seafile_export.settings, "ENABLE_SEAFILE", False)
        await _connect("bob")
        schedule_auto_save("t-off")
        assert not seafile_export._scheduled
        await _drain()

    assert fake.uploads == []
    assert await _export("t-none") is None
    assert await _export("t-off") is None


@pytest.mark.asyncio
async def test_auto_save_failure_leaves_transcription_completed(recording):
    async with get_db() as db:
        await db.execute(
            "INSERT INTO files (id, user_id, original_filename, file_path, media_type, file_size, expires_at) "
            "VALUES ('file-run', 'alice', 'talk.mp3', ?, 'mp3', 1, '2999-01-01 00:00:00')",
            (recording,),
        )
        await db.execute(
            "INSERT INTO transcriptions (id, user_id, file_id, status, created_at) "
            "VALUES ('t-run', 'alice', 'file-run', 'pending', '2026-12-03 10:11:12')"
        )
        await db.commit()
    await _connect()
    backend = AsyncMock()
    backend.submit.return_value = "asr-job-1"
    backend.get_status.return_value = TranscriptionStatus(id="asr-job-1", status="completed")
    backend.get_result.return_value = TranscriptionResult(
        id="asr-job-1",
        status="completed",
        utterances=[Utterance(start=0, end=1000, text="Hello", speaker="SPEAKER_00")],
        text="Hello",
        language="en",
    )
    provider = MagicMock()
    provider.generate_title = AsyncMock(return_value="Title")
    gate = asyncio.Event()

    async def _down(request):
        await gate.wait()
        return httpx.Response(500, text="Internal Server Error")

    async def _duration(_path):
        return 10.0

    before = _saves("auto", "failed")
    req = TranscriptionSettingsModel(file_id="file-run", language="en", model="base")
    with (
        respx.mock() as m,
        patch("app.routers.transcription.get_asr_backend", return_value=backend),
        patch("app.routers.transcription.get_media_duration", _duration),
        patch("app.services.llm.get_llm_provider", return_value=provider),
    ):
        m.get(f"{API}/dir/").mock(side_effect=_down)
        # Seafile hangs: the transcription must finish anyway, without waiting for it.
        await asyncio.wait_for(
            transcription_module._run_transcription("t-run", recording, req, submitted_at=0.0), timeout=5
        )
        async with get_db() as db:
            cursor = await db.execute("SELECT * FROM transcriptions WHERE id = 't-run'")
            done = dict(await cursor.fetchone())
        assert done["status"] == "completed"
        assert done["title"] == "Title"
        gate.set()
        await _drain()

    row = await _export("t-run")
    assert row["status"] == "failed"
    assert row["error_code"] == "seafile_unreachable"
    async with get_db() as db:
        cursor = await db.execute("SELECT * FROM transcriptions WHERE id = 't-run'")
        assert dict(await cursor.fetchone()) == done
    assert _saves("auto", "failed") == before + 1


@pytest.mark.asyncio
async def test_unauthorized_save_marks_connection():
    await _seed()
    await _connect()
    with respx.mock() as m:
        m.get(f"{API}/dir/").respond(401, json={"detail": "Invalid token"})
        schedule_auto_save("t1")
        await _drain()
    row = await _export()
    assert row["status"] == "failed"
    assert row["error_code"] == "seafile_unauthorized"
    assert await _connection_error() == "seafile_unauthorized"


async def _replace_token(new_token="lib-token-new"):
    """The user pastes another token while a save with the old one runs."""
    async with get_db() as db:
        await seafile_store.save_connection(
            db,
            "alice",
            token=new_token,
            repo_id="r1",
            repo_name="Audio",
            folder="/transkribierBAR",
            formats=("txt", "srt"),
            include_audio=True,
            auto_save=True,
        )
        return (await seafile_store.get_connection(db, "alice")).token_encrypted


@pytest.mark.asyncio
async def test_unauthorized_save_does_not_mark_a_token_replaced_meanwhile():
    await _seed()
    await _connect()
    gate = asyncio.Event()

    async def _revoked(request):
        await gate.wait()
        return httpx.Response(401, json={"detail": "Invalid token"})

    with respx.mock() as m:
        m.get(f"{API}/dir/").mock(side_effect=_revoked)
        assert await seafile_export.start_save("t1", "alice", "manual", [])
        await asyncio.sleep(0.05)
        await _replace_token()
        gate.set()
        await _drain()
    assert (await _export())["error_code"] == "seafile_unauthorized"
    assert await _connection_error() is None


@pytest.mark.asyncio
async def test_successful_save_does_not_clear_the_error_of_a_token_replaced_meanwhile():
    await _seed()
    await _connect()
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        fake.gate = asyncio.Event()
        assert await seafile_export.start_save("t1", "alice", "manual", [TextFile("talk.txt", "x")])
        await asyncio.sleep(0.05)
        blob = await _replace_token()
        async with get_db() as db:
            # Another save found the new token revoked.
            await seafile_store.set_connection_error(db, "alice", "seafile_unauthorized", token_encrypted=blob)
        fake.gate.set()
        await _drain()
    assert (await _export())["status"] == "saved"
    assert await _connection_error() == "seafile_unauthorized"


@pytest.mark.asyncio
async def test_refused_upload_does_not_mark_connection():
    """The upload link carries its own access token; its refusal says nothing about the library token."""
    await _seed()
    await _connect()
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        m.post(UPLOAD).respond(403, text="Access denied")
        schedule_auto_save("t1")
        await _drain()
    assert fake.files == {}
    row = await _export()
    assert row["status"] == "failed"
    assert row["error_code"] == "seafile_failed"
    assert await _connection_error() is None


@pytest.mark.asyncio
async def test_undecryptable_token_fails_the_save_as_unauthorized(monkeypatch):
    await _seed()
    await _connect()
    monkeypatch.setattr(seafile_store.settings, "SEAFILE_TOKEN_KEY", Fernet.generate_key().decode())
    with respx.mock(assert_all_called=False) as m:
        fake = FakeSeafile().install(m)
        async with _client() as c:
            r = await c.post("/api/seafile/transcriptions/t1/save", json={}, headers=ALICE)
            await _drain()
    assert r.status_code == 202
    assert fake.uploads == []
    assert (await _export())["error_code"] == "seafile_unauthorized"
    assert await _connection_error() == "seafile_unauthorized"


@pytest.mark.asyncio
async def test_save_of_a_deleted_transcription_sends_nothing():
    await _connect()
    before = (_saves("manual", "ok"), _saves("manual", "failed"))
    with respx.mock(assert_all_called=False) as m:
        fake = FakeSeafile().install(m)
        await seafile_export._run_save("gone", "alice", "manual", [])
    assert fake.uploads == []
    assert (_saves("manual", "ok"), _saves("manual", "failed")) == before


@pytest.mark.asyncio
async def test_auto_save_that_cannot_start_is_logged(monkeypatch, caplog):
    await _seed()
    await _connect()
    monkeypatch.setattr(seafile_export, "start_save", AsyncMock(side_effect=sqlite3.OperationalError("locked")))
    schedule_auto_save("t1")
    await _drain()
    assert "Seafile auto-save of t1 did not start: OperationalError" in caplog.text


@pytest.mark.asyncio
async def test_save_without_connection_fails_not_connected():
    await _seed()
    assert await seafile_export.start_save("t1", "alice", "manual", [])
    await _drain()
    row = await _export()
    assert row["status"] == "failed"
    assert row["error_code"] == "seafile_not_connected"


@pytest.mark.asyncio
async def test_failed_save_logs_no_token(caplog):
    caplog.set_level(logging.DEBUG)
    await _seed()
    await _connect()
    with respx.mock() as m:
        m.get(f"{API}/dir/").respond(500, text=f"Server error; Authorization: Token {TOKEN}")
        schedule_auto_save("t1")
        await _drain()
    assert (await _export())["error_code"] == "seafile_unreachable"

    async def _boom(request):
        raise RuntimeError(f"unexpected failure for {request.headers['authorization']}")

    with respx.mock() as m:
        m.get(f"{API}/dir/").mock(side_effect=_boom)
        assert await seafile_export.start_save("t1", "alice", "manual", [])
        await _drain()
    assert (await _export())["error_code"] == "seafile_failed"

    assert "t1" in caplog.text
    assert TOKEN not in caplog.text


# --- folder names ----------------------------------------------------------


@pytest.mark.asyncio
async def test_same_date_and_title_get_separate_folders():
    for txn_id in ("t-a", "t-b", "t-c"):
        await _seed(txn_id)
    await _connect(include_audio=False)
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        for txn_id in ("t-a", "t-b", "t-c"):
            schedule_auto_save(txn_id)
            await _drain()
        assert await seafile_export.start_save("t-a", "alice", "manual", [TextFile("again.txt", "x")])
        await _drain()
    folders = [(await _export(t))["folder"] for t in ("t-a", "t-b", "t-c")]
    # Seahub's own rename uses " (1)": ours starts at " (2)", so the two never mix.
    assert folders == [FOLDER, f"{FOLDER} (2)", f"{FOLDER} (3)"]
    assert set(fake.files) == {
        f"{FOLDER}/talk.txt",
        f"{FOLDER}/talk.srt",
        f"{FOLDER}/again.txt",
        f"{FOLDER} (2)/talk.txt",
        f"{FOLDER} (2)/talk.srt",
        f"{FOLDER} (3)/talk.txt",
        f"{FOLDER} (3)/talk.srt",
    }


@pytest.mark.asyncio
async def test_concurrent_first_saves_never_share_a_folder():
    for txn_id in ("t-a", "t-b", "t-c", "t-d"):
        await _seed(txn_id)
    await _connect(include_audio=False)
    with respx.mock(assert_all_called=False) as m:
        FakeSeafile().install(m)
        started = await asyncio.gather(
            *(seafile_export.start_save(t, "alice", "manual", []) for t in ("t-a", "t-b", "t-c", "t-d"))
        )
        await _drain()
    assert all(started)
    folders = sorted([(await _export(t))["folder"] for t in ("t-a", "t-b", "t-c", "t-d")])
    assert folders == [FOLDER, f"{FOLDER} (2)", f"{FOLDER} (3)", f"{FOLDER} (4)"]


@pytest.mark.asyncio
async def test_folder_names_are_unique_per_user_in_the_database():
    await _seed("t-a")
    await _seed("t-b")
    await _seed("t-bob", user_id="bob")
    async with get_db() as db:
        await db.execute(
            "INSERT INTO seafile_exports (transcription_id, user_id, folder, status, trigger) "
            "VALUES ('t-a', 'alice', '/x', 'saved', 'auto'), ('t-bob', 'bob', '/x', 'saved', 'auto')"
        )
        with pytest.raises(sqlite3.IntegrityError):
            await db.execute(
                "INSERT INTO seafile_exports (transcription_id, user_id, folder, status, trigger) "
                "VALUES ('t-b', 'alice', '/x', 'saved', 'auto')"
            )


@pytest.mark.asyncio
async def test_concurrent_saves_create_a_missing_folder_once():
    """Two saves that both find the base folder missing must not both mkdir it: Seahub would add "(1)"."""
    await _seed("t-a", title="A")
    await _seed("t-b", title="B")
    await _connect(include_audio=False)
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        fake.dirs = {"/"}  # the user deleted the base folder in Seafile
        fake.gate = asyncio.Event()
        for txn_id in ("t-a", "t-b"):
            assert await seafile_export.start_save(txn_id, "alice", "manual", [TextFile("talk.txt", txn_id)])
        await asyncio.sleep(0.1)  # both saves are at their first listing now, or waiting to list
        fake.gate.set()
        await _drain()
    assert fake.dirs == {"/", "/transkribierBAR", "/transkribierBAR/2026-12-03 A", "/transkribierBAR/2026-12-03 B"}
    assert fake.files == {
        "/transkribierBAR/2026-12-03 A/talk.txt": b"t-a",
        "/transkribierBAR/2026-12-03 B/talk.txt": b"t-b",
    }


@pytest.mark.asyncio
async def test_resave_after_reconnecting_reuses_its_own_folder():
    await _seed("t-a")
    await _connect(include_audio=False)
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        schedule_auto_save("t-a")
        await _drain()
        async with get_db() as db:
            await seafile_store.delete_connection(db, "alice")
        await _connect(include_audio=False)
        assert await seafile_export.start_save("t-a", "alice", "manual", [TextFile("talk.txt", "edited")])
        await _drain()
    assert (await _export("t-a"))["folder"] == FOLDER
    assert fake.files[f"{FOLDER}/talk.txt"] == b"edited"
    assert not [d for d in fake.dirs if d.startswith(f"{FOLDER} (")]


# --- manual save and routes -------------------------------------------------


@pytest.mark.asyncio
async def test_manual_save_uploads_posted_files_into_the_same_folder(recording):
    await _seed(file_path=recording)
    await _connect()
    before = _saves("manual", "ok")
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        schedule_auto_save("t1")
        await _drain()
        async with get_db() as db:
            await db.execute("UPDATE transcriptions SET title = 'Renamed' WHERE id = 't1'")
            await db.commit()
        files = [
            {"name": "talk.txt", "content": "[Ada]: Hello, edited"},
            {"name": "talk_analysis_summary.md", "content": "# Summary"},
        ]
        async with _client() as c:
            r = await c.post("/api/seafile/transcriptions/t1/save", json={"files": files}, headers=ALICE)
            assert r.status_code == 202
            assert r.json()["status"] == "saving"
            await _drain()
            got = await c.get("/api/seafile/transcriptions/t1", headers=ALICE)

    assert fake.uploads[3:] == [f"{FOLDER}/talk.txt", f"{FOLDER}/talk_analysis_summary.md"]
    assert fake.uploads.count(f"{FOLDER}/talk.mp3") == 1
    assert fake.files[f"{FOLDER}/talk.txt"] == b"[Ada]: Hello, edited"
    assert not [d for d in fake.dirs if d.endswith(" (1)")]
    assert got.status_code == 200
    body = got.json()
    assert body["status"] == "saved"
    assert body["error_code"] is None
    assert body["saved_at"]
    assert body["folder_url"] == f"{BASE}/library/r1/Audio/transkribierBAR/2026-12-03%20Title"
    row = await _export()
    assert row["trigger"] == "manual"
    assert _saves("manual", "ok") == before + 1


@pytest.mark.asyncio
async def test_long_file_name_is_saved_shortened_with_its_extensions(tmp_path):
    original = "Lecture recording " + "w" * 282 + ".mp3"
    path = tmp_path / "upload.mp3"
    path.write_bytes(b"ID3-recording")
    await _seed(filename=original, file_path=str(path), title="Long")
    await _connect(formats=("txt",))
    base = original.removesuffix(".mp3")  # as the browser names the files
    files = [
        {"name": f"{base}.txt", "content": "edited"},
        {"name": f"{base}.refined.txt", "content": "refined"},
        {"name": f"{base}_analysis_summary.md", "content": "# Summary"},
    ]
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        schedule_auto_save("t1")
        await _drain()
        auto = list(fake.uploads)
        async with _client() as c:
            r = await c.post("/api/seafile/transcriptions/t1/save", json={"files": files}, headers=ALICE)
            await _drain()
    assert r.status_code == 202
    assert (await _export())["status"] == "saved"
    folder = "/transkribierBAR/2026-12-03 Long"
    names = [p.removeprefix(folder + "/") for p in fake.uploads]
    assert all(len(n.encode()) <= MAX_NAME_BYTES for n in names)
    assert [n.rsplit("w", 1)[1] for n in names] == [".txt", ".mp3", ".txt", ".refined.txt", "_analysis_summary.md"]
    # The automatic copy and the button write the transcript under the same name.
    assert auto[0] == fake.uploads[2]
    assert len(fake.files) == 4


@pytest.mark.asyncio
async def test_manual_save_uploads_recording_when_missing(recording):
    await _seed(file_path=recording)
    await _connect(include_audio=True)
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        async with _client() as c:
            r = await c.post("/api/seafile/transcriptions/t1/save", json={}, headers=ALICE)
            await _drain()
    assert r.status_code == 202
    assert fake.uploads == [f"{FOLDER}/talk.mp3"]


@pytest.mark.asyncio
async def test_manual_save_rejects_bad_files():
    await _seed()
    await _connect()
    big = "x" * (7 * 1024 * 1024)
    bodies = {
        "seafile_invalid_file": [{"name": "x.exe", "content": "MZ"}],
        "seafile_too_large": [{"name": f"{i}.txt", "content": big} for i in range(3)],
    }
    async with _client() as c:
        for code, files in bodies.items():
            r = await c.post("/api/seafile/transcriptions/t1/save", json={"files": files}, headers=ALICE)
            assert r.status_code == 422
            assert r.json()["code"] == code
        many = [{"name": f"{i}.txt", "content": ""} for i in range(51)]
        r = await c.post("/api/seafile/transcriptions/t1/save", json={"files": many}, headers=ALICE)
        assert r.status_code == 422
        assert r.json()["code"] == "seafile_too_large"
        got = await c.get("/api/seafile/transcriptions/t1", headers=ALICE)
    assert got.json() == {"status": "none", "saved_at": None, "error_code": None, "folder_url": None}
    assert not seafile_export._running_saves


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "file",
    [{"name": "talk\ud800.txt", "content": "Hello"}, {"name": "talk.txt", "content": "Hello \ud800"}],
)
async def test_manual_save_refuses_invalid_unicode(file):
    await _seed()
    await _connect()
    # Escaped as the browser's JSON.stringify sends a lone surrogate.
    body = json.dumps({"files": [file]})
    async with _client() as c:
        r = await c.post(
            "/api/seafile/transcriptions/t1/save",
            content=body,
            headers={**ALICE, "Content-Type": "application/json"},
        )
    assert r.status_code == 422
    assert r.json()["code"] == "seafile_invalid_file"
    assert await _export() is None


@pytest.mark.asyncio
async def test_manual_save_answers_any_other_refusal_as_invalid_file(monkeypatch):
    await _seed()
    await _connect()
    monkeypatch.setattr(seafile_router, "check_manual_files", MagicMock(side_effect=ValueError("something else")))
    async with _client() as c:
        r = await c.post("/api/seafile/transcriptions/t1/save", json={"files": []}, headers=ALICE)
    assert r.status_code == 422
    assert r.json()["code"] == "seafile_invalid_file"


@pytest.mark.asyncio
async def test_second_save_while_running_is_409():
    await _seed()
    await _connect()
    with respx.mock() as m:
        fake = FakeSeafile().install(m)
        fake.gate = asyncio.Event()
        async with _client() as c:
            files = [{"name": "talk.txt", "content": "Hello"}]
            first = await c.post("/api/seafile/transcriptions/t1/save", json={"files": files}, headers=ALICE)
            second = await c.post("/api/seafile/transcriptions/t1/save", json={}, headers=ALICE)
            during = await c.get("/api/seafile/transcriptions/t1", headers=ALICE)
            schedule_auto_save("t1")  # an automatic save meanwhile is skipped too
            await asyncio.gather(*seafile_export._scheduled)
            fake.gate.set()
            await _drain()
            after = await c.get("/api/seafile/transcriptions/t1", headers=ALICE)
    assert first.status_code == 202
    assert second.status_code == 409
    assert second.json()["code"] == "seafile_save_in_progress"
    assert during.json()["status"] == "saving"
    assert after.json()["status"] == "saved"
    assert (await _export())["trigger"] == "manual"


@pytest.mark.asyncio
async def test_save_route_needs_connection_and_completed_transcription():
    await _seed()
    await _seed("t-busy", status="processing")
    async with _client() as c:
        r = await c.post("/api/seafile/transcriptions/t1/save", json={}, headers=ALICE)
        assert r.status_code == 409
        assert r.json()["code"] == "seafile_not_connected"
        await _connect()
        r = await c.post("/api/seafile/transcriptions/t-busy/save", json={}, headers=ALICE)
        assert r.status_code == 404
        r = await c.post("/api/seafile/transcriptions/nope/save", json={}, headers=ALICE)
        assert r.status_code == 404
    assert await _export() is None


@pytest.mark.asyncio
async def test_export_routes_404_for_another_users_transcription():
    await _seed()
    await _connect()
    await _connect("bob")
    async with _client() as c:
        got = await c.get("/api/seafile/transcriptions/t1", headers=BOB)
        posted = await c.post("/api/seafile/transcriptions/t1/save", json={}, headers=BOB)
    assert got.status_code == 404
    assert posted.status_code == 404
    assert await _export() is None


@pytest.mark.asyncio
async def test_export_routes_404_when_disabled(monkeypatch):
    await _seed()
    monkeypatch.setattr(seafile_router.settings, "ENABLE_SEAFILE", False)
    async with _client() as c:
        assert (await c.get("/api/seafile/transcriptions/t1", headers=ALICE)).status_code == 404
        assert (await c.post("/api/seafile/transcriptions/t1/save", json={}, headers=ALICE)).status_code == 404


@pytest.mark.asyncio
async def test_a_saving_row_without_a_running_save_reads_as_interrupted():
    await _seed()
    async with get_db() as db:
        await db.execute(
            "INSERT INTO seafile_exports (transcription_id, user_id, folder, status, trigger) "
            "VALUES ('t1', 'alice', '/x', 'saving', 'manual')"
        )
        await db.commit()
    async with _client() as c:
        got = await c.get("/api/seafile/transcriptions/t1", headers=ALICE)
    assert got.json()["status"] == "failed"
    assert got.json()["error_code"] == "seafile_interrupted"


@pytest.mark.asyncio
async def test_a_starting_save_never_reads_as_interrupted(monkeypatch):
    """The id is registered before the row says "saving", so a status request in between sees it running."""
    await _seed()
    await _connect()
    real_get_db = seafile_export.get_db
    seen = []

    @asynccontextmanager
    async def _spy():
        async with real_get_db() as db:
            yield db
        # Whatever this connection wrote is committed; a status request may come right now.
        async with real_get_db() as other:
            seen.append(await seafile_export.get_export(other, "t1", "alice"))

    monkeypatch.setattr(seafile_export, "get_db", _spy)
    with respx.mock(assert_all_called=False) as m:
        fake = FakeSeafile().install(m)
        fake.gate = asyncio.Event()
        assert await seafile_export.start_save("t1", "alice", "manual", [])
        first = seen[0]
        fake.gate.set()
        await _drain()
    assert first["status"] == "saving"
    assert (await _export())["status"] == "saved"


@pytest.mark.asyncio
async def test_a_result_that_cannot_be_stored_is_logged_and_counted(monkeypatch, caplog):
    await _seed()
    await _connect()
    locked = sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(seafile_export, "_finish", AsyncMock(side_effect=locked))
    before = (_saves("manual", "ok"), _saves("manual", "failed"))
    with respx.mock(assert_all_called=False) as m:
        FakeSeafile().install(m)
        assert await seafile_export.start_save("t1", "alice", "manual", [])
        await _drain()  # raises if the task ended with an exception
    assert "Seafile save of t1 could not store its result: OperationalError" in caplog.text
    assert (_saves("manual", "ok"), _saves("manual", "failed")) == (before[0], before[1] + 1)
    async with _client() as c:
        got = await c.get("/api/seafile/transcriptions/t1", headers=ALICE)
    assert (got.json()["status"], got.json()["error_code"]) == ("failed", "seafile_interrupted")


@pytest.mark.asyncio
async def test_mark_interrupted_saves():
    await _seed("t-a")
    await _seed("t-b")
    async with get_db() as db:
        await db.execute(
            "INSERT INTO seafile_exports (transcription_id, user_id, folder, status, trigger) "
            "VALUES ('t-a', 'alice', '/x', 'saving', 'auto'), ('t-b', 'alice', '/y', 'saved', 'manual')"
        )
        await db.commit()
    assert await mark_interrupted_saves() == 1
    a, b = await _export("t-a"), await _export("t-b")
    assert (a["status"], a["error_code"], a["folder"]) == ("failed", "seafile_interrupted", "/x")
    assert (b["status"], b["error_code"]) == ("saved", None)


def test_startup_marks_interrupted_saves(tmp_path, monkeypatch):
    # lifespan initializes settings.db_path, so seed that database
    monkeypatch.setattr(main_module.settings, "DATABASE_PATH", str(tmp_path / "startup.db"))

    async def seed():
        await database.init_db(main_module.settings.db_path)
        async with get_db() as db:
            await db.execute("INSERT INTO users (id) VALUES ('alice')")
            await db.commit()
        await _seed()
        async with get_db() as db:
            await db.execute(
                "INSERT INTO seafile_exports (transcription_id, user_id, status, trigger) "
                "VALUES ('t1', 'alice', 'saving', 'auto')"
            )
            await db.commit()

    asyncio.run(seed())
    with patch("app.main.fail_interrupted_transcriptions", AsyncMock(return_value=[])), TestClient(app):
        pass
    row = asyncio.run(_export())
    assert (row["status"], row["error_code"]) == ("failed", "seafile_interrupted")


# --- the hook in _run_transcription ----------------------------------------


def _mock_asr():
    backend = AsyncMock()
    backend.submit.return_value = "asr-job-1"
    backend.get_status.return_value = TranscriptionStatus(id="asr-job-1", status="completed")
    backend.get_result.return_value = TranscriptionResult(
        id="asr-job-1",
        status="completed",
        utterances=[Utterance(start=0, end=1000, text="Hello", speaker=None)],
        text="Hello",
        language="en",
    )
    return backend


async def _run(txn_id, schedule):
    async with get_db() as db:
        await db.execute("INSERT INTO transcriptions (id, user_id, status) VALUES (?, 'alice', 'pending')", (txn_id,))
        await db.commit()
    provider = MagicMock()
    provider.generate_title = AsyncMock(return_value="Greetings")
    req = TranscriptionSettingsModel(file_id="file-1", language="en", model="base")
    with (
        patch("app.routers.transcription.get_asr_backend", return_value=_mock_asr()),
        patch("app.services.llm.get_llm_provider", return_value=provider),
        patch("app.routers.transcription.schedule_auto_save", schedule),
    ):
        await transcription_module._run_transcription(txn_id, "/nonexistent/audio.mp3", req, submitted_at=0.0)
    async with get_db() as db:
        cursor = await db.execute("SELECT status, title FROM transcriptions WHERE id = ?", (txn_id,))
        return await cursor.fetchone()


@pytest.mark.asyncio
async def test_run_transcription_schedules_auto_save_after_title():
    calls = []

    def _schedule(transcription_id):
        # Synchronous, like the real hook: read the stored title straight from the file.
        with sqlite3.connect(database._db_path) as conn:
            title = conn.execute("SELECT title FROM transcriptions WHERE id = ?", (transcription_id,)).fetchone()[0]
        calls.append((transcription_id, title))

    row = await _run("t-hook", _schedule)
    assert calls == [("t-hook", "Greetings")]
    assert (row["status"], row["title"]) == ("completed", "Greetings")


@pytest.mark.asyncio
async def test_auto_save_hook_errors_never_fail_the_transcription():
    row = await _run("t-hook-err", MagicMock(side_effect=RuntimeError("no loop")))
    assert (row["status"], row["title"]) == ("completed", "Greetings")


# --- metrics ---------------------------------------------------------------


@pytest.mark.parametrize("flag", [True, False])
def test_saves_seeded_only_when_enabled(monkeypatch, flag):
    from app import metrics

    monkeypatch.setattr(metrics.settings, "ENABLE_SEAFILE", flag)
    metrics.seafile_saves_total._metrics.clear()

    metrics.init_label_series()

    expected = {(t, r) for t in ("auto", "manual") for r in ("ok", "failed")}
    assert set(metrics.seafile_saves_total._metrics) == (expected if flag else set())
