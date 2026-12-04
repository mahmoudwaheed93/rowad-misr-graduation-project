<div align="center">

# 🏠 Aqar-AI (عقار ذكي)

**Ask in Arabic or English. Get matched Egyptian listings.**

A bilingual conversational portal for Egyptian property search, market valuation
and agentic advisory — a **Digital Egypt Pioneers Initiative (DEPI) graduation
project**. Ask for *"3-bedroom apartment in New Cairo under 8M EGP and compare
them"* — or the same question in Arabic — and it answers from a hybrid RAG index
over a multi-source catalogue (Property Finder, Nawy, Aqarmap Egypt), with a
guarded LangGraph toolbelt behind the chat (search, compare, price stats,
installment, register interest) and a fair-value market evaluator beside it.

It runs on your own server as happily as it runs on an Azure VM.

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white)](#tech-stack)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?style=flat&logo=fastapi&logoColor=white)](#tech-stack)
[![LangGraph](https://img.shields.io/badge/Agent-LangGraph_StateGraph-FF6F61?style=flat)](#architecture)
[![Qdrant](https://img.shields.io/badge/RAG-Qdrant_Hybrid-DC382D?style=flat)](#architecture)
[![React](https://img.shields.io/badge/Web-React_19-149ECA?style=flat&logo=react&logoColor=white)](#the-design)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.x-3178C6?style=flat&logo=typescript&logoColor=white)](#the-design)
[![PostgreSQL](https://img.shields.io/badge/DB-PostgreSQL_16-4169E1?style=flat&logo=postgresql&logoColor=white)](#tech-stack)
[![Redis](https://img.shields.io/badge/Cache-Redis_7-DC382D?style=flat&logo=redis&logoColor=white)](#tech-stack)
[![Docker](https://img.shields.io/badge/Deploy-Docker_Compose_%2B_Caddy-2496ED?style=flat&logo=docker&logoColor=white)](#deploy-it-your-way)
[![Evals](https://img.shields.io/badge/Benchmark-45_bilingual_queries-2EA44F?style=flat)](#testing--evaluations)
[![Live Demo](https://img.shields.io/badge/Live_Demo-Hugging_Face_Spaces-FFD21E?style=flat&logo=huggingface&logoColor=black)](https://mahmoudwaheed-aqar-ai.hf.space)

**Live Demo:** [mahmoudwaheed-aqar-ai.hf.space](https://mahmoudwaheed-aqar-ai.hf.space) ([Space Repo](https://huggingface.co/spaces/mahmoudwaheed/aqar-ai))

</div>

<!-- markdownlint-disable MD051 -->
## Table of Contents

- [The interface](#the-interface)
- [The design](#the-design)
- [Deploy it your way](#deploy-it-your-way)
- [What it does](#what-it-does)
- [Why developers pick this](#why-developers-pick-this)
- [Tech stack](#tech-stack)
- [Architecture](#architecture)
- [The API at a glance](#the-api-at-a-glance)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [The dataset](#the-dataset)
- [Project structure](#project-structure)
- [Limitations, said out loud](#limitations-said-out-loud)
- [Questions people actually ask](#questions-people-actually-ask)
- [Documentation](#documentation)
- [Testing & evaluations](#testing--evaluations)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [The DEPI team](#the-depi-team)
<!-- markdownlint-restore -->

## The interface

A seven-route React 19 single-page app, Arabic-first and right-to-left, served
beside the API:

| Route | What it does |
|---|---|
| `/` | **Search** — hybrid bilingual retrieval over the catalogue, with filters |
| `/chat` | **Streaming AI advisor** — SSE tokens, tool calls and property cards |
| `/properties/:id` | **Property details** |
| `/compare` | **Compare** — shortlisted listings side by side |
| `/favorites` | **Favorites** — saved listings |
| `/evaluate` | **Evaluate** — fair-value market evaluator & installment planner |
| `/auth` | **Auth & buyer interests portal** |

Under the hood the client talks to the same `/api/v1/*` endpoints you can try in
Swagger, and the chat page reads the `ChatEvent` stream incrementally
(`token`, `tool`, `properties`, `done`, `error`), so answers appear as they are
written.

### Screenshots

#### Semantic Property Search (`/`)
![Semantic Property Search — bilingual filters and Egyptian residential listings](docs/screenshots/search.png)

#### Conversational AI Advisor (`/chat`)
![Conversational AI Advisor — Arabic search query with comparison table and retrieved property cards](docs/screenshots/chat.png)

#### Market Analytics & Fair-Value Evaluator (`/evaluate`)
![Market Analytics & Fair-Value Evaluator — neighborhood price distribution, P25/Median/P75 range, and comparable units](docs/screenshots/evaluate.png)

*Live captures from the deployed Limestone RTL interface at [mahmoudwaheed-aqar-ai.hf.space](https://mahmoudwaheed-aqar-ai.hf.space).*

## The design

**Calm Warm Limestone — an editorial architectural palette, RTL-first.**

The interface is designed for Arabic first and translated to English second: the
typography is Arabic-native, and every stream, card and form reads naturally
right-to-left. The theme tokens live in
[`frontend/src/index.css`](frontend/src/index.css):

| Token | Value | Where it appears |
|---|---|---|
| Warm Limestone | `#F7F5F0` | the canvas every screen sits on |
| Deep Pine | `#143F3B` | headings, primary actions, the advisor's voice |
| Terracotta | `#B46440` | accents, highlights and the terracotta CTA |

Type is set in **Cairo** and **IBM Plex Sans Arabic** (loaded via Google Fonts in
[`frontend/index.html`](frontend/index.html)), built with **React 19**,
**TypeScript**, **Vite 6**, **Tailwind CSS v4**, **TanStack React Query**,
**Zustand** and **Lucide React**.

## Deploy it your way

| | An Azure VM (the demo) | Docker Compose, anywhere | Local development |
|---|---|---|---|
| **What you need** | an Azure subscription | a machine with Docker Compose v2 | Python ≥ 3.11 and Node ≥ 20 |
| **What you do** | run the one-command deploy | copy one env file, `make up` | two terminals and an env file |
| **What you get** | HTTPS endpoint, dataset bootstrap, auto-deploys from `main` | the full 6-service stack behind Caddy | hot-reload backend and frontend |
| **Your data** | on your VM | on your disk, in your country | on your disk |

### On an Azure VM

[`deploy/azure/README.md`](deploy/azure/README.md) is the whole recipe: a
one-command deployment that brings up the stack with an HTTPS endpoint,
bootstraps the property dataset, and redeploys automatically from `main` — with
the cost estimate written down beside it.

### Or let the pipeline do it

GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) checks
the backend, the frontend and the compose stack on every push, and
[`.pre-commit-config.yaml`](.pre-commit-config.yaml) runs the same hygiene,
`ruff` and `ruff-format` hooks before a commit leaves your machine.

## What it does

| | |
|---|---|
| **Bilingual hybrid search** | Natural-language Arabic/English queries over one Qdrant collection carrying dense E5 embeddings *and* BM25 sparse vectors — with budget extraction that reads `مليون`/`million`/`m`, `ألف`/`k`, Arabic-Indic `٠-٩` and Eastern Arabic `۰-۹`, and 23 Egyptian district alias groups so both languages hit identical listings |
| **Multi-source portal** | Aggregated listings with per-source filters — Property Finder, Nawy, Aqarmap Egypt — deduplicated by `property_id`, every card tagged `cash / installments` with a link back to its source |
| **Guarded LangGraph advisor** | `guardrail_input → agent_model ↔ tools → guardrail_output`, streamed over SSE with five grounded tools: `search_properties`, `compare_properties`, `get_price_stats`, `register_interest`, `calculate_installment` |
| **Market valuation** | Sale/rent KPIs with sample confidence and freshness, district price and price/m² distributions, and a fair-value verdict with transaction-matched comparables |
| **Installment planner** | Indicative installment math on every listing card and inside the chat — honestly labelled, never a lending offer |
| **Buyer pipeline** | Favorites, non-binding viewing interests with a status workflow (`pending → contacted → scheduled → closed / cancelled`), per-user chat sessions |
| **Safety by default** | Bilingual prompt-injection/XSS input filter, untrusted listing text sanitized before a tool sees it, fabricated URLs stripped on output, a bilingual disclaimer whenever a booking is implied but never registered |
| **Runs without a key** | No LLM configured? The deterministic fallback answers through the real backend tools instead of hallucinating |
| **Persistence** | PostgreSQL (Argon2id + HS256 JWT) with Alembic migrations, Redis caching and rate limits with an in-memory fallback, and a LangGraph checkpointer hierarchy (Postgres → SQLite WAL → memory) |

## Why developers pick this

1. **A guardrail-first agent graph** — the LangGraph `StateGraph` wraps every
   model turn between an input guardrail (injection, XSS, null bytes, bidi
   overrides, intent classification) and an output guardrail (URL grounding,
   booking honesty). Untrusted text from a listing never reaches a tool payload
   unsanitized.
2. **Hybrid bilingual RAG out of the box** — dense
   (`intfloat/multilingual-e5-small`, 384-dim cosine, `passage:`/`query:`
   prefixes) and sparse (`Qdrant/bm25` via FastEmbedSparse) in the same
   collection, with strict payload filters, deduplication, graceful dense-only
   fallback offline, and an optional multilingual CrossEncoder reranker
   (`RERANK_ENABLED=true`).
3. **A graduation-grade reference stack** — FastAPI + React 19 + PostgreSQL +
   Redis + Qdrant under one Compose file with Caddy SSE routing, GitHub Actions
   CI, pre-commit, a 45-query bilingual evaluation benchmark, and a written
   defense guide for the DEPI panel.

## Tech stack

| Layer | Technology |
|---|---|
| Backend API | FastAPI (Python `3.11+`), Pydantic v2 contracts ([`backend/app/schemas/contract.py`](backend/app/schemas/contract.py)) |
| Agent | LangGraph `StateGraph` + LangChain tools, optional Langfuse telemetry |
| Retrieval | Qdrant hybrid collection — `intfloat/multilingual-e5-small` dense + `Qdrant/bm25` sparse, optional `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` reranker |
| LLM provider | Any OpenAI-compatible endpoint (OpenRouter / `meta-llama/llama-3.3-70b-instruct` by default), with a deterministic no-key fallback |
| Frontend | React 19 + TypeScript, Vite 6, Tailwind CSS v4, TanStack React Query, Zustand, Lucide React |
| Relational DB | PostgreSQL 16 + SQLAlchemy 2.0 + Alembic |
| Cache & limits | Redis 7 — JSON caches (`search:v2:<sha256>`, `stats:market:v2:<type>`) and sliding-window rate limits |
| Reverse proxy | Caddy — security headers, unbuffered SSE (`flush_interval -1`) |
| Container | Docker / Docker Compose (6 services) |
| CI/CD | GitHub Actions (backend, frontend, compose-check), pre-commit, Makefile |

## Architecture

```mermaid
graph LR
    UI["React 19 SPA (Arabic RTL)"] -->|"REST + SSE"| Caddy["Caddy Reverse Proxy"]
    Caddy --> API["FastAPI Backend"]
    API --> GI["guardrail_input"]
    GI -->|"blocked"| X["END"]
    GI --> Agent["agent_model (LLM)"]
    Agent <--> Tools["5 grounded tools"]
    Tools --> RAG["Hybrid RAG v2"]
    RAG --> QDR[("Qdrant — dense E5 + BM25")]
    Agent --> GO["guardrail_output"]
    GO --> SSE["SSE ChatEvent stream"]
    API --> PG[("PostgreSQL")]
    API --> RD[("Redis")]
```

- **The agent turn** — `START → guardrail_input → (END if blocked |
  agent_model ↔ tools) → guardrail_output → END`. The input guardrail also
  classifies the turn's intent (`search`, `compare`, `price_stats`,
  `installment`, `register_interest`, `general`) so the prompt and the tools
  match what the buyer actually wants.
- **Memory with a safety net** — the checkpointer hierarchy is
  `PostgresSaver → SqliteSaver (./data/agent_memory.db, WAL) → MemorySaver`, and
  every turn is persisted to PostgreSQL with its tool calls and matched
  properties (JSONB).
- **Streams, not spins** — `/api/v1/chat/stream` emits `ChatEvent` frames
  (`token`, `tool`, `properties`, `done`, `error`), and Caddy's
  `flush_interval -1` keeps them unbuffered end to end.

Full system design: [`docs/architecture.md`](docs/architecture.md).

## The API at a glance

Full request/response models and the SSE frame specification live in
[`docs/api-contract.md`](docs/api-contract.md) and
[`backend/app/schemas/contract.py`](backend/app/schemas/contract.py).

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | Public | Liveness for PostgreSQL, Qdrant and Redis |
| `GET` | `/ready` | Public | Qdrant point count, DB and Redis readiness (`503` if unindexed) |
| `POST` | `/api/v1/auth/register` | Public (rate-limited) | Argon2id-hashed registration, returns `TokenResponse` (`201`) |
| `POST` | `/api/v1/auth/login` | Public (rate-limited) | Verifies credentials, returns an HS256 JWT |
| `POST` | `/api/v1/search` | Optional JWT | Hybrid RAG search with filters and a Redis cache |
| `GET` | `/api/v1/properties/{property_id}` | Public | One property (Qdrant scroll → JSON fallback) |
| `POST` | `/api/v1/chat` | Optional JWT (rate-limited) | Synchronous agent turn |
| `POST` | `/api/v1/chat/stream` | Optional JWT (rate-limited) | Streaming SSE `ChatEvent`s (`token`, `tool`, `properties`, `done`, `error`) |
| `GET` | `/api/v1/sessions` | Bearer JWT | The user's chat sessions and ordered message history |
| `POST` | `/api/v1/interests` | Optional JWT | Records a non-binding viewing interest (`201`) |
| `GET` / `POST` / `DELETE` | `/api/v1/favorites` | Bearer JWT | Idempotent favorites CRUD |
| `GET` | `/api/v1/stats?transaction_type=sale\|rent` | Public | Market KPIs, sample confidence, freshness, top 10 locations |
| `POST` | `/api/v1/stats/evaluate` | Public | Fair-value verdict with transaction-matched comparables |

## Quick start

The fastest path is the containerized stack — six services
(`postgres`, `redis`, `qdrant`, `api`, `frontend`, `caddy`) defined in
[`deploy/docker-compose.yml`](deploy/docker-compose.yml) with an environment
template in [`deploy/.env.example`](deploy/.env.example):

```bash
cp deploy/.env.example deploy/.env
# Edit deploy/.env: POSTGRES_PASSWORD, JWT_SECRET, LLM_API_KEY, DOMAIN

docker compose -f deploy/docker-compose.yml up -d --build    # or: make up

# Bootstrap the property index inside the api container
docker compose -f deploy/docker-compose.yml exec api \
  python scripts/bootstrap.py --dataset waddahali/real-estate-listings
# ...or with a CSV already staged in data/raw/:
docker compose -f deploy/docker-compose.yml exec api \
  python scripts/bootstrap.py --skip-download
```

Then: web UI at `http://localhost`, liveness at `/health`, index readiness at
`/ready`. `make logs` and `make down` run the stack;
`bash deploy/backup.sh` dumps PostgreSQL and snapshots Qdrant.

### Local development

**Backend** — create `backend/.env` (loaded automatically by
[`backend/app/core/config.py`](backend/app/core/config.py)):

```env
PROJECT_NAME=Aqar-AI
DATABASE_URL=postgresql+psycopg://aqar:YOUR_LOCAL_PASSWORD@localhost:5432/aqar
REDIS_URL=redis://localhost:6379/0

QDRANT_LOCAL_PATH=./qdrant_storage        # or point QDRANT_URL at a server
QDRANT_COLLECTION=egypt_real_estate
EMBEDDING_MODEL=intfloat/multilingual-e5-small
EMBEDDING_DIM=384
RERANK_ENABLED=false

# Any OpenAI-compatible provider; leave the key blank to run the deterministic fallback
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=your_api_key_here
LLM_MODEL=meta-llama/llama-3.3-70b-instruct

JWT_SECRET=change-this-to-a-long-random-secret
```

Then four commands:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

alembic upgrade head                                # users, chat_sessions, chat_messages, favorites, interests
python scripts/bootstrap.py --dataset waddahali/real-estate-listings   # or: --source-csv ../data/raw/properties.csv
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Swagger UI at `http://localhost:8000/docs`, with `/health` and `/ready` beside
it.

**Frontend** — in a second terminal:

```bash
cd frontend
npm ci
npm run dev      # http://localhost:5173 — Vite proxies /api, /health, /ready to :8000
```

> **Single-origin build.** `npm run build` produces `frontend/dist/`, and
> [`backend/app/main.py`](backend/app/main.py) mounts it automatically — the
> whole app serves from port `8000` once the bundle is present.

## Configuration

Docker Compose reads [`deploy/.env`](deploy/.env.example) (copy the template
first); local development reads `backend/.env`. The settings you will touch most:

| Variable | Purpose | Default in the template |
|---|---|---|
| `POSTGRES_PASSWORD` | PostgreSQL password — set a private random value | *(empty)* |
| `JWT_SECRET` | HS256 signing secret — set a long random value in production | `change-me-use-a-long-random-secret` |
| `LLM_API_KEY` | Any OpenAI-compatible key; leave blank for the deterministic fallback | *(empty)* |
| `LLM_BASE_URL` / `LLM_MODEL` | Provider endpoint and model | OpenRouter · `meta-llama/llama-3.3-70b-instruct` |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | Dense embedding model and its size | `intfloat/multilingual-e5-small` · `384` |
| `RERANK_ENABLED` | Turn on the CrossEncoder reranker (CPU-heavy) | `false` |
| `ALLOWED_ORIGINS` | Comma-separated CORS origins | localhost origins |
| `DOMAIN` | Caddy site address: `:80` locally, your domain for automatic HTTPS | `:80` |
| `RATE_LIMIT_*_PER_MIN`, `CACHE_TTL_SECONDS` | Rate limits and cache lifetime | see the template |
| `LANGFUSE_*` | Optional tracing | *(empty)* |

The full list, with comments, is in [`deploy/.env.example`](deploy/.env.example).
Never commit a real `.env`.

## The dataset

The catalogue the portal serves is built by a deterministic ingestion pipeline
([`backend/scripts/bootstrap.py`](backend/scripts/bootstrap.py), documented in
[`docs/data.md`](docs/data.md)). The demo dataset is `waddahali/real-estate-listings`
on Kaggle — bootstrap it in one command, or stage a CSV of your own:

```bash
python scripts/bootstrap.py --dataset waddahali/real-estate-listings   # Kaggle (needs credentials)
python scripts/bootstrap.py --source-csv ../data/raw/properties.csv    # a local CSV
python scripts/inspect_dataset.py                                      # peek at raw & processed rows
```

What the pipeline guarantees before anything reaches Qdrant:

- **Bilingual normalization** — `normalize_text` folds Arabic and English text
  into one comparable form.
- **Budget parsing** — `parse_budget` reads `مليون`/`million`/`m`, `ألف`/`k`,
  Arabic-Indic `٠-٩` and Eastern Arabic `۰-۹` into one number.
- **23 Egyptian district alias groups** — `expand_location_aliases` maps every
  spelling and shorthand of a district onto one canonical location, so Arabic
  and English queries hit identical listings.
- **Rejection filters & dedup** — broken rows are dropped, duplicates collapse
  on `property_id`, and every record gets a deterministic UUID5 id, so
  re-indexing is idempotent.
- **Hybrid indexing** — chunks are embedded (`passage:` prefix) and upserted
  with BM25 sparse vectors into the single `egypt_real_estate` collection, with
  payload indexes on `price`, `bedrooms`, `area_sqm`, `location`,
  `property_type` and `sources`.

## Project structure

```text
aqar-ai/
├── backend/
│   ├── app/
│   │   ├── agent/        # LangGraph graph, guardrails, tools, prompts, memory
│   │   ├── api/v1/       # auth, chat (SSE), search, favorites, interest, stats, health
│   │   ├── core/         # config, security, deps, logging, Redis client
│   │   ├── db/           # SQLAlchemy models and session
│   │   ├── rag/          # ingestion, normalization, chunking, embeddings, Qdrant, retrieval, rerank
│   │   ├── schemas/      # Pydantic contract shared with the frontend
│   │   └── services/     # business logic (interests)
│   ├── alembic/          # database migrations
│   ├── scripts/          # bootstrap, dataset download and inspection
│   └── tests/            # unit and integration suites
├── frontend/
│   └── src/
│       ├── pages/        # Search, Chat, Details, Compare, Favorites, Evaluate, Auth
│       ├── components/   # cards, modal, layout, Markdown renderer
│       ├── api/          # REST + SSE client
│       ├── store/        # Zustand state
│       └── lib/          # formatting helpers
├── evals/                # 45-query bilingual benchmark and runner
├── deploy/               # Docker Compose, Caddy, Azure recipe, backups
├── docs/                 # architecture, data, API contract, limitations, defense guide
├── data/                 # raw and processed datasets (git-ignored)
├── .github/              # CI workflow and pull request template
└── Makefile
```

## Limitations, said out loud

The project writes its trade-offs down instead of hiding them
([`docs/limitations.md`](docs/limitations.md)):

- The dataset is downloaded from an external source — nothing is bundled.
- The CrossEncoder reranker runs on CPU in development, and the latency shows.
- The installment math is indicative, not a lending offer.
- `register_interest` records a lead; it does not bind a booking.

## Questions people actually ask

**Can I run it without a paid LLM key?**
Yes. Leave `LLM_API_KEY` blank and the agent answers through the deterministic
fallback — real backend tools (search, stats, compare, installment), no
hallucination. Add any OpenAI-compatible key to get the full conversational
advisor.

**Do I need Kaggle credentials?**
Only for the auto-download path. `bootstrap.py --source-csv` indexes a CSV you
stage yourself.

**Which languages?**
Arabic and English end to end: queries, normalization (Arabic-Indic numerals,
`مليون` and `million`), district aliases, guardrails, disclaimers and the
RTL-first interface.

**Is the data mine?**
Yes, when you self-host: PostgreSQL, Redis and Qdrant (embedded
`./qdrant_storage` locally, or the Compose service) all live on your disk.

**Does the agent book anything?**
No. `register_interest` records a non-binding viewing interest; the output
guardrail appends a bilingual disclaimer if the model ever confirms a booking it
did not register.

**How accurate are the installment numbers?**
They are indicative math, labelled as such — the trade-offs are written down in
[`docs/limitations.md`](docs/limitations.md) rather than hidden.

**Is Redis mandatory?**
No. In development the cache and rate limiter fall back to a thread-safe
in-memory sliding window when Redis is unreachable.

## Documentation

| Doc | Description |
|---|---|
| [Architecture & agent design](docs/architecture.md) | Infrastructure topology, the LangGraph `StateGraph`, checkpointer hierarchy, Redis caching & rate limiting, security & observability |
| [Data engineering pipeline](docs/data.md) | The Kaggle dataset, bilingual normalization, `parse_budget`, the 23 district alias groups, rejection filters, UUID5 indexing, CLI scripts |
| [API & SSE contract (`v1`)](docs/api-contract.md) | Canonical Pydantic schemas, `/health`, `/ready`, `/api/v1/*`, and the SSE `ChatEvent` protocol |
| [Evaluation framework](docs/evals.md) | 45 bilingual benchmark queries, the `evals/run.py` runner, constraint-precision metrics |
| [Limitations & roadmap](docs/limitations.md) | The honest trade-offs, and what comes next |
| [Azure live deployment](deploy/azure/README.md) | One-command Azure VM deployment, HTTPS, dataset bootstrap, auto-deploys from `main`, cost estimate |
| [Graduation defense guide](docs/defense-guide.md) | The DEPI presentation flow, live demo script, talking points, anticipated examiner Q&A |
| [Canonical SQL schema](docs/db-schema.sql) | PostgreSQL DDL mirror of the SQLAlchemy ORM models and Alembic `0001_init_tables` |

## Testing & evaluations

Everything below runs in CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml))
and through [`Makefile`](Makefile) shortcuts (`make test`, `make lint`,
`make frontend-test`, `make frontend-build`), with the same checks wired as
pre-commit hooks.

```bash
# Backend — lint, unit and integration suites
cd backend
ruff check app tests scripts ../evals && ruff format --check app tests
pytest tests/unit -v --cov=app --cov-report=term-missing
pytest tests/integration -v -m integration     # needs a live DATABASE_URL; skips cleanly otherwise

# Frontend — types, Vitest suites (6 test files), production bundle
cd frontend
npm run typecheck
npm test -- --run
npm run build

# RAG benchmark — 45 bilingual Arabic/English queries
python evals/run.py --dry-run                  # dataset validation, no Qdrant needed
python evals/run.py --k 6                      # constraint precision & latency vs the live index
```

Benchmark reports land in `evals/results/` as timestamped JSON; metric
definitions live in [`docs/evals.md`](docs/evals.md).

## Roadmap

The honest, longer version is in [`docs/limitations.md`](docs/limitations.md).
In short:

| Horizon | Milestone |
|---|---|
| **Short-term** | Scheduled data-refresh pipeline with freshness tracking and stale-listing expiry |
| **Short-term** | Publish the full Dense vs. Hybrid vs. CrossEncoder benchmark in [`docs/evals.md`](docs/evals.md) |
| **Mid-term** | Pre-computed district price statistics in PostgreSQL, so valuation scales past full-catalogue scrolling |
| **Mid-term** | A faster reranker service (ONNX or GPU) so `RERANK_ENABLED=true` is practical |
| **Long-term** | CRM integration for buyer interests and map-based search |

## Contributing

Work is split by area (see [The DEPI team](#the-depi-team)); changes inside
someone else's folder go through a pull request.

1. Branch from `develop`: `feat/<task>`, `fix/<task>` or `chore/<task>`.
2. Commit with a scope: `feat(rag): add hybrid retrieval`, `fix(api): ...`,
   `test: ...`, `docs: ...`.
3. Before opening the pull request, run the same checks CI runs:

   ```bash
   make lint
   make test
   make frontend-test
   make frontend-build
   ```

4. Open a PR against `develop` and fill in the
   [pull request template](.github/pull_request_template.md). Keep PRs small and
   get at least one review.

## The DEPI team

Five workstreams carry the project, and each owns its slice of the tree:

| Workstream | Responsibilities | Primary scope |
|---|---|---|
| **Data & RAG Engineering** | Dataset acquisition, bilingual normalization, budget parsing, rejection filtering, chunking, E5 + BM25 hybrid indexing, reranking, the valuation engine | `backend/app/rag/*`, `backend/scripts/*`, [`docs/data.md`](docs/data.md) |
| **Agentic AI & Guardrails** | The LangGraph `StateGraph`, the 5 grounded tools, bilingual guardrails, URL & booking grounding, checkpointer hierarchy, deterministic fallback, Langfuse | `backend/app/agent/*`, [`docs/architecture.md`](docs/architecture.md) |
| **Backend Platform, DB & Security** | FastAPI lifecycle, SQLAlchemy & Alembic, Argon2id + JWT auth, Redis caching & rate limiting, REST + SSE endpoints, the API contract | `backend/app/api/v1/*`, `backend/app/core/*`, `backend/app/db/*`, `backend/app/schemas/contract.py`, [`docs/api-contract.md`](docs/api-contract.md) |
| **Frontend UI/UX Engineering** | The Calm Warm Limestone design system, the React 19 SPA across 7 routes, the SSE streaming client, the Markdown comparison renderer, Zustand & React Query state | `frontend/src/*`, [`frontend/Dockerfile`](frontend/Dockerfile), [`frontend/nginx.conf`](frontend/nginx.conf) |
| **DevOps, QA, Evals & Defense** | Compose + Caddy + backup automation, GitHub Actions CI & pre-commit, the pytest/Vitest suites, the 45-query benchmark, technical docs & defense readiness | `deploy/*`, [`.github/workflows/ci.yml`](.github/workflows/ci.yml), [`Makefile`](Makefile), `backend/tests/*`, `evals/*`, [`docs/defense-guide.md`](docs/defense-guide.md) |

---

<div align="center">

**Aqar-AI (عقار ذكي)** — the buyer asks in their language, the agent answers
with real listings, and every number says where it came from.

Made with FastAPI, LangGraph, Qdrant and React 19 — a Digital Egypt Pioneers
Initiative (DEPI) graduation project.

</div>