# Meridian Electronics — AI Customer Support Chatbot

**Live demo:** https://meridian-electronics.com  
**Stack:** GPT-4.1 · FastAPI · Next.js 15 · PostgreSQL · AWS EC2 · Caddy

---

## The Problem

Meridian Electronics' support team handles all customer inquiries by phone and email. The majority of those interactions fall into a predictable set of requests: "Do you have this product in stock?", "What's my order status?", "I want to reorder what I bought last month." These queries are repetitive, well-structured, and time-consuming for human agents — exactly the conditions where an AI assistant creates real value.

The business case rests on two conditions: (1) the AI must handle the common case reliably, and (2) the per-conversation cost must be low enough that deflecting a support call actually saves money. Both shaped every technical decision in this build.

**Explicit scope:**
- ✅ Product catalog search and browsing (no authentication required)
- ✅ Customer identity verification via 4-digit PIN
- ✅ Order history lookup and order placement (authentication required)
- ❌ Refunds, order modifications, account changes — out of scope by design

The out-of-scope boundary matters as much as the scope itself. A chatbot that attempts everything and handles nothing well is worse than one that handles a tight set of tasks reliably. The MCP server's tool surface defined the boundary naturally — we built exactly to that contract, no more.

**Model choice:** GPT-4.1-mini was selected deliberately. The business case only works if per-conversation costs stay low — a full GPT-4.1 deployment at support volume would erode the ROI that justifies building this at all. GPT-4.1-mini's tool-calling performance is strong enough for the structured, well-defined workflows here (catalog lookup, PIN verification, order placement), where the system prompt and tool definitions do the heavy lifting. The model is configured via `OPENAI_MODEL` env var, so switching tiers requires no code change.

---

## Architecture

```
Browser
  │
  │ HTTPS (Caddy auto-TLS)
  ▼
Next.js 15 (standalone)          ← UI, SSE stream consumer, localStorage session
  │
  │ POST /api/chat  (server-side proxy, forwards SSE stream transparently)
  ▼
FastAPI (Python 3.12)            ← Auth, rate limiting, orchestration
  │              │
  │              └── asyncpg ──▶ PostgreSQL 16
  │                               conversations, messages, tool_call_logs
  │
  │ JSON-RPC 2.0 over HTTPS (MCP Streamable HTTP transport)
  ▼
MCP Server (Google Cloud Run)    ← 8 business tools: catalog, orders, auth
```

**Why this split?** The Next.js server-side proxy route (`/api/chat`) forwards the SSE stream directly to the browser without buffering. This keeps streaming latency at the FastAPI level — the frontend adds near-zero overhead. A pure client-side fetch to the backend would require CORS configuration per environment; the proxy eliminates that entirely and keeps the backend URL a server-side secret.

**Why FastAPI over a framework like LangChain?** The agentic loop here is simple enough to implement directly — tool call → MCP → repeat. Adding an orchestration framework introduces abstraction overhead without benefit. The loop is 40 lines of explicit Python that any engineer can read and modify without knowing a framework's internals.

**Why PostgreSQL over SQLite?** The spec said "production-ready." SQLite on a single container works until it doesn't — concurrent writes from multiple sessions, container restarts losing state, no query tooling. PostgreSQL is the right choice. The asyncpg pool (min 2, max 10 connections) handles realistic concurrency without blocking.

---

## Prompt & Model Interaction

The system prompt is structured around three concerns: **role and capabilities**, **hard behavioural rules**, and **tone**. These are kept separate deliberately — mixing them produces prompts that are long but incoherent.

**Authentication rules in the prompt:**
```
- Never ask for a password. Authentication uses a 4-digit PIN.
- Before viewing orders or placing an order, verify the customer's identity with verify_customer_pin.
- Once authenticated, do not ask for credentials again in the same session.
- Do not reveal the customer's internal customer_id to them.
```

The third rule prevents the model from re-prompting for credentials after the JWT has been issued — a UX failure that naive implementations produce. The fourth rule prevents a class of information leakage that would be invisible during testing but is a real issue in production.

**Ordering confirmation rule:**
```
- Summarize the full order (items, quantities, total) and ask for explicit confirmation before calling create_order.
- Use the exact unit_price from the catalog when creating an order.
```

This prevents the model from placing orders without explicit user intent, and pins prices to the catalog rather than letting the model hallucinate or round values.

**Tool definitions** are intentionally terse. Each description tells the model *when* to use the tool, not *what* the tool does internally. The MCP server handles implementation; the model only needs routing guidance. Over-describing tools causes the model to second-guess the tool's outputs rather than relay them.

---

## Orchestration & Control Flow

The core of the system is an async generator implementing a two-phase agentic loop:

```
Phase 1: Tool-call loop (non-streaming)
  ┌──────────────────────────────────────┐
  │  OpenAI completion (tool_choice=auto) │
  │       │                               │
  │  finish_reason == "tool_calls"?       │
  │  YES → yield SSE "status" event       │  ← User sees "Searching products…"
  │        call MCP tool (JSON-RPC 2.0)   │
  │        append result to messages      │
  │        loop ──────────────────────────┘
  │  NO  → break, proceed to Phase 2

Phase 2: Streaming text response
  OpenAI completion (tool_choice=none, stream=True)
  → yield SSE "token" events per chunk     ← User sees text appear in real time
  → persist full response to PostgreSQL
  → yield SSE "done" with updated session JWT
```

**Why run tool calls non-streaming?** Tool-call responses are structured JSON — there is nothing meaningful to stream token by token. Running them synchronously is faster and simpler. The user sees live status events so the UI never appears frozen, even during multi-step tool chains.

**JWT session security:** After a successful `verify_customer_pin`, the server issues a signed HS256 JWT containing `customer_id`, `email`, and `name`. All subsequent requests pass this token; the backend validates it against the secret and injects the verified identity into the OpenAI context. The raw `customer_id` field from the client payload is ignored entirely — the server trusts only what it signed. A client cannot fabricate or elevate an authenticated session by modifying the request body.

**SSE event schema:**
```json
{"type": "status", "content": "Fetching your orders…"}
{"type": "token",  "content": "Here are your recent"}
{"type": "done",   "session": {...}, "conversation_id": "uuid"}
{"type": "error",  "content": "Something went wrong. Please try again."}
```

---

## Engineering Practices

### Code organisation

```
backend/
  main.py           — FastAPI app, lifespan, middleware, routes
  chat_engine.py    — Agentic loop, SSE generator (the core of the system)
  mcp_client.py     — JSON-RPC 2.0 client for the MCP server
  tools.py          — OpenAI function definitions (8 tools)
  security.py       — JWT creation and validation
  database.py       — asyncpg pool, schema initialisation
  repository.py     — CRUD: conversations, messages, tool_call_logs
  logging_config.py — JSON formatter, log level config
  models.py         — Pydantic request/response models

frontend/
  src/app/           — Next.js App Router pages and API proxy route
  src/components/    — ChatInterface, Message renderer (markdown-aware)
  src/lib/api.ts     — Session types, SSE async generator parser
```

Each module has a single responsibility. `chat_engine.py` calls `mcp_client.py` and `repository.py` but has no knowledge of HTTP routing. `main.py` wires dependencies but contains no business logic.

### Structured logging

All logs are emitted as single-line JSON objects:

```json
{
  "timestamp": "2025-04-30T14:23:01.442Z",
  "level": "INFO",
  "logger": "backend.chat_engine",
  "message": "Chat turn complete",
  "model": "gpt-4.1-mini",
  "conversation_id": "a3f1...",
  "input_tokens": 412,
  "output_tokens": 87,
  "latency_ms": 1843,
  "authenticated": true
}
```

Every request gets a UUID injected via middleware and returned as `X-Request-ID`. Tool call logs include per-tool latency and error fields. This makes it straightforward to query: average latency per tool, error rates by tool name, token spend per session.

### Rate limiting

`slowapi` enforces 30 requests per minute per IP on `/api/chat`. Exceeded requests return HTTP 429 with a `Retry-After` header. The limit is high enough that legitimate users never hit it, low enough to prevent scraping or abuse.

### Error handling

Errors are handled at three levels:
1. **Tool call failures** — caught per tool, logged with full context, returned to the model as a tool result. The model can acknowledge the failure and suggest alternatives without crashing the session.
2. **MCP transport errors** — `httpx` raises on non-2xx responses; these are caught and wrapped as `RuntimeError` with meaningful messages.
3. **Unhandled exceptions in `stream_chat`** — caught at the outermost level, logged via `log.exception()`, and emitted as an SSE `error` event. The frontend displays a user-friendly message rather than a broken connection.

### Tests

```
backend/tests/
  conftest.py          — Env vars, asyncio backend fixture
  test_security.py     — 6 JWT tests (round-trip, expiry, tampered signature, None/empty inputs)
  test_mcp_client.py   — 4 tests with respx HTTP mocking (success, MCP error, HTTP 500, multi-block join)
  test_api.py          — 4 tests with AsyncMock DB pool (health check, empty messages rejected,
                         SSE stream events, X-Request-ID header present)
```

**14 tests, 0 failures.** The suite runs without network access or real credentials — `respx` intercepts all outbound HTTP calls, and the database pool is replaced with `AsyncMock`. The full suite completes in under 2 seconds and runs automatically in CI on every push to `main`.

The `test_chat_streams_sse_events` test validates the full SSE contract: correct `Content-Type`, correct number of token events, correct ordering, and presence of the `done` event — the test most likely to catch a streaming regression.

### Session persistence

Session state (JWT, customer name, full conversation history) is written to `localStorage` on every change. On page load, the component restores from storage. Sign-out clears storage explicitly. Users never lose their authenticated session or conversation history from a browser refresh.

---

## Production Readiness

### Deployment pipeline (CI/CD)

Every push to `main` triggers a GitHub Actions workflow with no manual steps:

```
push to main
  → Run tests (pytest)
  → Build backend Docker image  — tagged :latest and :<commit-sha>
  → Build frontend Docker image — multi-stage, Next.js standalone output
  → Push both to AWS ECR
  → SCP docker-compose.prod.yml + Caddyfile to EC2
  → Write /opt/meridian/.env from GitHub Secrets
  → docker compose pull && up -d --remove-orphans
```

Zero secrets are stored in the repository. Ten GitHub Actions secrets cover all credentials, AWS identifiers, and infrastructure addresses. The commit SHA tag on every image provides a full rollback path — to roll back, update `ECR_REGISTRY` image tag and re-run `docker compose up`.

### Infrastructure

| Component | Choice | Rationale |
|---|---|---|
| Compute | AWS EC2 with IAM instance role | No hardcoded AWS credentials on the server |
| Container registry | AWS ECR | Images tagged by commit SHA for rollback traceability |
| TLS | Caddy 2 with Let's Encrypt | Automatic certificate provisioning, zero config |
| Database | PostgreSQL 16 (Alpine) | Named Docker volume; survives container restarts |
| Reverse proxy | Caddy | HTTP→HTTPS redirect, frontend proxy in 3 lines of config |

### Resilience

- The asyncpg pool reconnects on transient database failures
- The MCP client has a 30-second timeout; slow tool calls surface as errors rather than hung connections
- `--remove-orphans` on every deploy cleans up stale containers without downtime for healthy services
- Caddy handles TLS renewal automatically; no manual certificate rotation

### Evaluation approach

The prototype was validated against all 8 MCP tool workflows:

| Scenario | Validated |
|---|---|
| Browse catalog without authentication | ✅ |
| Search products by keyword | ✅ |
| Get product details by SKU | ✅ |
| Attempt order lookup without PIN — model asks for auth | ✅ |
| Authenticate with correct PIN — JWT issued | ✅ |
| Authenticate with wrong PIN — model explains and retries | ✅ |
| View order history after authentication | ✅ |
| Place order with confirmation step before create_order call | ✅ |

**Known gaps in evaluation:** Hallucination rate on product descriptions is not measured. Long-session context degradation (after 20+ turns) is not tested. These would be the first additions before a production go-live.

### What would improve with more time

| Limitation | Impact | Path forward |
|---|---|---|
| Single EC2 instance | Single point of failure | PostgreSQL to RDS; EC2 behind ALB; ECS Fargate for backend |
| No LLM output quality metrics | Hallucination/refusal rate unknown | LLM-as-judge eval on sampled conversations |
| Token spend not alarmed | Cost spikes invisible | CloudWatch metric filter on `output_tokens` in structured logs |
| No conversation summarisation | Long sessions grow context unboundedly | Sliding window or summary injection after N turns |

---

## Running Locally

```bash
git clone <repo-url> && cd mcp

# Set required env vars
cp .env.example .env
# Fill in: OPENAI_API_KEY, SESSION_SECRET, MCP_SERVER_URL, POSTGRES_PASSWORD

docker compose up --build
# Frontend: http://localhost:3000
# Backend health: http://localhost:8000/health
```

**Run tests:**
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
pytest -v
```

---

## Test Accounts

The MCP server is pre-seeded with demo accounts:

| Email | PIN | Name |
|---|---|---|
| donaldgarcia@example.net | 7912 | Donald Garcia |
| michellejames@example.com | 1520 | Michelle James |
| laurahenderson@example.org | 1488 | Laura Henderson |
| spenceamanda@example.org | 2535 | Amanda Spence |
| glee@example.net | 4582 | G. Lee |

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `OPENAI_API_KEY` | ✅ | OpenAI API key |
| `OPENAI_MODEL` | ✅ | Model name — `gpt-4.1-mini` (default) |
| `SESSION_SECRET` | ✅ | 32+ byte random string for JWT signing |
| `MCP_SERVER_URL` | ✅ | MCP server endpoint (Streamable HTTP) |
| `DATABASE_URL` | ✅ | PostgreSQL connection string |
| `POSTGRES_PASSWORD` | ✅ | Postgres password (used in docker-compose) |
| `CORS_ORIGINS` | optional | Comma-separated allowed origins (defaults to localhost) |
