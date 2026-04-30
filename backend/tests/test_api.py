"""
API-level tests. OpenAI and MCP calls are mocked so these run without
any external network access or real credentials.
"""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport

# We patch before import resolves the heavy dependencies
import sys
import types

# ── App import (env vars set in conftest.py) ──────────────────────────────────
from backend.main import app


@pytest.fixture
def mock_db_pool():
    pool = AsyncMock()
    pool.fetchval = AsyncMock(return_value=1)
    pool.fetchrow = AsyncMock(return_value={"id": "conv-uuid-1234"})
    pool.fetch = AsyncMock(return_value=[])
    pool.execute = AsyncMock()
    pool.acquire = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=pool)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=None)
    return pool


@pytest.fixture
def client_with_db(mock_db_pool):
    app.state.db = mock_db_pool
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_health_returns_ok(mock_db_pool):
    app.state.db = mock_db_pool
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "db" in data


@pytest.mark.asyncio
async def test_chat_rejects_empty_messages(mock_db_pool):
    app.state.db = mock_db_pool
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.post("/api/chat", json={"messages": [], "session": {}})
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_chat_streams_sse_events(mock_db_pool):
    """End-to-end: mocked OpenAI returns a simple text reply, we get SSE tokens."""

    # Mock the chat engine to yield predictable SSE events
    async def fake_stream(*args, **kwargs):
        yield 'data: {"type": "token", "content": "Hello"}\n\n'
        yield 'data: {"type": "token", "content": " world"}\n\n'
        yield 'data: {"type": "done", "session": {}, "conversation_id": null}\n\n'

    app.state.db = mock_db_pool
    with patch("backend.main.stream_chat", side_effect=fake_stream):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post(
                "/api/chat",
                json={
                    "messages": [{"role": "user", "content": "Hi"}],
                    "session": {},
                },
            )

    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]

    events = [
        json.loads(line[6:])
        for line in resp.text.strip().split("\n")
        if line.startswith("data: ")
    ]
    token_events = [e for e in events if e["type"] == "token"]
    assert len(token_events) == 2
    assert token_events[0]["content"] == "Hello"
    assert token_events[1]["content"] == " world"

    done_events = [e for e in events if e["type"] == "done"]
    assert len(done_events) == 1


@pytest.mark.asyncio
async def test_chat_returns_request_id_header(mock_db_pool):
    async def fake_stream(*args, **kwargs):
        yield 'data: {"type": "done", "session": {}, "conversation_id": null}\n\n'

    app.state.db = mock_db_pool
    with patch("backend.main.stream_chat", side_effect=fake_stream):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await c.post(
                "/api/chat",
                json={"messages": [{"role": "user", "content": "Hi"}], "session": {}},
            )
    assert "x-request-id" in resp.headers
