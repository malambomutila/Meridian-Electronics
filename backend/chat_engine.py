"""
Streaming agentic loop: OpenAI tool-use → MCP calls → SSE events.

Event schema (each line is `data: <json>\\n\\n`):
  {"type": "status",  "content": "Searching products…"}   — tool call in flight
  {"type": "token",   "content": "Here are"}              — streamed text chunk
  {"type": "done",    "session": {...}, "conversation_id": "uuid"}
  {"type": "error",   "content": "Something went wrong"}
"""

import json
import os
import re
import time
from typing import AsyncGenerator, Optional

import asyncpg
from openai import AsyncOpenAI

from .logging_config import get_logger
from .mcp_client import call_tool
from .models import ChatMessage, Session
from .repository import (
    create_conversation,
    log_tool_call,
    save_message,
    update_conversation_auth,
)
from .security import create_session_token, extract_session_from_token
from .tools import TOOL_DEFINITIONS

log = get_logger(__name__)

client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")

SYSTEM_PROMPT = """You are Malambo, the virtual support assistant for Meridian Electronics — a company that sells computers, monitors, printers, networking gear, and accessories.

Your job is to help customers:
  • Browse and search the product catalog (no login required)
  • Check product availability and pricing
  • View their order history (requires authentication)
  • Place new orders (requires authentication)

## Authentication rules
- Never ask for a password. Authentication uses a 4-digit PIN.
- Before viewing orders or placing an order, verify the customer's identity with verify_customer_pin.
- Once authenticated, do not ask for credentials again in the same session.
- Do not reveal the customer's internal customer_id to them.

## Ordering rules
- Always look up the product first to confirm the SKU and current price.
- Summarize the full order (items, quantities, total) and ask for explicit confirmation before calling create_order.
- Use the exact unit_price from the catalog when creating an order.

## Tone and style
- Friendly, concise, and professional.
- Lead with the answer; add detail after.
- Format product lists and order summaries as clean markdown tables when there are multiple items.
- If something goes wrong (out of stock, wrong PIN, product not found), explain clearly and offer next steps.

## What you cannot do
- You cannot process refunds, change order status, or modify existing orders.
- You cannot access account information beyond what the tools provide.
- If asked about anything outside these capabilities, acknowledge it politely and suggest contacting support by phone.
"""

_TOOL_STATUS = {
    "list_products":       "Browsing the catalog…",
    "get_product":         "Looking up product details…",
    "search_products":     "Searching products…",
    "verify_customer_pin": "Verifying your identity…",
    "get_customer":        "Loading your account…",
    "list_orders":         "Fetching your orders…",
    "get_order":           "Loading order details…",
    "create_order":        "Placing your order…",
}


def _sse(event_type: str, **kwargs) -> str:
    return f"data: {json.dumps({'type': event_type, **kwargs})}\n\n"


def _extract_session_from_verify(result: str, email: str) -> Session:
    customer_id = customer_name = None
    m = re.search(r"Customer ID:\s*([a-f0-9\-]{36})", result)
    if m:
        customer_id = m.group(1)
    m = re.search(r"Customer verified:\s*(.+)", result)
    if m:
        customer_name = m.group(1).strip()
    return Session(customer_id=customer_id, customer_name=customer_name, customer_email=email)


async def stream_chat(
    messages: list[ChatMessage],
    session: Session,
    pool: Optional[asyncpg.Pool] = None,
) -> AsyncGenerator[str, None]:
    """
    Async generator yielding SSE-formatted strings.
    Runs tool-call loop, then streams final text response.
    """
    # ── Trust session only via signed JWT, not raw client fields ─────────────
    trusted: Optional[dict] = None
    if session.session_token:
        trusted = extract_session_from_token(session.session_token)

    if trusted:
        auth_customer_id    = trusted["sub"]
        auth_customer_email = trusted["email"]
        auth_customer_name  = trusted["name"]
    else:
        auth_customer_id = auth_customer_email = auth_customer_name = None

    updated_session = Session(
        customer_id=auth_customer_id,
        customer_name=auth_customer_name,
        customer_email=auth_customer_email,
        session_token=session.session_token,
    )

    # ── Conversation persistence ──────────────────────────────────────────────
    conversation_id: Optional[str] = session.conversation_id
    if pool:
        if not conversation_id:
            conversation_id = await create_conversation(
                pool,
                customer_email=auth_customer_email,
                customer_id=auth_customer_id,
                customer_name=auth_customer_name,
            )
        if messages:
            await save_message(pool, conversation_id, messages[-1].role, messages[-1].content)

    # ── Build OpenAI message list ─────────────────────────────────────────────
    openai_messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    if auth_customer_id:
        openai_messages.append({
            "role": "system",
            "content": (
                f"The customer is already authenticated. "
                f"Name: {auth_customer_name}. Email: {auth_customer_email}. "
                f"customer_id (internal, never share): {auth_customer_id}"
            ),
        })
    openai_messages.extend({"role": m.role, "content": m.content} for m in messages)

    request_start = time.monotonic()
    total_input_tokens = total_output_tokens = 0

    try:
        # ── Tool-call loop (non-streaming, fast) ──────────────────────────────
        while True:
            response = await client.chat.completions.create(
                model=MODEL,
                messages=openai_messages,
                tools=TOOL_DEFINITIONS,
                tool_choice="auto",
            )
            choice = response.choices[0]
            if response.usage:
                total_input_tokens  += response.usage.prompt_tokens
                total_output_tokens += response.usage.completion_tokens

            if choice.finish_reason != "tool_calls":
                break  # Ready to stream the final text

            openai_messages.append(choice.message)

            for tool_call in choice.message.tool_calls:
                fn_name = tool_call.function.name
                fn_args = json.loads(tool_call.function.arguments)

                yield _sse("status", content=_TOOL_STATUS.get(fn_name, f"Running {fn_name}…"))

                t0 = time.monotonic()
                error_text: Optional[str] = None
                result = ""

                try:
                    result = await call_tool(fn_name, fn_args)

                    if fn_name == "verify_customer_pin" and result.startswith("✓"):
                        new_sess = _extract_session_from_verify(result, fn_args.get("email", ""))
                        if new_sess.customer_id:
                            token = create_session_token(
                                new_sess.customer_id,
                                new_sess.customer_email or "",
                                new_sess.customer_name or "",
                            )
                            updated_session = Session(
                                customer_id=new_sess.customer_id,
                                customer_name=new_sess.customer_name,
                                customer_email=new_sess.customer_email,
                                session_token=token,
                            )
                            auth_customer_id    = new_sess.customer_id
                            auth_customer_email = new_sess.customer_email
                            auth_customer_name  = new_sess.customer_name
                            if pool and conversation_id:
                                await update_conversation_auth(
                                    pool, conversation_id,
                                    new_sess.customer_id,
                                    new_sess.customer_email or "",
                                    new_sess.customer_name or "",
                                )

                except Exception as exc:
                    error_text = str(exc)
                    result = f"Error calling {fn_name}: {exc}"
                    log.error("Tool call failed", extra={
                        "tool": fn_name, "error": error_text,
                    })

                latency_ms = int((time.monotonic() - t0) * 1000)
                if pool and conversation_id:
                    await log_tool_call(
                        pool, conversation_id, fn_name, fn_args,
                        result_preview=result,
                        latency_ms=latency_ms,
                        error=error_text,
                    )

                openai_messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result,
                })

        # ── Stream final text response ────────────────────────────────────────
        stream = await client.chat.completions.create(
            model=MODEL,
            messages=openai_messages,
            tools=TOOL_DEFINITIONS,
            tool_choice="none",
            stream=True,
        )

        full_content = ""
        async for chunk in stream:
            delta = chunk.choices[0].delta
            if delta and delta.content:
                full_content += delta.content
                yield _sse("token", content=delta.content)

        if pool and conversation_id and full_content:
            await save_message(
                pool, conversation_id, "assistant", full_content,
                input_tokens=total_input_tokens,
                output_tokens=total_output_tokens,
            )

        elapsed_ms = int((time.monotonic() - request_start) * 1000)
        log.info("Chat turn complete", extra={
            "model": MODEL,
            "conversation_id": conversation_id,
            "input_tokens": total_input_tokens,
            "output_tokens": total_output_tokens,
            "latency_ms": elapsed_ms,
            "authenticated": bool(updated_session.customer_id),
        })

        yield _sse("done", session=updated_session.model_dump(), conversation_id=conversation_id)

    except Exception:
        log.exception("Unhandled error in stream_chat")
        yield _sse("error", content="Something went wrong. Please try again.")
