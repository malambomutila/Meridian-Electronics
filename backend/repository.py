"""
All database reads and writes. Every function accepts a pool (or connection)
so callers stay decoupled from connection management.
"""

import json
import asyncpg
from typing import Optional


async def create_conversation(
    pool: asyncpg.Pool,
    customer_email: Optional[str] = None,
    customer_id: Optional[str] = None,
    customer_name: Optional[str] = None,
) -> str:
    row = await pool.fetchrow(
        """
        INSERT INTO conversations (customer_email, customer_id, customer_name)
        VALUES ($1, $2, $3)
        RETURNING id::text
        """,
        customer_email, customer_id, customer_name,
    )
    return row["id"]


async def update_conversation_auth(
    pool: asyncpg.Pool,
    conversation_id: str,
    customer_id: str,
    customer_email: str,
    customer_name: str,
) -> None:
    await pool.execute(
        """
        UPDATE conversations
        SET customer_id = $1, customer_email = $2, customer_name = $3,
            updated_at = NOW()
        WHERE id = $4::uuid
        """,
        customer_id, customer_email, customer_name, conversation_id,
    )


async def save_message(
    pool: asyncpg.Pool,
    conversation_id: str,
    role: str,
    content: str,
    input_tokens: Optional[int] = None,
    output_tokens: Optional[int] = None,
) -> str:
    row = await pool.fetchrow(
        """
        INSERT INTO messages (conversation_id, role, content, input_tokens, output_tokens)
        VALUES ($1::uuid, $2, $3, $4, $5)
        RETURNING id::text
        """,
        conversation_id, role, content, input_tokens, output_tokens,
    )
    return row["id"]


async def log_tool_call(
    pool: asyncpg.Pool,
    conversation_id: str,
    tool_name: str,
    arguments: dict,
    result_preview: Optional[str] = None,
    latency_ms: Optional[int] = None,
    error: Optional[str] = None,
) -> None:
    await pool.execute(
        """
        INSERT INTO tool_call_logs
            (conversation_id, tool_name, arguments, result_preview, latency_ms, error)
        VALUES ($1::uuid, $2, $3::jsonb, $4, $5, $6)
        """,
        conversation_id,
        tool_name,
        json.dumps(arguments),
        result_preview[:500] if result_preview else None,
        latency_ms,
        error,
    )


async def get_conversation_messages(
    pool: asyncpg.Pool,
    conversation_id: str,
) -> list[dict]:
    rows = await pool.fetch(
        """
        SELECT role, content, created_at
        FROM messages
        WHERE conversation_id = $1::uuid
        ORDER BY created_at ASC
        """,
        conversation_id,
    )
    return [{"role": r["role"], "content": r["content"]} for r in rows]
