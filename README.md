# End-to-End Server-Sent Events from LLM to Browser — A Multi-Agent Reference

**Microsoft Agent Framework + Streamlit + FastAPI + Azure API Management (SSE streaming end-to-end)**

![cover](/assets/cover.png)

A reference implementation of a **streaming, multi-agent** application. A Streamlit frontend speaks to a FastAPI backend through **Azure API Management acting as an AI gateway**; the backend orchestrates a Planner → dependency-aware Workers → Summarizer → Critic pipeline built on the **Microsoft Agent Framework (MAF)**, and reaches Azure OpenAI through the same APIM gateway. Every stage streams **Server-Sent Events (SSE)** end-to-end — APIM forwards the SSE response unchanged, so the user sees the plan, every worker's token-by-token output, the synthesized final answer, and a groundedness/accuracy critique render live.

---

## High-Level Architecture

```mermaid
flowchart LR
    U([User browser]) -->|HTTPS| FE[Streamlit Frontend<br/>SSE consumer]
    FE -->|POST /agent/stream<br/>text/event-stream| GW1[APIM<br/>AI Gateway]
    GW1 -->|forwards SSE response| FE
    GW1 --> BE[FastAPI Backend<br/>Microsoft Agent Framework]
    BE -->|Chat Completions<br/>chunked streaming| GW2[APIM<br/>AI Gateway]
    GW2 --> AOAI[(Azure OpenAI<br/>gpt-4o)]
    AOAI -->|stream chunks| GW2
    GW2 --> BE
    BE -->|SSE events| GW1
```

**End-to-end flow.** The user's browser hits the Streamlit frontend; the frontend POSTs to **APIM**, which forwards to the backend; the backend's orchestrator produces a plan, runs workers, and asks Azure OpenAI for streamed completions — again **through APIM** — for every agent stage. Token chunks bubble back up the same chain. The connection between every hop is held open for the full duration of the turn, so the user sees the answer being composed in real time.

**Why APIM as the AI gateway.** APIM sits in front of both directions of traffic:

- **Front door (frontend → backend):** terminates TLS, presents the SSE endpoint as a managed API, applies subscription-key auth, rate limits, CORS, and request logging without any backend code changes.
- **AI back door (backend → Azure OpenAI):** lets the backend hold one configuration (`AZURE_OPENAI_ENDPOINT=https://<apim-host>/`) while APIM enforces token quotas, performs key-based authentication to AOAI, and (optionally) load-balances across multiple AOAI deployments or regions.
- **SSE-transparent.** APIM proxies `text/event-stream` responses without buffering, so every SSE event (`plan`, `task_started`, `task_token`, `task_completed`, `summary_token`, `summary_completed`, `critique`, `error`, `done`) reaches the frontend with the same latency it had inside the backend.

---

## Agentic Pipeline

```mermaid
flowchart TD
    Q[User question] --> P[Planner]
    P -->|TodoList JSON| S{Dependency-aware<br/>wave scheduler}
    S -->|wave 1, parallel| R[Researcher]
    S -->|wave 1, parallel| Cm[Communicator]
    S -->|wave 1, parallel| W[Writer]
    S -.->|wave 2, needs Researcher| Ca[Calculator]
    R --> J[Worker results]
    Cm --> J
    W --> J
    Ca --> J
    J --> Sm[Summarizer]
    Sm --> Cr[Critic]
    Cr --> D[Final answer + score]
```

| Tier          | Agent        | Output                    | Tools                                     | Streams? |
| ------------- | ------------ | ------------------------- | ----------------------------------------- | -------- |
| Orchestration | Planner      | `TodoList` (JSON)         | none                                      | no       |
| Worker        | Researcher   | Markdown                  | `fetch_current_datetime`, `fetch_weather` | yes      |
| Worker        | Calculator   | Markdown                  | `convert_temperature`                     | yes      |
| Worker        | Communicator | Markdown                  | `send_email_using_recipient_name`         | yes      |
| Worker        | Writer       | Long-form Markdown prose  | none                                      | yes      |
| Quality       | Summarizer   | Markdown                  | none                                      | yes      |
| Quality       | Critic       | `Critique` (JSON)         | none                                      | no       |

**Dependency-aware fan-out.** The Planner attaches `depends_on: list[str]` to every task. The orchestrator runs whichever tasks are currently unblocked in parallel (`asyncio.gather`), then runs the next wave with parent results injected into the dependent task's prompt. Independent tasks never wait for slow siblings; dependent tasks always see real upstream values rather than hallucinating them.

For the full breakdown of each agent, schemas, the wave scheduler, the SSE event catalog, and a file map, see **[docs/agent_arch.md](docs/agent_arch.md)**.

---

## SSE event types

| Event               | Payload                                            |
| ------------------- | -------------------------------------------------- |
| `thread_id`         | `{thread_id}` — first event of every stream        |
| `plan`              | `{tasks: [{id, agent, description, depends_on}]}`  |
| `task_started`      | `{task_id, agent}`                                 |
| `task_token`        | `{task_id, delta}` — one chunk of worker output    |
| `task_completed`    | `{task_id, result}`                                |
| `summary_token`     | `{delta}` — one chunk of the final answer          |
| `summary_completed` | `{text}`                                           |
| `critique`          | `{groundedness: 1-5, accuracy: 1-5, rationale}`    |
| `error`             | `{message}`                                        |
| `done`              | `{}` — stream terminator                           |

---

## What the frontend renders

- **To-do panel** — populated on `plan`, ticks ⏳ → 🔄 → ✅ on `task_started` / `task_completed`.
- **Per-task expanders** — one per worker, fill concurrently from `task_token` events. Workers in different waves visibly start at different times.
- **Final answer area** — streams from `summary_token`; replaced by `summary_completed`.
- **Critique footer** — `Groundedness X/5 · Accuracy Y/5 — rationale`.
- **Real-time facts in bold** — the Researcher wraps live values (e.g. `**22 °C**`) in Markdown bold; the Summarizer preserves that emphasis.

---

## Prerequisites

- Azure subscription (owner / contributor on the target resource group)
- **Azure OpenAI** resource with a chat deployment (default: `gpt-4o`)
- **Azure API Management** instance (any tier that supports your throughput) configured as the AI gateway in front of Azure OpenAI; the same APIM also fronts the backend SSE endpoint
- Azure App Service (when deploying frontend / backend)
- *(optional)* Application Insights + Log Analytics Workspace for tracing
- Visual Studio Code with the Azure extensions
- Python 3.12

---

## Authentication model

- **Frontend → APIM:** subscription key in the `Ocp-Apim-Subscription-Key` header (or `api-key`, depending on your APIM API config).
- **APIM → Backend:** any APIM-supported scheme (mTLS, header injection, managed identity to the backend's App Service). The backend itself does not authenticate clients beyond what APIM provides.
- **Backend → APIM:** subscription key sent in the `api-key` header (matches what the OpenAI Python SDK already emits).
- **APIM → Azure OpenAI:** either an APIM-managed key, or APIM's managed identity granted the **Cognitive Services OpenAI User** role on the AOAI resource (recommended).
- **Local dev shortcut:** point the backend directly at `https://<your-aoai>.openai.azure.com/` and use `AZURE_OPENAI_API_KEY` or `DefaultAzureCredential` to bypass APIM while iterating.

---

## How this Solution Accelerator speeds up your development

- **Single SSE endpoint** (`POST /agent/stream`) covers the whole multi-agent flow — no extra protocol design.
- **Generic dependency-aware orchestrator** — adding a worker means adding a YAML block and (optionally) a tool function; the scheduler and Planner adapt automatically.
- **Streaming-first UI** — Streamlit consumes the same SSE the backend emits, so latency is what you actually feel.
- **APIM in the loop from day one** — production patterns (quotas, key rotation, multi-AOAI fan-out) are a portal change away rather than a refactor.

---

## How to use this repo

Clone and follow:

- [Setup Frontend](/frontend/README.md)
- [Setup Backend](/backend/README.md)
- [Agent architecture deep dive](/docs/agent_arch.md)

---

## References

- [Microsoft Agent Framework (Python)](https://learn.microsoft.com/agent-framework/)
- [Azure API Management as an AI gateway](https://learn.microsoft.com/azure/api-management/genai-gateway-capabilities)
- [Server-Sent Events — MDN](https://developer.mozilla.org/docs/Web/API/Server-sent_events)
- [Azure OpenAI Service](https://learn.microsoft.com/azure/ai-services/openai/)
- [FastAPI streaming responses](https://fastapi.tiangolo.com/advanced/custom-response/#streamingresponse)
