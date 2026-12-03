# Aqar-AI (عقار ذكي)

**Egyptian Real Estate RAG, Market Valuation & Agentic AI Copilot** — *Digital Egypt Pioneers Initiative (DEPI) Graduation Project*

Aqar-AI (`عقار ذكي`) is a full-stack bilingual (Arabic & English) Egyptian real estate discovery, market valuation, and conversational advisory platform. It pairs a **Hybrid Vector + BM25 RAG v2 pipeline** (Qdrant + `intfloat/multilingual-e5-small` + optional multilingual CrossEncoder reranking) with a **Multi-Node LangGraph Agent** guarded by input/output safety checks, backed by **FastAPI**, **PostgreSQL**, **Redis**, and a **React 19 + TypeScript Calm Warm Limestone Arabic RTL** web interface.

---

## Documentation Index

| Document | Scope |
|---|---|
| [Architecture & Agent Design](docs/architecture.md) | Infrastructure topology, LangGraph `StateGraph` (`guardrail_input` → `agent_model` ↔ `tools` → `guardrail_output`), memory checkpointer hierarchy, Redis caching & rate limiting, security & observability |
| [Data Engineering Pipeline](docs/data.md) | Kaggle dataset (`waddahali/real-estate-listings`), bilingual Arabic/English normalization, `parse_budget`, 23 Egyptian district alias groups, rejection filters, deterministic UUID5 indexing, CLI scripts |
| [API & SSE Contract (`v1`)](docs/api-contract.md) | Canonical Pydantic schemas (`backend/app/schemas/contract.py`), `/health`, `/ready`, `/api/v1/*` endpoints, and Server-Sent Events `ChatEvent` streaming protocol |
| [Evaluation Framework](docs/evals.md) | 45 bilingual benchmark queries (`evals/dataset.jsonl`), `evals/run.py` runner, constraint precision metrics, and benchmark template |
| [Limitations & Roadmap](docs/limitations.md) | Honest technical trade-offs (external dataset download, CPU CrossEncoder latency, indicative installment math, lead logging vs. binding booking) & future milestones |
| [Azure Live Deployment](deploy/azure/README.md) | One-command Azure VM deployment, HTTPS endpoint, dataset bootstrap, automatic deploys from `main`, and cost estimate |
| [Graduation Defense Guide](docs/defense-guide.md) | DEPI presentation flow, live demo script, system talking points, and anticipated examiner Q&A |
| [Canonical SQL Schema](docs/db-schema.sql) | PostgreSQL DDL mirror of SQLAlchemy ORM models and Alembic migration `0001_init_tables` |

---

## Key Features

- **Hybrid Bilingual Arabic/English RAG v2 ([`backend/app/rag/`](backend/app/rag/)):**
  - Combines **dense multilingual embeddings** (`intfloat/multilingual-e5-small`, 384-dim cosine similarity with `passage:` / `query:` prefixes) and **Qdrant BM25 sparse vectors** (`FastEmbedSparse("Qdrant/bm25")`) in a single hybrid Qdrant collection (`egypt_real_estate`), with clean fallback to dense-only retrieval if sparse weights are unavailable offline.
  - Bilingual text normalization (`normalize_text`), budget extraction (`parse_budget` supporting Arabic-Indic numerals `٠-٩`, Eastern Arabic digits `۰-۹`, `مليون`/`million`/`m`, and `ألف`/`k`), and **23 Egyptian district alias groups** (`expand_location_aliases`) so Arabic and English queries hit identical listings.
  - Strict Qdrant payload filtering (`price`, `bedrooms`, `area_sqm`, `location`, `property_type`, `sources`), `property_id` deduplication, and optional multilingual CrossEncoder reranking (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` when `RERANK_ENABLED=true`).

- **Multi-Node LangGraph Agent with 5 Grounded Tools & Guardrails ([`backend/app/agent/`](backend/app/agent/)):**
  - `StateGraph(AgentState)` flow: `START` → `guardrail_input` → (`END` if blocked | `agent_model` ↔ `tools`) → `guardrail_output` → `END`.
  - **Input Guardrail:** Blocks prompt injection (English & Arabic), XSS/HTML payloads, null bytes, and excessive control/bidi override characters (`validate_user_input`), while classifying turn intent (`register_interest`, `compare`, `price_stats`, `installment`, `search`, `general`).
  - **5 Grounded Tools:** `search_properties`, `compare_properties`, `get_price_stats`, `register_interest`, and `calculate_installment`. Untrusted text from listings is sanitized (`sanitize_untrusted_text`) before entering tool payloads.
  - **Output Guardrail:** Strips unverified or disallowed URLs (including `javascript:`, `data:`, and fabricated `/search?q=` links) and appends a bilingual disclaimer if any false booking confirmation appears without `register_interest`.
  - **Deterministic Fallback:** When `LLM_API_KEY` is unconfigured or the upstream LLM fails before streaming tokens, `_deterministic_fallback` answers strictly via the real backend tools rather than hallucinating.

- **PostgreSQL + Redis + Qdrant Persistence & Production Stack:**
  - **PostgreSQL + Alembic (`backend/alembic/versions/0001_init_tables.py`):** Stores `users` (Argon2id password hashes), `chat_sessions`, `chat_messages` (with JSONB `properties_json` & `tool_calls_json`), `favorites`, and `interests` (replacing legacy JSON orders).
  - **LangGraph Memory Hierarchy:** `PostgresSaver` → `SqliteSaver` (`./data/agent_memory.db` with WAL mode) → `MemorySaver`.
  - **Redis (`backend/app/core/redis_client.py`):** Caches `/api/v1/search` (`search:v2:<sha256>`) and sale/rent market stats (`stats:market:v2:<type>`) and enforces auth/chat/interest rate limits with thread-safe in-memory sliding-window fallback if Redis is offline.
  - **Containerized Reverse-Proxy Stack ([`deploy/`](deploy/docker-compose.yml)):** 6-service Docker Compose (`postgres`, `redis`, `qdrant`, `api`, `frontend`, `caddy`) with unbuffered SSE routing (`flush_interval -1` in [`deploy/Caddyfile`](deploy/Caddyfile)), backup script ([`deploy/backup.sh`](deploy/backup.sh)), and optional **Langfuse** telemetry.

- **Calm Warm Limestone Arabic RTL UI ([`frontend/`](frontend/)):**
  - Built with **React 19**, **TypeScript**, **Vite 6**, **Tailwind CSS v4**, **TanStack React Query**, **Zustand**, and **Lucide React**.
  - Editorial architectural palette (`#F7F5F0` Warm Limestone canvas, `#143F3B` Deep Pine, `#B46440` Terracotta) with RTL-first typography (`Cairo` & `IBM Plex Sans Arabic`).
  - 7 client routes: Search (`/`), Streaming AI Advisor (`/chat`), Property Details (`/properties/:id`), Side-by-Side Compare (`/compare`), Favorites (`/favorites`), Fair-Value Market Evaluator & Installment Planner (`/evaluate`), and Auth & Buyer Interests Portal (`/auth`).

---

## Project Directory Tree

```text
aqar-ai/
├── .github/
│   ├── pull_request_template.md
│   └── workflows/
│       └── ci.yml                         # GitHub Actions CI (backend, frontend, compose-check)
├── .gitignore
├── .pre-commit-config.yaml                # Pre-commit hooks (hygiene + ruff + ruff-format)
├── Makefile                               # Developer shortcuts (up, down, test, lint, index, eval)
├── README.md                              # Project overview & quickstart
├── backend/
│   ├── Dockerfile                         # Non-root FastAPI + Alembic production image
│   ├── pyproject.toml                     # Pytest & Ruff configuration
│   ├── requirements.txt                   # Core Python runtime dependencies
│   ├── requirements-dev.txt               # Dev/test dependencies (pytest, pytest-cov, ruff)
│   ├── alembic.ini                        # Alembic migration config
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   │       └── 0001_init_tables.py        # users, chat_sessions, chat_messages, favorites, interests
│   ├── app/
│   │   ├── main.py                        # FastAPI app, CORS, request logging, SPA static mount
│   │   ├── agent/
│   │   │   ├── graph.py                   # LangGraph StateGraph & ChatOpenAI binding
│   │   │   ├── guardrails.py              # Bilingual injection/XSS filter, intent, URL/booking grounding
│   │   │   ├── memory.py                  # PostgresSaver -> SqliteSaver -> MemorySaver + PG turn persistence
│   │   │   ├── observability.py           # Optional Langfuse callback + JSON agent telemetry
│   │   │   ├── prompts.py                 # Grounded system prompt & per-intent guidance
│   │   │   ├── service.py                 # run_chat, stream_chat SSE generator & deterministic fallback
│   │   │   ├── state.py                   # AgentState, turn message slicing & history trimming
│   │   │   └── tools.py                   # 5 grounded LangChain tools
│   │   ├── api/v1/
│   │   │   ├── auth.py                    # /auth/register, /auth/login, /auth/me
│   │   │   ├── chat.py                    # /chat, /chat/stream, /sessions (+ /chat/sessions aliases)
│   │   │   ├── favorites.py               # /favorites CRUD
│   │   │   ├── health.py                  # /health & /ready probes
│   │   │   ├── interest.py                # /interests (+ /interest alias) CRUD
│   │   │   ├── search.py                  # /search & /properties/{property_id}
│   │   │   └── stats.py                   # /stats, /stats/price, /stats/evaluate
│   │   ├── core/
│   │   │   ├── config.py                  # Pydantic Settings (.env)
│   │   │   ├── deps.py                    # get_current_user & get_optional_user JWT deps
│   │   │   ├── logging.py                 # Structured JSON formatter
│   │   │   ├── redis_client.py            # Redis JSON cache & rate limiter with memory fallback
│   │   │   └── security.py                # Argon2id hashing & HS256 JWT helpers
│   │   ├── db/
│   │   │   ├── models.py                  # SQLAlchemy 2.0 ORM models
│   │   │   └── session.py                 # Engine, SessionLocal & DB health check
│   │   ├── rag/
│   │   │   ├── chunking.py                # Arabic/English RecursiveCharacterTextSplitter & Document builder
│   │   │   ├── embeddings.py              # E5Embeddings ('passage:' / 'query:') & HF loader
│   │   │   ├── indexing.py                # Deterministic UUID5 batch upsert CLI into Qdrant
│   │   │   ├── ingestion.py               # CSV normalization, rejection filters & dedup
│   │   │   ├── normalize.py               # Arabic/English text normalization, parse_budget & 23 district groups
│   │   │   ├── rerank.py                  # Multilingual CrossEncoder reranker
│   │   │   ├── retrieval.py               # Hybrid search, Qdrant filters, stats & fair-value evaluation
│   │   │   └── vector_store.py            # QdrantClient, hybrid dense+sparse collection & payload indexes
│   │   ├── schemas/
│   │   │   └── contract.py                # Canonical API & SSE Pydantic v2 contracts
│   │   └── services/
│   │       └── interest.py                # Buyer phone/name validation & interest persistence
│   ├── scripts/
│   │   ├── bootstrap.py                   # End-to-end download -> ingest -> Qdrant index CLI
│   │   ├── download_data.py               # Kaggle / URL / local CSV staging CLI
│   │   └── inspect_dataset.py             # Raw CSV & processed JSON inspection CLI
│   └── tests/
│       ├── conftest.py
│       ├── integration/
│       │   └── test_auth_and_db.py
│       └── unit/
│           ├── test_agent.py
│           ├── test_api_auth_and_security.py
│           ├── test_api_interest_favorites_chat.py
│           ├── test_api_search_stats.py
│           ├── test_ingestion.py
│           ├── test_normalize.py
│           └── test_rag.py
├── data/
│   ├── raw/.gitkeep
│   └── processed/.gitkeep
├── deploy/
│   ├── .env.example                       # Docker Compose environment template
│   ├── Caddyfile                          # Reverse proxy (SSE flush_interval -1, security headers)
│   ├── backup.sh                          # PostgreSQL dump + Qdrant snapshot backup script
│   └── docker-compose.yml                 # 6-service production Compose stack
├── docs/
│   ├── api-contract.md
│   ├── architecture.md
│   ├── data.md
│   ├── db-schema.sql
│   ├── defense-guide.md
│   ├── evals.md
│   ├── limitations.md
│   └── legacy-ui/index.html               # Legacy pre-React single-file prototype
├── evals/
│   ├── dataset.jsonl                      # 45 bilingual Arabic/English evaluation queries
│   ├── run.py                             # Retrieval constraint precision & latency evaluator
│   └── results/                           # Generated JSON eval reports (gitignored)
└── frontend/
    ├── Dockerfile                         # Node 20 builder -> Nginx 1.27 Alpine SPA image
    ├── index.html                         # RTL Arabic shell & Google Fonts
    ├── nginx.conf                         # SPA routing & /nginx-health
    ├── package.json
    ├── vite.config.ts                     # Dev proxy (/api, /health, /ready -> 127.0.0.1:8000) & Vitest config
    └── src/
        ├── App.tsx                        # React Router v7 route definitions
        ├── index.css                      # Warm Limestone theme tokens & Markdown prose styles
        ├── types.ts                       # TypeScript mirrors of backend schemas
        ├── api/client.ts                  # Typed fetch + SSE streaming client
        ├── store/useAppStore.ts           # Zustand persisted auth, favorites IDs & compare items
        ├── lib/format.ts                  # EGP, date & safe URL formatters
        ├── components/                    # CompareBar, Layout, MarkdownText, PropertyCard, PropertyModal
        └── pages/                         # SearchPage, ChatPage, PropertyDetailsPage, ComparePage, FavoritesPage, EvaluationPage, AuthPage
```

---

## Quickstart

### Prerequisites

- **Python** `>= 3.11` and **Node.js** `>= 20` (for local development)
- **Docker & Docker Compose v2** (for the containerized production stack)
- **PostgreSQL 16**, **Redis 7** (optional in dev — falls back gracefully to in-memory rate limiting), and **Qdrant** (embedded `./qdrant_storage` locally or `qdrant/qdrant:v1.12.4` via Compose)

---

### Option 1: Docker Compose Stack (Recommended)

The production stack is defined in [`deploy/docker-compose.yml`](deploy/docker-compose.yml) with an environment template in [`deploy/.env.example`](deploy/.env.example).

1. **Configure environment variables:**
   ```bash
   cp deploy/.env.example deploy/.env
   # Edit deploy/.env to set POSTGRES_PASSWORD, JWT_SECRET, LLM_API_KEY, and DOMAIN (:80 for local HTTP)
   ```

2. **Start all 6 services (`postgres`, `redis`, `qdrant`, `api`, `frontend`, `caddy`):**
   ```bash
   docker compose -f deploy/docker-compose.yml up -d --build
   # Or using the root Makefile shortcut:
   make up
   ```

3. **Bootstrap the property index inside the `api` container:**
   ```bash
   docker compose -f deploy/docker-compose.yml exec api python scripts/bootstrap.py --dataset waddahali/real-estate-listings
   # Or if data/raw/properties.csv is already staged locally:
   docker compose -f deploy/docker-compose.yml exec api python scripts/bootstrap.py --skip-download
   ```

4. **Verify & Access:**
   - Web UI & Reverse Proxy (Caddy): `http://localhost`
   - Health Check: `http://localhost/health`
   - Index Readiness: `http://localhost/ready`
   - View logs / stop stack: `make logs` / `make down`
   - Back up PostgreSQL & Qdrant snapshot: `bash deploy/backup.sh`

---

### Option 2: Local Development Setup

#### 1. Backend Setup & Database Migrations

```bash
cd backend
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1

pip install -r requirements-dev.txt
```

Create `backend/.env` (loaded automatically by [`backend/app/core/config.py`](backend/app/core/config.py)):

```env
PROJECT_NAME=Aqar-AI
VERSION=1.0.0
ENV=dev
LOG_LEVEL=INFO
ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:8000,http://localhost:8000

# PostgreSQL & Redis
# Set your local database credentials; production requires a strong unique password.
DATABASE_URL=postgresql+psycopg://aqar:YOUR_LOCAL_PASSWORD@localhost:5432/aqar
REDIS_URL=redis://localhost:6379/0

# Qdrant & Embeddings (leave QDRANT_URL unset to use local ./qdrant_storage)
# QDRANT_URL=http://localhost:6333
QDRANT_LOCAL_PATH=./qdrant_storage
QDRANT_COLLECTION=egypt_real_estate
EMBEDDING_MODEL=intfloat/multilingual-e5-small
EMBEDDING_DIM=384
EMBEDDING_DEVICE=cpu
RERANK_ENABLED=false

# LLM Provider (OpenAI-compatible endpoint; deterministic fallback runs if blank)
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=your_api_key_here
LLM_MODEL=meta-llama/llama-3.3-70b-instruct

# Security
JWT_SECRET=change-this-to-a-long-random-secret
JWT_EXPIRE_MIN=1440

# Optional Langfuse Observability
# LANGFUSE_PUBLIC_KEY=
# LANGFUSE_SECRET_KEY=
# LANGFUSE_HOST=https://cloud.langfuse.com
```

Run Alembic database migrations and bootstrap the dataset (see [Data Pipeline Guide](docs/data.md)):

```bash
cd backend
alembic upgrade head

# Option A: Bootstrap from Kaggle (requires Kaggle credentials)
python scripts/bootstrap.py --dataset waddahali/real-estate-listings

# Option B: Bootstrap from a local CSV file
python scripts/bootstrap.py --source-csv ../data/raw/properties.csv
```

Start the FastAPI backend:

```bash
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- Swagger UI: `http://localhost:8000/docs`
- Health check: `http://localhost:8000/health`
- Index readiness: `http://localhost:8000/ready`

#### 2. Frontend Setup

In a separate terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. During development, [`frontend/vite.config.ts`](frontend/vite.config.ts) proxies `/api`, `/health`, and `/ready` to `http://127.0.0.1:8000`.

> **Single-Origin Production Build:** Running `npm run build` in `frontend/` generates `frontend/dist/`. When `frontend/dist/index.html` is present, [`backend/app/main.py`](backend/app/main.py) automatically mounts `/assets` and serves the React SPA directly on port `8000`.

---

## API Endpoints Overview

Full request/response models and SSE frame specifications live in [`docs/api-contract.md`](docs/api-contract.md) and [`backend/app/schemas/contract.py`](backend/app/schemas/contract.py).

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | Public | Liveness & connectivity status for PostgreSQL, Qdrant, and Redis |
| `GET` | `/ready` | Public | Qdrant collection point count, DB, and Redis readiness (`503` if Qdrant unavailable) |
| `POST` | `/api/v1/auth/register` | Public (Rate-limited) | Register user with Argon2id password hash; returns `TokenResponse` (`201`) |
| `POST` | `/api/v1/auth/login` | Public (Rate-limited) | Verify credentials; returns HS256 JWT `TokenResponse` (`200`) |
| `GET` | `/api/v1/auth/me` | Bearer JWT | Return authenticated `UserOut` profile |
| `POST` | `/api/v1/search` | Optional JWT | Hybrid RAG property search with optional sale/rent filter, Qdrant filters & Redis cache |
| `GET` | `/api/v1/properties/{property_id}` | Public | Fetch single property by `property_id` (Qdrant scroll → JSON fallback) |
| `POST` | `/api/v1/chat` | Optional JWT (Rate-limited) | Synchronous LangGraph agent conversation turn |
| `POST` | `/api/v1/chat/stream` | Optional JWT (Rate-limited) | Streaming SSE `ChatEvent` (`token`, `tool`, `properties`, `done`, `error`) |
| `GET` | `/api/v1/sessions` | Bearer JWT | List authenticated user's chat sessions (alias: `/api/v1/chat/sessions`) |
| `GET` | `/api/v1/sessions/{session_id}` | Bearer JWT (Owner) | Fetch session & ordered message history (alias: `/api/v1/chat/sessions/{session_id}`) |
| `DELETE` | `/api/v1/sessions/{session_id}` | Bearer JWT (Owner) | Delete owned session (`204`, alias: `/api/v1/chat/sessions/{session_id}`) |
| `POST` | `/api/v1/interests` | Optional JWT | Record non-binding buyer viewing interest (`201`, alias: `/api/v1/interest`) |
| `GET` | `/api/v1/interests` | Bearer JWT | List authenticated user's submitted buyer interests |
| `PATCH` | `/api/v1/interests/{interest_id}` | Bearer JWT (Owner) | Update status (`pending`, `contacted`, `scheduled`, `closed`, `cancelled`) or notes |
| `DELETE` | `/api/v1/interests/{interest_id}` | Bearer JWT (Owner) | Delete owned interest (`204`) |
| `GET` | `/api/v1/favorites` | Bearer JWT | List saved user favorites |
| `POST` | `/api/v1/favorites` | Bearer JWT | Idempotently save/refresh a favorite property (`201`) |
| `DELETE` | `/api/v1/favorites/{property_id}` | Bearer JWT | Remove favorite (`204`) |
| `GET` | `/api/v1/stats?transaction_type=sale\|rent` | Public | Sale or monthly-rent market KPIs, sample confidence, freshness and top 10 locations |
| `GET` | `/api/v1/stats/price?location=...&transaction_type=sale\|rent` | Public | District price and price/m² distribution for one transaction type |
| `POST` | `/api/v1/stats/evaluate` | Public | Sale or rent fair-value verdict with transaction-matched comparables |

---

## Testing, Linting & Evaluations

All checks run automatically in CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)), via [`Makefile`](Makefile) shortcuts, and via [`.pre-commit-config.yaml`](.pre-commit-config.yaml) hooks.

### Backend Tests & Linting

```bash
cd backend

# Syntax check
python -m compileall app scripts

# Ruff lint & format check (configured in backend/pyproject.toml)
ruff check app tests scripts ../evals
ruff format --check app tests

# Unit tests across auth, search, stats, ingestion, normalization, RAG & agent
pytest tests/unit -v --cov=app --cov-report=term-missing

# Integration tests (requires live DATABASE_URL; skips cleanly if unreachable)
pytest tests/integration -v -m integration
```

*(Root [`Makefile`](Makefile) shortcuts: `make test`, `make lint`, `make format`.)*

### Frontend Typecheck, Tests & Production Build

```bash
cd frontend

# TypeScript type-checking
npm run typecheck

# Vitest unit/component test suite (27 tests across 5 test files)
npm test -- --run

# Production bundle build (outputs to frontend/dist/)
npm run build
```

*(Root [`Makefile`](Makefile) shortcuts: `make frontend-test`, `make frontend-build`.)*

### RAG Benchmark Evaluations

```bash
# Dry-run dataset validation (no Qdrant or embedding model download required)
python evals/run.py --dry-run

# Full retrieval benchmark against indexed Qdrant (45 bilingual queries)
python evals/run.py --k 6
```

Results are written to timestamped JSON reports under `evals/results/` (gitignored). See [`docs/evals.md`](docs/evals.md) for metric definitions and evaluation instructions.

---

## DEPI Graduation Team Roles

| Workstream | Responsibilities | Primary Code & Docs Scope |
|---|---|---|
| **Data & RAG Engineering** | Dataset acquisition, bilingual Arabic/English normalization, budget parsing, rejection filtering, chunking, E5 + BM25 hybrid indexing, CrossEncoder reranking, market stats & valuation engine | `backend/app/rag/*`, `backend/scripts/*`, [`docs/data.md`](docs/data.md) |
| **Agentic AI & Guardrails** | LangGraph `StateGraph`, 5 grounded tools, bilingual prompt/output guardrails, URL & booking verification, checkpointer hierarchy, deterministic fallback, Langfuse observability | `backend/app/agent/*`, [`docs/architecture.md`](docs/architecture.md) |
| **Backend Platform, DB & Security** | FastAPI app lifecycle, SQLAlchemy ORM & Alembic migrations, Argon2id + HS256 JWT auth, Redis caching & rate limiting, REST + SSE endpoints, API contract | `backend/app/api/v1/*`, `backend/app/core/*`, `backend/app/db/*`, `backend/app/schemas/contract.py`, [`docs/api-contract.md`](docs/api-contract.md) |
| **Frontend UI/UX Engineering** | Calm Warm Limestone Arabic RTL design system, React 19 SPA across 7 routes, SSE token/tool/property streaming client, Markdown comparison renderer, Zustand & React Query state | `frontend/src/*`, `frontend/Dockerfile`, `frontend/nginx.conf` |
| **DevOps, QA, Evals & Defense Readiness** | Docker Compose + Caddy + backup automation, GitHub Actions CI & pre-commit, Pytest/Vitest suites, 45-query bilingual evaluation benchmark, technical docs & defense readiness | `deploy/*`, `.github/workflows/ci.yml`, `Makefile`, `backend/tests/*`, `evals/*`, `docs/*`, [`docs/defense-guide.md`](docs/defense-guide.md) |
