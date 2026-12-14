from __future__ import annotations

TITLE_RECORD = "custom-title"


def title_in(record: dict) -> str | None:
    if record.get("type") != TITLE_RECORD:
        return None
    return str(record.get("customTitle") or "")
