import json
import os
import time

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

agentic_backend = os.getenv("AGENTIC_BACKEND", "http://localhost:8000/agent/stream")
APIM_SUBSCRIPTION_KEY = os.getenv("APIM_SUBSCRIPTION_KEY", "").strip()
BACKEND_HEADERS: dict[str, str] = (
    {"Ocp-Apim-Subscription-Key": APIM_SUBSCRIPTION_KEY} if APIM_SUBSCRIPTION_KEY else {}
)
DISMISS_SSE_AFTER_ANSWER = os.getenv("dismissSSEafteranswer", "false").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)

st.set_page_config(page_title="Agentic Server Side Event Demo", page_icon="🤖")
st.title("Agentic Server Side Event Demo")

DEFAULT_PROMPT = (
    "I'm preparing a long-form post (around 1500 words) on how climate change "
    "is showing up in everyday weather. Get me the current time and the weather "
    "in Tokyo, convert that temperature from Celsius to Fahrenheit, email Alice "
    "a one-line \"publishing now\" note, and draft the full long-form post "
    "using Tokyo's current weather as the opening hook."
)


# ------------------------------ SSE consumer ------------------------------ #

STATUS_ICON = {"pending": "⏳", "running": "🔄", "done": "✅"}


def _parse_sse(line_iter):
    """Yield (event, data_dict) pairs from a `requests` iter_lines stream."""
    event = None
    data_lines: list[str] = []
    for raw in line_iter:
        if raw is None:
            continue
        line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        if line == "":
            if event and data_lines:
                payload = "\n".join(data_lines)
                try:
                    yield event, json.loads(payload)
                except json.JSONDecodeError:
                    yield event, {"_raw": payload}
            event, data_lines = None, []
            continue
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())


def stream_turn(message: str, thread_id: str | None, container) -> tuple[str, str | None, dict | None, dict]:
    """Render a streaming agent turn into `container`. Returns (final, thread_id, critique, tasks)."""
    payload = {"message": message}
    if thread_id:
        payload["thread_id"] = thread_id

    todo_panel = container.empty()
    task_area = container.container()
    answer_header = container.empty()
    answer_panel = container.empty()
    critique_panel = container.empty()

    tasks: dict[str, dict] = {}  # id -> {agent, description, status, text}
    task_renderers: dict[str, callable] = {}
    final_answer_chunks: list[str] = []
    critique: dict | None = None
    new_thread_id = thread_id

    def render_todo():
        if not tasks:
            todo_panel.markdown("_Planning..._")
            return
        lines = ["**To-do**"]
        for tid, t in tasks.items():
            lines.append(f"- {STATUS_ICON[t['status']]} **{t['agent']}** — {t['description']}")
        todo_panel.markdown("\n".join(lines))

    render_todo()

    try:
        with requests.post(
            agentic_backend,
            json=payload,
            headers=BACKEND_HEADERS,
            stream=True,
            timeout=300,
        ) as resp:
            resp.raise_for_status()
            for event, data in _parse_sse(resp.iter_lines(decode_unicode=False)):
                if event == "thread_id":
                    new_thread_id = data.get("thread_id")
                elif event == "plan":
                    for t in data.get("tasks", []):
                        tasks[t["id"]] = {**t, "status": "pending", "text": ""}
                        with task_area.expander(
                            f"{STATUS_ICON['pending']} {t['agent']} — {t['description']}",
                            expanded=True,
                        ):
                            task_renderers[t["id"]] = st.empty()
                    render_todo()
                elif event == "task_started":
                    if data["task_id"] in tasks:
                        tasks[data["task_id"]]["status"] = "running"
                        render_todo()
                elif event == "task_token":
                    tid = data["task_id"]
                    if tid in tasks:
                        tasks[tid]["text"] += data.get("delta", "")
                        if tid in task_renderers:
                            task_renderers[tid].markdown(tasks[tid]["text"])
                elif event == "task_completed":
                    tid = data["task_id"]
                    if tid in tasks:
                        tasks[tid]["status"] = "done"
                        if data.get("result") and tid in task_renderers:
                            task_renderers[tid].markdown(data["result"])
                        render_todo()
                elif event == "summary_token":
                    final_answer_chunks.append(data.get("delta", ""))
                    answer_header.markdown("**Final answer**")
                    answer_panel.markdown("".join(final_answer_chunks))
                elif event == "summary_completed":
                    answer_panel.markdown(data.get("text", "".join(final_answer_chunks)))
                elif event == "critique":
                    critique = data
                    critique_panel.markdown(
                        f"_Groundedness {data['groundedness']}/5 · "
                        f"Accuracy {data['accuracy']}/5 — {data['rationale']}_"
                    )
                elif event == "error":
                    container.error(f"Backend error: {data.get('message')}")
                elif event == "done":
                    break
    except Exception as exc:  # noqa: BLE001
        container.error(f"Stream error: {exc}")

    return "".join(final_answer_chunks).strip(), new_thread_id, critique, tasks


# ------------------------------ Session state ------------------------------ #

if "messages" not in st.session_state:
    st.session_state.messages = []  # list of {role, content, critique?}
if "thread_id" not in st.session_state:
    st.session_state.thread_id = None


# ------------------------------ Render history ------------------------------ #

chat_history_container = st.container()
with chat_history_container:
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            if msg.get("tasks"):
                tasks = msg["tasks"]
                todo_lines = ["**To-do**"]
                for t in tasks.values():
                    todo_lines.append(
                        f"- {STATUS_ICON.get(t.get('status', 'done'), '✅')} "
                        f"**{t['agent']}** — {t['description']}"
                    )
                st.markdown("\n".join(todo_lines))
                for t in tasks.values():
                    icon = STATUS_ICON.get(t.get("status", "done"), "✅")
                    with st.expander(f"{icon} {t['agent']} — {t['description']}", expanded=False):
                        st.markdown(t.get("text", "") or "_(no output captured)_")
            st.markdown(msg["content"])
            if msg.get("critique"):
                c = msg["critique"]
                st.markdown(
                    f"_Groundedness {c['groundedness']}/5 · "
                    f"Accuracy {c['accuracy']}/5 — {c['rationale']}_"
                )

st.divider()

control_cols = st.columns([1, 6])

with control_cols[0]:
    if st.button("New Chat"):
        st.session_state.thread_id = None
        st.session_state.messages = []
        st.rerun()

with control_cols[1]:
    with st.form(key="input_form", clear_on_submit=True):
        user_text = st.text_area(
            "Your message",
            height=120,
            label_visibility="collapsed",
        )
        send_btn = st.form_submit_button("Send")


def _handle_user_turn(text: str) -> None:
    st.session_state.messages.append({"role": "user", "content": text})
    with chat_history_container:
        st.chat_message("user").markdown(text)
        with st.chat_message("assistant"):
            stream_container = st.container()
            final, new_thread_id, critique, tasks = stream_turn(
                text, st.session_state.thread_id, stream_container
            )
    if new_thread_id:
        st.session_state.thread_id = new_thread_id
    assistant_msg = {"role": "assistant", "content": final, "critique": critique}
    if not DISMISS_SSE_AFTER_ANSWER:
        assistant_msg["tasks"] = tasks
    st.session_state.messages.append(assistant_msg)


if send_btn:
    message = user_text.strip() if user_text else ""
    if not message:
        message = DEFAULT_PROMPT
    _handle_user_turn(message)
    st.rerun()


st.markdown(
    """
    <style>
    div[data-testid="stMarkdownContainer"] > div { min-width: 400px; max-width: 800px; }
    .stButton > button { height: 50px; font-size: 13px; width: 100%; }
    </style>
    """,
    unsafe_allow_html=True,
)
