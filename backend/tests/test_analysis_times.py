"""Analysis times: the model copies HH:MM:SS from the transcript, the app stores milliseconds.

The transcript shows every line as "[HH:MM:SS] speaker: text". Asking the model
to turn that into milliseconds itself went wrong often (seconds instead of
milliseconds, minutes read as seconds), so the conversion happens in code.
"""

import copy
import json
from unittest.mock import AsyncMock, patch

import pytest

from app.models import ChapterHint
from app.services.llm.openai import OpenAIProvider
from app.services.llm.prompt import ANALYSIS_TEMPLATES, build_analysis_system_prompt, build_consolidation_prompt
from tests.test_analysis_api import _client
from tests.test_analysis_output_limit import _setup


def _provider(*replies):
    provider = OpenAIProvider()
    provider._json_chat = AsyncMock(side_effect=list(replies))
    return provider


def _chapter(start, end, title="c"):
    return {"title": title, "start_time": start, "end_time": end, "summary": "s"}


def _protocol(timestamp):
    return {
        "title": "Meeting",
        "participants": ["Ann"],
        "key_points": [{"topic": "t", "speaker": "Ann", "timestamp": timestamp, "content": "c"}],
        "decisions": [{"decision": "d", "timestamp": timestamp}],
        "action_items": [{"task": "t", "assignee": "Ann", "timestamp": timestamp}],
    }


@pytest.mark.parametrize("template", list(ANALYSIS_TEMPLATES))
def test_prompt_asks_for_the_transcripts_own_time_format(template):
    prompt, _ = build_analysis_system_prompt(template_name=template)
    assert "HH:MM:SS" in prompt
    assert "millisecond" not in prompt


def test_hints_without_a_match_get_zero_in_the_same_format():
    prompt, _ = build_analysis_system_prompt(template_name="summary", chapter_hints=[ChapterHint(title="Budget")])
    assert "both set to 00:00:00" in prompt


@pytest.mark.asyncio
async def test_summary_chapter_times_become_milliseconds():
    provider = _provider(
        {"summary": "s", "chapters": [_chapter("00:00:00", "00:06:14"), _chapter("00:06:14", "01:02:05")]}
    )
    result = await provider.generate_summary("[00:00:00] Hello")
    assert [(c.start_time, c.end_time) for c in result.chapters] == [(0, 374_000), (374_000, 3_725_000)]


@pytest.mark.asyncio
async def test_protocol_times_become_milliseconds():
    result = await _provider(_protocol("00:06:14")).generate_protocol("[00:00:00] Ann: Hello")
    assert result.key_points[0].timestamp == 374_000
    assert result.decisions[0].timestamp == 374_000
    assert result.action_items[0].timestamp == 374_000


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("[00:06:14]", 374_000),
        (" 00:06:14 ", 374_000),
        ("06:14", 374_000),
        ("00:06:14.5", 374_500),
        ("00:06:14,250", 374_250),
        ("125:00:01", 450_001_000),
        (374_000, 374_000),
        (374_000.4, 374_000),
        (None, None),
        ("", None),
        ("unknown", None),
        ("00:99:14", None),
    ],
)
async def test_time_spellings(reply, expected):
    result = await _provider(_protocol(reply)).generate_protocol("[00:00:00] Ann: Hello")
    assert result.key_points[0].timestamp == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(("start", "end"), [("start", "00:06:14"), ("00:06:14", None)])
async def test_chapter_with_an_unreadable_time_shows_none(start, end):
    """0/0 is what the frontend shows as a chapter without a time."""
    result = await _provider({"summary": "s", "chapters": [_chapter(start, end)]}).generate_summary("[00:00:00] Hello")
    assert (result.chapters[0].start_time, result.chapters[0].end_time) == (0, 0)


@pytest.mark.asyncio
async def test_consolidation_sees_the_chunks_times_in_the_format_it_must_answer_in():
    chunk = {"summary": "s", "chapters": [_chapter("00:06:14", "00:07:00")]}
    expected = build_consolidation_prompt("\n\n---\n\n".join([json.dumps(chunk)] * 2))
    provider = _provider(*(copy.deepcopy(chunk) for _ in range(3)))
    with patch("app.services.llm.base.chunk_transcript", return_value=["a", "b"]):
        result = await provider.generate_summary("long")
    consolidation = provider._json_chat.await_args_list[2].args[1]
    assert consolidation == expected
    assert result.chapters[0].start_time == 374_000


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("txn_id", "body"),
    [
        ("t-times-agenda", {"template": "agenda", "agenda": "1. Budget"}),
        ("t-times-custom", {"template": "summary", "custom_prompt": "Chapters, please"}),
    ],
)
async def test_directly_returned_results_are_converted_and_stored_in_milliseconds(txn_id, body):
    provider = _provider({"summary": "s", "chapters": [_chapter("00:00:05", "00:06:14")]})
    async with _client() as client:
        await _setup(client, txn_id)
        with patch("app.routers.analysis.get_llm_provider", return_value=provider):
            created = await client.post(f"/api/analysis/{txn_id}", json=body)
        assert created.status_code == 200
        stored = await client.get(f"/api/analysis/{txn_id}/{created.json()['id']}")
    for data in (created.json(), stored.json()):
        assert (data["chapters"][0]["start_time"], data["chapters"][0]["end_time"]) == (5_000, 374_000)


@pytest.mark.asyncio
async def test_custom_result_of_another_shape_is_left_alone():
    reply = {"chapters": "none", "key_points": ["a", {"point": "b"}], "timestamp": "00:06:14", "answer": 42}
    async with _client() as client:
        await _setup(client, "t-times-shape")
        with patch("app.routers.analysis.get_llm_provider", return_value=_provider(dict(reply))):
            resp = await client.post("/api/analysis/t-times-shape", json={"custom_prompt": "Do X"})
    assert resp.status_code == 200
    assert {k: resp.json()[k] for k in reply} == reply
