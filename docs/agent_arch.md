# Agent Architecture

This document describes the multi-agent system that powers the
`POST /agent/stream` SSE endpoint. It explains the roles of each agent, how
the orchestrator wires them together, the data flow between them, and the
runtime concurrency model.

---

## 1. Roles at a glance

The system uses **seven agents**, each a thin wrapper around the same
`OpenAIChatCompletionClient` (Azure OpenAI via APIM). Roles split into three
tiers: orchestration, work, and quality.

| Tier            | Agent        | Output type                  | Tools                              | Streams? |
| --------------- | ------------ | ---------------------------- | ---------------------------------- | -------- |
| Orchestration   | Planner      | Structured `TodoList` JSON   | none                               | no       |
| Work (worker)   | Researcher   | Free text (Markdown)         | `fetch_current_datetime`, `fetch_weather` | yes |
| Work (worker)   | Calculator   | Free text (Markdown)         | `convert_temperature`              | yes      |
| Work (worker)   | Communicator | Free text (Markdown)         | `send_email_using_recipient_name`  | yes      |
| Work (worker)   | Writer       | Long-form Markdown prose     | none                               | yes      |
| Quality         | Summarizer   | Free text (Markdown)         | none                               | yes      |
| Quality         | Critic       | Structured `Critique` JSON   | none                               | no       |

All agent instructions live in
[backend/config/agentmember_instruction.yaml](../backend/config/agentmember_instruction.yaml).
All agents are constructed in
[backend/agents/factory.py](../backend/agents/factory.py) by `build_agents()`.

---

## 2. Pipeline overview

Steps with the same prefix number share a dependency tier. **Step 1** must
finish before **Step 2**; within Step 2, the lettered substeps (`2a`, `2b`,
`2c`, …) fan out concurrently in the same wave. Substeps that depend on an
earlier sibling (e.g. `2d` needs `2a`) execute in a later wave but keep the
same Step 2 prefix because they belong to the worker tier.

> **Planner vs. wave scheduler.** The **Planner** is an LLM agent
> (one of the seven in section 1) that decides *what* tasks to run and emits
> a `TodoList`. The **wave scheduler** is the orchestrator's `while` loop
> inside [`run_workflow`](../backend/utils/workflow.py) (see section 5) that
> decides *when* each task runs based on `depends_on`. It is runtime code,
> not an agent. The diagram shows it as a diamond node to make the hand-off
> explicit.

```mermaid
flowchart TD
    U([User message]) --> P

    subgraph S1["Step 1 — Plan"]
        P["<b>Planner</b> (Agent)<br/><i>structured TodoList</i>"]
    end

    P -->|TodoList JSON| D{{"Wave scheduler<br/><i>run_workflow loop<br/>(orchestrator code, not an agent)</i>"}}

    subgraph S2["Step 2 — Workers (fan-out, dependency-aware)"]
        direction TB
        subgraph W1["Wave 1 — depends_on = []  (run in parallel)"]
            direction LR
            R["Step 2a · <b>Researcher</b> (Agent)<br/>fetch_current_datetime<br/>fetch_weather"]
            C["Step 2b · <b>Communicator</b> (Agent)<br/>send_email_using_recipient_name"]
            W["Step 2c · <b>Writer</b> (Agent)<br/><i>long-form prose, slow stream</i>"]
        end
        subgraph W2["Wave 2 — depends_on = [2a] (runs after 2a)"]
            CA["Step 2d · <b>Calculator</b> (Agent)<br/>convert_temperature"]
        end
        W1 -. parent results injected as context .-> W2
    end

    D --> R
    D --> C
    D --> W
    R -. t1 result .-> CA

    R --> J["Collected worker results<br/>(worker_blob)"]
    C --> J
    W --> J
    CA --> J

    J --> SUM

    subgraph S3["Step 3 — Summarize"]
        SUM["<b>Summarizer</b> (Agent)<br/><i>streams final answer</i>"]
    end

    SUM -->|final answer text| CR

    subgraph S4["Step 4 — Critique"]
        CR["<b>Critic</b> (Agent)<br/><i>structured Critique</i><br/>groundedness · accuracy"]
    end

    CR --> PERSIST["Step 5 — Persist turn<br/>(user msg + final answer)"]
    PERSIST --> OUT([SSE 'done'])

    %% SSE side-channel
    P -. plan event .-> SSE[/asyncio.Queue → SSE stream/]
    R -. task_started / task_token / task_completed .-> SSE
    C -. task_started / task_token / task_completed .-> SSE
    W -. task_started / task_token / task_completed .-> SSE
    CA -. task_started / task_token / task_completed .-> SSE
    SUM -. summary_token / summary_completed .-> SSE
    CR -. critique event .-> SSE
    OUT -. done event .-> SSE
    SSE --> FE([Streamlit frontend])

    classDef step1 fill:#e3f2fd,stroke:#1976d2,stroke-width:1px;
    classDef step2 fill:#fff3e0,stroke:#f57c00,stroke-width:1px;
    classDef step3 fill:#e8f5e9,stroke:#388e3c,stroke-width:1px;
    classDef step4 fill:#f3e5f5,stroke:#7b1fa2,stroke-width:1px;
    classDef step5 fill:#fce4ec,stroke:#c2185b,stroke-width:1px;
    class P step1;
    class R,C,W,CA step2;
    class SUM step3;
    class CR step4;
    class PERSIST,OUT step5;
```

Legend for the step labels (the example shows the four-task plan from
section 5; in any given run only the workers the Planner picked are
dispatched):

| Step  | Tier            | Agent / action          | Concurrency |
| ----- | --------------- | ----------------------- | ----------- |
| 1     | Orchestration   | Planner                 | sequential  |
| 2a    | Worker (wave 1) | Researcher              | parallel with 2b, 2c |
| 2b    | Worker (wave 1) | Communicator            | parallel with 2a, 2c |
| 2c    | Worker (wave 1) | Writer                  | parallel with 2a, 2b |
| 2d    | Worker (wave 2) | Calculator (`depends_on=[2a]`) | runs after 2a, may overlap 2b/2c |
| 3     | Quality         | Summarizer              | sequential, streams |
| 4     | Quality         | Critic                  | sequential  |
| 5     | Persistence     | thread_store + SSE done | sequential  |

The orchestrator that drives this graph is
[`run_workflow`](../backend/utils/workflow.py) in `backend/utils/workflow.py`.
It is *not* a static graph — the Planner emits the to-do list at runtime, and
the scheduler then dispatches whichever subset of workers is needed. Step 2's
substep letters in this diagram are illustrative; at runtime the wave
scheduler assigns `t1`, `t2`, … in plan order.

---

## 3. Agent responsibilities

### Planner (orchestrator entry point)

- **Input**: user message + prior turn history.
- **Output**: `TodoList` Pydantic model: `tasks: list[Task]` where each `Task`
  has `id`, `agent`, `description`, and `depends_on: list[str]`.
- **Key behavior**: chooses 1–4 tasks, assigns each to exactly one worker, and
  declares `depends_on` only when one task literally needs another's runtime
  output. Tasks with no real dependency MUST have `depends_on: []` so they
  run in parallel.
- **Schema**:
  [`TodoList`](../backend/agents/schemas.py) (enforced via
  `options={"response_format": TodoList}` in `_plan`).

### Researcher

- **Tools**: `fetch_current_datetime`, `fetch_weather`.
- **Job**: answer factual look-ups about time and weather.
- **Demo touch**: wraps live values in Markdown bold (e.g.
  `**22 °C**`, `**2026-06-05 14:32 JST**`) so the UI emphasises real-time
  facts. Streams tokens to the SSE queue as they are generated.

### Calculator

- **Tools**: `convert_temperature`.
- **Job**: deterministic math, currently temperature conversion.
- **Typical dependency**: when the user asks "convert that to Fahrenheit",
  the Planner sets `depends_on: ["t1"]` so the Calculator runs in wave 2 with
  the Researcher's actual °C value injected into its prompt.

### Communicator

- **Tools**: `send_email_using_recipient_name`.
- **Job**: draft and send outbound email; confirm what was sent.
- Always independent — runs in wave 1 alongside the Researcher.

### Writer

- **Tools**: none.
- **Job**: long-form prose (essays, blog posts, reports). Targets ~1500 words
  unless the user specifies otherwise. Uses Markdown `##` headings.
- **Demo touch**: streams continuously for ~30 s — it is the *slow* worker in
  the parallel wave, which is exactly the point. Fast workers tick ✅ while
  the Writer is still streaming.

### Summarizer

- **Tools**: none.
- **Input**: original user message + concatenated worker outputs.
- **Output**: a single final answer for the user, streamed token by token.
- **Behaviour**: when a Writer worker produced long-form prose, the
  Summarizer folds that prose verbatim into the body and weaves short
  factual results (time, weather, conversions, email confirmations) in
  naturally. Preserves any Markdown bold the workers used.

### Critic

- **Tools**: none.
- **Input**: user question + worker results + Summarizer's final answer.
- **Output**: structured
  [`Critique`](../backend/agents/schemas.py) with `groundedness` (1–5),
  `accuracy` (1–5), and a one-sentence `rationale`. Non-streaming.

---

## 4. Data structures

```text
TodoList                          Critique
└── tasks: list[Task]             ├── groundedness: 1..5
                                  ├── accuracy: 1..5
Task                              └── rationale: str
├── id: "t1" | "t2" | ...
├── agent: Researcher | Calculator | Communicator | Writer
├── description: str
└── depends_on: list[str]
```

Both `TodoList` and `Critique` are enforced as structured outputs through
the underlying chat client's `response_format` option, so the orchestrator
can rely on parsed objects rather than parsing free text.

---

## 5. Dependency-aware wave scheduler

The orchestrator does NOT use a fixed `Planner → all-workers-in-parallel →
Summarizer → Critic` graph. The middle stage is dynamic.

```python
pending = list(plan.tasks)
worker_results = {}
while pending:
    ready = [t for t in pending if all(d in worker_results for d in t.depends_on)]
    if not ready:
        raise RuntimeError("unsatisfiable dependencies")
    outputs = await asyncio.gather(
        *[_run_worker(agents[t.agent], t, queue, worker_results) for t in ready]
    )
    for task, out in zip(ready, outputs):
        worker_results[task.id] = out
    pending = [t for t in pending if t.id not in worker_results]
```

Key properties:

- **Per wave**, all currently-ready tasks fan out via `asyncio.gather`.
- **Dependent tasks** wait one wave; when they start, their parent results
  are injected into the prompt as:

  ```text
  Context from prior tasks:
  [t1] <Researcher's full text>

  Your task: <task.description>
  ```

- **Cycle / missing parent**: if a wave produces zero ready tasks while
  pending is non-empty, the orchestrator raises and the `error` SSE event is
  emitted with the blocked-task list.

### Example: 4-task plan

```mermaid
sequenceDiagram
    participant Sched as Wave scheduler
    participant R as <b>Researcher</b> (Agent)
    participant Cm as <b>Communicator</b> (Agent)
    participant W as <b>Writer</b> (Agent)
    participant Ca as <b>Calculator</b> (Agent)

    Note over Sched: wave 1 (deps: none)
    par
        Sched->>R: t1 fetch Tokyo weather
        Sched->>Cm: t3 email Alice
        Sched->>W: t4 write 1500-word post
    end
    R-->>Sched: task_completed t1 ("**22 °C**")
    Cm-->>Sched: task_completed t3
    Note over Sched: wave 2 (t2.depends_on=[t1])
    Sched->>Ca: t2 convert 22 °C → °F (with t1 context)
    Ca-->>Sched: task_completed t2
    W-->>Sched: task_completed t4 (much later)
    Note over Sched: all done → Summarizer → Critic
```

The Calculator is **idle until the Researcher finishes**, which is why it can
report a real value rather than hallucinating "I don't have real-time data".

---

## 6. Streaming model (SSE)

The workflow code is doing two things at once:

1. **Data path** — `await` worker `.run(...)` calls; aggregate their final
   text into `worker_results` for the next stage.
2. **Event path** — push fine-grained events into a shared `asyncio.Queue`.

The FastAPI endpoint owns the queue, runs `run_workflow` as a background
task, and yields SSE frames as events arrive:

```mermaid
flowchart LR
    WF[run_workflow coroutine] -- Event objects --> Q[asyncio.Queue]
    Q -- yield --> SSE[StreamingResponse<br/>text/event-stream]
    SSE --> FE[Streamlit frontend]
```

### Event types

| Event              | Emitted by                       | Payload                              |
| ------------------ | -------------------------------- | ------------------------------------ |
| `thread_id`        | endpoint, on first event         | `{thread_id}`                        |
| `plan`             | after Planner                    | `{tasks: [...]}` (full TodoList)     |
| `task_started`     | `_run_worker` entry              | `{task_id, agent}`                   |
| `task_token`       | `_run_worker` per stream chunk   | `{task_id, delta}`                   |
| `task_completed`   | `_run_worker` exit               | `{task_id, result}`                  |
| `summary_token`    | `_summarize` per stream chunk    | `{delta}`                            |
| `summary_completed`| `_summarize` exit                | `{text}`                             |
| `critique`         | after Critic                     | `{groundedness, accuracy, rationale}`|
| `error`            | exception path                   | `{message}`                          |
| `done`             | `finally` block                  | `{}` (stream terminator)             |

Because every worker pushes `task_token` events independently, the frontend
can render concurrent expanders that fill in at their own pace. The Writer's
slow stream does not block the Summarizer logic — the Summarizer only starts
once all workers have hit `task_completed`, but `task_token` events from any
worker can interleave with each other freely while that is happening.

---

## 7. Conversation memory

Each turn the orchestrator persists only the **user message** and the
**Summarizer's final answer** into `thread_store` keyed by `thread_id`. The
Planner reads that history on the next turn so the system can follow up
("now do the same for Paris"). Worker traces and Critic scores are not
stored — this keeps the context lean and the Planner focused on
user-visible intent.

---

## 8. Why this shape

- **Planner / worker / summarizer split** mirrors the classic
  orchestrator-worker pattern. The Planner reasons about *what* to do; the
  workers reason about *how*; the Summarizer reasons about *how to present*.
- **Worker specialization with tools** keeps each agent's prompt small and
  its tool surface tight, which improves both latency and tool-call accuracy.
- **Dependency-aware fan-out** is a single, generic capability that emerges
  from one schema field (`depends_on`). It avoids hardcoding any
  worker-to-worker edges in code, so adding a new worker requires only a
  YAML entry and (if it has tools) a `_TOOLS` registration.
- **LLM-as-judge Critic** gives the demo a visible quality signal without
  pulling in a separate evaluation framework.
- **Streaming everywhere** — workers, Summarizer — lets the UI show progress
  while the slow Writer is still composing, which is the visual hook for
  the demo.

---

## 9. Where to look in the code

| Concern                       | File                                                                   |
| ----------------------------- | ---------------------------------------------------------------------- |
| Agent construction            | [backend/agents/factory.py](../backend/agents/factory.py)              |
| Agent prompts + tool bindings | [backend/config/agentmember_instruction.yaml](../backend/config/agentmember_instruction.yaml) |
| Structured-output schemas     | [backend/agents/schemas.py](../backend/agents/schemas.py)              |
| Orchestrator + wave scheduler | [backend/utils/workflow.py](../backend/utils/workflow.py)              |
| SSE endpoint + event framing  | [backend/main.py](../backend/main.py), [backend/utils/sse.py](../backend/utils/sse.py) |
| Tool implementations          | [backend/utils/user_functions_with_traces.py](../backend/utils/user_functions_with_traces.py) |
| Chat-client factory           | [backend/utils/llm_client.py](../backend/utils/llm_client.py)          |
| Per-thread history store      | [backend/utils/thread_store.py](../backend/utils/thread_store.py)      |
| Streamlit SSE consumer / UI   | [frontend/main.py](../frontend/main.py)                                |
