"""Stand-ins for the remote ASR and LLM servers, for end-to-end tests and local runs.

One process serves both:
  - a MurmurAI-compatible ASR API under /v1/transcript  (ASR_BACKEND=murmurai, ASR_URL=<base>)
  - an OpenAI-compatible chat API at /v1/chat/completions (LLM_PROVIDER=openai, LLM_BASE_URL=<base>/v1)

Answers are canned and deterministic; nothing is transcribed or generated. Start with:
  python -m scripts.fake_services --port 8880

A third part fakes a Seafile server (Seahub's via-repo-token API) with one in-memory
library per token: a token starting with "fake-rw-" gets read-write, "fake-ro-" read-only,
any other token is refused with 401. GET /_fake/seafile/{token} shows what a library holds.

An initial prompt containing "fake:fail" makes the ASR job fail, so the failure
path can be exercised from the UI. One containing "fake:slow-title" puts that marker
into the transcript, and the title request for it is answered only after
SLOW_TITLE_SECONDS, as a slow LLM would, so the transcript shows before its title.
GET /_fake/requests lists what was received.
"""

import argparse
import asyncio
import json
import re
import uuid

import uvicorn
from fastapi import FastAPI, Form, HTTPException, Query, Request, Response, UploadFile

app = FastAPI(title="Fake ASR/LLM services")

transcripts: dict[str, dict] = {}
requests_log: list[dict] = []

UTTERANCES = [
    (0, 2400, "Welcome to the weekly project meeting."),
    (2400, 5200, "Thanks. Today we look at the test suite."),
    (5200, 8000, "We agreed to add end-to-end tests."),
    (8000, 10500, "Great, let us write them this week."),
]


SLOW_TITLE = "fake:slow-title"
SLOW_TITLE_SECONDS = 8


def _transcript(job_id: str, diarize: bool, language: str | None, slow_title: bool = False) -> dict:
    utterances = [
        {
            "start": start,
            "end": end,
            "text": text,
            "speaker": (f"SPEAKER_0{i % 2}" if diarize else None),
        }
        for i, (start, end, text) in enumerate(UTTERANCES)
    ]
    if slow_title:
        utterances[-1]["text"] += f" ({SLOW_TITLE})"
    return {
        "id": job_id,
        "status": "completed",
        "language": language or "en",
        "text": " ".join(u["text"] for u in utterances),
        "utterances": utterances,
    }


@app.post("/v1/transcript")
async def submit(
    file: UploadFile,
    speaker_labels: str = Form("false"),
    language_code: str | None = Form(None),
    model: str | None = Form(None),
    initial_prompt: str | None = Form(None),
):
    size = len(await file.read())
    job_id = str(uuid.uuid4())
    requests_log.append(
        {
            "api": "asr",
            "method": "POST",
            "id": job_id,
            "bytes": size,
            "speaker_labels": speaker_labels,
            "language_code": language_code,
            "model": model,
        }
    )
    if initial_prompt and "fake:fail" in initial_prompt:
        transcripts[job_id] = {"id": job_id, "status": "error", "error": "Fake ASR failure"}
    else:
        slow_title = bool(initial_prompt and SLOW_TITLE in initial_prompt)
        transcripts[job_id] = _transcript(job_id, speaker_labels == "true", language_code, slow_title)
    return {"id": job_id, "status": "queued"}


@app.get("/v1/transcript/{job_id}")
async def get_transcript(job_id: str):
    if job_id not in transcripts:
        raise HTTPException(404)
    return transcripts[job_id]


@app.delete("/v1/transcript/{job_id}")
async def delete_transcript(job_id: str):
    requests_log.append({"api": "asr", "method": "DELETE", "id": job_id})
    if transcripts.pop(job_id, None) is None:
        raise HTTPException(404)
    return Response(status_code=204)


def _chat_reply(system: str, user: str) -> str:
    """Pick a canned answer from the shape of the prompt the app sent."""
    if system.startswith("Generate a short descriptive title"):
        return "Weekly project meeting"
    if not system:
        # Consolidation of several refinement summaries.
        return "Fixed punctuation."
    try:
        payload = json.loads(user)
    except ValueError:
        payload = None
    if isinstance(payload, list):
        # Translation and refinement both echo every utterance back.
        if system.startswith("You are a subtitle translator"):
            match = re.search(r"translate all text to ([^.\n]+)", system)
            tag = match.group(1) if match else "translated"
            return json.dumps({"utterances": [{**u, "text": f"[{tag}] {u['text']}"} for u in payload]})
        return json.dumps(
            {
                "utterances": [{**u, "text": u["text"].replace("let us", "let's")} for u in payload],
                "changes_summary": "Fixed punctuation.",
            }
        )
    if system.startswith("You are a meeting protocol generator"):
        return json.dumps(
            {
                "title": "Weekly project meeting",
                "participants": ["SPEAKER_00", "SPEAKER_01"],
                "key_points": [
                    {
                        "topic": "Testing",
                        "speaker": "SPEAKER_01",
                        "timestamp": "00:00:02",
                        "content": "The test suite was reviewed.",
                    }
                ],
                "decisions": [{"decision": "Add end-to-end tests.", "timestamp": "00:00:05"}],
                "action_items": [{"task": "Write the tests", "assignee": "SPEAKER_00", "timestamp": "00:00:08"}],
            }
        )
    return json.dumps(
        {
            "summary": "The team agreed to add end-to-end tests.",
            "chapters": [
                {
                    "title": "Opening",
                    "start_time": "00:00:00",
                    "end_time": "00:00:05",
                    "summary": "Welcome and agenda.",
                },
                {
                    "title": "Decision",
                    "start_time": "00:00:05",
                    "end_time": "00:00:10",
                    "summary": "Tests get written.",
                },
            ],
        }
    )


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    messages = body.get("messages", [])
    system = next((m["content"] for m in messages if m["role"] == "system"), "")
    user = next((m["content"] for m in messages if m["role"] == "user"), "")
    requests_log.append({"api": "llm", "method": "POST", "system": system[:80]})
    if system.startswith("Generate a short descriptive title") and SLOW_TITLE in user:
        await asyncio.sleep(SLOW_TITLE_SECONDS)
    content = _chat_reply(system, user)
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": 0,
        "model": body.get("model", "fake"),
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        "usage": {
            "prompt_tokens": len(user) // 4,
            "completion_tokens": len(content) // 4,
            "total_tokens": (len(user) + len(content)) // 4,
        },
    }


# --- Seafile -----------------------------------------------------------------

libraries: dict[str, dict] = {}  # token -> {"dirs": set of paths, "files": {path: size}, "uploads": count}
upload_links: dict[str, str] = {}  # link id -> token
_SEAFILE_API = "/api/v2.1/via-repo-token"


def _library(request: Request) -> tuple[str, dict]:
    """The library of the request's token; 401 for a token the fake does not know."""
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Token ") if header.startswith("Token ") else ""
    return token, _library_of(token)


def _library_of(token: str) -> dict:
    if not token.startswith(("fake-rw-", "fake-ro-")):
        raise HTTPException(401)
    return libraries.setdefault(token, {"dirs": {"/"}, "files": {}, "uploads": 0})


def _writable(token: str) -> None:
    if not token.startswith("fake-rw-"):
        raise HTTPException(403)


def _parent(path: str) -> str:
    return path.rsplit("/", 1)[0] or "/"


@app.get(f"{_SEAFILE_API}/repo-info/")
async def seafile_repo_info(request: Request):
    token, _ = _library(request)
    return {"repo_id": f"repo-{token}", "repo_name": f"Library of {token}"}


@app.get(f"{_SEAFILE_API}/dir/")
async def seafile_list(request: Request, path: str = Query()):
    token, library = _library(request)
    if path not in library["dirs"]:
        raise HTTPException(404)
    prefix = path.rstrip("/") + "/"
    dirents = [
        {"name": p.removeprefix(prefix), "type": kind}
        for kind, paths in (("dir", library["dirs"]), ("file", library["files"]))
        for p in paths
        if p.startswith(prefix) and "/" not in p.removeprefix(prefix) and p != path
    ]
    return {"user_perm": "rw" if token.startswith("fake-rw-") else "r", "dirent_list": dirents}


@app.post(f"{_SEAFILE_API}/dir/")
async def seafile_mkdir(request: Request, path: str = Query(), operation: str = Form()):
    token, library = _library(request)
    _writable(token)
    if operation != "mkdir" or _parent(path) not in library["dirs"]:
        raise HTTPException(404)
    # Seahub never refuses an existing name: it creates "name (1)" instead.
    created, n = path, 0
    while created in library["dirs"] or created in library["files"]:
        n += 1
        created = f"{path} ({n})"
    library["dirs"].add(created)
    return {"name": created.rsplit("/", 1)[1], "type": "dir"}


@app.get(f"{_SEAFILE_API}/upload-link/")
async def seafile_upload_link(request: Request, path: str = Query(), replace: str = Query("0")):
    token, library = _library(request)
    _writable(token)
    if path not in library["dirs"]:
        raise HTTPException(404)
    link_id = uuid.uuid4().hex
    upload_links[link_id] = token
    return f"{str(request.base_url).rstrip('/')}/seafhttp/upload-api/{link_id}?replace={replace}"


@app.post("/seafhttp/upload-api/{link_id}")
async def seafile_upload(link_id: str, file: UploadFile, parent_dir: str = Form()):
    # The link carries the authorization, as in Seafile: no Authorization header here.
    token = upload_links.get(link_id)
    if token is None:
        raise HTTPException(403)
    library = _library_of(token)
    if parent_dir not in library["dirs"]:
        raise HTTPException(400)
    library["uploads"] += 1
    library["files"][f"{parent_dir.rstrip('/')}/{file.filename}"] = len(await file.read())
    return [{"name": file.filename}]


@app.get("/_fake/seafile/{token}")
async def seafile_state(token: str):
    library = _library_of(token)
    return {"dirs": sorted(library["dirs"]), "files": library["files"], "uploads": library["uploads"]}


@app.get("/_fake/requests")
async def received():
    return requests_log


@app.get("/_fake/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8880)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
