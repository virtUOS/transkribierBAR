import httpx
import pytest
import respx

from app.config import settings
from app.services.asr.base import TranscriptionSettings
from app.services.asr.whisperx import WhisperXBackend

URL = "http://asr.test/v1/audio/transcriptions"

SEGMENTS = [
    {"start": 0.0, "end": 1.25, "text": " Hallo ", "speaker": "SPEAKER_00", "words": []},
    {"start": 1.25, "end": 2.5, "text": "Welt"},
]
# With align=true the server nests the list: {"segments": [...], "word_segments": [...]}.
PAYLOAD = {"text": "Hallo Welt", "language": "de", "segments": {"segments": SEGMENTS, "word_segments": []}}


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(settings, "ASR_URL", "http://asr.test")
    monkeypatch.setattr(settings, "ASR_API_KEY", "tw-key")
    return WhisperXBackend()


@pytest.fixture
def audio(tmp_path):
    p = tmp_path / "a.mp3"
    p.write_bytes(b"abc123")
    return str(p)


def _ts(**kw):
    return TranscriptionSettings(language="de", model="large-v3", **kw)


def test_form_data_full():
    ts = TranscriptionSettings(
        language="de", model="large-v3", min_speakers=1, max_speakers=3, initial_prompt="Kontext", hotwords="Osnabrück"
    )
    assert WhisperXBackend._form_data(ts) == {
        "model": "large-v3",
        "language": "de",
        "prompt": "Kontext",
        "hotwords": "Osnabrück",
        "response_format": "verbose_json",
        "align": "true",
        "suppress_numerals": "false",
        "diarize": "true",
        "min_speakers": "1",
        "max_speakers": "3",
    }


def test_form_data_auto_language_no_diarize():
    data = WhisperXBackend._form_data(TranscriptionSettings(language="auto", model="large-v3-turbo"))
    assert set(data) == {"model", "response_format", "align", "suppress_numerals", "diarize"}
    assert data["diarize"] == "false"


def test_form_data_min_only():
    data = WhisperXBackend._form_data(TranscriptionSettings(model="large-v3", min_speakers=2, max_speakers=0))
    assert data["min_speakers"] == "2"
    assert "max_speakers" not in data
    assert data["diarize"] == "true"


def test_form_data_model_prefix(monkeypatch):
    """A gateway route like `whisperx/*` gets the prefixed name, the other fields stay as they are (#454)."""
    monkeypatch.setattr(settings, "ASR_MODEL_PREFIX", "whisperx/")
    data = WhisperXBackend._form_data(TranscriptionSettings(language="de", model="large-v3", max_speakers=2))
    assert data["model"] == "whisperx/large-v3"
    assert (data["language"], data["diarize"], data["max_speakers"]) == ("de", "true", "2")


def test_form_data_prefix_without_model(monkeypatch):
    """No model, no prefix: the server's default model still applies."""
    monkeypatch.setattr(settings, "ASR_MODEL_PREFIX", "whisperx/")
    assert "model" not in WhisperXBackend._form_data(TranscriptionSettings(model=""))


def test_timeout_for():
    t = WhisperXBackend._timeout_for(TranscriptionSettings(job_timeout=3600.0))
    assert (t.read, t.write, t.connect, t.pool) == (3600.0, 3600.0, 30.0, 30.0)
    d = WhisperXBackend._timeout_for(TranscriptionSettings(job_timeout=None))
    assert (d.read, d.pool) == (600.0, 30.0)


@pytest.mark.asyncio
async def test_submit_sends_bearer_and_request_id(backend, audio):
    with respx.mock:
        route = respx.post(URL).mock(return_value=httpx.Response(200, json=PAYLOAD))
        await backend.submit(audio, _ts(request_id="txn-1"))
        request = route.calls.last.request
        await request.aread()
    assert request.headers["Authorization"] == "Bearer tw-key"
    assert request.headers["X-Request-ID"] == "txn-1"
    assert b'name="suppress_numerals"\r\n\r\nfalse' in request.content


@pytest.mark.asyncio
async def test_submit_without_key_sends_no_auth_header(backend, audio, monkeypatch):
    monkeypatch.setattr(settings, "ASR_API_KEY", "")
    backend = WhisperXBackend()
    with respx.mock:
        route = respx.post(URL).mock(return_value=httpx.Response(200, json=PAYLOAD))
        await backend.submit(audio, _ts())
        request = route.calls.last.request
    assert "Authorization" not in request.headers


@pytest.mark.asyncio
async def test_result_parsing(backend, audio):
    with respx.mock:
        respx.post(URL).mock(return_value=httpx.Response(200, json=PAYLOAD))
        job = await backend.submit(audio, _ts())
    assert (await backend.get_status(job)).status == "completed"
    result = await backend.get_result(job)
    assert [(u.start, u.end, u.text, u.speaker) for u in result.utterances] == [
        (0, 1250, "Hallo", "SPEAKER_00"),
        (1250, 2500, "Welt", None),
    ]
    assert result.text == "Hallo Welt"
    assert result.language == "de"


@pytest.mark.asyncio
async def test_text_fallback_joins_segments(backend, audio):
    payload = {"segments": PAYLOAD["segments"]}  # nested shape, no text
    with respx.mock:
        respx.post(URL).mock(return_value=httpx.Response(200, json=payload))
        job = await backend.submit(audio, _ts())
    assert (await backend.get_result(job)).text == "Hallo Welt"


@pytest.mark.asyncio
async def test_segment_missing_fields_defaults(backend, audio):
    with respx.mock:
        respx.post(URL).mock(
            return_value=httpx.Response(200, json={"segments": {"segments": [{"text": "x"}], "word_segments": []}})
        )
        job = await backend.submit(audio, _ts())
    result = await backend.get_result(job)
    assert [(u.start, u.end, u.text, u.speaker) for u in result.utterances] == [(0, 0, "x", None)]


@pytest.mark.asyncio
async def test_http_status_error_becomes_failed_job(backend, audio):
    with respx.mock:
        respx.post(URL).mock(return_value=httpx.Response(422, json={"detail": "max_speakers must be >= min_speakers"}))
        job = await backend.submit(audio, _ts())
    status = await backend.get_status(job)
    assert status.status == "failed"
    assert status.error == "max_speakers must be >= min_speakers"


@pytest.mark.asyncio
async def test_http_status_error_without_detail(backend, audio):
    with respx.mock:
        respx.post(URL).mock(return_value=httpx.Response(503, text="busy"))
        job = await backend.submit(audio, _ts())
    assert (await backend.get_status(job)).error == "ASR server returned HTTP 503"


@pytest.mark.asyncio
async def test_transport_error_propagates(backend, audio):
    with respx.mock:
        respx.post(URL).mock(side_effect=httpx.ConnectError("boom"))
        with pytest.raises(httpx.ConnectError):
            await backend.submit(audio, _ts())


@pytest.mark.asyncio
async def test_read_timeout_raises_timeout_error(backend, audio):
    with respx.mock:
        respx.post(URL).mock(side_effect=httpx.ReadTimeout("slow"))
        with pytest.raises(TimeoutError, match="3600"):
            await backend.submit(audio, _ts(job_timeout=3600.0))


@pytest.mark.asyncio
async def test_connect_timeout_propagates(backend, audio):
    with respx.mock:
        respx.post(URL).mock(side_effect=httpx.ConnectTimeout("no route"))
        with pytest.raises(httpx.ConnectTimeout):
            await backend.submit(audio, _ts())


@pytest.mark.asyncio
async def test_cleanup_is_noop(backend):
    with respx.mock:
        assert await backend.cleanup("x") is None
        assert len(respx.calls) == 0


@pytest.mark.asyncio
async def test_flat_segments_for_silence(backend, audio):
    with respx.mock:
        respx.post(URL).mock(return_value=httpx.Response(200, json={"language": "de", "segments": []}))
        job = await backend.submit(audio, _ts())
    result = await backend.get_result(job)
    assert result.utterances == []
    assert result.text == ""


@pytest.mark.asyncio
async def test_flat_segments_list_still_parsed(backend, audio):
    with respx.mock:
        respx.post(URL).mock(
            return_value=httpx.Response(200, json={"segments": [{"start": 0.0, "end": 1.0, "text": "Hi"}]})
        )
        job = await backend.submit(audio, _ts())
    result = await backend.get_result(job)
    assert [(u.start, u.end, u.text) for u in result.utterances] == [(0, 1000, "Hi")]


@pytest.mark.asyncio
async def test_http_status_error_list_detail(backend, audio):
    detail = [
        {"type": "enum", "loc": ["body", "language"], "msg": "Input should be 'de' or 'en'"},
        {"type": "missing", "loc": ["body", "file"], "msg": "Field required"},
    ]
    with respx.mock:
        respx.post(URL).mock(return_value=httpx.Response(422, json={"detail": detail}))
        job = await backend.submit(audio, _ts())
    status = await backend.get_status(job)
    assert status.status == "failed"
    assert status.error == "body.language: Input should be 'de' or 'en'; body.file: Field required"


@pytest.mark.asyncio
async def test_trailing_slash_in_asr_url(monkeypatch, audio):
    monkeypatch.setattr(settings, "ASR_URL", "http://asr.test/")
    monkeypatch.setattr(settings, "ASR_API_KEY", "")
    backend = WhisperXBackend()
    with respx.mock:
        route = respx.post(URL).mock(return_value=httpx.Response(200, json=PAYLOAD))
        await backend.submit(audio, _ts())
    assert str(route.calls.last.request.url) == "http://asr.test/v1/audio/transcriptions"


@pytest.mark.asyncio
async def test_submit_cancelled_leaves_no_status(backend, audio):
    """A delete mid-request cancels submit(); the job's in-memory status must not linger."""
    import asyncio
    from unittest.mock import patch

    from app.services.asr import whisperx as module

    started = asyncio.Event()

    async def _hang(file_path, ts):
        started.set()
        await asyncio.Event().wait()

    before = set(module._statuses)
    with patch.object(backend, "_call_whisperx", side_effect=_hang):
        task = asyncio.create_task(backend.submit(audio, _ts(request_id="txn-1")))
        await asyncio.wait_for(started.wait(), timeout=2)
        assert len(module._statuses) == len(before) + 1  # registered as processing
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert set(module._statuses) == before


@pytest.mark.asyncio
async def test_cleanup_drops_in_memory_entries(backend):
    """A task cancelled between submit() and get_result() (#309) must not leave the transcript behind."""
    from app.models import TranscriptionResult
    from app.services.asr import whisperx as module

    module._results["j1"] = TranscriptionResult(id="j1", status="completed", text="secret")
    module._statuses["j1"] = "completed"
    module._errors["j1"] = "x"
    await backend.cleanup("j1")
    assert "j1" not in module._results
    assert "j1" not in module._statuses
    assert "j1" not in module._errors
    await backend.cleanup("unknown")  # a job id it does not know is a no-op
