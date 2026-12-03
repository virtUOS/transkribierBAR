import pytest
from prometheus_client import REGISTRY

from app import main
from app.database import get_db
from app.metrics import gauge_set, seafile_connections


def _connections(auto_save: str) -> float | None:
    return REGISTRY.get_sample_value("transcription_seafile_connections", {"auto_save": auto_save})


async def _seed(rows: list[tuple[str, bool]]) -> None:
    async with get_db() as db:
        for user_id, auto_save in rows:
            await db.execute("INSERT INTO users (id, email) VALUES (?, ?)", (user_id, f"{user_id}@example.com"))
            await db.execute(
                "INSERT INTO seafile_connections "
                "(user_id, token_encrypted, repo_id, repo_name, folder, formats, include_audio, auto_save) "
                "VALUES (?, 'x', 'r', 'Lib', '/transkribierBAR', 'txt', 1, ?)",
                (user_id, int(auto_save)),
            )
        await db.commit()


@pytest.mark.asyncio
async def test_counts_connected_libraries_by_auto_save(monkeypatch):
    monkeypatch.setattr(main.settings, "ENABLE_SEAFILE", True)
    await _seed([("ada", True), ("bob", True), ("cy", False)])

    async with get_db() as db:
        await main.refresh_seafile_gauge(db)

    assert _connections("on") == 2
    assert _connections("off") == 1


@pytest.mark.asyncio
async def test_no_connections_reads_zero_for_both(monkeypatch):
    monkeypatch.setattr(main.settings, "ENABLE_SEAFILE", True)

    async with get_db() as db:
        await main.refresh_seafile_gauge(db)

    assert _connections("on") == 0
    assert _connections("off") == 0


@pytest.mark.asyncio
async def test_left_alone_while_seafile_is_off(monkeypatch):
    monkeypatch.setattr(main.settings, "ENABLE_SEAFILE", False)
    gauge_set(seafile_connections, 7, "on")
    await _seed([("ada", True)])

    async with get_db() as db:
        await main.refresh_seafile_gauge(db)

    assert _connections("on") == 7
