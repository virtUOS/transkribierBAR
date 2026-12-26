# Project: Transcription Whisper

Instructions for coding agents working in this repository.

## Quick Reference

- **Frontend**: React 19 + TypeScript, Vite 8, Zustand, Tailwind CSS 4
- **Backend**: FastAPI (Python, version in `backend/.python-version`), async SQLite, Uvicorn
- **Deployment**: Multi-stage Docker build, Caddy reverse proxy

## Commands

### Checking a change

```bash
scripts/check.sh           # what CI runs on a pull request: backend lint/tests, frontend lint/types/tests, with coverage floors
scripts/check.sh --e2e     # plus the end-to-end tests (needs ffmpeg and `npx playwright install chromium firefox`)
scripts/check.sh --image   # plus building and smoke-testing the container image (docker or podman)
```

Run `scripts/check.sh` before calling a change done, and `--e2e` when it touches a
user-facing flow or the frontend↔backend contract. The backend runs with `$PYTHON`,
else `.venv/bin/python` at the repo root, else `python3`.

### Frontend
```bash
cd frontend
npm install          # install dependencies
npm run dev          # dev server on :5173
npm run build        # production build (runs `tsc -b` first, so it also type-checks)
npm run typecheck    # type-check only (`tsc -b`)
npm run lint         # eslint
npm test             # vitest, single run
npm run test:watch   # vitest in watch mode
npm run test:coverage  # vitest with the coverage thresholds from vitest.config.ts
npm run test:e2e     # Playwright end-to-end tests (see "Testing" below)
```

Do **not** use `npx tsc --noEmit` here — the root `tsconfig.json` is solution-style
(`"files": []` plus project references), so that command silently checks nothing and
exits 0 even with type errors in `src/`. Use `npm run typecheck`.

### Backend
```bash
cd backend
pip install -r requirements-dev.txt   # runtime + test deps
uvicorn app.main:app --reload --port 8000
pytest               # run tests
pytest --cov         # with the coverage floor from .coveragerc, as CI runs it
ruff check           # lint; rules in pyproject.toml, CI runs it
ruff format          # format; CI runs `ruff format --check`
python -m scripts.fake_services --port 8880   # fake ASR+LLM servers for running the app without GPUs
```

Dependencies are pinned with hashes. Edit `requirements.in` (runtime) or
`requirements-dev.in` (test-only), never the generated `requirements*.txt`, then
regenerate both lock files with the `uv pip compile` commands in the header of
`requirements.in`. The Docker image installs only `requirements.txt`, with
`--require-hashes`, so test packages never reach production.

### Docker
```bash
docker build -t transcription-app .
docker run -p 8000:8000 --env-file .env transcription-app

# Subpath deployment (e.g., /test/)
docker build --build-arg VITE_BASE_PATH=/test -t transcription-test .
```

## Testing

Four layers, all run in CI on every pull request:

- **Backend unit/API tests** (`backend/tests/`, pytest): routers are tested through the
  FastAPI app with respx/monkeypatched ASR and LLM clients; no network. Every endpoint
  that takes an id must be tested with another user's id (expect 404).
- **Frontend unit/component tests** (`frontend/src/**/*.test.ts(x)`, vitest + Testing
  Library): mock `api/client.ts`, assert through roles and visible text. Behavior that
  depends on the browser or OS (the recorder's system-audio modes) is tested by mocking
  `utils/platformDetect.ts`; `RecordingSources` reads it when the module loads, so see
  `RecordingSources.platforms.test.tsx` for re-importing it per mode.
- **End-to-end tests** (`frontend/e2e/*.spec.ts`, Playwright): the real backend and the
  Vite dev server, with `backend/scripts/fake_services.py` standing in for the MurmurAI
  and OpenAI-compatible servers (canned, deterministic answers; an initial prompt
  containing `fake:fail` makes the ASR job fail, one containing `fake:slow-title` makes the title
  come 8 s late, as from a real LLM). `e2e/stack.ts` starts the backend on a
  throwaway database. Each test signs in as its own user through the
  `X-Auth-Request-User` header (see `e2e/fixtures.ts`), so tests run in parallel without
  seeing each other's data. Use the `data-help` attributes as selectors where they exist.
  Add an e2e test for a new user-facing flow; keep edge cases in the unit layers. Everything
  runs in Chromium; `recorder.spec.ts` also runs in Firefox, since the recorder adapts to
  the browser. Both get fake media devices. The projects deliberately use no Playwright
  device presets, which would replace the user agent with a Windows one. Firefox mixes the
  recorder's inputs only with an audio output, so CI gives the runner a PulseAudio null
  sink; the recorder tests check that the recording is not silent.
- **Container smoke test** (`scripts/smoke-test-image.sh <image>`): starts the built
  image and checks the API, the SPA fallback and `/handbuch/`, including that no
  build-time placeholder of the guide is left in the page.

A bug found while writing tests gets a GitHub issue first, then a test that links it:
a strict `xfail` whose reason starts with the issue URL (backend), or an `it.todo` naming
the issue URL (frontend). A test that works around a bug, or will need changing once it
is fixed, says so in a comment with the issue URL. Fix the bug and the test together.

Coverage floors (`backend/.coveragerc`, `frontend/vitest.config.ts`) sit just below the
current numbers. Raise them when coverage grows; never lower them to get a change through.

## Architecture

- Frontend SPA served as static files by FastAPI, view-based navigation (archive/upload/record/detail/presets/settings)
- API routes under `/api/*`, WebSocket at `/api/ws/status/{id}`
- Pluggable ASR backends: MurmurAI or WhisperX — both remote HTTP API servers the app calls out to (README §"Usage & Configuration" names the server projects). WhisperX means Nyralei's whisperx-api-server (≥ 1.4.1.0): one synchronous `POST /v1/audio/transcriptions` per job with the bearer key from `ASR_API_KEY` and the model name behind `ASR_MODEL_PREFIX` (empty by default; set for a gateway that namespaces the server's models, #454), always `align=true` and `suppress_numerals=false`, the HTTP read timeout equal to the job timeout (`TranscriptionSettings.job_timeout`, set by `_run_transcription`) and `X-Request-ID` = the transcription id; a 4xx/5xx becomes a failed job carrying the server's `detail`, a read timeout the `timeout` error code. With `RESULT_STORE__ENABLED=false` the server stores nothing, so its cleanup is the inherited no-op. The admin picks one at deploy time via the `ASR_BACKEND` env var; the choice is not user-facing and there is no UI control to switch backends. `ASRBackend.cleanup(job_id)` is a best-effort hook (no-op by default) that `_run_transcription` calls after the result is stored, and after a failure when a job id exists; MurmurAI implements it as `DELETE /v1/transcript/{id}` because the server otherwise keeps every transcript forever. It must never raise — failures log a warning and count `errors_total{error_type="asr_cleanup_failed"}`. Deleting a transcription cancels its `_run_transcription` task (`_running_transcriptions` in `routers/transcription.py`, filled by `_spawn_transcription_task`), which drops the in-flight whisperx request so the server's `CANCEL_ON_DISCONNECT` frees the GPU (#309); `_run_transcription` lets `CancelledError` through, so nothing in it may catch `BaseException`.
- Initial prompt and hotwords together may take at most 223 Whisper tokens (`services/prompt_budget.py`, counted with the vendored `app/assets/whisper-multilingual.tiktoken`): faster-whisper caps each field at 223 but not their sum, and a longer pair fails the job (decoder > 448 positions) or leaves text-dense chunks less room for their text. `POST /api/transcribe` and transcription-preset create/update return `prompt_too_long_response(...)` (422, `code: prompt_too_long`); any new path that stores or sends them must check it too. `POST /api/prompt-budget` feeds the frontend's usage note.
- Pluggable LLM providers: OpenAI-compatible API (OpenAI, vLLM, etc.) or Ollama — for analysis, translation, and transcription refinement
- Analysis times: the transcript reaches the model as `[HH:MM:SS]` lines and the prompts ask for times copied in that format, never converted; `analysis_times_to_ms` (`services/llm/analysis_times.py`) turns them into the milliseconds that are stored and served. Every path that returns a final analysis reply must call it, and the replies for the parts of a long transcript stay unconverted until the consolidation is done.
- Refined and translated utterances keep the original's speaker labels; names from `speaker_mappings` are applied only at display/export time (frontend, the backend export `GET /api/transcription/{id}/export/{fmt}` for the original only) and in `format_transcript_for_llm` (analysis). When called with `expect_same_count=True`, `chunked_utterance_call` enforces this by copying each returned utterance's `speaker` from the one sent at the same index, so any new LLM path that rewrites utterances one-to-one must use it that way.
- Transcript formats (TXT, SRT, VTT, JSON) are rendered twice, by `frontend/src/utils/transcriptFormats.ts` (the format tabs, downloads and the manual Seafile save) and by `backend/app/services/formats.py` (the export endpoint and the automatic Seafile copy), and both must produce identical bytes, since they write the same files (#362). The browser's rendering is the reference; `frontend/src/utils/transcriptFormats.fixture.json` pins it, tested by `transcriptFormats.test.ts` and `backend/tests/test_formats.py`. A format change goes into both and the fixture.
- `transcriptions.original_result_json` holds the ASR result as delivered. Only `_run_transcription` (at completion, same string as `result_json`) and the `init_db` backfill (rows without one get their current `result_json`) write it, and `PUT /api/transcription/{id}` must never touch it. It is served only by `GET /api/transcription/{id}/original`; the transcription response carries just `edited` (the saved utterances differ from it in parsed content). Not to be confused with `source = 'original'` in refinement/translation/analysis code, which means `result_json`.
- `transcriptions.language` is the requested language (NULL: Auto-detect); `transcriptions.detected_language` is the one the ASR result reported, written once by `_run_transcription` at completion (NULL for rows from before it existed). The detail view names it only for Auto-detect transcriptions.
- Optional support assistant behind `ENABLE_SUPPORT_ASSISTANT` (needs an LLM): its manual is `dist/assistant/<lang>.md`, built from the help markdown by `scripts/build-assistant-corpus.ts` with the guide's sentinel/feature contract and filled by `services/support_assistant.py`. `POST /api/assistant/chat` streams SSE, refuses API tokens, keeps one request per user and stores nothing; its situation context (sent to the LLM with the question, the chat and the manual) is the current view, the interface language, the contact address and, for the user's own open transcription only (`AND user_id = ?`), its status, error code/message, requested/detected language and model, never transcript text. Rerun `backend/scripts/audit_support_assistant.py` on testing after changing the instructions or the help.
- Optional saving to the user's own Seafile library behind `ENABLE_SEAFILE` (`SEAFILE_URL`, display name `SEAFILE_NAME`, `SEAFILE_TOKEN_KEY`; `/api/seafile/*` answers 404 while off): each user connects one library with a read-write library API token (Seahub's `via-repo-token` API, header `Authorization: Token …`), stored Fernet-encrypted with `SEAFILE_TOKEN_KEY` and never returned or logged; a token that no longer decrypts reads as `seafile_unauthorized`. A Seafile problem is never answered with 401/403, which make `fetchApi` reload the page: `seafile_error_response` sends 422/502 with `code: seafile_*`. Seahub's `mkdir` renames an existing name to `name (1)`, so `ensure_folder` lists before every `mkdir`, and saves run it one at a time (`_folder_lock`), since two that both found a folder missing would both create it. The auto-save hook `schedule_auto_save` sits after title generation in `_run_transcription` (the title names the folder) and only spawns a task, so a save never fails, delays or changes the transcription. Saves run at most 2 at once and 1 per transcription, hold no DB connection across Seafile calls, and `mark_interrupted_saves` fails at startup those a restart cut off; `get_export` reads a `saving` row whose id is in neither `_running_saves` nor `_starting` (registered before the row is written) as `failed`/`seafile_interrupted`, so a save whose final status write failed does not stay "saving". The transcript view's `SeafileSave` polls the status every 2 s while it is `saving`, and while it is `none` with `auto_save` on for up to 3 minutes (also once when the title arrives), since the automatic copy starts only after the title. `e2e/seafile.spec.ts` runs against the fake Seafile in `scripts/fake_services.py`, with a slow title.
- Database: async SQLite with foreign keys enabled. Every table a user owns references `users(id)`, so a route that may write the first such row for a user calls `ensure_user(db, user.id, user.email)` from `database.py` first (#359)
- All frontend API calls go through centralized client at `frontend/src/api/client.ts`
- Base path for subpath deployments configured via `VITE_BASE_PATH` env var at build time
- Two authentication paths share one dependency (`get_current_user`): reverse-proxy headers (`X-Auth-Request-User/Email`) for the browser, and `Authorization: Bearer tw_…` for personal API tokens when `ENABLE_API_TOKENS=true`. `api_token_from_header` in `dependencies.py` is the only parser of that header (scheme case-insensitive, `tw_` prefix case-sensitive, the same as the Caddy bypass `^(?i:bearer)\s+tw_` in `deploy/compose/Caddyfile` and the deployment; change both together), and every path that refuses tokens must use it. Token path wins when present; invalid tokens return 401 without header fallback. Tokens are sha256-hashed in `api_tokens`, surfaced via `/api/tokens` (router mounted only when flag is on; OpenAPI hidden when off) and a Settings view. The token-management endpoints use `get_session_user` instead, which refuses any `Bearer tw_…` with 403 (a token cannot mint or list tokens); new credential-management endpoints must use it too. WS (`/api/ws/status/{id}`) accepts `?token=tw_…` since browsers cannot set custom WS headers

## Code Style

- Frontend: ESLint 10 + TypeScript ESLint, no semicolons enforced by formatter
- Backend: Ruff with `F`, `S`, `ASYNC`, `I`, `UP`, `B` and `E501` (line length 120), and `ruff format` (config in `backend/pyproject.toml`, #290). The target stays `py312`, so the code also runs in a 3.12 venv, not only in the 3.15 image. A deliberate finding gets `# noqa: <code>` with a one-line reason on that line (for a multi-line string, after its closing quotes: the LLM prompt templates keep their long lines that way, since wrapping them would change what the model reads), never a bare `# noqa`; the per-file ignores in `pyproject.toml` (tests, `scripts/seed_help_demo.py`) are the only config-level ones, and a new one needs a reason in a comment there. A commit that only reformats or applies automatic fixes goes into `.git-blame-ignore-revs` by its full SHA, so its pull request is merged with a merge commit, not squashed or rebased. In async code, files go through `anyio` (`anyio.open_file`, `anyio.Path(...).exists()` / `.unlink(missing_ok=True)`) and longer file-system work through `asyncio.to_thread`. Standard Python conventions, async/await throughout
- Commit messages: conventional commits (`feat:`, `fix:`, `refactor:`, etc.)
- Never add "Co-Authored-By" lines to commit messages

## Key Directories

- `frontend/src/api/` — API client and types
- `frontend/src/components/` — React components (SubtitleEditor, AnalysisView, SpeakerMapping, FormatViewer, HelpDrawer, etc.)
- `frontend/src/help/` — Help drawer markdown content (en/, de/) and SVG diagram assets (assets/)
- `frontend/src/i18n/` — Internationalization locale files (en.json, de.json)
- `frontend/src/utils/` — Utility functions (formatting, downloads)
- `frontend/src/store/index.ts` — Zustand state management
- `frontend/src/hooks/` — Custom React hooks (e.g. useBeforeUnloadWarning)
- `backend/app/routers/` — FastAPI route handlers (upload, transcription, analysis, translation, refinement, presets, config_router, tokens, seafile)
- `backend/app/services/api_tokens.py` — API-token service helpers (create/list/revoke/resolve/cleanup). `resolve_token` returns `(UserInfo, token_id) | None`. `cleanup_stale_tokens` is invoked from the existing `cleanup_old_files` loop in `main.py`; do not start a second scheduler
- `backend/app/services/token_expiry.py` — API-token expiry rules (thresholds 14/3/1 days, the 80 % relevance rule, the list's `expiry_warning`) and the reminder run `send_expiry_reminders`, called last in `cleanup_old_files`, after the ASR remote deletes, with its own `get_db()` and `try`: a slow relay delays no cleanup step, and an error in it neither skips one nor fails the run. Sent, logged and rejected reminders are recorded per (token, threshold) in `api_token_expiry_notices`; a record also covers every wider threshold. Without `SMTP_HOST`/`SMTP_FROM` it only logs, never the email address. Mail goes through `send_token_expiry_email` in `services/email.py`, which shares `_send` (Date, Message-ID) with invitations
- `backend/app/services/seafile_client.py`, `seafile_store.py`, `seafile_export.py` — the Seafile library-token client (the one place an HTTP status becomes an error code), the encrypted per-user connection, and the saves: folder `<base>/<YYYY-MM-DD> <title or file stem>` (the UTC creation date, as the help says), fixed at the first save in `seafile_exports`, with ` (2)`, ` (3)`, … when another of the user's stored exports has that name (the unique index `idx_seafile_exports_user_folder` makes the claim atomic; the library is not listed for it, so a re-save after reconnecting gets its old folder back; Seahub's own rename uses ` (1)`); a new library or base folder, or disconnecting, deletes those rows
- `backend/app/services/asr/` — ASR backend implementations
- `backend/app/services/llm/` — LLM provider implementations and prompt templates
- `backend/app/models.py` — Pydantic request/response models
- `backend/app/dependencies.py` — Authentication/authorization dependencies
- `backend/app/database.py` — SQLite schema and connection management
- `backend/app/config.py` — Environment variable configuration
- `backend/app/metrics.py` — Prometheus metrics definitions and instrumentation helpers (`inc`, `observe`, `gauge_inc/dec/set`, `track_llm_tokens`)

### Help content

- Help text lives in `frontend/src/help/{de,en}/`; the section list is `frontend/src/help/sectionList.ts`.
- German uses "Sie" and gender-neutral forms (no `:innen`/`*innen`); English is gender-neutral.
- The only allowed placeholders are `{{contact_email}}`, `{{retention_days}}`, `{{archive_retention_days}}`, `{{default_model}}`, `{{api_token_expiry_days}}` and `{{seafile_name}}` (see `helpText.ts`); the `help.sections` labels may use them too. Never hard-code those values, and never write "MyShare": it is Osnabrück's `SEAFILE_NAME`.
- `frontend/src/help/parity.test.ts` must pass: both languages need the same files, heading outline and images.
- Check every claim against the frontend/backend code, not against README or old help text.
- Screenshots are regenerated with `cd frontend && PYTHON=/path/to/venv/bin/python npm run help:shots [-- --only <id>]` (needs ffmpeg and, once per machine, `npx playwright install chromium`; specs in `frontend/scripts/help-shots/shots.ts`; the run never contacts the real ASR/LLM hosts).
- English help uses American spelling, as `en.json` does ("Customize", "Minimize", "color"); German help names the key "Eingabetaste" and says "KI-Funktionen" (English "AI features") in prose.

### Public guide (`/handbuch`)

- `/handbuch/` is public (no auth) and is generated at build time (`npm run build` → `dist/handbuch/`) by `frontend/src/help/render/staticGuide.ts`; the backend side is `backend/app/public_pages.py` and `backend/app/routers/public_pages.py`.
- The router must stay registered before the SPA catch-all in `main.py`, and its static mount before the router. Never put non-guide routes under `/handbuch`.
- The sentinel/feature contract lives in `staticGuide.ts` ↔ `public_pages.py`: `__TW_SETTING_<key>__`, `<!--tw-feature:X-->…<!--/tw-feature:X-->` (non-nested; `llm`, `api_tokens`, `privacy`, `contact`, `seafile`), `__TW_PRIVACY_NOTICE__`, `__TW_NOTICE_LANG__`, `__TW_NOTICE_FALLBACK__`. Change both sides and their tests together.
- Operators supply the privacy notice through `PRIVACY_NOTICE_FILE_DE` / `PRIVACY_NOTICE_FILE_EN`.

## Observability

- Metrics are exposed at `/metrics` when `ENABLE_METRICS=true`. Use the safe helpers in `metrics.py` rather than calling `Counter/Gauge/Histogram` directly — they no-op when metrics are disabled.
- Transcription flow emits: `queue_depth` / `queue_wait_seconds` (submission → processing), `audio_duration_seconds` (via `ffprobe`), `duration_seconds` and `realtime_factor` (on completion). All carry a `backend` label (`murmurai`/`whisperx`); `jobs_total` and `duration_seconds` were updated to include it.
- Diarization speaker counts are tracked as `diarization_speakers_total{count="N"}` — a Counter labelled by exact speaker count, capped at 20 (the product limit). Not a histogram: speaker count is a bounded small-integer category, so per-value counters give exact, directly-readable counts in dashboards. Increment via `inc(diarization_speakers_total, str(min(n, 20)))`.
- LLM providers (`openai.py`, `ollama.py`) call `track_llm_tokens(provider, model, operation, usage)` inside their shared chat helpers. New LLM calls added outside these helpers (e.g. a direct `_call_llm` path) must call it too — pass the matching `operation` label (`analysis`, `translation`, `refinement`, `title`, plus `support` for the assistant).
- Support assistant: `support_assistant_requests_total{result}` with `ok`, `busy`, `llm_error`, `output_limit`, `aborted`; it and the `support` operation label on the LLM metrics are seeded in `init_label_series` only when `ENABLE_SUPPORT_ASSISTANT` is on.
- Storage usage gauge is refreshed at startup and after each cleanup run in `main.py` — no separate task.
- WebSocket handler tracks message counts and disconnect reasons; auth failures are counted in `dependencies.py` and the WS handler.
- API-token auth emits `api_token_auth_total{result}` on both HTTP and WS paths; `api_tokens_created_total` / `api_tokens_revoked_total` wrap the management endpoints; `api_tokens_active` gauge is refreshed at startup and inside `cleanup_old_files`. `auth_failures_total{reason}` gained `invalid_token` — expired/revoked tokens are merged into that bucket (service returns `None` uniformly).
- Seafile saves count `seafile_saves_total{trigger,result}` (`auto`/`manual`, `ok`/`failed`), seeded in `init_label_series` only when `ENABLE_SEAFILE` is on. The gauge `seafile_connections{auto_save}` (`on`/`off`) counts connected libraries; `refresh_seafile_gauge` in `main.py` sets it at startup and in each cleanup run, next to the user gauges, and does nothing while the feature is off.
- Expiry reminders count `api_token_expiry_reminders_total{result}`: `sent`, `logged` (no SMTP configured), `rejected` (recipient gone: a `5.1.x` refusal other than `5.1.0`, or an address with a line break; recorded, not retried) and `failed` (any other error from the send, or a notice that could not be recorded; retried next run). No send error may escape `send_expiry_reminders`: it would end the reminder run for every other token.
