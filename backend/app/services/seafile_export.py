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
import sqlite3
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
from app.services.seafile_store import SeafileConnection, folder_url, get_connection, set_connection_error

logger = logging.getLogger(__name__)

MAX_FILES = 50
MAX_TEXT_BYTES = 20 * 1024 * 1024
# Seafile refuses names over 255 bytes; the folder name adds a date and maybe " (2)".
MAX_NAME_BYTES = 200
ALLOWED_EXTENSIONS = frozenset({"txt", "srt", "vtt", "json", "md"})

_RENDERERS = {"txt": generate_txt, "srt": generate_srt, "vtt": generate_vtt, "json": generate_json}

# Lone surrogates too: they have no UTF-8 form, so Seafile could not take them.
_UNSAFE = re.compile(r'[/\\:*?"<>|\x00-\x1f\x7f-\x9f\ud800-\udfff]')
_EMOJI = re.compile("[\U0001f300-\U0001fad6]")
_SPACES = re.compile(r"\s+")
_EXTENSION = re.compile(r"\.[A-Za-z0-9]{1,16}$")
# A shortened file name keeps this many characters of its stem's end, where the
# names of one save's files differ (`.refined`, `.de`, `_analysis_summary_2`).
_KEPT_END = 40
_CUT = "…"


def _fit(text: str, max_bytes: int) -> str:
    """The longest start of `text` whose UTF-8 form fits in `max_bytes`, never half a character."""
    return text.encode()[:max_bytes].decode(errors="ignore")


def _shorten(stem: str, max_bytes: int, keep_end: bool) -> str:
    if len(stem.encode()) <= max_bytes:
        return stem
    if not keep_end:
        return _fit(stem, max_bytes)
    end = stem[-_KEPT_END:]
    head = _fit(stem[:-_KEPT_END], max_bytes - len(end.encode()) - len(_CUT.encode()))
    return f"{head.rstrip(' .')}{_CUT}{end}"


def safe_name(name: str, fallback: str = "transcription", *, keep_extension: bool = False) -> str:
    """A file or folder name Seafile accepts, made from any title or filename.

    Dots at both ends go, so `..` cannot survive; a name left empty, or made only
    of replaced characters, becomes `fallback`. A name longer than MAX_NAME_BYTES
    in UTF-8 is shortened. With `keep_extension`, a file name keeps its extension
    and, when shortened, the start and the end of its stem, cut in the middle.
    """
    extension = ""
    if keep_extension and (match := _EXTENSION.search(name)):
        name, extension = name[: match.start()], match.group()
    cleaned = _EMOJI.sub("", _UNSAFE.sub("_", name))
    cleaned = _SPACES.sub(" ", cleaned).strip(" .")
    cleaned = _shorten(cleaned, MAX_NAME_BYTES - len(extension), keep_extension).strip(" .")
    return (cleaned if cleaned.strip("_") else fallback) + extension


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
    names = set()
    total = 0
    for f in files:
        try:
            # A lone surrogate (a JS string split inside an emoji) has no UTF-8 form.
            f.name.encode()
            size = len(f.content.encode())
        except UnicodeEncodeError:
            raise ValueError("seafile_invalid_file") from None
        name = safe_name(f.name, keep_extension=True)
        _, dot, extension = name.rpartition(".")
        # Two names made the same, by replaced characters or a cut, would overwrite each other.
        if not dot or extension.lower() not in ALLOWED_EXTENSIONS or name in names:
            raise ValueError("seafile_invalid_file")
        names.add(name)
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
# Saves whose row start_save is writing, before their task exists.
_starting: set[str] = set()
# Makes start_save's check and start one step across its awaited row write.
_start_lock = asyncio.Lock()
_save_slots = asyncio.Semaphore(2)
# One save at a time lists and creates folders: two that both found a folder missing
# would both mkdir it, and Seahub would name the second "name (1)".
_folder_lock = asyncio.Lock()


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
        # Known as running before the row says "saving", so get_export never reads a
        # save that is starting as interrupted.
        _starting.add(transcription_id)
        try:
            async with get_db() as db:
                await db.execute(
                    "INSERT INTO seafile_exports (transcription_id, user_id, status, trigger) "
                    "VALUES (?, ?, 'saving', ?) "
                    "ON CONFLICT(transcription_id) DO UPDATE SET status = 'saving', trigger = excluded.trigger, "
                    "error_code = NULL, updated_at = CURRENT_TIMESTAMP",
                    (transcription_id, user_id, trigger),
                )
                await db.commit()
            task = asyncio.create_task(_run_save(transcription_id, user_id, trigger, files))
            _running_saves[transcription_id] = task
        finally:
            _starting.discard(transcription_id)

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
        # The stored form of the token this save uses, so _finish marks or clears only that token.
        token_encrypted: str | None = None
        try:
            async with get_db() as db:
                conn = await get_connection(db, user_id)
            if conn is None:
                raise SeafileError("not_connected")
            token_encrypted = conn.token_encrypted
            if conn.token is None:
                raise SeafileError("unauthorized")
            job = await _prepare(transcription_id, user_id, conn, files)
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
        try:
            await _finish(transcription_id, user_id, error_code, token_encrypted)
        except Exception as err:
            # The row stays "saving", which get_export reads as interrupted once this task is gone.
            logger.warning("Seafile save of %s could not store its result: %s", transcription_id, type(err).__name__)
            error_code = error_code or "seafile_failed"
        inc(seafile_saves_total, trigger, "failed" if error_code else "ok")


async def _prepare(
    transcription_id: str, user_id: str, conn: SeafileConnection, files: list[TextFile] | None
) -> _Job | None:
    async with get_db() as db:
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
            name = transcription_folder(conn.folder, row["created_at"], row["title"], filename)
            folder = await _claim_folder(db, transcription_id, name)
        mappings = await load_speaker_mappings(db, transcription_id) if files is None else {}
    if files is None:
        utterances = [Utterance(**u) for u in json.loads(row["result_json"] or "[]")]
        # Named as the browser names them for the manual save, so both write the same files.
        files = [
            TextFile(safe_name(f"{_stem(filename)}.{fmt}", keep_extension=True), _RENDERERS[fmt](utterances, mappings))
            for fmt in conn.formats
        ]
    return _Job(
        token=conn.token,
        folder=folder,
        files=files,
        recording_name=safe_name(filename, keep_extension=True),
        recording_path=row["file_path"] if conn.include_audio else None,
    )


async def _claim_folder(db, transcription_id: str, name: str) -> str:
    """Store `name` as the transcription's folder, or `name (2)`, `name (3)`, … if another of the user's
    saved transcriptions has it.

    The unique index on (user_id, folder) makes the choice atomic across concurrent saves. Only
    the stored folders count, not the library: a transcription saved again after reconnecting
    gets its old folder back. Seahub's own rename uses " (1)", so ours starts at " (2)".
    """
    folder, n = name, 1
    while True:
        try:
            await db.execute(
                "UPDATE seafile_exports SET folder = ? WHERE transcription_id = ?", (folder, transcription_id)
            )
        except sqlite3.IntegrityError:
            n += 1
            folder = f"{name} ({n})"
            continue
        await db.commit()
        return folder


async def _send(job: _Job) -> None:
    async with SeafileClient(settings.SEAFILE_URL, job.token) as client:
        async with _folder_lock:
            await client.ensure_folder(job.folder)
        for f in job.files:
            await client.upload_bytes(job.folder, f.name, f.content.encode())
        if job.recording_path and await anyio.Path(job.recording_path).exists():
            if job.recording_name not in (await client.list_names(job.folder) or set()):
                await client.upload_file(job.folder, job.recording_name, job.recording_path)


async def _finish(transcription_id: str, user_id: str, error_code: str | None, token_encrypted: str | None) -> None:
    # An UPDATE, never an insert: a row deleted meanwhile (the transcription, or a
    # new library or base folder) stays deleted.
    async with get_db() as db:
        if error_code is None:
            await db.execute(
                "UPDATE seafile_exports SET status = 'saved', saved_at = CURRENT_TIMESTAMP, error_code = NULL, "
                "updated_at = CURRENT_TIMESTAMP WHERE transcription_id = ?",
                (transcription_id,),
            )
        else:
            await db.execute(
                "UPDATE seafile_exports SET status = 'failed', error_code = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE transcription_id = ?",
                (error_code, transcription_id),
            )
        if token_encrypted is not None and error_code in (None, "seafile_unauthorized"):
            await set_connection_error(db, user_id, error_code, token_encrypted=token_encrypted)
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
    status, error_code = row["status"], row["error_code"]
    if status == "saving" and transcription_id not in _running_saves and transcription_id not in _starting:
        # No save runs for it (one process, as _running_transcriptions assumes): its
        # task ended without storing a result, so the row would read "saving" forever.
        status, error_code = "failed", "seafile_interrupted"
    url = folder_url(row["repo_id"], row["repo_name"], row["folder"]) if row["folder"] and row["repo_id"] else None
    return {"status": status, "saved_at": row["saved_at"], "error_code": error_code, "folder_url": url}


async def mark_interrupted_saves() -> int:
    """Fail every save still marked as running. Only called at startup, when none can be."""
    async with get_db() as db:
        cursor = await db.execute(
            "UPDATE seafile_exports SET status = 'failed', error_code = 'seafile_interrupted', "
            "updated_at = CURRENT_TIMESTAMP WHERE status = 'saving'"
        )
        await db.commit()
    return cursor.rowcount
