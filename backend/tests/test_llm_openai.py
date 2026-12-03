import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.llm.openai import OpenAIProvider


@pytest.mark.asyncio
async def test_generate_summary_parses_response():
    provider = OpenAIProvider()

    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = json.dumps(
        {
            "summary": "Test summary",
            "chapters": [{"title": "Intro", "start_time": 0, "end_time": 60000, "summary": "Introduction"}],
        }
    )

    with patch.object(provider, "_client") as mock_client:
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        result = await provider.generate_summary("[00:00:00] Hello world")

    assert result.summary == "Test summary"
    assert len(result.chapters) == 1
    assert result.chapters[0].title == "Intro"


@pytest.mark.asyncio
async def test_generate_protocol_parses_response():
    provider = OpenAIProvider()

    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = json.dumps(
        {
            "title": "Weekly Standup",
            "participants": ["Alice", "Bob"],
            "key_points": [{"topic": "Sprint progress", "speaker": "Alice", "timestamp": 5000, "content": "On track"}],
            "decisions": [{"decision": "Ship on Friday", "timestamp": 30000}],
            "action_items": [{"task": "Update docs", "assignee": "Bob", "timestamp": 45000}],
        }
    )

    with patch.object(provider, "_client") as mock_client:
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        result = await provider.generate_protocol("[00:00:00] Alice: Hello")

    assert result.title == "Weekly Standup"
    assert len(result.participants) == 2
    assert len(result.key_points) == 1
    assert result.key_points[0].speaker == "Alice"
    assert len(result.decisions) == 1
    assert len(result.action_items) == 1


@pytest.mark.asyncio
async def test_generate_refinement_parses_response():
    provider = OpenAIProvider()

    utterances = [
        {"start": 0, "end": 3000, "text": "Helo world", "speaker": "Speaker 1"},
        {"start": 3000, "end": 6000, "text": "This is a test", "speaker": "Speaker 2"},
    ]

    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = json.dumps(
        {
            "utterances": [
                {"start": 0, "end": 3000, "text": "Hello world", "speaker": "Speaker 1"},
                {"start": 3000, "end": 6000, "text": "This is a test", "speaker": "Speaker 2"},
            ],
            "changes_summary": "Fixed typo in first utterance",
        }
    )

    with patch.object(provider, "_client") as mock_client:
        mock_client.chat.completions.create = AsyncMock(return_value=mock_response)
        result = await provider.generate_refinement(json.dumps(utterances))

    assert len(result.utterances) == 2
    assert result.utterances[0].text == "Hello world"
    assert result.changes_summary == "Fixed typo in first utterance"
