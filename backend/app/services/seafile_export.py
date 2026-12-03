"""Saving a transcription into the user's connected Seafile library.

A save runs in its own task, at most two at once and one per transcription at a
time, and never touches the transcription: its outcome lives in `seafile_exports`.
No database connection stays open while Seafile is called, since an upload can
take minutes. Log lines name the transcription id, never the token.
"""

import asyncio
import json
import logging
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import anyio

from app.config import settings
from app.database import get_db
from app.metrics import inc, seafile_saves_total
from app.models import Utterance
from app.router_helpers import load_speaker_mappings
from app.services.formats import generate_json, generate_srt, generate_txt, generate_vtt
from app.services.seafile_client import SeafileClient, SeafileError
from app.services.seafile_store import folder_url, get_connection, set_connection_error

logger = logging.getLogger(__name__)

MAX_FILES = 50
MAX_TEXT_BYTES = 20 * 1024 * 1024
ALLOWED_EXTENSIONS = frozenset({"txt", "srt", "vtt", "json", "md"})

_RENDERERS = {"txt": generate_txt, "srt": generate_srt, "vtt": generate_vtt, "json": generate_json}

_UNSAFE = re.compile(r'[/\\:*?"<>|\x00-\x1f\x7f-\x9f]')
_EMOJI = re.compile("[\U0001f300-\U0001fad6]")
_SPACES = re.compile(r"\s+")


def safe_name(name: str, fallback: str = "transcription", max_len: int = 150) -> str:
    """A file or folder name Seafile accepts, made from any title or filename.

    Dots at both ends go, so `..` cannot survive; a name left empty, or made only
    of replaced characters, becomes `fallback`.
    """
    cleaned = _EMOJI.sub("", _UNSAFE.sub("_", name))
    cleaned = _SPACES.sub(" ", cleaned).strip(" .")
    cleaned = cleaned[:max_len].strip(" .")
    return cleaned if cleaned.strip("_") else fallback


def _stem(filename: str) -> str:
    return os.path.splitext(filename)[0]


def transcription_folder(base: str, created_at: str, title: str | None, original_filename: str) -> str:
    """The library folder of one transcription: `<base>/<creation date> <title or file stem>`."""
    return f"{base}/{created_at[:10]} {safe_name(title or _stem(original_filename))}"


@dataclass(frozen=True)
class TextFile:
    name: str
    content: str


def check_manual_files(files: Sequence[TextFile]) -> list[TextFile]:
    """The posted files under safe names; ValueError(code) if one is not allowed or they are too much."""
    if len(files) > MAX_FILES:
        raise ValueError("seafile_too_large")
    checked = []
    total = 0
    for f in files:
        try:
            # A lone surrogate (a JS string split inside an emoji) has no UTF-8 form.
            f.name.encode()
            size = len(f.content.encode())
        except UnicodeEncodeError:
            raise ValueError("seafile_invalid_file") from None
        name = safe_name(f.name)
        _, dot, extension = name.rpartition(".")
        if not dot or extension.lower() not in ALLOWED_EXTENSIONS:
            raise ValueError("seafile_invalid_file")
        total += size
        if total > MAX_TEXT_BYTES:
            raise ValueError("seafile_too_large")
        checked.append(TextFile(name, f.content))
    return checked


# Running saves by transcription id, which allows one per transcription at a
# time; also the strong references asyncio asks callers to keep.
_running_saves: dict[str, asyncio.Task] = {}
# Automatic saves between schedule_auto_save and start_save (strong references).
_scheduled: set[asyncio.Task] = set()
# Makes start_save's check and start one step across its awaited row write.
_start_lock = asyncio.Lock()
_save_slots = asyncio.Semaphore(2)


async def start_save(
    transcription_id: str, user_id: str, trigger: Literal["auto", "manual"], files: list[TextFile] | None
) -> bool:
    """Mark the save as running and start it in its own task; False if one is running already.

    `files` are the manual save's checked files; None renders the connection's
    formats from the transcript (the automatic save).
    """
    async with _start_lock:
        if transcription_id in _running_saves:
            return False
        async with get_db() as db:
            await db.execute(
                "INSERT INTO seafile_exports (transcription_id, user_id, status, trigger) VALUES (?, ?, 'saving', ?) "
                "ON CONFLICT(transcription_id) DO UPDATE SET status = 'saving', trigger = excluded.trigger, "
                "error_code = NULL, updated_at = CURRENT_TIMESTAMP",
                (transcription_id, user_id, trigger),
            )
            await db.commit()
        task = asyncio.create_task(_run_save(transcription_id, user_id, trigger, files))
        _running_saves[transcription_id] = task

    def _forget(t: asyncio.Task) -> None:
        if _running_saves.get(transcription_id) is t:
            del _running_saves[transcription_id]

    task.add_done_callback(_forget)
    return True


def schedule_auto_save(transcription_id: str) -> None:
    """Start the automatic save of a finished transcription if its owner wants one.

    Returns at once: the owner and the connection are read in the new task, so
    the transcription waits neither for the database nor for Seafile.
    """
    if not settings.ENABLE_SEAFILE:
        return
    task = asyncio.create_task(_auto_save(transcription_id))
    _scheduled.add(task)
    task.add_done_callback(_scheduled.discard)


async def _auto_save(transcription_id: str) -> None:
    try:
        async with get_db() as db:
            cursor = await db.execute(
                "SELECT user_id FROM transcriptions WHERE id = ? AND status = 'completed'", (transcription_id,)
            )
            row = await cursor.fetchone()
            conn = await get_connection(db, row["user_id"]) if row else None
        if conn is None or conn.token is None or not conn.auto_save:
            return
        await start_save(transcription_id, conn.user_id, "auto", None)
    except Exception as err:
        logger.warning("Seafile auto-save of %s did not start: %s", transcription_id, type(err).__name__)


@dataclass(frozen=True)
class _Job:
    """What one save sends, read from the database before Seafile is called."""

    token: str = field(repr=False)
    folder: str
    files: list[TextFile]
    recording_name: str
    recording_path: str | None


async def _run_save(
    transcription_id: str, user_id: str, trigger: Literal["auto", "manual"], files: list[TextFile] | None
) -> None:
    async with _save_slots:
        error_code: str | None = None
        try:
            job = await _prepare(transcription_id, user_id, files)
            if job is None:
                return  # the transcription was deleted meanwhile
            await _send(job)
        except SeafileError as err:
            error_code = f"seafile_{err.code}"
            logger.warning("Seafile save of %s failed: %s", transcription_id, error_code)
        except Exception as err:
            # Only the type: the message of an unexpected error could carry request details.
            error_code = "seafile_failed"
            logger.warning("Seafile save of %s failed: %s", transcription_id, type(err).__name__)
        await _finish(transcription_id, user_id, error_code)
        inc(seafile_saves_total, trigger, "failed" if error_code else "ok")


async def _prepare(transcription_id: str, user_id: str, files: list[TextFile] | None) -> _Job | None:
    async with get_db() as db:
        conn = await get_connection(db, user_id)
        if conn is None:
            raise SeafileError("not_connected")
        if conn.token is None:
            raise SeafileError("unauthorized")
        cursor = await db.execute(
            "SELECT t.title, t.created_at, t.result_json, f.original_filename, f.file_path, e.folder "
            "FROM transcriptions t LEFT JOIN files f ON f.id = t.file_id "
            "LEFT JOIN seafile_exports e ON e.transcription_id = t.id "
            "WHERE t.id = ? AND t.user_id = ?",
            (transcription_id, user_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        filename = row["original_filename"] or ""
        folder = row["folder"]
        if folder is None:
            # Fixed at the first save, so later saves overwrite the same files.
            folder = transcription_folder(conn.folder, row["created_at"], row["title"], filename)
            await db.execute(
                "UPDATE seafile_exports SET folder = ? WHERE transcription_id = ?", (folder, transcription_id)
            )
            await db.commit()
        mappings = await load_speaker_mappings(db, transcription_id) if files is None else {}
    if files is None:
        utterances = [Utterance(**u) for u in json.loads(row["result_json"] or "[]")]
        stem = safe_name(_stem(filename))
        files = [TextFile(f"{stem}.{fmt}", _RENDERERS[fmt](utterances, mappings)) for fmt in conn.formats]
    return _Job(
        token=conn.token,
        folder=folder,
        files=files,
        recording_name=safe_name(filename),
        recording_path=row["file_path"] if conn.include_audio else None,
    )


async def _send(job: _Job) -> None:
    async with SeafileClient(settings.SEAFILE_URL, job.token) as client:
        await client.ensure_folder(job.folder)
        for f in job.files:
            await client.upload_bytes(job.folder, f.name, f.content.encode())
        if job.recording_path and await anyio.Path(job.recording_path).exists():
            if job.recording_name not in (await client.list_names(job.folder) or set()):
                await client.upload_file(job.folder, job.recording_name, job.recording_path)


async def _finish(transcription_id: str, user_id: str, error_code: str | None) -> None:
    # An UPDATE, never an insert: a row deleted meanwhile (the transcription, or a
    # new library or base folder) stays deleted.
    async with get_db() as db:
        if error_code is None:
            await db.execute(
                "UPDATE seafile_exports SET status = 'saved', saved_at = CURRENT_TIMESTAMP, error_code = NULL, "
                "updated_at = CURRENT_TIMESTAMP WHERE transcription_id = ?",
                (transcription_id,),
            )
            await set_connection_error(db, user_id, None)
        else:
            await db.execute(
                "UPDATE seafile_exports SET status = 'failed', error_code = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE transcription_id = ?",
                (error_code, transcription_id),
            )
            if error_code == "seafile_unauthorized":
                await set_connection_error(db, user_id, error_code)
        await db.commit()


async def get_export(db, transcription_id: str, user_id: str) -> dict | None:
    """The save status of the user's transcription; None if it is not theirs."""
    cursor = await db.execute(
        "SELECT e.status, e.saved_at, e.error_code, e.folder, c.repo_id, c.repo_name FROM transcriptions t "
        "LEFT JOIN seafile_exports e ON e.transcription_id = t.id "
        "LEFT JOIN seafile_connections c ON c.user_id = t.user_id "
        "WHERE t.id = ? AND t.user_id = ?",
        (transcription_id, user_id),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    if row["status"] is None:
        return {"status": "none", "saved_at": None, "error_code": None, "folder_url": None}
    url = folder_url(row["repo_id"], row["repo_name"], row["folder"]) if row["folder"] and row["repo_id"] else None
    return {"status": row["status"], "saved_at": row["saved_at"], "error_code": row["error_code"], "folder_url": url}


async def mark_interrupted_saves() -> int:
    """Fail every save still marked as running. Only called at startup, when none can be."""
    async with get_db() as db:
        cursor = await db.execute(
            "UPDATE seafile_exports SET status = 'failed', error_code = 'seafile_interrupted', "
            "updated_at = CURRENT_TIMESTAMP WHERE status = 'saving'"
        )
        await db.commit()
    return cursor.rowcount
