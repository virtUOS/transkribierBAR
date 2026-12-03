import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, Response

from app.config import settings
from app.database import ensure_user, get_db
from app.dependencies import get_current_user, get_session_user
from app.models import (
    SeafileConnectionRequest,
    SeafileConnectionResponse,
    SeafileExportResponse,
    SeafileSaveRequest,
    UserInfo,
)
from app.services.seafile_client import SeafileClient, SeafileError
from app.services.seafile_export import (
    MAX_FILES,
    MAX_TEXT_BYTES,
    TextFile,
    check_manual_files,
    get_export,
    start_save,
)
from app.services.seafile_store import (
    SeafileConnection,
    delete_connection,
    folder_url,
    get_connection,
    normalize_folder,
    save_connection,
    update_options,
)


async def _require_seafile() -> None:
    if not settings.ENABLE_SEAFILE:
        raise HTTPException(status_code=404)


router = APIRouter(dependencies=[Depends(_require_seafile)])

_MESSAGES = {
    "unauthorized": "Seafile did not accept the library token.",
    "read_only": "The library token is read-only; it needs write access.",
    "not_found": "The library or folder was not found.",
    "quota_exceeded": "The library is out of space.",
    "too_large": "The file is too large for Seafile.",
    "unreachable": "Seafile could not be reached.",
    "failed": "Seafile refused the request.",
}


# A library token is hex; this only keeps out what cannot go into a header, such as a
# zero-width space or a line break pasted with it.
_TOKEN = re.compile(r"[!-~]+")


def seafile_error_response(err: SeafileError) -> JSONResponse:
    """A coded error for a failed Seafile call; never 401/403, which make the frontend reload."""
    return JSONResponse(
        status_code=502 if err.code == "unreachable" else 422,
        content={"detail": _MESSAGES.get(err.code, _MESSAGES["failed"]), "code": f"seafile_{err.code}"},
    )


def _coded(status: int, detail: str, code: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail, "code": code})


def _response(conn: SeafileConnection | None) -> SeafileConnectionResponse:
    if conn is None:
        return SeafileConnectionResponse(connected=False)
    return SeafileConnectionResponse(
        connected=True,
        repo_name=conn.repo_name,
        folder=conn.folder,
        formats=list(conn.formats),
        include_audio=conn.include_audio,
        auto_save=conn.auto_save,
        error_code="seafile_unauthorized" if conn.token is None else conn.error_code,
        folder_url=folder_url(conn.repo_id, conn.repo_name, conn.folder),
    )


@router.get("/api/seafile/connection", response_model=SeafileConnectionResponse)
async def get_seafile_connection(user: UserInfo = Depends(get_current_user)):
    async with get_db() as db:
        return _response(await get_connection(db, user.id))


@router.put("/api/seafile/connection", response_model=SeafileConnectionResponse)
async def put_seafile_connection(body: SeafileConnectionRequest, user: UserInfo = Depends(get_session_user)):
    try:
        folder = normalize_folder(body.folder)
    except ValueError:
        return _coded(422, "The folder is not a valid library path.", "seafile_invalid_folder")
    options = {"formats": body.formats, "include_audio": body.include_audio, "auto_save": body.auto_save}
    token = body.token.strip() if body.token else None
    if token is not None and not _TOKEN.fullmatch(token):
        # Never pydantic's 422, whose body repeats the input. Seafile never saw this token.
        return _coded(422, "The library token contains characters a Seafile token cannot have.", "seafile_unauthorized")
    try:
        async with get_db() as db:
            if token:
                async with SeafileClient(settings.SEAFILE_URL, token) as client:
                    info = await client.library_info()
                    if info.permission != "rw":
                        return _coded(422, _MESSAGES["read_only"], "seafile_read_only")
                    await client.ensure_folder(folder)
                await ensure_user(db, user.id, user.email)
                await save_connection(
                    db,
                    user.id,
                    token=token,
                    repo_id=info.repo_id,
                    repo_name=info.repo_name,
                    folder=folder,
                    **options,
                )
            else:
                conn = await get_connection(db, user.id)
                if conn is None:
                    return _coded(409, "No Seafile library is connected.", "seafile_not_connected")
                if conn.folder != folder:
                    if conn.token is None:
                        return _coded(422, _MESSAGES["unauthorized"], "seafile_unauthorized")
                    async with SeafileClient(settings.SEAFILE_URL, conn.token) as client:
                        await client.ensure_folder(folder)
                await update_options(db, user.id, folder=folder, **options)
            return _response(await get_connection(db, user.id))
    except SeafileError as err:
        return seafile_error_response(err)


@router.delete("/api/seafile/connection", status_code=204)
async def delete_seafile_connection(user: UserInfo = Depends(get_session_user)):
    async with get_db() as db:
        if not await delete_connection(db, user.id):
            raise HTTPException(status_code=404, detail="No Seafile library is connected.")
    return Response(status_code=204)


_FILE_MESSAGES = {
    "seafile_invalid_file": "A file name or content is not valid; only .txt, .srt, .vtt, .json and .md can be saved.",
    "seafile_too_large": f"At most {MAX_FILES} files and {MAX_TEXT_BYTES // (1024 * 1024)} MB can be saved at once.",
}


@router.get("/api/seafile/transcriptions/{transcription_id}", response_model=SeafileExportResponse)
async def get_seafile_export(transcription_id: str, user: UserInfo = Depends(get_current_user)):
    async with get_db() as db:
        export = await get_export(db, transcription_id, user.id)
    if export is None:
        raise HTTPException(status_code=404, detail="Transcription not found")
    return SeafileExportResponse(**export)


@router.post(
    "/api/seafile/transcriptions/{transcription_id}/save", status_code=202, response_model=SeafileExportResponse
)
async def save_to_seafile(transcription_id: str, body: SeafileSaveRequest, user: UserInfo = Depends(get_current_user)):
    async with get_db() as db:
        cursor = await db.execute(
            "SELECT 1 FROM transcriptions WHERE id = ? AND user_id = ? AND status = 'completed'",
            (transcription_id, user.id),
        )
        if await cursor.fetchone() is None:
            raise HTTPException(status_code=404, detail="Transcription not found")
        conn = await get_connection(db, user.id)
    if conn is None:
        return _coded(409, "No Seafile library is connected.", "seafile_not_connected")
    try:
        files = check_manual_files([TextFile(f.name, f.content) for f in body.files])
    except ValueError as err:
        code = str(err)
        detail = _FILE_MESSAGES.get(code)
        if detail is None:
            code, detail = "seafile_invalid_file", _FILE_MESSAGES["seafile_invalid_file"]
        return _coded(422, detail, code)
    if not await start_save(transcription_id, user.id, "manual", files):
        return _coded(409, "This transcription is being saved already.", "seafile_save_in_progress")
    async with get_db() as db:
        export = await get_export(db, transcription_id, user.id)
    # "saving", or what the save reached meanwhile; None only if the transcription was just deleted.
    return SeafileExportResponse(**(export or {"status": "saving"}))
