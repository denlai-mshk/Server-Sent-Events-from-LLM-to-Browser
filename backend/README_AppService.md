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

![startupscript](/backend/startupscript.jpg)

```bash
az webapp config set \
  --startup-file "gunicorn -w 2 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000 main:app" \
  --name $APP_SERVICE_NAME --resource-group $RESOURCE_GROUP_NAME

az webapp restart --name $APP_SERVICE_NAME --resource-group $RESOURCE_GROUP_NAME
```

> **SSE note:** App Service supports streaming responses out of the box. If you sit behind an additional reverse proxy, ensure response buffering is disabled.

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
