from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, Response

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user, get_session_user
from app.models import SeafileConnectionRequest, SeafileConnectionResponse, UserInfo
from app.services.seafile_client import SeafileClient, SeafileError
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
    try:
        async with get_db() as db:
            if body.token:
                async with SeafileClient(settings.SEAFILE_URL, body.token) as client:
                    info = await client.library_info()
                    if info.permission != "rw":
                        return _coded(422, _MESSAGES["read_only"], "seafile_read_only")
                    await client.ensure_folder(folder)
                await save_connection(
                    db,
                    user.id,
                    token=body.token,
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
