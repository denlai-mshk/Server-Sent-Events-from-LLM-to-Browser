"""Build the six agents used by the orchestrator."""
import yaml
from pathlib import Path
from agent_framework import Agent

from utils.user_functions_with_traces import (
    fetch_current_datetime,
    fetch_weather,
    send_email_using_recipient_name,
    convert_temperature,
)

_CFG_PATH = Path(__file__).resolve().parent.parent / "config" / "agentmember_instruction.yaml"

_TOOLS = {
    "fetch_current_datetime": fetch_current_datetime,
    "fetch_weather": fetch_weather,
    "send_email_using_recipient_name": send_email_using_recipient_name,
    "convert_temperature": convert_temperature,
}


def _load_config() -> dict:
    with open(_CFG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["agents"]


def build_agents(chat_client) -> dict:
    cfg = _load_config()

    def _make(name: str) -> Agent:
        spec = cfg[name]
        tools = [_TOOLS[fn] for fn in spec.get("user_functions", [])]
        return Agent(
            client=chat_client,
            instructions=spec["instructions"],
            name=name,
            tools=tools or None,
        )

    return {n: _make(n) for n in ("Planner", "Researcher", "Calculator", "Communicator", "Writer", "Summarizer", "Critic")}
