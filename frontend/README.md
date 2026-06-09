# Frontend — Streamlit SSE Client

Live UI ("Agentic Server Side Event Demo") for the multi-agent backend. Renders the orchestrator's to-do list, per-worker streaming output (concurrent expanders), the final synthesized answer, and a groundedness/accuracy critique footer — all updated incrementally as SSE events arrive.

## Quickstart

- Local debug: see [README_localdebug.md](README_localdebug.md)
- App Service deploy: see [README_AppService.md](README_AppService.md)

## How it talks to the backend

Posts JSON to the backend's SSE endpoint and consumes `text/event-stream` line-by-line:

```
POST {AGENTIC_BACKEND}
content-type: application/json

{"message": "<user query>", "thread_id": "<optional>"}
```

The default `AGENTIC_BACKEND` value is `http://localhost:8000/agent/stream`.

## Environment variables

| Var                              | Required | Purpose                                                       |
|----------------------------------|----------|---------------------------------------------------------------|
| `AGENTIC_BACKEND`                | yes      | Full URL to the backend SSE endpoint (`/agent/stream`)        |
| `APIM_SUBSCRIPTION_KEY`          | optional | APIM `Ocp-Apim-Subscription-Key` header value; required when `AGENTIC_BACKEND` is an APIM endpoint |
| `WEBSITES_PORT`                  | optional | `8000` for App Service                                        |
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | optional | `true` for App Service builds                                 |
| `dismissSSEafteranswer`          | optional | `true` drops per-task expanders from chat history once the final answer arrives (default `false`) |

## UI elements

- **Prompt text area** — multi-line input. Type your message and click **Send**; the text area is cleared after each submission.
- **New Chat button** — resets the conversation thread and clears history.
- **To-do panel** — emits when the Planner returns. Status icons: ⏳ pending → 🔄 running → ✅ done.
- **Per-task expanders** — one per worker, fill concurrently as `task_token` events arrive.
- **Final answer** — streams in as `summary_token` chunks.
- **Critique footer** — `Groundedness X/5 · Accuracy Y/5 — rationale`.
