# System & Agent Architecture

This document details the runtime infrastructure, **LangGraph** multi-node agent orchestration, memory persistence hierarchy, **Redis** caching/rate-limiting layers, and defense-in-depth security architecture of **Aqar-AI (عقار ذكي)**.

---

## 1. Overall System Architecture

Aqar-AI separates presentation, API orchestration, agent reasoning, hybrid vector retrieval, relational persistence, and caching into clear, loosely coupled boundaries.

```mermaid
flowchart TD
    User["User Browser (Arabic RTL / English)"] -->|"HTTPS / REST + SSE"| Frontend["React 19 SPA (frontend/src/* / Nginx or Vite)"]
    Frontend -->|"REST JSON + POST /api/v1/chat/stream"| API["FastAPI Gateway (backend/app/main.py)"]

    subgraph BackendCore["FastAPI Application Layer (backend/app)"]
        API --> MW["CORS + Request Logging Middleware (X-Request-ID)"]
        MW --> Auth["JWT Auth & Argon2id Security (core/deps.py, core/security.py)"]
        MW --> Routes["API v1 Routers (api/v1/*.py)"]
        Routes --> CacheRL["Redis Cache & Rate Limiter (core/redis_client.py)"]
        Routes --> AgentSvc["Agent Service & SSE Streamer (agent/service.py)"]
        Routes --> RAG["Hybrid RAG & Valuation Engine (rag/retrieval.py)"]
    end

    subgraph AgentLayer["LangGraph Orchestration (agent/graph.py)"]
        AgentSvc --> LG["Compiled StateGraph (AgentState)"]
        LG --> Tools["5 Grounded Tools (agent/tools.py)"]
        Tools --> RAG
        Tools --> InterestSvc["Interest Service (services/interest.py)"]
    end

    subgraph DataStores["Persistence & External Services"]
        CacheRL -->|"Fallback: In-Memory Sliding Window"| Redis[("Redis 7 Cache & Counters")]
        Routes -->|"SQLAlchemy 2.0 + Alembic"| PG[("PostgreSQL 16 (users, chat_sessions, chat_messages, favorites, interests)")]
        LG -->|"Checkpointer: PG -> SQLite -> Memory"| Ckpt[("LangGraph Checkpoints")]
        RAG -->|"Dense E5 + Sparse BM25"| Qdrant[("Qdrant Vector Store (egypt_real_estate)")]
        LG -->|"ChatOpenAI (streaming=True)"| LLM["OpenAI-Compatible LLM (OpenRouter / Configurable)"]
        LG -.->|"Optional Callbacks"| Langfuse["Langfuse Telemetry"]
    end
```

### Component Responsibilities

| Layer | Implementation | Key Responsibilities |
|---|---|---|
| **Frontend SPA** | [`frontend/src/App.tsx`](../frontend/src/App.tsx), [`frontend/src/api/client.ts`](../frontend/src/api/client.ts) | Arabic-first RTL UI across 7 routes (`/`, `/chat`, `/properties/:id`, `/compare`, `/favorites`, `/evaluate`, `/auth`); consumes typed JSON APIs and parses SSE `ChatEvent` frames via `ReadableStream`. |
| **API Gateway** | [`backend/app/main.py`](../backend/app/main.py) | Registers `/health`, `/ready`, and `/api/v1/*` routers; rejects placeholder or undersized `JWT_SECRET` values in `ENV=prod`; injects `X-Request-ID`; emits structured JSON logs; serves built `frontend/dist/` when present. |
| **Relational DB** | [`backend/app/db/models.py`](../backend/app/db/models.py), [`backend/alembic/versions/0001_init_tables.py`](../backend/alembic/versions/0001_init_tables.py) | Authoritative storage for `users`, `chat_sessions`, `chat_messages`, `favorites`, and `interests`. |
| **Vector Store** | [`backend/app/rag/vector_store.py`](../backend/app/rag/vector_store.py), [`backend/app/rag/retrieval.py`](../backend/app/rag/retrieval.py) | Hybrid dense (`intfloat/multilingual-e5-small`, 384-dim cosine) + sparse (`Qdrant/bm25`) search with strict metadata payload indexes and optional CrossEncoder reranking. |
| **Cache & Limiter** | [`backend/app/core/redis_client.py`](../backend/app/core/redis_client.py) | Caches search and transaction-specific market stats (`CACHE_TTL_SECONDS=300`) and enforces per-IP/per-user auth, chat, and buyer-interest rate limits with graceful in-memory fallback. |

---

## 2. Multi-Node LangGraph Agent Architecture

The conversational advisor is compiled in [`backend/app/agent/graph.py`](../backend/app/agent/graph.py) as a `StateGraph(AgentState)` with four nodes and strict conditional routing.

```mermaid
flowchart TD
    Start(("START")) --> GI["guardrail_input"]
    GI -->|"guardrail_blocked == True"| EndNode(("END"))
    GI -->|"guardrail_blocked == False"| AM["agent_model"]
    AM -->|"tools_condition -> tool_calls present"| Tools["tools (ToolNode)"]
    Tools -->|"tool results appended"| AM
    AM -->|"tools_condition -> __end__"| GO["guardrail_output"]
    GO --> EndNode
```

### `AgentState` Definition ([`backend/app/agent/state.py`](../backend/app/agent/state.py))

```python
class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    session_id: str
    user_id: str | None
    intent: str
    guardrail_blocked: bool
    block_reason: str | None
    turn_properties: list[dict[str, Any]]
    grounding_warnings: list[str]
```

### Node-by-Node Execution Flow

1. **`guardrail_input` ([`backend/app/agent/graph.py`](../backend/app/agent/graph.py), [`backend/app/agent/guardrails.py`](../backend/app/agent/guardrails.py)):**
   - Extracts the latest `HumanMessage` and runs `validate_user_input()`:
     - Rejects null bytes (`\x00`), >3 ASCII control characters, or >3 Unicode bidi override characters (`\u202a–\u202e`, `\u2066–\u2069`).
     - Scans for XSS payloads (`<script>`, `<iframe>`, `javascript:`, `data:text/html`, inline `on*=`) and bilingual Arabic/English prompt injection / jailbreak / system-prompt extraction patterns.
     - If unsafe, sets `guardrail_blocked=True`, appends `BILINGUAL_REFUSAL_MESSAGE`, and routes directly to `END` without invoking the LLM.
   - Runs `classify_intent()` with deterministic priority:
     `register_interest` → `compare` → `price_stats` → `installment` → `search` → `general`.

2. **`agent_model` ([`backend/app/agent/graph.py`](../backend/app/agent/graph.py), [`backend/app/agent/prompts.py`](../backend/app/agent/prompts.py)):**
   - Trims conversation history via `trim_conversation_messages(..., max_messages=16)` in atomic blocks so an `AIMessage` with `tool_calls` is never separated from its corresponding `ToolMessage` responses, and orphaned `ToolMessage` records are dropped.
   - Prepends `build_system_message(intent)`, combining the 7 strict grounding rules in `SYSTEM_PROMPT` with turn-specific `_INTENT_GUIDANCE`.
   - Invokes `get_llm().bind_tools(TOOLS)` (`ChatOpenAI`, `temperature=0.2`, `streaming=True`, `timeout=60`, `max_retries=2`, `recursion_limit=12`).

3. **`tools` (`ToolNode(TOOLS)` in [`backend/app/agent/tools.py`](../backend/app/agent/tools.py)):**
   - Executes any of the 5 grounded tools requested by the model:
     - `search_properties`: Queries `retrieve_properties(..., k=6)` and sanitizes listing text with `sanitize_untrusted_text()`.
     - `compare_properties`: Fetches 1–6 listings via `get_property()`, computes `price_per_sqm`, `down_payment_10pct`, and `monthly_8yr_0pct`, and flags `lowest_price_id` & `best_value_per_sqm_id`.
     - `get_price_stats`: Calls `get_location_price_stats()` across the indexed catalog.
     - `register_interest`: Validates buyer name (`>= 3` chars), Egyptian mobile (`^(?:\+20|0)1[0125][0-9]{8}$`), and verified `property_id`, then persists an `interests` row (`status="pending"`) via `create_interest()`.
     - `calculate_installment`: Validates finite positive numeric bounds and computes down payment, financed principal, monthly, quarterly, and total payable amounts (supporting 0% and interest-bearing amortized plans, tagged `"estimate only"`).

4. **`guardrail_output` ([`backend/app/agent/graph.py`](../backend/app/agent/graph.py), [`backend/app/agent/guardrails.py`](../backend/app/agent/guardrails.py)):**
   - Slices messages strictly **after the last `HumanMessage`** (`extract_turn_messages`) so prior turns' listings never bleed into the current turn's `turn_properties`.
   - Extracts and validates `Property` objects from `PROPERTY_TOOL_NAMES` (`{"search_properties", "compare_properties", "get_price_stats"}`).
   - Calls `verify_grounded_response()`:
     - Redacts any Markdown or bare URL not present in the current turn's retrieved `turn_properties` (and blocks `javascript:`, `vbscript:`, `data:`, and `/search?q=` links).
     - Detects false booking confirmations (e.g., `تم الحجز النهائي`, `booking is confirmed`) when `register_interest` was not called and appends `_BOOKING_DISCLAIMER`.
     - Updates the final `AIMessage` in state if redacted/annotated and records `grounding_warnings`.

### Streaming & Deterministic Fallback (`backend/app/agent/service.py`)

- `stream_chat()` uses `agent.stream(..., stream_mode=["messages", "updates"])`:
  - Emits `token` events for `AIMessageChunk` text deltas from the `agent_model` node.
  - Emits `tool` `started` and `completed` events from `agent_model` and `tools` updates.
  - Emits `properties` with deduplicated `Property[]` objects at turn completion, persists the turn to PostgreSQL (`persist_chat_turn`), logs telemetry (`log_agent_run`), and closes with `done`.
- If `LLM_API_KEY` is blank (and no mock is active) or the LLM errors **before** any tokens are emitted, `_deterministic_fallback()` executes tool-grounded intent routing (`get_price_stats`, `calculate_installment`, `compare_properties`, `register_interest`, or `search_properties`) and streams valid `ChatEvent` frames cleanly.

---

## 3. Memory & Persistence Hierarchy

Aqar-AI maintains **two complementary persistence layers** for conversations:

### A. LangGraph Graph State Checkpointer ([`backend/app/agent/memory.py`](../backend/app/agent/memory.py))

`get_checkpointer()` initializes the checkpoint backend in strict priority order, keyed by the server-generated `ChatSession.checkpoint_id`. Existing authenticated sessions retain their original checkpoint key during migration; deleted and recreated sessions get a new key.
Deleting an owned session calls the checkpointer's `delete_thread()` before removing its relational rows. Migration downgrade is refused while any active session has a rotated checkpoint key, avoiding silent loss of agent continuity.

```mermaid
flowchart TD
    Init["get_checkpointer()"] --> PGCheck{"DATABASE_URL is PostgreSQL & reachable (2s timeout)?"}
    PGCheck -->|Yes| PGSaver["PostgresSaver (psycopg_pool ConnectionPool 1..10)"]
    PGCheck -->|No| SQLiteCheck{"AGENT_MEMORY_DB writable?"}
    SQLiteCheck -->|Yes| SQLiteSaver["SqliteSaver (WAL mode, synchronous=NORMAL)"]
    SQLiteCheck -->|No| MemSaver["MemorySaver (In-process volatile fallback)"]
```

- Connection cleanup is registered via `atexit.register(close_checkpointer)`.

### B. Canonical PostgreSQL Chat History ([`backend/app/db/models.py`](../backend/app/db/models.py))

Independent of the LangGraph checkpoint binary blobs, `persist_chat_turn()` writes structured conversation turns to PostgreSQL:
- `chat_sessions`: `id` (`VARCHAR(64)`), `user_id` (`UUID`, nullable for anonymous sessions, `ON DELETE SET NULL`), `title` (first 60 characters of the initial user prompt), `created_at`, `updated_at`.
- `chat_messages`: `id` (`UUID`), `session_id` (`FK -> chat_sessions.id ON DELETE CASCADE`), `role` (`user`/`assistant`), `content`, `properties_json` (`JSONB`), `tool_calls_json` (`JSONB`), `created_at`.
- **Ownership Enforcement:** `_enforce_session_ownership()` binds registered sessions to their JWT user and guest sessions to a random capability whose hash is stored in `chat_sessions`. Checkpoint generations rotate when a row is recreated, so deleted sessions cannot resume old checkpoint state.

---

## 4. Redis Caching & Rate Limiting

Implemented in [`backend/app/core/redis_client.py`](../backend/app/core/redis_client.py) with a `1.5s` socket/connect timeout and a `30s` reconnect cooldown when Redis is unreachable:

| Feature | Redis Key Pattern | TTL / Window | Fallback When Redis Unavailable |
|---|---|---|---|
| **Search Cache** | `search:v2:<sha256(normalized SearchRequest)>` | `CACHE_TTL_SECONDS` (default `300s`, skipped if `include_live=true`) | Cache miss (`cached=false`); live Qdrant query runs |
| **Market Stats Cache** | `stats:market:v2:<transaction_type>` | `CACHE_TTL_SECONDS` (default `300s`) | Recomputed from the full deduplicated listing corpus |
| **Auth Rate Limit** | `rl:auth:<client_ip>:<bucket>` | Fixed 60s window, `RATE_LIMIT_AUTH_PER_MIN` (default `20/min`) | Thread-safe in-memory `deque` sliding window (bounded at 4,096 buckets) |
| **Chat Rate Limit** | `rl:chat:user:<uuid>:<bucket>` or `rl:chat:ip:<ip>:<bucket>` | Fixed 60s window, `RATE_LIMIT_CHAT_PER_MIN` (default `30/min`) | Thread-safe in-memory `deque` sliding window |

---

## 5. Security & Observability Model

- **Authentication & Password Hashing ([`backend/app/core/security.py`](../backend/app/core/security.py)):**
  - Passwords hashed with **Argon2id** (`argon2.PasswordHasher()`).
  - Stateless **HS256 JWT** access tokens (`sub`, `iat`, `exp`, `type="access"`), expiring after `JWT_EXPIRE_MIN` (default `1440` min / 24h).
  - Production startup invariants in [`backend/app/main.py`](../backend/app/main.py): refuses to boot (`RuntimeError`) when `JWT_SECRET` or the PostgreSQL password is a known placeholder, shorter than 32 bytes, or obviously low-diversity. Docker Compose also requires `POSTGRES_PASSWORD` instead of supplying a shared default.
- **Untrusted Content & Frontend XSS Protection:**
  - Scraped/CSV listing descriptions and titles pass through `sanitize_untrusted_text()` (stripping `<script>`, `<style>`, `<iframe>`, HTML tags, control characters, and LLM delimiter tokens like `<|im_start|>`, `[INST]`, `<<SYS>>`).
  - Frontend [`MarkdownText.tsx`](../frontend/src/components/MarkdownText.tsx) renders safe React nodes without `dangerouslySetInnerHTML`, and `safeHttpUrl()` permits only `http:` / `https:` links.
- **CORS & Reverse-Proxy Hardening:**
  - Strict CORS allowlist (`settings.origins`), explicit methods (`GET`, `POST`, `PATCH`, `DELETE`, `OPTIONS`), and headers (`Authorization`, `Content-Type`, `X-Request-ID`).
  - [`backend/Dockerfile`](../backend/Dockerfile) runs under non-root UID/GID `10001` (`appuser`).
  - [`deploy/Caddyfile`](../deploy/Caddyfile) sets security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`), strips `Server`, and configures `flush_interval -1` on `/api/v1/chat/stream` so SSE tokens flush unbuffered without proxy buffering.
- **Structured Observability ([`backend/app/core/logging.py`](../backend/app/core/logging.py), [`backend/app/agent/observability.py`](../backend/app/agent/observability.py)):**
  - Every HTTP request gets an `X-Request-ID` correlation header and emits a JSON `http_request` log with `rid`, `method`, `path`, `status`, and `ms`.
  - Every agent turn emits an `agent_run` JSON event with `session_id`, `intent`, `tools`, `latency_ms`, `property_count`, `warnings`, and `warning_count`. Langfuse traces are attached only when credentials are configured and neither the current turn nor stored session history contains contact details; a privacy-check database failure suppresses the trace.
