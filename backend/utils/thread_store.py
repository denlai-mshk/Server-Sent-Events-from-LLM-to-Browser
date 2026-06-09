"""In-memory conversation store keyed by thread_id."""
from typing import Dict, List
from agent_framework import Message

_STORE: Dict[str, List[Message]] = {}


def get_history(thread_id: str) -> List[Message]:
    return _STORE.setdefault(thread_id, [])


def append(thread_id: str, *messages: Message) -> None:
    _STORE.setdefault(thread_id, []).extend(messages)
