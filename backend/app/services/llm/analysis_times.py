"""Turn the times in an analysis reply into the milliseconds the app stores.

format_transcript_for_llm shows the model every line as "[HH:MM:SS] …" and the
analysis prompts ask for times copied in that format. Models copy a time
reliably but often get a conversion to milliseconds wrong, so it happens here.
"""

import re

_TIME = re.compile(r"\[?(?:(\d+):)?([0-5]?\d):([0-5]\d)(?:[.,](\d{1,3}))?\]?")


def _to_ms(value) -> int | None:
    """Milliseconds for "HH:MM:SS" or "MM:SS"; None if there is no readable time.

    A number is already in milliseconds: a custom prompt may still ask for them.
    """
    if isinstance(value, int | float):
        return round(value)
    match = _TIME.fullmatch(value.strip()) if isinstance(value, str) else None
    if match is None:
        return None
    hours, minutes, seconds, fraction = match.groups()
    return ((int(hours or 0) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int((fraction or "").ljust(3, "0"))


def analysis_times_to_ms(data: dict) -> dict:
    """Convert the known time fields of a final analysis reply in place.

    Only for the final reply: the replies for the parts of a long transcript go
    back to the model, which must see the format it is asked to answer in. A
    custom prompt can return any shape, so everything else is left alone.
    """

    def items(field: str) -> list[dict]:
        value = data.get(field)
        return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []

    for chapter in items("chapters"):
        times = {key: _to_ms(chapter[key]) for key in ("start_time", "end_time") if key in chapter}
        # Zero for both is how the frontend knows a chapter without a time.
        chapter.update(dict.fromkeys(times, 0) if None in times.values() else times)
    for field in ("key_points", "decisions", "action_items"):
        for item in items(field):
            if "timestamp" in item:
                item["timestamp"] = _to_ms(item["timestamp"])
    return data
