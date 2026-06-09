# Frontend — Local Debug

### Step 1: Fill `.env` in `/frontend`

Copy `.env.example` to `.env` and adjust as needed:

```env
AGENTIC_BACKEND=http://localhost:8000/agent/stream
WEBSITES_PORT=8000
SCM_DO_BUILD_DURING_DEPLOYMENT=true
```

### Step 2–6: Set up Python venv

```powershell
cd frontend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### Step 7: Run Streamlit

```powershell
streamlit run main.py
```

The browser tab opens as **Agentic Server Side Event Demo**. Type a prompt in the text area and click **Send**.

### Step 8: Start the backend

Follow [/backend/README_localdebug.md](/backend/README_localdebug.md).

## Test prompt

Paste a prompt like this into the text area:

```
I'm preparing a long-form post (around 1500 words) on how climate change is
showing up in everyday weather. Get me the current time and the weather in
Tokyo, convert that temperature from Celsius to Fahrenheit, email Alice a
one-line "publishing now" note, and draft the full long-form post using
Tokyo's current weather as the opening hook.
```

You should see:
1. A to-do list appear at the top.
2. Task expanders fill concurrently (Researcher / Calculator / Communicator / Writer).
3. The final answer streams in.
4. A critique footer appears with groundedness + accuracy scores.
