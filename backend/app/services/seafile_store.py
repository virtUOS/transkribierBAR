"""Per-user Seafile library connection, with the library token encrypted at rest.

The token never leaves this module in clear except through `SeafileConnection.token`
for the caller that talks to Seafile; it is not logged and not part of any exception.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

FORMATS: tuple[str, ...] = ("txt", "srt", "vtt", "json")
DEFAULT_FOLDER = "/transkribierBAR"
DEFAULT_FORMATS = ("txt", "srt")

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_EMOJI = re.compile("[\U0001f300-\U0001fad6]")


@dataclass(frozen=True)
class SeafileConnection:
    user_id: str
    repo_id: str
    repo_name: str
    folder: str
    formats: tuple[str, ...]
    include_audio: bool
    auto_save: bool
    error_code: str | None
    token: str | None = field(repr=False)  # None when it cannot be decrypted
    # As stored: Fernet output differs per encryption, so it tells a replaced token apart.
    token_encrypted: str = field(repr=False)


def folder_url(repo_id: str, repo_name: str, path: str) -> str:
    """The web URL of a folder in the library."""
    return f"{settings.SEAFILE_URL}/library/{repo_id}/{quote(repo_name)}{quote(path)}"


def _fernet() -> Fernet:
    return Fernet(settings.SEAFILE_TOKEN_KEY.encode())


def encrypt_token(token: str) -> str:
    return _fernet().encrypt(token.encode()).decode()


def decrypt_token(blob: str) -> str | None:
    try:
        return _fernet().decrypt(blob.encode()).decode()
    except (InvalidToken, ValueError, TypeError):
        return None


def normalize_folder(folder: str) -> str:
    """Return the folder as an absolute library path, or raise ValueError if it is invalid."""
    if "\\" in folder or _CONTROL.search(folder) or _EMOJI.search(folder):
        raise ValueError("invalid folder")
    cleaned = [part.strip() for part in folder.strip().split("/") if part != ""]
    if not cleaned or any(not part or part in (".", "..") for part in cleaned):
        raise ValueError("invalid folder")
    return "/" + "/".join(cleaned)


def _row_to_connection(row) -> SeafileConnection:
    return SeafileConnection(
        user_id=row["user_id"],
        repo_id=row["repo_id"],
        repo_name=row["repo_name"],
        folder=row["folder"],
        formats=tuple(f for f in row["formats"].split(",") if f),
        include_audio=bool(row["include_audio"]),
        auto_save=bool(row["auto_save"]),
        error_code=row["error_code"],
        token=decrypt_token(row["token_encrypted"]),
        token_encrypted=row["token_encrypted"],
    )


async def get_connection(db, user_id: str) -> SeafileConnection | None:
    cursor = await db.execute("SELECT * FROM seafile_connections WHERE user_id = ?", (user_id,))
    row = await cursor.fetchone()
    return _row_to_connection(row) if row else None


async def _clear_exports(db, user_id: str) -> None:
    await db.execute("DELETE FROM seafile_exports WHERE user_id = ?", (user_id,))


async def save_connection(
    db,
    user_id: str,
    *,
    token: str,
    repo_id: str,
    repo_name: str,
    folder: str,
    formats: Sequence[str],
    include_audio: bool,
    auto_save: bool,
) -> None:
    cursor = await db.execute("SELECT repo_id, folder FROM seafile_connections WHERE user_id = ?", (user_id,))
    old = await cursor.fetchone()
    if old is not None and (old["repo_id"] != repo_id or old["folder"] != folder):
        await _clear_exports(db, user_id)
    await db.execute(
        "INSERT INTO seafile_connections "
        "(user_id, token_encrypted, repo_id, repo_name, folder, formats, include_audio, auto_save, error_code) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL) "
        "ON CONFLICT(user_id) DO UPDATE SET token_encrypted = excluded.token_encrypted, "
        "repo_id = excluded.repo_id, repo_name = excluded.repo_name, folder = excluded.folder, "
        "formats = excluded.formats, include_audio = excluded.include_audio, auto_save = excluded.auto_save, "
        "error_code = NULL, updated_at = CURRENT_TIMESTAMP",
        (
            user_id,
            encrypt_token(token),
            repo_id,
            repo_name,
            folder,
            ",".join(formats),
            int(include_audio),
            int(auto_save),
        ),
    )
    await db.commit()


async def update_options(
    db,
    user_id: str,
    *,
    folder: str,
    formats: Sequence[str],
    include_audio: bool,
    auto_save: bool,
) -> bool:
    cursor = await db.execute("SELECT folder FROM seafile_connections WHERE user_id = ?", (user_id,))
    old = await cursor.fetchone()
    if old is None:
        return False
    if old["folder"] != folder:
        await _clear_exports(db, user_id)
    await db.execute(
        "UPDATE seafile_connections SET folder = ?, formats = ?, include_audio = ?, auto_save = ?, "
        "updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
        (folder, ",".join(formats), int(include_audio), int(auto_save), user_id),
    )
    await db.commit()
    return True


async def delete_connection(db, user_id: str) -> bool:
    # The saved folders belong to this library; a library connected later must not show them.
    await _clear_exports(db, user_id)
    cursor = await db.execute("DELETE FROM seafile_connections WHERE user_id = ?", (user_id,))
    await db.commit()
    return cursor.rowcount > 0


async def set_connection_error(db, user_id: str, error_code: str | None, *, token_encrypted: str) -> None:
    """Set or clear the connection's error while it still holds the token a save used.

    A token the user pasted meanwhile is neither marked by the old token's refusal nor
    cleared by its success.
    """
    await db.execute(
        "UPDATE seafile_connections SET error_code = ?, updated_at = CURRENT_TIMESTAMP "
        "WHERE user_id = ? AND token_encrypted = ?",
        (error_code, user_id, token_encrypted),
    )
    await db.commit()
