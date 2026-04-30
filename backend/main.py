import os
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from .chat_engine import stream_chat
from .database import create_pool, init_db
from .logging_config import configure_logging, get_logger
from .models import ChatRequest
from .repository import get_conversation_messages

configure_logging()
log = get_logger(__name__)

limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Starting up — connecting to database")
    pool = await create_pool()
    await init_db(pool)
    app.state.db = pool
    log.info("Database ready")
    yield
    await pool.close()
    log.info("Database pool closed")


app = FastAPI(title="Meridian Support Chatbot", version="2.0.0", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

CORS_ORIGINS = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000",
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.get("/health")
async def health(request: Request):
    db_ok = False
    try:
        await request.app.state.db.fetchval("SELECT 1")
        db_ok = True
    except Exception:
        pass
    return {"status": "ok", "db": "connected" if db_ok else "unavailable", "version": "2.0.0"}


@app.post("/api/chat")
@limiter.limit("30/minute")
async def chat(request: Request, body: ChatRequest):
    if not body.messages:
        raise HTTPException(status_code=400, detail="messages cannot be empty")

    pool = getattr(request.app.state, "db", None)

    async def event_stream():
        async for chunk in stream_chat(body.messages, body.session, pool):
            yield chunk

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # Prevents Nginx/Caddy from buffering SSE
        },
    )


@app.get("/api/conversations/{conversation_id}/messages")
async def get_messages(conversation_id: str, request: Request):
    """Return message history for a conversation (Agent 2: add Clerk auth guard here)."""
    pool = request.app.state.db
    messages = await get_conversation_messages(pool, conversation_id)
    return {"conversation_id": conversation_id, "messages": messages}
