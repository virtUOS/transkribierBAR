import json
from pathlib import Path

import pytest

from app.models import Utterance
from app.services.formats import generate_json, generate_srt, generate_txt, generate_vtt

# The browser renders the same formats (frontend/src/utils/transcriptFormats.ts) and is
# tested against this fixture too, so the export endpoint, the automatic Seafile copy and
# the browser's downloads and manual save all write identical files (#362).
FIXTURE = Path(__file__).resolve().parents[2] / "frontend" / "src" / "utils" / "transcriptFormats.fixture.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
GENERATORS = {"txt": generate_txt, "srt": generate_srt, "vtt": generate_vtt, "json": generate_json}


@pytest.mark.parametrize(
    ("case", "fmt"),
    [(c, fmt) for c in CASES for fmt in c["expected"]],
    ids=[f"{fmt}: {c['name']}" for c in CASES for fmt in c["expected"]],
)
def test_matches_the_browser_rendering(case, fmt):
    utterances = [Utterance(**u) for u in case["utterances"]]
    assert GENERATORS[fmt](utterances, case["mappings"]) == case["expected"][fmt]


def test_without_mappings_uses_the_labels():
    utterances = [
        Utterance(start=0, end=1000, text="Hi", speaker="SPEAKER_00"),
        Utterance(start=1000, end=2000, text="Ho"),
    ]
    assert generate_txt(utterances) == "SPEAKER_00: Hi\nHo"
    assert generate_srt(utterances) == (
        "1\n00:00:00,000 --> 00:00:01,000\n[SPEAKER_00]: Hi\n\n2\n00:00:01,000 --> 00:00:02,000\nHo"
    )
