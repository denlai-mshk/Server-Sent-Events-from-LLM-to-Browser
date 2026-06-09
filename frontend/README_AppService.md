# Frontend — Deploy to Azure App Service

### Step 1: Create App Service Plan (Linux)

### Step 2: Create App Service (Web App) — Python 3.12

### Step 3: Configure App Settings

```env
AGENTIC_BACKEND=https://<your-backend-app>.azurewebsites.net/agent/stream
WEBSITES_PORT=8000
SCM_DO_BUILD_DURING_DEPLOYMENT=true
```

If your backend is fronted by Azure API Management, also set:

```env
APIM_SUBSCRIPTION_KEY=<your-apim-subscription-key>
```

---

## ⚠️⚠️⚠️ MANDATORY: Enable these two General settings ⚠️⚠️⚠️

> **Without these toggles the app will appear to start successfully, but clicking _Send_ in the UI does NOTHING — the "Planning..." label flashes for a moment then disappears with no further updates.**

In the Portal: **App Service → Settings → Configuration → General settings**

| Setting | Required value | Why it is mandatory |
|---|---|---|
| **Always On** | **On** | Streamlit holds a long-lived WebSocket from the browser back to the server. With Always On Off, the worker is unloaded after ~20 min idle; on the first click after idling the WebSocket is dropped and the SSE turn never reaches the browser. |
| **Session affinity** (ARR affinity cookie) | **On** | Streamlit keeps per-user UI state in `st.session_state` on a single worker. Without sticky sessions the WebSocket and the form-submit POST can land on different workers — the second worker has no session, so the streamed `task_token` / `summary_token` updates have nowhere to render. **This is the #1 cause of the "Send button does nothing on App Service" symptom.** |

### What you will see if either is missing

- Page loads fine, WebSocket shows status `101 / connected`, 2 initial binary frames flow.
- After you click **Send**, **"Planning..."** appears for ~1 second then disappears.
- No to-do list, no task expanders, no final answer.
- Log stream shows the script ran (`[stream_turn] event=plan ...`) but the browser never renders the output.

### Apply via CLI (alternative)

```bash
az webapp config set \
  --name $APP_SERVICE_NAME --resource-group $RESOURCE_GROUP_NAME \
  --always-on true \
  --client-affinity-enabled true
```

> After toggling, **redeploy or fully restart** the app — a "Save" alone has been observed to leave the front-end ARR routing on the old config until the next worker recycle.

---

### Step 4: Deploy with VS Code Azure Extension

1. Open VS Code with `/frontend` as the project root.
2. Switch to the Azure extension.
3. Right-click your App Service → **Deploy to Web App**.
4. Confirm overwrite, wait for deployment.

### Step 5: Set startup command & restart

```
pip install -r requirements.txt && python -m streamlit run main.py --server.port 8000 --server.address 0.0.0.0
```

![startupscript](/frontend/startupscript.jpg)

```bash
az webapp config set \
  --startup-file "pip install -r requirements.txt && python -m streamlit run main.py --server.port 8000 --server.address 0.0.0.0" \
  --name $APP_SERVICE_NAME --resource-group $RESOURCE_GROUP_NAME

az webapp restart --name $APP_SERVICE_NAME --resource-group $RESOURCE_GROUP_NAME
```

### Step 6: Confirm SSE works end-to-end

Open the deployed **Agentic Server Side Event Demo** app, type a prompt into the text area, click **Send**, and verify the to-do panel, per-task expanders, streaming answer, and critique footer all render.

---

## ❓ Do I need to extend any timeout to give the LLM more thinking time?

**Short answer: No — as long as the stream keeps producing events, you don't need to change anything.**

### How the App Service timeout actually works

App Service has **one** timeout that matters for long requests: the front-end will close a connection if **no bytes flow for ~230 seconds**. It is *not* a total request limit — it's an **idle** timer that **resets every time the server sends something**.

| What you might think | What actually happens |
|---|---|
| "There's a 230s max request limit, my LLM will get cut off." | ❌ Wrong — only silence kills it. A 30-minute response is fine if events keep flowing. |
| "I need to raise a timeout setting." | ❌ There is no user-adjustable request-duration knob on App Service. |
| "Streaming saves me." | ✅ Correct — every SSE event resets the 230s idle timer. |

### Why this app is already safe

This app streams continuously:
- `plan` event → steady stream of `task_token` chunks → `summary_token` chunks → `done`.
- As long as the model is producing tokens, the connection stays alive **indefinitely**.

So **no App Service timeout setting needs to be changed.**

### The only case where you'd need a heartbeat

If your backend ever goes silent for more than ~3 minutes (e.g., a slow tool call that produces no tokens), the connection will drop at the 230s mark.

The fix is **on the backend**, not App Service: emit an SSE comment line every 15–30 seconds during silent periods:

```
: keep-alive

```

SSE clients (including this frontend's `requests.iter_lines`) silently ignore lines starting with `:`. No frontend change needed.

### Things that are NOT the fix (don't waste time on these)

- ❌ `WEBSITES_CONTAINER_START_TIME_LIMIT` — only affects cold start, not running requests.
- ❌ Streamlit `--server.*` timeout flags — those control the browser↔Streamlit WebSocket, not the SSE call to the backend.
- ❌ Raising APIM timeouts — APIM's default already matches App Service (~300s of silence). Only touch this if your backend has long silent gaps.

### Rule of thumb

> If your backend emits **anything** at least every 2 minutes, App Service will hold the stream open as long as you need. No timeout changes required.
