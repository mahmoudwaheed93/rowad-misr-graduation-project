# Aqar-AI (عقار ذكي)

Egyptian Real Estate RAG & Agentic AI Copilot built with **FastAPI**, **LangGraph**, **Qdrant**, and **HuggingFace Multilingual Embeddings** (`intfloat/multilingual-e5-small`).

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
