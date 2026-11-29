<<<<<<< HEAD
# Aqar-AI (عقار ذكي)

Egyptian Real Estate RAG & Agentic AI Copilot built with **FastAPI**, **LangGraph**, **Qdrant**, and **HuggingFace Multilingual Embeddings** (`intfloat/multilingual-e5-small`).

=======
<<<<<<< HEAD
# 🏡 Aqar-AI (عقار ذكي) — Egyptian Real Estate RAG & Agentic Portal

**Aqar-AI** is an end-to-end AI-powered real estate search, comparison, and reservation platform tailored for the Egyptian property market. It combines semantic vector retrieval (**Qdrant**), multi-source portal integration (**CSV Dataset**, **Property Finder Egypt**, **Nawy**, and **Aqarmap Egypt**), and autonomous agent orchestration (**LangGraph** + **LangChain**) behind a **FastAPI** backend and a **2-branch interactive dark-mode web dashboard**.

---
=======
# Aqar-AI (عقار ذكي)

Egyptian Real Estate RAG & Agentic AI Copilot built with **FastAPI**, **LangGraph**, **Qdrant**, and **HuggingFace Multilingual Embeddings** (`intfloat/multilingual-e5-small`).

>>>>>>> 8a9a3f0
## Key Features

- **2-Branch Interactive UI** ([`ui/index.html`](ui/index.html)):
  - **Explore Properties**: Search & filter by keyword (Arabic/English), max price, bedrooms, and resource origin (`All`, `CSV File`, `Property Finder`, `Nawy`, `Aqarmap`). Select 2+ cards to compare side-by-side or click any photo/button to inspect, calculate installments, or reserve.
  - **Chat Assistant (LangGraph)**: Streams agent reasoning via SSE (`/api/v1/chat/stream`), supports Arabic/English (`dir="auto"` + LTR/RTL toggle), compares properties, calculates installments, and syncs retrieved listings to the property grid.
- **Multi-Source Retrieval (Up to 9 per Source)** ([`app/tools/property_tools.py`](app/tools/property_tools.py)):
  - **CSV Dataset (Qdrant)**: Semantic + metadata-filtered search returning `source_type="csv"`, `source_file`, `chunk_id`, and `chunk_text`.
  - **Property Finder**: Enriched with exact `detail_url` links from the dataset.
  - **Nawy**: Live extraction from `nawy.com` (`__NEXT_DATA__`) with exact `shareLink` listing URLs.
  - **Aqarmap**: Live extraction from `aqarmap.com.eg` with exact `/en/listing/...` URLs.
- **Resource-Aware Reservations & Orders**:
  - Website reservations return and store the **exact listing URL** (never generic `/search?q=` links).
  - CSV dataset reservations return and store the **exact file path, chunk ID, and file chunk text** in `data/orders/purchase_orders.json` (viewable via `GET /api/v1/orders` and the **Reservations** modal).
- **Property Comparison Tool** (`compare_properties`):
  - Side-by-side Markdown comparison of Price (EGP), Area (m²), Price/m², Bedrooms/Bathrooms, 10% Down Payment, 8-Year Monthly Installment, and Resource Origin.
- **Multilingual Embeddings & Chunking** ([`app/rag/embeddings.py`](app/rag/embeddings.py), [`app/rag/chunking.py`](app/rag/chunking.py)):
  - Uses `intfloat/multilingual-e5-small` (384-dim) for Arabic and English semantic search with Arabic/English-aware text splitting and chunk metadata tracking.

## Project Structure

```text
aqar-ai/
├── app/
│   ├── main.py                    # FastAPI entrypoint, UI serving, /health check
│   ├── api/routes.py              # /api/v1/search, /rag, /chat, /chat/stream, /orders
│   ├── agents/real_estate_agent.py# LangGraph ReAct agent, streaming, & fallback handlers
│   ├── core/config.py             # Pydantic settings (.env)
│   ├── memory/session_memory.py   # SQLite checkpointer (with MemorySaver fallback)
│   ├── rag/
│   │   ├── chunking.py            # chunk_text & load_property_documents
│   │   ├── embeddings.py          # intfloat/multilingual-e5-small loader
│   │   ├── generation.py          # LLM & grounded RAG chain
│   │   ├── indexing.py            # Qdrant batch indexer
│   │   ├── ingestion.py           # CSV normalization & detail_url extraction
│   │   ├── retrieval.py           # Qdrant filter builder, deduplication & scoring
│   │   └── vector_store.py        # Qdrant client & collection management
│   ├── schemas/property.py        # Request/response Pydantic models
│   └── tools/property_tools.py    # Multi-source search, compare, mortgage, & order tools
├── ui/index.html                  # 2-branch Tailwind + Marked.js dashboard
├── evals/rag_eval.py              # Offline filter, bilingual & mortgage evaluations
├── tests/unit/                    # Unit tests
├── Dockerfile                     # Non-root production container with /health check
├── docker-compose.yml             # Qdrant + Aqar-AI services
└── requirements.txt
```

## Quick Start (Local)

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure `.env`**:
   ```env
   LLM_BASE_URL=https://openrouter.ai/api/v1
   LLM_API_KEY=your_api_key_here
   LLM_MODEL=meta-llama/llama-3.3-70b-instruct
   EMBEDDING_MODEL=intfloat/multilingual-e5-small
   QDRANT_LOCAL_PATH=./qdrant_storage
   QDRANT_COLLECTION=egypt_real_estate
   ```

3. **(Optional) Index / Re-index dataset into Qdrant**:
   ```bash
   python -m app.rag.indexing
   ```

4. **Run the server**:
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```
   Open [http://localhost:8000](http://localhost:8000) for the UI or [http://localhost:8000/docs](http://localhost:8000/docs) for Swagger docs.

## Docker Compose
<<<<<<< HEAD

```bash
docker compose up --build
```
This starts `qdrant` (port `6333`) and `aqar-ai` (port `8000`) with persistent storage and healthchecks.

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service & Qdrant connectivity status |
| `POST` | `/api/v1/search` | Multi-source property search (up to `k=9` per source) |
| `POST` | `/api/v1/rag` | Stateless RAG query over Qdrant |
| `POST` | `/api/v1/chat` | LangGraph agent chat returning `answer`, `properties`, and `steps` |
| `POST` | `/api/v1/chat/stream` | SSE streaming LangGraph chat |
| `GET` | `/api/v1/orders` | List saved property reservations |

## Verification & Evals

```bash
python -m compileall app evals
python evals/rag_eval.py
pytest tests/unit -v
```
=======
>>>>>>> 93352bd (Update app and docs after VS Code edits)

## ✨ Key Features

- **Multi-Source Retrieval (Up to 9 per Source):**
  - **CSV Dataset (Qdrant):** Semantic + metadata-filtered search returning `source_type="csv"`, `source_file`, `chunk_id`, and `chunk_text`.
  - **Property Finder:** Enriched with exact `detail_url` links from the dataset.
  - **Nawy:** Live extraction from `nawy.com` (`__NEXT_DATA__`) with exact `shareLink` listing URLs, payment plans, and unit specs.
  - **Aqarmap:** Live extraction from `aqarmap.com.eg` with exact `/en/listing/...` URLs.
- **Multilingual Embeddings & Arabic/English Chunking:**
  - Encodes property documents into 384-dimensional dense embeddings using **`intfloat/multilingual-e5-small`** for both Arabic and English queries.
  - Supports Arabic/English-aware text splitting (`chunk_text` & `load_property_documents`) with chunk metadata tracking (`chunk_id`, `chunk_index`, `total_chunks`, `source_type`).
- **Stateful LangGraph AI Advisor (Streaming & Thread-Safe):**
  - Supports bilingual conversations (Arabic & English) with persistent SQLite checkpointer (`SqliteSaver` with `MemorySaver` fallback), SSE streaming (`/api/v1/chat/stream`), and autonomous tool-calling:
    - `search_egypt_properties`: Queries Qdrant CSV + live websites (up to 9 per source, with optional `sources` filtering).
    - `compare_properties`: Generates a side-by-side Markdown comparison table (Price, Area, Price/m², Beds/Baths, 10% Down Payment, 8-Yr Monthly Installment, and Resource Origin).
    - `calculate_mortgage_installment`: Computes down payments and monthly/quarterly installments in EGP.
    - `submit_property_purchase_order`: Saves reservations to `data/orders/purchase_orders.json` and returns the **exact listing URL** (for website listings) or the **exact CSV file chunk** (`source_file`, `chunk_id`, `chunk_text`) for CSV records.
- **Interactive 2-Branch Dark Dashboard (`ui/index.html`):**
  - **Branch 1 — Explore Properties:** Resource filter tabs (`All`, `CSV File`, `Property Finder`, `Nawy`, `Aqarmap`), multi-card `+ Compare` selection, interactive photo/chunk inspector modal, and 1-click reservation.
  - **Branch 2 — Chat Assistant:** Bilingual (LTR/RTL) streaming LangGraph assistant with Markdown tables, quick prompts, and automatic grid syncing, plus a **Reservations** modal (`/api/v1/orders`).
- **Production & CI/CD Ready:**
  - Non-root `Dockerfile` with `/health` check, `docker-compose.yml` (`qdrant` + `aqar-ai`), GitHub Actions CI (`.github/workflows/ci.yml`), unit tests (`tests/unit/`), and offline evaluations (`evals/rag_eval.py`).

---

## 🏗️ System Architecture

```text
[ CSV Dataset (Qdrant) | Property Finder | Nawy | Aqarmap ]
                             │
                             ▼
            1. Ingestion & Arabic/English Chunking
         (Normalize EGP • detail_url • chunk_id • Validate)
                             │
                             ▼
            2. Multilingual Embeddings + Qdrant Vector DB
        (intfloat/multilingual-e5-small 384-dim + Metadata Filters)
                             │
                             ▼
            3. LangGraph ReAct Agent (Streaming SSE)
       (Search 9/Source • Compare • Installments • Reserve)
                             │
                             ▼
            4. FastAPI Backend + 2-Branch Web Portal UI
```

---

## 📂 Project Structure

```text
aqar-ai/
├── app/
│   ├── agents/
│   │   └── real_estate_agent.py   # LangGraph ReAct agent, SSE streaming & fallbacks
│   ├── api/
│   │   └── routes.py              # /search, /rag, /chat, /chat/stream, /orders
│   ├── core/
│   │   └── config.py              # Pydantic settings & environment configuration
│   ├── memory/
│   │   └── session_memory.py      # SQLite / MemorySaver conversation checkpointer
│   ├── rag/
│   │   ├── ingestion.py           # CSV cleaning, detail_url & JSON serialization
│   │   ├── chunking.py            # chunk_text & Arabic/English document chunking
│   │   ├── embeddings.py          # intfloat/multilingual-e5-small loader
│   │   ├── vector_store.py        # Qdrant client & collection management
│   │   ├── indexing.py            # Batch vector upsert pipeline
│   │   ├── retrieval.py           # Similarity search + score dedup + metadata filters
│   │   └── generation.py          # LCEL RAG prompt & LLM chain
│   ├── schemas/
│   │   └── property.py            # Pydantic request/response models
│   ├── tools/
│   │   └── property_tools.py      # Multi-source search, compare, mortgage & orders
│   └── main.py                    # FastAPI entrypoint, /health check & UI server
├── data/
│   ├── processed/
│   │   └── property_documents.json
│   └── orders/
│       └── purchase_orders.json   # Saved buyer reservation records
├── evals/
│   └── rag_eval.py                # Offline filter, bilingual & mortgage evals
├── tests/unit/                    # Unit tests
├── ui/
│   └── index.html                 # 2-Branch Dark Dashboard & Chatbot UI
├── .github/workflows/ci.yml       # GitHub Actions CI pipeline
├── Dockerfile                     # Non-root production container
├── docker-compose.yml             # Qdrant + Aqar-AI services
├── requirements.txt
└── README.md
```

---

## 🚀 Getting Started

### 1. Clone & Set Up Virtual Environment
```powershell
git clone https://github.com/mahmoudwaheed93/rowad-misr-graduation-project.git
cd rowad-misr-graduation-project
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure Environment Variables (`.env`)
```env
PROJECT_NAME=Aqar-AI
VERSION=0.1.0

# LLM Provider (OpenRouter / Groq / OpenAI / Local llama-server)
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=your_api_key_here
LLM_MODEL=meta-llama/llama-3.3-70b-instruct

# Qdrant Vector Store
QDRANT_LOCAL_PATH=./qdrant_storage
QDRANT_COLLECTION=egypt_real_estate

# Embeddings
EMBEDDING_MODEL=intfloat/multilingual-e5-small
EMBEDDING_DEVICE=cpu
```

### 3. Build / Re-index Qdrant Index (Optional)
```powershell
python -m app.rag.indexing
```

### 4. Start the FastAPI Server & Web Portal
```powershell
python -m uvicorn app.main:app --reload --port 8000
```
- **Web Portal & AI Chatbot:** [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
- **Interactive Swagger API Docs:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

### 5. Run with Docker Compose
```bash
docker compose up --build
```
This starts `qdrant` (port `6333`) and `aqar-ai` (port `8000`) with persistent storage and healthchecks.

<<<<<<< HEAD
### 6. Run Tests & Evaluations
```powershell
=======
## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service & Qdrant connectivity status |
| `POST` | `/api/v1/search` | Multi-source property search (up to `k=9` per source) |
| `POST` | `/api/v1/rag` | Stateless RAG query over Qdrant |
| `POST` | `/api/v1/chat` | LangGraph agent chat returning `answer`, `properties`, and `steps` |
| `POST` | `/api/v1/chat/stream` | SSE streaming LangGraph chat |
| `GET` | `/api/v1/orders` | List saved property reservations |

## Verification & Evals

```bash
>>>>>>> 93352bd (Update app and docs after VS Code edits)
python -m compileall app evals
python evals/rag_eval.py
pytest tests/unit -v
```
<<<<<<< HEAD

---

## 🛠️ Tech Stack

- **Data Processing:** Python, Pandas, BeautifulSoup4, HTTPX
- **Embeddings:** HuggingFace Sentence-Transformers (`intfloat/multilingual-e5-small`, `384-dim`)
- **Vector Database:** Qdrant (`qdrant-client`, `langchain-qdrant`)
- **RAG & Agent Orchestration:** LangChain, LangGraph (SSE streaming + SQLite checkpointer)
- **LLM Inference:** OpenRouter / Groq / `llama.cpp` (`meta-llama/llama-3.3-70b-instruct`)
- **Backend & Frontend:** FastAPI, Uvicorn, TailwindCSS, Marked.js, Vanilla JS
- **DevOps:** Docker, Docker Compose, GitHub Actions CI
=======
>>>>>>> 93352bd (Update app and docs after VS Code edits)
>>>>>>> 8a9a3f0
