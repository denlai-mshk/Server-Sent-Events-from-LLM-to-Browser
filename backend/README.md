# Backend — FastAPI + Microsoft Agent Framework (SSE)

Single SSE endpoint that runs a Planner → concurrent Workers → Summarizer → Critic workflow.

## Endpoints

- `POST /agent/stream` — SSE streaming response.
  - Request body: `{"message": "...", "thread_id": "optional-string"}`
  - Response: `text/event-stream` (see top-level [README](/README.md#sse-event-types) for event list)
- `GET /ping` — liveness check.

## Project layout

```
backend/
├── main.py                            # FastAPI app, /agent/stream SSE endpoint
├── requirements.txt
├── agents/
│   ├── factory.py                     # Builds Planner/Researcher/Calculator/Communicator/Writer/Summarizer/Critic
│   └── schemas.py                     # TodoList, Task (with depends_on), Critique (Pydantic)
├── utils/
│   ├── llm_client.py                  # OpenAIChatCompletionClient against Azure OpenAI
│   ├── workflow.py                    # Orchestrator (plan → dependency-aware worker waves → summarize → critique)
│   ├── sse.py                         # Event dataclass + SSE formatter
│   ├── thread_store.py                # In-memory conversation history
│   └── user_functions_with_traces.py  # Tool functions (datetime/weather/email/temp convert)
└── config/
    ├── agent_team_config.yaml         # Planner & Critic prompt templates
    └── agentmember_instruction.yaml   # Per-agent instructions + tool bindings
```

## Quickstart

See [README_localdebug.md](README_localdebug.md) for local dev and [README_AppService.md](README_AppService.md) for App Service deploy.

## Environment variables

| Var                                | Required | Purpose                                                  |
|------------------------------------|----------|----------------------------------------------------------|
| `AZURE_OPENAI_ENDPOINT`            | yes      | e.g. `https://my-aoai.openai.azure.com/`                 |
| `AZURE_OPENAI_DEPLOYMENT`          | no       | Chat deployment name (default `gpt-4o`)                  |
| `AZURE_OPENAI_API_VERSION`         | no       | Default `2024-10-21`                                     |
| `AZURE_OPENAI_API_KEY`             | no       | If unset, `DefaultAzureCredential` is used               |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | no  | Enables OpenTelemetry export to App Insights             |

## Prompt engineering

Edit instructions and prompts in:

- `config/agent_team_config.yaml` — `PLANNER_USER_TEMPLATE`, `CRITIC_USER_TEMPLATE`
- `config/agentmember_instruction.yaml` — instructions for each of the 7 agents and their bound tool names

## References

- [Microsoft Agent Framework](https://learn.microsoft.com/agent-framework/)
- [FastAPI streaming responses](https://fastapi.tiangolo.com/advanced/custom-response/#streamingresponse)
