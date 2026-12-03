# Known Limitations & Future Engineering Roadmap

Aqar-AI (`عقار ذكي`) is a graduation-grade production prototype engineered with explicit transparency and honesty constraints. This document records known architectural, data, and domain trade-offs alongside planned next-stage enhancements.

---

## 1. Current Technical & Domain Limitations

### 1.1 External Dataset Acquisition & Repository Size
- **Not Bundled in Git:** Raw CSV files (`data/raw/*`), processed documents (`data/processed/*`), and Qdrant vector indexes (`qdrant_storage/`) are intentionally excluded via [`.gitignore`](../.gitignore).
- **Operational Impact:** Running Aqar-AI from a fresh clone yields `status: "empty_index"` (`points: 0`) on `GET /ready` until an operator stages the Kaggle dataset (`waddahali/real-estate-listings`) or another CSV source via [`backend/scripts/bootstrap.py`](../backend/scripts/bootstrap.py).
- **Live Portal Flag (`SearchRequest.include_live`):** While `include_live` exists in the API schema ([`backend/app/schemas/contract.py`](../backend/app/schemas/contract.py)) and bypasses Redis caching in [`backend/app/api/v1/search.py`](../backend/app/api/v1/search.py), active search executes strictly against the indexed Qdrant catalog rather than performing brittle runtime HTML scraping during user requests.

### 1.2 CPU CrossEncoder Reranking Trade-offs
- **Default Configuration:** `RERANK_ENABLED` defaults to `false` in [`backend/app/core/config.py`](../backend/app/core/config.py) with `EMBEDDING_DEVICE=cpu`.
- **Why:** Scoring `k * 4` (24 documents for `k=6`) query-document pairs through `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` adds noticeable CPU inference latency (~200–800 ms+ per request depending on hardware) and increases container memory footprint.
- **Implication:** Operators on CPU-only deployments trade marginal top-k precision gains for sub-second search latency unless GPU acceleration or dedicated inference workers are provisioned.

### 1.3 Scale Ceiling of In-Process Market Statistics
- `_load_all_indexed_properties()` in [`backend/app/rag/retrieval.py`](../backend/app/rag/retrieval.py) scrolls all unique listings into Python memory to compute `/api/v1/stats`, `/api/v1/stats/price`, and `/api/v1/stats/evaluate` metrics. A short-lived process cache and Redis API cache reduce repeated work.
- Reading the complete corpus avoids silently skewed statistics on catalogs larger than 5,000 listings. For multi-hundred-thousand listing catalogs, pre-aggregated SQL materialized views or Qdrant facet aggregations would be needed instead of full client-side scrolling.

### 1.4 Indicative Installment Calculations Only
- `calculate_installment` ([`backend/app/agent/tools.py`](../backend/app/agent/tools.py)) and the frontend installment planner (`calculateInstallmentEstimate` in [`frontend/src/components/PropertyCard.tsx`](../frontend/src/components/PropertyCard.tsx)) compute standardized mathematical estimates (`down_payment`, `financed_principal`, `monthly`, `quarterly`, `total_payable` for 0% or fixed-rate amortization).
- **Not Official Quotes:** Real Egyptian developer and mortgage bank contracts involve delivery payments, maintenance deposits (typically 5–10%), club memberships, balloon installments, CBE mortgage-initiative eligibility, and variable interest rates not modeled in static CSV metadata.

### 1.5 Non-Binding Lead Registration vs. Binding Property Booking
- `register_interest` and `POST /api/v1/interests` record a **non-binding viewing inquiry / sales callback lead** (`status="pending"`) in PostgreSQL after validating buyer name, Egyptian phone (`010/011/012/015`), and an indexed `property_id`.
- Aqar-AI does **not** process payments, hold inventory locks, verify live unit availability with developers, or execute legally binding reservation contracts (`عقد ابتدائي`).

### 1.6 Heuristic Intent Routing & Deterministic Fallback Limits
- Input safety (`validate_user_input`), intent classification (`classify_intent`), and deterministic fallback extraction (`_deterministic_fallback`) rely on curated bilingual regexes and 23 district alias groups.
- When `LLM_API_KEY` is unconfigured, the deterministic fallback handles structured searches, comparisons, stats, installments, and explicit lead registration reliably, but cannot perform free-form multi-turn conversational synthesis across complex Egyptian dialect nuances.

---

## 2. Future Roadmap

| Horizon | Milestone | Engineering Value |
|---|---|---|
| **Short-Term** | Scheduled Data Refresh Pipeline | Automate periodic ingestion from verified feeds/APIs with `scraped_at` freshness tracking and stale-listing expiration. |
| **Short-Term** | Live Benchmark Publication | Index full `waddahali/real-estate-listings` snapshots and publish Dense vs. Hybrid vs. CrossEncoder metrics in [`docs/evals.md`](evals.md). |
| **Mid-Term** | SQL / Pre-Computed Valuation Store | Materialize district price-per-m² quantiles (`p25`, `median`, `p75`) in PostgreSQL during indexing to scale beyond the 5,000-listing scroll window. |
| **Mid-Term** | GPU / ONNX Reranker Service | Serve `mmarco-mMiniLMv2-L12-H384-v1` via ONNX Runtime or a GPU sidecar so `RERANK_ENABLED=true` runs under <50 ms. |
| **Long-Term** | Verified Developer CRM Integration & Map Search | Sync `interests` leads to brokerage CRMs via webhooks and add interactive GeoJSON compound/polygon map filtering across Greater Cairo, New Capital, and coastal developments. |
