# Data Engineering & Hybrid RAG Pipeline

This document specifies the dataset ingestion, bilingual Arabic/English normalization, rejection & deduplication rules, provenance guarantees, deterministic Qdrant indexing, and CLI workflows implemented in [`backend/app/rag/`](../backend/app/rag/) and [`backend/scripts/`](../backend/scripts/).

---

## 1. Source Dataset

- **Primary Kaggle Dataset:** [`waddahali/real-estate-listings`](https://www.kaggle.com/datasets/waddahali/real-estate-listings) (Egyptian residential listings).
- **Storage Locations (Git-ignored except `.gitkeep`):**
  - Raw CSV (`settings.RAW_CSV_PATH`): `data/raw/properties.csv` (configured relative to `backend/` as `../data/raw/properties.csv`).
  - Processed JSON (`settings.PROCESSED_JSON_PATH`): `data/processed/property_documents.json` (configured relative to `backend/` as `../data/processed/property_documents.json`).
- **Path Resolution (`resolve_data_path` in [`backend/app/rag/ingestion.py`](../backend/app/rag/ingestion.py)):**
  Resolves `../data/...` cleanly whether scripts are executed from `backend/` or the repository root.

---

## 2. Bilingual Arabic & English Normalization ([`backend/app/rag/normalize.py`](../backend/app/rag/normalize.py))

Real-estate queries and raw portal CSV rows mix Modern Standard Arabic, Egyptian colloquial phrasing, Eastern/Arabic-Indic numerals, diacritics, and English terms. `normalize_text()` standardizes text before indexing, matching, and parsing:

1. **Digit Transliteration:** Maps Arabic-Indic (`٠-٩`) and Eastern Arabic (`۰-۹`) digits to ASCII `0-9`; maps Arabic decimal separator `٫` → `.` and thousands separator `٬` → `,`.
2. **Orthographic Normalization:**
   - Alef variants `إ`, `أ`, `آ` → `ا`
   - Alef Maksura `ى` → `ي`
   - Taa Marbuta `ة` → `ه`
3. **Diacritic & Tatweel Removal:** Strips Arabic tashkeel (`[\u064B-\u065F\u0670]`) and tatweel/kashida (`\u0640`).
4. **Case & Whitespace:** Lowercases Latin characters and collapses whitespace to single spaces.

### Budget Extraction (`parse_budget`)

`parse_budget(text)` extracts an EGP budget ceiling from bilingual queries:
- Strips thousands commas (`3,500,000` → `3500000`) and converts decimal commas (`3,5 مليون` → `3.5 مليون`).
- Multiplier units:
  - Millions (`× 1,000,000`): `مليون`, `ملايين`, `million`, `m`
  - Thousands (`× 1,000`): `الف`, `الاف`, `k`
- Bare numeric fallback (`_BARE_BUDGET_RE`) explicitly excludes numbers followed by room or area units (`غرف`, `غرفه`, `حمام`, `bed`, `bedrooms`, `bath`, `sqm`, `m2`, `m²`, `متر`) so `"شقة 3 غرف 180 متر"` does not parse `180` or `3` as a budget.

### Egyptian District Alias Expansion (`expand_location_aliases`)

`_LOCATION_GROUPS` defines **23 canonical bilingual district/city alias groups** covering Egyptian real-estate hotspots:

| Canonical District / Area | Bilingual Aliases Mapped Together |
|---|---|
| **New Cairo / 5th Settlement** | `التجمع الخامس`, `التجمع`, `القاهرة الجديدة`, `القاهره الجديده`, `new cairo`, `fifth settlement`, `5th settlement` |
| **Sheikh Zayed** | `الشيخ زايد`, `زايد`, `sheikh zayed`, `el sheikh zayed`, `zayed` |
| **6th of October** | `6 اكتوبر`, `اكتوبر`, `السادس من اكتوبر`, `6th of october`, `6th october`, `october`, `6 october` |
| **Maadi** | `المعادي`, `maadi` |
| **Madinaty** | `مدينتي`, `madinaty` |
| **New Administrative Capital** | `العاصمة الادارية`, `العاصمه الاداريه`, `العاصمة الادارية الجديدة`, `العاصمه الاداريه الجديده`, `new capital`, `new administrative capital`, `administrative capital` |
| **Heliopolis** | `مصر الجديدة`, `مصر الجديده`, `هيليوبوليس`, `هليوبوليس`, `heliopolis` |
| **Nasr City** | `مدينة نصر`, `مدينه نصر`, `nasr city` |
| **North Coast** | `الساحل الشمالي`, `الساحل`, `north coast`, `sahel` |
| **Ain Sokhna** | `العين السخنة`, `العين السخنه`, `السخنة`, `السخنه`, `ain sokhna`, `sokhna`, `al ain al sokhna` |
| **Rehab City** | `الرحاب`, `rehab`, `al rehab`, `el rehab`, `rehab city` |
| **Shorouk City** | `الشروق`, `shorouk`, `el shorouk`, `al shorouk`, `shorouk city` |
| **Giza** | `الجيزة`, `الجيزه`, `giza` |
| **Alexandria** | `الاسكندرية`, `الاسكندريه`, `اسكندرية`, `اسكندريه`, `alexandria`, `alex` |
| **Zamalek** | `الزمالك`, `zamalek` |
| **Dokki** | `الدقي`, `dokki` |
| **Mohandessin** | `المهندسين`, `mohandessin`, `mohandiseen` |
| **Mokattam** | `المقطم`, `mokattam` |
| **Mostakbal City** | `مستقبل سيتي`, `مدينة المستقبل`, `مدينه المستقبل`, `mostakbal city`, `al mostakbal` |
| **El Obour** | `العبور`, `obour`, `el obour`, `obour city` |
| **Hurghada** | `الغردقة`, `الغردقه`, `hurghada` |
| **El Gouna** | `الجونة`, `الجونه`, `el gouna`, `gouna` |
| **Cairo (Governorate)** | `القاهرة`, `القاهره`, `cairo` |

**Precision Safeguard:** `expand_location_aliases()` checks exact alias matches first and skips generic `"cairo"` / `"القاهره"` when scanning compound location strings (such as `"5th Settlement, New Cairo"`), ensuring `"New Cairo"` expands to New Cairo aliases without broadening to all of Cairo.

---

## 3. Ingestion, Rejection Filters & Provenance Guarantees ([`backend/app/rag/ingestion.py`](../backend/app/rag/ingestion.py))

`ingest_all_sources()` (aliased as `ingest_csv_to_json`) transforms raw CSV rows via `normalize_row()` into canonical `Property`-compatible records:

### Field Extraction & Normalization
- Accepts heterogeneous CSV column names via `_first()` (e.g., `price` / `price_egp` / `amount` / `total_price`; `area_sqm` / `area_value` / `area` / `size` / `sqm` / `built_up_area`; `detail_url` / `url` / `link` / `listing_url`).
- `_clean_number()` parses Arabic digits, multipliers (`مليون`, `الف`, `m`, `k`), and maps `"Studio"` / `"استوديو"` / `"استديو"` bedrooms to `0`.
- `_parse_amenities()` parses JSON arrays, Python literal lists, or delimited strings (`,`, `;`, `|`, `•`, `\n`) with case-insensitive deduplication.
- Computes `price_per_sqm = round(price / area_sqm, 2)` when both values are positive.

### Quality & Rejection Filters
Records failing any of these checks are rejected and counted in structured ingestion telemetry:
1. `no_price`: `price is None`
2. `low_price`: `price < settings.MIN_PRICE_EGP` (default `50,000.0` EGP, filtering out rental/noise entries)
3. `no_location`: Normalized `location` is empty or `"unknown"`
4. `duplicate`: Deduplicated by normalized `("url", url)` when a URL exists, otherwise by `("tuple", normalize_text(title), price, loc_norm)`

### Provenance Guarantees
- **`source` Detection (`detect_source`):** Inspects URL and source columns to classify `"Property Finder"`, `"Nawy"`, or `"Aqarmap"`, falling back to `settings.DEFAULT_SOURCE` (`"Property Finder"`).
- **`source_type` Strict Split:**
  - `"website"` — ONLY when `detail_url` / `url` / `link` / `listing_url` starts with `http://` or `https://`. `url` holds the exact listing link; `source_file` is `None`.
  - `"csv"` — When no valid HTTP(S) URL exists. `url` is strictly `None` (never synthesized or guessed) and `source_file` records the originating raw CSV or processed JSON path.

---

## 4. Chunking, Embeddings & Deterministic Qdrant Indexing

### Document Chunking ([`backend/app/rag/chunking.py`](../backend/app/rag/chunking.py))
- `load_property_documents()` reads `data/processed/property_documents.json` and splits descriptions longer than `max_chunk_size=1200` (`chunk_overlap=150`) with `RecursiveCharacterTextSplitter(separators=["\n\n", "\n", "。", ".", "،", " ", ""])`.
- When split, each continuation chunk is prefixed with a contextual header (`Title: ... | Location: ... | Price: ... EGP`) so chunk embeddings retain property identity.
- Assigns deterministic chunk metadata: `chunk_index`, `total_chunks`, `chunk_id = f"{prop_id}::chunk_{chunk_idx}"`, and `chunk_text` (raw unnormalized display text).
- Stores `Document.page_content = normalize_text(raw_chunk_text)` so vector and BM25 lexical matching run on normalized bilingual text while raw display text stays intact in metadata.

### Hybrid Dense + Sparse Embeddings ([`backend/app/rag/embeddings.py`](../backend/app/rag/embeddings.py), [`backend/app/rag/vector_store.py`](../backend/app/rag/vector_store.py))
- **Dense Vector (`"dense"`):** `E5Embeddings` wraps `SentenceTransformer("intfloat/multilingual-e5-small")` (`EMBEDDING_DIM=384`, cosine distance, L2-normalized). Automatically prepends `"passage: "` for `embed_documents()` and `"query: "` for `embed_query()`.
- **Sparse Vector (`"sparse"`):** `FastEmbedSparse(model_name="Qdrant/bm25")` with `rest.Modifier.IDF`. If sparse model weights are unavailable offline, `get_vector_store()` gracefully degrades to `RetrievalMode.DENSE`.
- **Qdrant Payload Indexes (`_PAYLOAD_INDEXES`):**
  - `metadata.price` (`FLOAT`)
  - `metadata.area_sqm` (`FLOAT`)
  - `metadata.bedrooms` (`INTEGER`)
  - `metadata.property_type` (`TEXT`)
  - `metadata.property_id` (`KEYWORD`)
  - `metadata.location` (`TEXT`)
  - `metadata.source` (`KEYWORD`)

### Deterministic UUID5 Point IDs ([`backend/app/rag/indexing.py`](../backend/app/rag/indexing.py))
`index_properties()` upserts batches (default `batch_size=256`) using deterministic UUID5 identifiers:

```python
uuid5(NAMESPACE_DNS, f"prop_{doc.metadata.get('chunk_id') or doc.metadata['property_id']}")
```

Re-running ingestion/indexing updates existing chunks idempotently without creating duplicate Qdrant points.

### Retrieval & Optional CrossEncoder Reranking ([`backend/app/rag/retrieval.py`](../backend/app/rag/retrieval.py), [`backend/app/rag/rerank.py`](../backend/app/rag/rerank.py))
- `build_qdrant_filter()` constructs `rest.Filter(must=...)` enforcing exact ranges (`price`, `bedrooms`, `area_sqm`), bilingual `location` OR-expansion (`should` over `expand_location_aliases()`), `property_type` match, and `sources` `MatchAny`.
- When `RERANK_ENABLED=true`, `retrieve_properties()` fetches a `k * 4` candidate pool, deduplicates by `property_id`, and reranks with `CrossEncoder("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1")`.

---

## 5. Data Pipeline CLI Commands

Run all commands from `backend/` with the virtual environment activated:

### Download / Stage Raw Dataset (`backend/scripts/download_data.py`)
```bash
# Download primary dataset from Kaggle (requires Kaggle credentials / kagglehub auth)
python scripts/download_data.py --dataset waddahali/real-estate-listings

# Or stage from a direct CSV URL or local CSV path
python scripts/download_data.py --url https://example.com/properties.csv
python scripts/download_data.py --source-csv /path/to/local_listings.csv --force
```

### Inspect Raw CSV & Processed JSON (`backend/scripts/inspect_dataset.py`)
```bash
# Inspect raw CSV shape, columns, dtypes, nulls, duplicates & sample rows
python scripts/inspect_dataset.py --rows 5

# Inspect both raw CSV and processed JSON source breakdown
python scripts/inspect_dataset.py --include-processed
```

### Index / Re-index Qdrant Collection (`backend/app/rag/indexing.py`)
```bash
# Build JSON if missing and upsert into Qdrant
python -m app.rag.indexing

# Rebuild processed JSON from raw CSV and recreate Qdrant collection from scratch
python -m app.rag.indexing --rebuild --recreate --batch-size 256

# Quick dev smoke-index of 500 chunks
python -m app.rag.indexing --limit 500
```

### One-Command Full Bootstrap (`backend/scripts/bootstrap.py`)
Downloads (if absent and `--dataset`/`--url`/`--source-csv`/`KAGGLE_DATASET` provided), normalizes CSV → JSON, indexes into Qdrant, and prints market summary stats:
```bash
python scripts/bootstrap.py --dataset waddahali/real-estate-listings --rebuild --recreate
# Or using an already-downloaded raw CSV:
python scripts/bootstrap.py --skip-download --rebuild --recreate
```
