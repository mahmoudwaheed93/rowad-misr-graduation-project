# RAG Evaluation Framework

Aqar-AI includes an automated, reproducible retrieval evaluation harness in [`evals/run.py`](../evals/run.py) paired with a 45-query bilingual benchmark dataset in [`evals/dataset.jsonl`](../evals/dataset.jsonl).

---

## 1. Benchmark Dataset (`evals/dataset.jsonl`)

[`evals/dataset.jsonl`](../evals/dataset.jsonl) contains **45 structured queries** spanning **10 Egyptian real-estate markets** (New Cairo / Fifth Settlement, Sheikh Zayed, 6th of October, Maadi, Madinaty, New Administrative Capital, North Coast, Ain Sokhna, Heliopolis, and Rehab City) and **8 property types** (`Apartment`, `Villa`, `Townhouse`, `Twin House`, `Duplex`, `Penthouse`, `Chalet`, `Studio`).

### Linguistic Coverage
- **English queries:** e.g., `"3 bedroom apartment in New Cairo under 6 million EGP"`
- **Modern Standard & Egyptian Arabic queries:** e.g., `"شقة 3 غرف في التجمع الخامس بسعر أقل من 5.5 مليون جنيه"`
- **Arabic-Indic numerals (`٠-٩`):** e.g., `"شقة ٣ غرف في الشيخ زايد تحت ٧ مليون"` and `"فيلا ٥ غرف في السادس من أكتوبر بحد أقصى ٢٠ مليون"`
- **Code-switched bilingual queries:** e.g., `"Duplex في 6 أكتوبر 3 bedrooms under 7.5M EGP"`

### Entry Schema
Each line in [`evals/dataset.jsonl`](../evals/dataset.jsonl) provides a natural-language `query` and structured `expect` constraints:
```json
{
  "query": "شقة 3 غرف في التجمع الخامس بسعر أقل من 5.5 مليون جنيه",
  "expect": {
    "max_price": 5500000,
    "min_bedrooms": 3,
    "location_any": ["New Cairo", "Fifth Settlement", "التجمع الخامس", "القاهرة الجديدة"],
    "property_type": "Apartment"
  }
}
```

---

## 2. Evaluation Runner (`evals/run.py`) & Metrics

`evaluate_dataset()` executes `retrieve_properties(query, k=k)` across all entries in [`evals/dataset.jsonl`](../evals/dataset.jsonl) and writes a timestamped JSON report into [`evals/results/`](../evals/results/).

### Constraint Matching Rules (`matches_expect`)
A retrieved listing satisfies `expect` if and only if **every** non-null constraint matches:
1. `max_price`: `float(meta["price"]) <= float(expect["max_price"])`
2. `min_bedrooms`: `int(meta["bedrooms"]) >= int(expect["min_bedrooms"])`
3. `location_any`: At least one normalized alias in `location_any` appears in `normalize_text(meta["location"])`
4. `property_type`: `normalize_text(expect["property_type"])` matches `normalize_text(meta["property_type"])`

### Reported Aggregate Metrics

| Metric | Formula / Definition | Purpose |
|---|---|---|
| `constraint_precision_at_k` | Mean across all $N$ queries of $\frac{\text{matched docs in top-}k}{\text{returned docs}}$ (`0.0` if empty) | Measures strict filter & metadata adherence in retrieved results |
| `empty_rate` | $\frac{\text{queries returning } 0 \text{ docs}}{N}$ | Measures recall gaps / overly strict filter drops |
| `avg_latency_ms` | Mean retrieval wall-clock latency in milliseconds per query | Tracks end-to-end search + embedding + optional rerank latency |

### CLI Usage

```bash
# 1. Dry-run schema & pipeline validation (does not require Qdrant or embedding weights)
python evals/run.py --dry-run

# 2. Quick subset evaluation (e.g., first 10 queries at k=6)
python evals/run.py --k 6 --limit 10

# 3. Full 45-query benchmark against indexed Qdrant
python evals/run.py --k 6
```

To compare retrieval modes, toggle settings via environment variables before running `python evals/run.py --k 6`:
- **Hybrid Dense + BM25 (default):** `RERANK_ENABLED=false`
- **Hybrid + CrossEncoder Reranking:** `RERANK_ENABLED=true` (`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`)

---

## 3. Baseline Status & Mode Comparison Template

> **Honesty Note:** The repository currently does **not** ship a pre-populated Qdrant vector index (`data/raw/*` and `qdrant_storage/` are excluded from Git). Checked-in baseline reports [`evals/results/20261202T084010Z.json`](../evals/results/20261202T084010Z.json) (`--dry-run`) and [`evals/results/20261202T084045Z.json`](../evals/results/20261202T084045Z.json) (`index_empty: true`) validate the 45-query runner cleanly with `errors: 0`.  
> Live vector retrieval numbers **must be recorded after downloading and indexing** `waddahali/real-estate-listings` via [`backend/scripts/bootstrap.py`](../backend/scripts/bootstrap.py).

| Configuration | `queries` | `k` | `constraint_precision_at_k` | `empty_rate` | `avg_latency_ms` | Report File / Status |
|---|---|---|---|---|---|---|
| **Dry-Run (`--dry-run`)** | 45 | 6 | `0.0` | `1.0` | `0.0` | [`evals/results/20261202T084010Z.json`](../evals/results/20261202T084010Z.json) (`errors: 0`) |
| **Unindexed Qdrant (`index_empty: true`)** | 45 | 6 | `0.0` | `1.0` | `0.0` | [`evals/results/20261202T084045Z.json`](../evals/results/20261202T084045Z.json) (`errors: 0`) |
| **Dense Only (`E5-small`, no sparse)** | 45 | 6 | *TBD after indexing* | *TBD* | *TBD* | Run after `bootstrap.py` |
| **Hybrid (`E5-small` + `Qdrant/bm25`, `RERANK_ENABLED=false`)** | 45 | 6 | *TBD after indexing* | *TBD* | *TBD* | Run after `bootstrap.py` |
| **Hybrid + CrossEncoder (`RERANK_ENABLED=true`)** | 45 | 6 | *TBD after indexing* | *TBD* | *TBD* | Run after `bootstrap.py` |

### Unit Verification Coverage
In addition to live retrieval evals, offline unit tests in [`backend/tests/unit/test_rag.py`](../backend/tests/unit/test_rag.py) and [`backend/tests/unit/test_normalize.py`](../backend/tests/unit/test_normalize.py) verify:
- `normalize_text()` across Arabic-Indic/Eastern numerals, Alef/Yaa/Taa-Marbuta, tashkeel, and tatweel
- `parse_budget()` across Arabic and English multipliers without room/area false positives
- `expand_location_aliases()` precision across all 23 district alias groups
- `build_qdrant_filter()` filter translation, `_deduplicate_docs()`, `rerank()`, `get_market_stats()`, and `evaluate_property()`
