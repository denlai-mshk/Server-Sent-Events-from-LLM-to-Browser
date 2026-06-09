"""SSE event helpers."""
import json
from dataclasses import dataclass
from typing import Any


@dataclass
class Event:
    type: str
    data: dict[str, Any]


def format_sse(ev: Event) -> str:
    return f"event: {ev.type}\ndata: {json.dumps(ev.data, ensure_ascii=False)}\n\n"


DONE = Event(type="done", data={})
