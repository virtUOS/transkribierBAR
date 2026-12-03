"""Transcript formats, byte for byte as the browser renders them (frontend/src/utils/transcriptFormats.ts).

The export endpoint and the automatic Seafile copy use these; the browser's downloads and
manual save use its own. Both are tested against frontend/src/utils/transcriptFormats.fixture.json,
so a file has the same content whichever path wrote it (#362).
"""

import json

from app.models import Utterance


def _format_srt_timestamp(ms: int) -> str:
    s, ms_rem = divmod(ms, 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(ms_rem):03d}"


def _format_vtt_timestamp(ms: int) -> str:
    return _format_srt_timestamp(ms).replace(",", ".")


def _speaker_label(speaker: str | None, mappings: dict[str, str] | None) -> str:
    """The name shown for a speaker: its mapped name, or the label when it has none (or an empty one)."""
    if not speaker:
        return ""
    return (mappings or {}).get(speaker) or speaker


def _cue_text(utt: Utterance, mappings: dict[str, str] | None) -> str:
    label = _speaker_label(utt.speaker, mappings)
    return f"[{label}]: {utt.text}" if label else utt.text


def generate_srt(utterances: list[Utterance], speaker_mappings: dict[str, str] | None = None) -> str:
    return "\n\n".join(
        f"{i}\n{_format_srt_timestamp(u.start)} --> {_format_srt_timestamp(u.end)}\n{_cue_text(u, speaker_mappings)}"
        for i, u in enumerate(utterances, 1)
    )


def generate_vtt(utterances: list[Utterance], speaker_mappings: dict[str, str] | None = None) -> str:
    cues = "\n\n".join(
        f"{_format_vtt_timestamp(u.start)} --> {_format_vtt_timestamp(u.end)}\n{_cue_text(u, speaker_mappings)}"
        for u in utterances
    )
    return f"WEBVTT\n\n{cues}"


def generate_txt(utterances: list[Utterance], speaker_mappings: dict[str, str] | None = None) -> str:
    lines = []
    for u in utterances:
        label = _speaker_label(u.speaker, speaker_mappings)
        lines.append(f"{label}: {u.text}" if label else u.text)
    return "\n".join(lines)


def generate_json(utterances: list[Utterance], speaker_mappings: dict[str, str] | None = None) -> str:
    # ensure_ascii=False: JSON.stringify writes non-ASCII characters as they are.
    return json.dumps(
        [
            {
                "start": u.start,
                "end": u.end,
                "text": u.text,
                "speaker": _speaker_label(u.speaker, speaker_mappings) or u.speaker,
            }
            for u in utterances
        ],
        indent=2,
        ensure_ascii=False,
    )
