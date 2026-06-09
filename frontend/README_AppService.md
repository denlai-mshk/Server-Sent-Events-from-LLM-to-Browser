# Frontend — Deploy to Azure App Service

### Step 1: Create App Service Plan (Linux)

### Step 2: Create App Service (Web App) — Python 3.12

### Step 3: Configure App Settings

```env
AGENTIC_BACKEND=https://<your-backend-app>.azurewebsites.net/agent/stream
WEBSITES_PORT=8000
SCM_DO_BUILD_DURING_DEPLOYMENT=true
```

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
