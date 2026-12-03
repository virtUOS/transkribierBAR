"""Client for one Seafile library API token (Seahub 11 ``via-repo-token`` API).

The token never appears in an exception message or a log line.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import anyio
import httpx

_API = "/api/v2.1/via-repo-token"


class SeafileError(Exception):
    """A failed Seafile call; ``code`` is one of the documented error codes."""

    def __init__(self, code: str, status: int | None = None):
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class LibraryInfo:
    repo_id: str
    repo_name: str
    permission: str


def _map_status(status: int, *, write: bool) -> str:
    """The one place an HTTP status becomes an error code.

    ``write`` marks mkdir and upload-link, where 403 means the token is read-only.
    """
    if status == 401:
        return "unauthorized"
    if status == 403:
        return "read_only" if write else "unauthorized"
    if status == 404:
        return "not_found"
    if status == 443:
        return "quota_exceeded"
    # 442: Seafile's file server refusing a file over max_upload_size; 413: a proxy's body limit.
    if status in (413, 442):
        return "too_large"
    if status >= 500:
        return "unreachable"
    return "failed"


def _origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    default = {"http": 80, "https": 443}.get(parts.scheme)
    try:
        port = parts.port or default
    except ValueError:
        port = None
    return parts.scheme, (parts.hostname or "").lower(), port


class SeafileClient:
    def __init__(self, base_url: str, token: str, http: httpx.AsyncClient | None = None):
        self._base = base_url.rstrip("/")
        self._token = token
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0), follow_redirects=False)

    async def __aenter__(self) -> SeafileClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def _request(
        self, method: str, url: str, *, write: bool = False, auth: bool = True, **kwargs: Any
    ) -> httpx.Response:
        headers = {"Authorization": f"Token {self._token}"} if auth else {}
        try:
            response = await self._http.request(method, url, headers=headers, follow_redirects=False, **kwargs)
        except httpx.HTTPError:
            # Not chained: the exception text could carry request details.
            raise SeafileError("unreachable") from None
        except UnicodeError:
            # A header or URL that cannot be encoded (say, a token with a stray character);
            # not chained either, since the error holds the whole string.
            raise SeafileError("failed") from None
        if response.status_code >= 300:
            raise SeafileError(_map_status(response.status_code, write=write), response.status_code)
        return response

    def _json(self, response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            raise SeafileError("failed", response.status_code) from None

    async def _dir(self, path: str) -> dict[str, Any]:
        response = await self._request("GET", f"{self._base}{_API}/dir/", params={"path": path})
        data = self._json(response)
        if not isinstance(data, dict):
            raise SeafileError("failed", response.status_code)
        return data

    async def library_info(self) -> LibraryInfo:
        info = self._json(await self._request("GET", f"{self._base}{_API}/repo-info/"))
        listing = await self._dir("/")
        if not isinstance(info, dict):
            raise SeafileError("failed")
        return LibraryInfo(
            repo_id=str(info.get("repo_id", "")),
            repo_name=str(info.get("repo_name", "")),
            permission=str(listing.get("user_perm", "")),
        )

    async def list_names(self, path: str) -> set[str] | None:
        try:
            data = await self._dir(path)
        except SeafileError as err:
            if err.code == "not_found":
                return None
            raise
        return {str(d["name"]) for d in data.get("dirent_list", []) if isinstance(d, dict) and "name" in d}

    async def _mkdir(self, path: str) -> None:
        await self._request(
            "POST", f"{self._base}{_API}/dir/", write=True, params={"path": path}, data={"operation": "mkdir"}
        )

    async def ensure_folder(self, path: str) -> None:
        parent = "/"
        for part in [p for p in path.split("/") if p]:
            names = await self.list_names(parent)
            if names is None:
                raise SeafileError("not_found", 404)
            current = f"{parent.rstrip('/')}/{part}"
            if part not in names:
                await self._mkdir(current)
            parent = current

    async def _upload_url(self, folder: str) -> str:
        response = await self._request(
            "GET", f"{self._base}{_API}/upload-link/", write=True, params={"path": folder, "replace": "1"}
        )
        link = self._json(response)
        if not isinstance(link, str) or _origin(link) != _origin(self._base):
            raise SeafileError("failed")
        parts = urlsplit(link)
        query = dict(parse_qsl(parts.query))
        query["ret-json"] = "1"
        return urlunsplit(parts._replace(query=urlencode(query)))

    async def _post_file(self, folder: str, filename: str, content: Any) -> None:
        url = await self._upload_url(folder)
        try:
            await self._request(
                "POST",
                url,
                auth=False,
                data={"parent_dir": folder, "replace": "1"},
                files={"file": (filename, content)},
            )
        except SeafileError as err:
            # The link's own access token authorizes this request, not the library
            # token: a refusal (say, an expired link) must not read as a revoked token.
            if err.code == "unauthorized":
                raise SeafileError("failed", err.status) from None
            raise

    async def upload_bytes(self, folder: str, filename: str, data: bytes) -> None:
        await self._post_file(folder, filename, data)

    async def upload_file(self, folder: str, filename: str, file_path: str) -> None:
        if not await anyio.Path(file_path).exists():
            raise SeafileError("failed")
        with open(file_path, "rb") as f:  # noqa: ASYNC230  # httpx reads a multipart file with blocking read()s anyway
            await self._post_file(folder, filename, f)
