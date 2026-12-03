import pytest
from cryptography.fernet import Fernet

from app.database import get_db
from app.services import seafile_store
from app.services.seafile_store import (
    decrypt_token,
    delete_connection,
    encrypt_token,
    get_connection,
    normalize_folder,
    save_connection,
    set_connection_error,
    update_options,
)


@pytest.fixture(autouse=True)
def fernet_key(monkeypatch):
    monkeypatch.setattr(seafile_store.settings, "SEAFILE_TOKEN_KEY", Fernet.generate_key().decode())


async def _seed_user(db, user_id="u1"):
    await db.execute("INSERT INTO users (id, email) VALUES (?, ?)", (user_id, f"{user_id}@example.com"))
    await db.commit()


async def _save(db, **overrides):
    args = {
        "token": "tok-123",
        "repo_id": "repo-1",
        "repo_name": "MyShare",
        "folder": "/transkribierBAR",
        "formats": ["txt", "srt"],
        "include_audio": False,
        "auto_save": True,
    }
    args.update(overrides)
    await save_connection(db, "u1", **args)


async def _seed_export(db):
    await db.execute("INSERT OR IGNORE INTO files (id, user_id) VALUES ('f1', 'u1')")
    await db.execute(
        "INSERT OR IGNORE INTO transcriptions (id, user_id, file_id, status) VALUES ('t1', 'u1', 'f1', 'completed')"
    )
    await db.execute(
        "INSERT OR REPLACE INTO seafile_exports (transcription_id, user_id, folder, status, trigger) "
        "VALUES ('t1', 'u1', '/transkribierBAR/x', 'saved', 'auto')"
    )
    await db.commit()


async def _export_count(db):
    cursor = await db.execute("SELECT COUNT(*) FROM seafile_exports")
    return (await cursor.fetchone())[0]


def test_token_round_trips_and_is_not_stored_in_clear():
    blob = encrypt_token("tok-123")
    assert decrypt_token(blob) == "tok-123"
    assert "tok-123" not in blob


def test_decrypt_with_another_key_returns_none(monkeypatch):
    blob = encrypt_token("tok-123")
    monkeypatch.setattr(seafile_store.settings, "SEAFILE_TOKEN_KEY", Fernet.generate_key().decode())
    assert decrypt_token(blob) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("transkribierBAR", "/transkribierBAR"),
        ("/a//b/", "/a/b"),
        ("  /Lectures 2026 ", "/Lectures 2026"),
    ],
)
def test_normalize_folder(raw, expected):
    assert normalize_folder(raw) == expected


@pytest.mark.parametrize("raw", ["", "/", "/a/../b", "/a/\x01", "/🎙", "/a/./b", "/a\\b", "/a/ /b"])
def test_normalize_folder_rejects(raw):
    with pytest.raises(ValueError, match="invalid folder"):
        normalize_folder(raw)


@pytest.mark.asyncio
async def test_save_get_delete_connection():
    async with get_db() as db:
        await _seed_user(db)
        assert await get_connection(db, "u1") is None
        await _save(db, formats=["txt", "vtt"], include_audio=True, auto_save=False)
        conn = await get_connection(db, "u1")
        assert conn is not None
        assert conn.token == "tok-123"
        assert conn.user_id == "u1"
        assert conn.repo_id == "repo-1"
        assert conn.repo_name == "MyShare"
        assert conn.folder == "/transkribierBAR"
        assert conn.formats == ("txt", "vtt")
        assert conn.include_audio is True
        assert conn.auto_save is False
        assert conn.error_code is None
        cursor = await db.execute("SELECT token_encrypted FROM seafile_connections")
        assert "tok-123" not in (await cursor.fetchone())[0]

        await set_connection_error(db, "u1", "token_invalid", token_encrypted=encrypt_token("tok-123"))
        assert (await get_connection(db, "u1")).error_code is None  # another encryption: another token
        await set_connection_error(db, "u1", "token_invalid", token_encrypted=conn.token_encrypted)
        assert (await get_connection(db, "u1")).error_code == "token_invalid"
        await _save(db)
        assert (await get_connection(db, "u1")).error_code is None

        assert await delete_connection(db, "u1") is True
        assert await delete_connection(db, "u1") is False


@pytest.mark.asyncio
async def test_connection_repr_leaves_out_the_token():
    async with get_db() as db:
        await _seed_user(db)
        await _save(db)
        conn = await get_connection(db, "u1")
    assert conn.token == "tok-123"
    assert "tok-123" not in repr(conn)


@pytest.mark.asyncio
async def test_undecryptable_token_gives_none(monkeypatch):
    async with get_db() as db:
        await _seed_user(db)
        await _save(db)
        monkeypatch.setattr(seafile_store.settings, "SEAFILE_TOKEN_KEY", Fernet.generate_key().decode())
        conn = await get_connection(db, "u1")
        assert conn is not None
        assert conn.token is None


@pytest.mark.asyncio
async def test_new_library_or_folder_clears_saved_export_folders():
    async with get_db() as db:
        await _seed_user(db)
        await _save(db)
        await _seed_export(db)

        await _save(db, token="other", formats=["json"])
        assert await _export_count(db) == 1

        await _save(db, repo_id="repo-2")
        assert await _export_count(db) == 0

        await _seed_export(db)
        await _save(db, repo_id="repo-2", folder="/elsewhere")
        assert await _export_count(db) == 0

        await _seed_export(db)
        assert await update_options(db, "u1", folder="/elsewhere", formats=["txt"], include_audio=False, auto_save=True)
        assert await _export_count(db) == 1
        assert await update_options(db, "u1", folder="/new", formats=["txt"], include_audio=False, auto_save=True)
        assert await _export_count(db) == 0
        assert (await get_connection(db, "u1")).folder == "/new"


@pytest.mark.asyncio
async def test_disconnecting_forgets_saved_export_folders():
    """Saved folders belong to the old library: after connecting another, none may show as saved there."""
    async with get_db() as db:
        await _seed_user(db)
        await _seed_user(db, "u2")
        await _save(db)
        await _seed_export(db)
        await db.execute("INSERT INTO files (id, user_id) VALUES ('f2', 'u2')")
        await db.execute(
            "INSERT INTO transcriptions (id, user_id, file_id, status) VALUES ('t2', 'u2', 'f2', 'completed')"
        )
        await db.execute(
            "INSERT INTO seafile_exports (transcription_id, user_id, folder, status, trigger) "
            "VALUES ('t2', 'u2', '/transkribierBAR/y', 'saved', 'manual')"
        )
        await db.commit()

        assert await delete_connection(db, "u1") is True

        cursor = await db.execute("SELECT transcription_id FROM seafile_exports")
        assert [row[0] for row in await cursor.fetchall()] == ["t2"]  # another user's save stays


@pytest.mark.asyncio
async def test_update_options_without_connection_returns_false():
    async with get_db() as db:
        await _seed_user(db)
        assert not await update_options(db, "u1", folder="/a", formats=["txt"], include_audio=False, auto_save=False)


@pytest.mark.asyncio
async def test_deleting_transcription_deletes_its_export_row():
    async with get_db() as db:
        await _seed_user(db)
        await _seed_export(db)
        assert await _export_count(db) == 1
        await db.execute("DELETE FROM transcriptions")
        await db.commit()
        assert await _export_count(db) == 0
