"""Files stored before has_video existed get it at startup, from the file on disk."""

import asyncio
from unittest.mock import AsyncMock, patch

from starlette.testclient import TestClient

import app.main as main_module
from app.database import get_db, init_db
from app.main import app


def test_startup_fills_in_has_video_from_the_file_on_disk(tmp_path, monkeypatch):
    video = tmp_path / "talk.mp4"
    video.write_bytes(b"x")
    # The settings object startup reads: tests elsewhere reload app.config, after which
    # app.config.settings is a different object.
    settings = main_module.settings
    monkeypatch.setattr(settings, "DATABASE_PATH", str(tmp_path / "startup.db"))

    async def seed():
        await init_db(settings.db_path)
        async with get_db() as db:
            await db.execute("INSERT INTO users (id, email) VALUES ('u', 'u@x')")
            for file_id, path in [("f-video", str(video)), ("f-gone", str(tmp_path / "gone.mp4")), ("f-none", None)]:
                await db.execute(
                    "INSERT INTO files (id, user_id, original_filename, file_path, media_type, file_size, expires_at, "
                    "has_video) VALUES (?, 'u', 'a.mp4', ?, 'mp4', 1, '2999-01-01 00:00:00', NULL)",
                    (file_id, path),
                )
            await db.commit()

    async def has_video():
        async with get_db() as db:
            cursor = await db.execute("SELECT id, has_video FROM files ORDER BY id")
            return {row["id"]: row["has_video"] for row in await cursor.fetchall()}

    asyncio.run(seed())
    # ffprobe is not what this tests: only a file that exists is probed.
    probe = AsyncMock(return_value=True)
    with patch("app.main.has_video_stream", probe), TestClient(app) as client:
        assert client.get("/api/health").status_code == 200

    probe.assert_awaited_once_with(str(video))
    assert asyncio.run(has_video()) == {"f-gone": 0, "f-none": 0, "f-video": 1}
