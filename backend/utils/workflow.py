"""Orchestrator: planner -> concurrent workers -> summarizer -> critic.

The workflow streams events through a shared asyncio.Queue out-of-band from
the data path, so that the FastAPI SSE generator can forward token-level
updates from every worker concurrently while the actual data path waits for
each stage to complete before advancing.
"""
import asyncio
import logging
import yaml
from pathlib import Path
from typing import Any

from agent_framework import Message

from agents.schemas import TodoList, Critique, Task
from utils.sse import Event
from utils import thread_store

logger = logging.getLogger(__name__)

_CFG_PATH = Path(__file__).resolve().parent.parent / "config" / "agent_team_config.yaml"
with open(_CFG_PATH, "r", encoding="utf-8") as f:
    _CFG = yaml.safe_load(f)


def _result_value(result, model_cls):
    """Extract a structured-output instance from an AgentResponse."""
    value = getattr(result, "value", None)
    if isinstance(value, model_cls):
        return value
    text = getattr(result, "text", None) or str(result)
    return model_cls.model_validate_json(text)


async def _plan(planner, user_message: str, history: list[Message]) -> TodoList:
    prompt = _CFG["PLANNER_USER_TEMPLATE"].format(user_message=user_message)
    messages = list(history) + [Message(role="user", contents=[prompt])]
    result = await planner.run(messages, options={"response_format": TodoList})
    return _result_value(result, TodoList)


async def _run_worker(
    worker,
    task: Task,
    queue: asyncio.Queue,
    parent_results: dict[str, str] | None = None,
) -> str:
    await queue.put(Event("task_started", {"task_id": task.id, "agent": task.agent}))
    if task.depends_on and parent_results:
        context_blocks = "\n\n".join(
            f"[{pid}] {parent_results[pid]}" for pid in task.depends_on if pid in parent_results
        )
        prompt = (
            "Context from prior tasks:\n"
            f"{context_blocks}\n\n"
            f"Your task: {task.description}"
        )
    else:
        prompt = task.description
    chunks: list[str] = []
    try:
        stream = worker.run(prompt, stream=True)
        async for chunk in stream:
            text = getattr(chunk, "text", None)
            if text:
                chunks.append(text)
                await queue.put(Event("task_token", {"task_id": task.id, "delta": text}))
    except Exception as exc:  # noqa: BLE001
        logger.exception("worker %s/%s failed", task.agent, task.id)
        msg = f"[{task.agent} error: {exc}]"
        chunks.append(msg)
        await queue.put(Event("task_token", {"task_id": task.id, "delta": msg}))
    result = "".join(chunks).strip()
    await queue.put(Event("task_completed", {"task_id": task.id, "result": result}))
    return result


async def _summarize(summarizer, user_message: str, worker_blob: str, queue: asyncio.Queue) -> str:
    prompt = (
        f"User question:\n{user_message}\n\n"
        f"Worker results:\n{worker_blob}\n\n"
        "Write the final answer for the user now."
    )
    chunks: list[str] = []
    stream = summarizer.run(prompt, stream=True)
    async for chunk in stream:
        text = getattr(chunk, "text", None)
        if text:
            chunks.append(text)
            await queue.put(Event("summary_token", {"delta": text}))
    final = "".join(chunks).strip()
    await queue.put(Event("summary_completed", {"text": final}))
    return final


async def _critique(critic, user_message: str, worker_blob: str, final_answer: str) -> Critique:
    prompt = _CFG["CRITIC_USER_TEMPLATE"].format(
        user_message=user_message,
        worker_results=worker_blob,
        final_answer=final_answer,
    )
    result = await critic.run(prompt, options={"response_format": Critique})
    return _result_value(result, Critique)


async def run_workflow(
    agents: dict[str, Any],
    user_message: str,
    thread_id: str,
    queue: asyncio.Queue,
) -> None:
    """Drive the full pipeline; pushes Events into queue and a final 'done'."""
    try:
        history = thread_store.get_history(thread_id)

        # 1. Plan
        plan = await _plan(agents["Planner"], user_message, history)
        await queue.put(Event("plan", {"tasks": [t.model_dump() for t in plan.tasks]}))

        # 2. Workers in dependency-aware waves: tasks with no unmet deps run in
        # parallel; dependents wait one wave and receive parent results as
        # context in their prompt.
        worker_results: dict[str, str] = {}
        pending: list[Task] = list(plan.tasks)
        while pending:
            ready = [t for t in pending if all(d in worker_results for d in t.depends_on)]
            if not ready:
                blocked = ", ".join(
                    f"{t.id}(needs {t.depends_on})" for t in pending
                )
                raise RuntimeError(
                    f"Planner produced unsatisfiable task dependencies: {blocked}"
                )
            outputs = await asyncio.gather(
                *[_run_worker(agents[t.agent], t, queue, worker_results) for t in ready]
            )
            for task, out in zip(ready, outputs):
                worker_results[task.id] = out
            pending = [t for t in pending if t.id not in worker_results]

        worker_blob = (
            "\n\n".join(
                f"[{t.agent} / {t.id}] {t.description}\n{worker_results[t.id]}"
                for t in plan.tasks
            )
            or "(no workers were dispatched; answer from general knowledge)"
        )

        # 3. Summarize (streaming)
        final_answer = await _summarize(agents["Summarizer"], user_message, worker_blob, queue)

        # 4. Critique
        critique = await _critique(agents["Critic"], user_message, worker_blob, final_answer)
        await queue.put(Event("critique", critique.model_dump()))

        # 5. Persist this turn (only user + final answer to keep context lean)
        thread_store.append(
            thread_id,
            Message(role="user", contents=[user_message]),
            Message(role="assistant", contents=[final_answer]),
        )

    except Exception as exc:  # noqa: BLE001
        logger.exception("workflow failed: %s", exc)
        await queue.put(Event("error", {"message": str(exc)}))
    finally:
        await queue.put(Event("done", {}))
