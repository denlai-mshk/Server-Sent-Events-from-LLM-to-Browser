"""Pydantic schemas for structured agent outputs."""
from typing import Literal
from pydantic import BaseModel, Field


WorkerName = Literal["Researcher", "Calculator", "Communicator", "Writer"]


class Task(BaseModel):
    id: str = Field(description="Short unique id like 't1', 't2'.")
    agent: WorkerName
    description: str = Field(description="What the worker should do, in one sentence.")
    depends_on: list[str] = Field(
        default_factory=list,
        description=(
            "Ids of earlier tasks whose runtime output this task needs as input. "
            "Leave empty when the task can run in parallel with its siblings."
        ),
    )


class TodoList(BaseModel):
    tasks: list[Task] = Field(default_factory=list)


class Critique(BaseModel):
    groundedness: int = Field(ge=1, le=5)
    accuracy: int = Field(ge=1, le=5)
    rationale: str
