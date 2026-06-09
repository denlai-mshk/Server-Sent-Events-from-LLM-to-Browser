# Backend — Local Debug

## Step 1: Fill `.env` in `/backend`

Copy `.env.example` to `.env` and fill in your values:

```env
AZURE_OPENAI_ENDPOINT=https://<your-aoai>.openai.azure.com/
AZURE_OPENAI_DEPLOYMENT=gpt-4o
AZURE_OPENAI_API_VERSION=2024-10-21

# Option A — key auth (simplest for local dev)
AZURE_OPENAI_API_KEY=<your-key>

# Option B — AAD auth (recommended). Omit AZURE_OPENAI_API_KEY and run `az login`.
# DefaultAzureCredential will be used. Grant your user/SP the
# "Cognitive Services OpenAI User" role on the AOAI resource.

# Optional tracing
APPLICATIONINSIGHTS_CONNECTION_STRING=<connection-string>
```

## Step 2–6: Set up Python venv

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Step 7: Run the server

```powershell
uvicorn main:app --reload --port 8000
```

Agents are constructed in-process at app startup via the FastAPI lifespan.

### Debug logging

Backend exceptions inside the workflow are caught and re-emitted as an SSE `error` event so the HTTP response itself completes with `200`. Tracebacks are also written to the **backend terminal** via `logger.exception` — watch the uvicorn console.

For deeper HTTP-level tracing of the OpenAI SDK (request URLs, status codes, payloads), set:

```powershell
$env:DEBUG_OPENAI = "1"
uvicorn main:app --reload --log-level debug
```

## Step 8: Smoke-test the SSE endpoint

```powershell
curl.exe -N -X POST http://localhost:8000/agent/stream `
  -H "content-type: application/json" `
  -d '{"message":"What is the weather in Tokyo, convert 25C to F, and email Alice a summary?"}'
```

You should see, in order:
- `event: plan` — to-do list
- multiple interleaved `event: task_token` — concurrent worker streams
- `event: summary_token` — final answer streaming
- `event: critique` — `{groundedness, accuracy, rationale}`
- `event: done` — `{thread_id}`

To continue a conversation, pass the returned `thread_id` in the next request body.

## Testing with the frontend

Run the Streamlit app per [/frontend/README_localdebug.md](/frontend/README_localdebug.md). It will render the to-do panel, per-task expanders, final answer, and critique footer live.

## Prompt engineering

Edit:
- `config/agent_team_config.yaml`
- `config/agentmember_instruction.yaml`

## References

- [Microsoft Agent Framework](https://learn.microsoft.com/agent-framework/)
