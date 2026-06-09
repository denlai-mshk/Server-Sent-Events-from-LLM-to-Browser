import asyncio
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from agents.factory import build_agents
from utils.llm_client import build_chat_client
from utils.sse import Event, format_sse
from utils.workflow import run_workflow

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
if os.getenv("DEBUG_OPENAI") == "1":
    # Surfaces full HTTP request/response detail (URL, headers, payload, status)
    # from the OpenAI SDK and httpx — useful for diagnosing 404s and auth errors.
    logging.getLogger("openai").setLevel(logging.DEBUG)
    logging.getLogger("httpx").setLevel(logging.DEBUG)
    logging.getLogger("httpcore").setLevel(logging.DEBUG)

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    chat_client = build_chat_client()
    _state["chat_client"] = chat_client
    _state["agents"] = build_agents(chat_client)
    try:
        yield
    finally:
        close = getattr(chat_client, "close", None)
        if close:
            result = close()
            if asyncio.iscoroutine(result):
                await result


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str
    thread_id: Optional[str] = None


@app.get("/ping")
async def ping():
    return {"ping": datetime.utcnow().strftime("%y-%m-%d %H:%M:%S")}


@app.post("/agent/stream")
async def agent_stream(req: ChatRequest):
    thread_id = req.thread_id or str(uuid.uuid4())
    queue: asyncio.Queue[Event] = asyncio.Queue()

    async def producer():
        await run_workflow(_state["agents"], req.message, thread_id, queue)

    async def event_source():
        # First, hand the thread_id back so the client can persist it.
        yield format_sse(Event("thread_id", {"thread_id": thread_id}))

        task = asyncio.create_task(producer())
        try:
            while True:
                ev = await queue.get()
                yield format_sse(ev)
                if ev.type == "done":
                    break
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000)
