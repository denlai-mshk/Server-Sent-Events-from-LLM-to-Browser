# Backend — Deploy to Azure App Service

## Step 1: Create App Service Plan (Linux)

## Step 2: Create App Service (Web App) — Python 3.12

## Step 3: Configure App Settings

```env
AZURE_OPENAI_ENDPOINT=https://<your-aoai>.openai.azure.com/
AZURE_OPENAI_DEPLOYMENT=gpt-4o
AZURE_OPENAI_API_VERSION=2024-10-21
APPLICATIONINSIGHTS_CONNECTION_STRING=<connection-string>
SCM_DO_BUILD_DURING_DEPLOYMENT=true
```

**Auth options:**
- **Recommended (no key):** enable App Service System Assigned Managed Identity (Step 6) and grant it the **Cognitive Services OpenAI User** role on the Azure OpenAI resource. Do **not** set `AZURE_OPENAI_API_KEY`.
- **Key-based:** also set `AZURE_OPENAI_API_KEY=<your-key>`.

## Step 4: Deploy with VS Code Azure Extension

1. Open VS Code with `/backend` as the project root.
2. Switch to the Azure extension.
3. Right-click your App Service → **Deploy to Web App**.
4. Confirm overwrite, wait for deployment.

## Step 5: Set startup command & restart

In the Azure Portal (Configuration → General settings → Startup Command) or via CLI:

```
gunicorn -w 2 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000 main:app
```

> **Note — tune `-w` (worker count) to your App Service Plan SKU.** The `-w 2` above assumes a 2‑vCPU plan. Set it to the number of vCPUs (vCores) your plan provides — e.g. on a 4‑vCPU plan use `-w 4`. A common starting point is `workers = number_of_vCPUs` (some tune to `2 × vCPUs + 1`). More workers than vCPUs wastes memory without adding throughput; fewer underutilizes the plan. Remember each worker keeps its **own** in-memory `thread_store`, so raising `-w` further fragments conversation history across workers (see the ARR note below).

![startupscript](/backend/startupscript.jpg)

```bash
az webapp config set \
  --startup-file "gunicorn -w 2 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000 main:app" \
  --name $APP_SERVICE_NAME --resource-group $RESOURCE_GROUP_NAME

az webapp restart --name $APP_SERVICE_NAME --resource-group $RESOURCE_GROUP_NAME
```

> **SSE note:** App Service supports streaming responses out of the box. If you sit behind an additional reverse proxy, ensure response buffering is disabled.

---

## ❓ Do I need Always On, Session affinity (ARR), or a timeout change for SSE to pass through?

**Short answer: No setting is required for SSE to flow through the backend.** Unlike the frontend, the backend does **not** hold a browser WebSocket and does **not** keep per-user UI state, so the toggles that are *mandatory* for the Streamlit frontend are **not** mandatory here. Recommendations differ — see below.

In the Portal: **App Service → Settings → Configuration → General settings**

| Setting | Required for SSE? | Recommendation | Why |
|---|---|---|---|
| **Always On** | ❌ No | **On** (recommended) | Stops the worker being unloaded after ~20 min idle, avoiding cold-start latency on the first request. Pure reliability hygiene, not SSE-specific. Not available on Free/Shared tiers. |
| **Session affinity** (ARR affinity cookie) | ❌ No | **Off** is fine for single-turn; **On** only *partially* helps multi-turn | A single `POST /agent/stream` is one long-lived connection pinned to whatever instance accepted it — affinity has no effect on the stream itself. Affinity only matters because conversation history is held **in memory** (see note below). |

### Why ARR is *not* the fix for conversation memory here

`utils/thread_store.py` keeps history in an **in-process Python dict** (`_STORE`). Two consequences on App Service:

- ARR affinity pins by **instance**, not by **worker process**. The startup command runs `gunicorn -w 2` (two workers), so even with affinity On a follow-up request carrying a `thread_id` may land on the *other* worker and find no history.
- If you ever scale out to multiple instances, in-memory history is lost across them entirely.

**The correct fix for reliable multi-turn `thread_id` continuity is an external shared store (e.g. Redis / Cosmos DB), not ARR.** If you only ever do single-turn requests, you can ignore this and leave affinity Off.

### Apply via CLI (optional)

```bash
az webapp config set \
  --name $APP_SERVICE_NAME --resource-group $RESOURCE_GROUP_NAME \
  --always-on true \
  --client-affinity-enabled false
```

> Set `--client-affinity-enabled true` only if you accept the partial, single-instance benefit described above.

---

## ❓ Do I need to extend any timeout to give the LLM more thinking time?

**Short answer: No — as long as the stream keeps producing events, you don't need to change anything.**

App Service has **one** timeout that matters for long requests: the front-end closes a connection if **no bytes flow for ~230 seconds**. It is *not* a total request limit — it's an **idle** timer that **resets every time the server sends something**.

| What you might think | What actually happens |
|---|---|
| "There's a 230s max request limit, my LLM will get cut off." | ❌ Wrong — only silence kills it. A 30-minute response is fine if events keep flowing. |
| "I need to raise a timeout setting." | ❌ There is no user-adjustable request-duration knob on App Service. |
| "Streaming saves me." | ✅ Correct — every SSE event resets the 230s idle timer. |

### Why this backend is already safe

`main.py` streams continuously — `thread_id` → `plan` → interleaved `task_token` chunks → `summary_token` chunks → `done`. It also sets `Cache-Control: no-cache` and `X-Accel-Buffering: no` on the `StreamingResponse`, so no proxy buffers the events. As long as the model is producing tokens, the connection stays alive indefinitely.

### The only case where you'd need a heartbeat

If the workflow ever goes silent for more than ~3 minutes (e.g. a slow tool call producing no tokens), the connection drops at the 230s mark. The fix is **on the backend**, not App Service: emit an SSE comment line every 15–30 seconds during silent periods:

```
: keep-alive

```

SSE clients silently ignore lines starting with `:`.

### Things that are NOT the fix

- ❌ `WEBSITES_CONTAINER_START_TIME_LIMIT` — only affects cold start, not running requests.
- ❌ Raising APIM timeouts — only relevant if your backend has long silent gaps (and note APIM buffers SSE by default, a separate concern).

> **Rule of thumb:** if the backend emits **anything** at least every 2 minutes, App Service holds the stream open as long as you need. No timeout changes required.

## Step 6: Enable App Service System-Assigned Managed Identity

## Step 7: Grant **Cognitive Services OpenAI User** role to that identity on your Azure OpenAI resource

## Smoke test

```bash
curl -N -X POST https://<your-app>.azurewebsites.net/agent/stream \
  -H "content-type: application/json" \
  -d '{"message":"hi"}'
```

## Prompt engineering

Edit and redeploy:
- `config/agent_team_config.yaml`
- `config/agentmember_instruction.yaml`

## References

- [Quickstart: Python on App Service](https://learn.microsoft.com/azure/app-service/quickstart-python)
- [Microsoft Agent Framework](https://learn.microsoft.com/agent-framework/)
