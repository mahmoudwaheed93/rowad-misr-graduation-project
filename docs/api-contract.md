# Aqar-AI API & SSE Contract (`v1`)

> **Single Source of Truth:** Canonical request/response schemas live in [`backend/app/schemas/contract.py`](../backend/app/schemas/contract.py), and route handlers live in [`backend/app/api/v1/`](../backend/app/api/v1/).  
> Both FastAPI handlers and the TypeScript client ([`frontend/src/api/client.ts`](../frontend/src/api/client.ts), [`frontend/src/types.ts`](../frontend/src/types.ts)) conform strictly to these models and wire formats.

---

## 1. Conventions

- **API Prefix:** `/api/v1` (except `/health` and `/ready`)
- **Interactive API Docs:** `/docs`, `/redoc`, and `/openapi.json` are enabled outside production and disabled when `ENV=prod`.
- **Content-Type:** `application/json; charset=utf-8` (except `POST /api/v1/chat/stream` which returns `text/event-stream`)
- **Authentication:** `Authorization: Bearer <access_token>` (HS256 JWT issued by `/api/v1/auth/register` or `/api/v1/auth/login`)
- **Session IDs:** Must match `^[A-Za-z0-9_-]{6,64}$`
- **Timestamps:** ISO-8601 UTC strings
- **Request Correlation:** Every response includes `X-Request-ID`
- **Standard Error Body:**
  ```json
  {
    "detail": "Human-readable error explanation"
  }
  ```
- **Rate Limits (`backend/app/core/redis_client.py`):**
  - Auth endpoints (`/register`, `/login`): `RATE_LIMIT_AUTH_PER_MIN` (default `20` req/min per client IP) → `429 Too Many Requests`
  - Chat endpoints (`/chat`, `/chat/stream`): `RATE_LIMIT_CHAT_PER_MIN` (default `30` req/min per user ID if authenticated, else client IP) → `429 Too Many Requests`
  - Buyer interest (`/interests`): `RATE_LIMIT_INTEREST_PER_MIN` (default `10` req/min per user ID if authenticated, else client IP) → `429 Too Many Requests`

---

## 2. Canonical Data Schemas

### `Property`
| Field | Type | Default / Constraint | Notes |
|---|---|---|---|
| `property_id` | `string` | required | Unique listing ID (e.g., `PF-1234`, `NAWY-567`, `gen_pr_0`) |
| `title` | `string` | required | Listing title |
| `transaction_type` | `"sale" \| "rent" \| "unknown"` | `"unknown"` | Deal type, independent from the building type |
| `price_period` | `"one_time" \| "monthly" \| "unknown"` | `"unknown"` | Price cadence; rent figures are EGP/month |
| `property_type` | `string \| null` | `null` | e.g., `Apartment`, `Villa`, `Townhouse`, `Duplex`, `Chalet`, `Studio` |
| `location` | `string \| null` | `null` | District / compound / governorate |
| `price` | `number \| null` | `null` | Price in EGP |
| `area_sqm` | `number \| null` | `null` | Unit area in square meters |
| `bedrooms` | `integer \| null` | `null` | Number of bedrooms (`0` for Studio) |
| `bathrooms` | `integer \| null` | `null` | Number of bathrooms |
| `payment_method` | `string \| null` | `null` | Cash or installment terms |
| `amenities` | `string[]` | `[]` | Normalized list of amenities (comma strings auto-split) |
| `description` | `string \| null` | `null` | Property description |
| `url` | `string \| null` | `null` | Direct listing URL (`website` only; strictly `null` for `csv`) |
| `source` | `string` | `"Unknown"` | `Property Finder`, `Nawy`, `Aqarmap`, etc. |
| `source_type` | `"csv" \| "website" \| null` | `null` | Provenance category |
| `source_file` | `string \| null` | `null` | CSV/JSON file path when `source_type == "csv"` |
| `chunk_id` | `string \| null` | `null` | Vector chunk identifier (e.g., `PF-1234::chunk_0`) |
| `chunk_text` | `string \| null` | `null` | Indexed passage text |
| `relevance_score` | `number \| null` | `null` | Retrieval or CrossEncoder rerank score |
| `scraped_at` | `datetime \| null` | `null` | ISO-8601 timestamp |
| `price_per_sqm` | `number \| null` | auto-computed if `price > 0` and `area_sqm > 0` | Rounded to 2 decimals |

### `SearchRequest`
```json
{
  "query": "3 bedroom apartment in New Cairo",
  "transaction_type": "sale",
  "min_price": 3000000,
  "max_price": 8000000,
  "min_bedrooms": 3,
  "min_area": 140,
  "location_keyword": "New Cairo",
  "property_type": "Apartment",
  "sources": ["Property Finder", "Nawy"],
  "include_live": false,
  "k": 6
}
```
Validation rules:
- `query`: `min_length=2`, `max_length=500`
- `transaction_type`: optional `sale` or `rent` filter
- `min_price`, `max_price`, `min_area`: `>= 0` (`max_price >= min_price` enforced when both set)
- `min_bedrooms`: `0..50`
- `location_keyword`: `max_length=120`
- `property_type`: `max_length=80`
- `include_live`: `boolean` (default `false`; skips Redis search cache when `true`)
- `k`: `1..20` (default `6`)

### `ChatRequest`
```json
{
  "message": "شقة 3 غرف في التجمع الخامس تحت 7 مليون",
  "session_id": "sess_abc12345",
  "session_token": "<64-character-random-hex-secret>"
}
```
Validation rules:
- `message`: `min_length=1`, `max_length=1500`
- `session_id`: regex `^[A-Za-z0-9_-]{6,64}$`
- `session_token`: 32-byte random hex capability required for guest sessions; authenticated requests are bound to the JWT owner.

---

## 3. SSE `ChatEvent` Streaming Protocol (`POST /api/v1/chat/stream`)

Streams Server-Sent Events with `Content-Type: text/event-stream`, `Cache-Control: no-cache`, and `X-Accel-Buffering: no`.

Each SSE frame is formatted strictly as:
```text
data: {"type": "<event_type>", "data": <payload>}\n\n
```

Every emitted JSON object conforms to `ChatEvent`:
```python
class ChatEvent(BaseModel):
    type: Literal["token", "tool", "properties", "done", "error"]
    data: Any = None
```

| Event `type` | `data` Shape | Meaning & Frontend Behavior |
|---|---|---|
| `"token"` | `string` | Incremental assistant Markdown text token; appended to the active assistant bubble. |
| `"tool"` | `{"name": string, "status": "started" \| "completed", "summary"?: string}` | Tool lifecycle badge (`search_properties`, `compare_properties`, `get_price_stats`, `register_interest`, `calculate_installment`). |
| `"properties"` | `Property[]` | Deduplicated `Property` objects retrieved/referenced in the current turn; rendered as property cards under the turn. |
| `"done"` | `{"session_id": string, "message_id"?: string}` | Stream finished cleanly; persist turn state and close reader. |
| `"error"` | `{"detail": string, "code"?: string}` | Recoverable stream error; display error banner and terminate stream cleanly. |

**Ordering guarantee:** Zero or more `tool`, `token`, and `properties` events are followed by one terminal `done` (or `error`) event. If session ownership check fails before streaming starts, the route raises HTTP `403 Forbidden`.

---

## 4. Endpoints Reference

### 4.1 Health & Readiness ([`backend/app/api/v1/health.py`](../backend/app/api/v1/health.py))

#### `GET /health`
- **Auth:** None
- **Response (`200 OK`):** `HealthResponse`
```json
{
  "status": "ok",
  "service": "Aqar-AI",
  "version": "1.0.0",
  "env": "dev",
  "database": "connected",
  "qdrant": "connected",
  "redis": "connected"
}
```
(`status` is `"degraded"` when any of `database`, `qdrant`, or `redis` reports `"unavailable"`.)

#### `GET /ready`
- **Auth:** None
- **Response (`200 OK` or `503 Service Unavailable`):** `ReadyResponse`
```json
{
  "status": "ready",
  "points": 12450,
  "database": "connected",
  "redis": "connected",
  "error": null
}
```
- `status` is `"ready"` when Qdrant points `> 0`, `"empty_index"` when `points == 0`, or `"degraded"` (with HTTP `503`) if Qdrant cannot be reached.

---

### 4.2 Authentication ([`backend/app/api/v1/auth.py`](../backend/app/api/v1/auth.py))

#### `POST /api/v1/auth/register`
- **Auth:** None (rate-limited by `RATE_LIMIT_AUTH_PER_MIN`)
- **Request:** `UserRegisterRequest` (`email: EmailStr`, `password: 8..128`, `full_name: 2..120`, optional `phone: max 40`)
- **Response (`201 Created`):** `TokenResponse` (`access_token`, `token_type: "bearer"`, `expires_in`, `user: UserOut`)
- **Errors:** `409 Conflict` if email already registered; `422 Unprocessable Entity` on validation error; `429 Too Many Requests` on rate limit.

#### `POST /api/v1/auth/login`
- **Auth:** None (rate-limited by `RATE_LIMIT_AUTH_PER_MIN`)
- **Request:** `UserLoginRequest` (`email: EmailStr`, `password: 1..128`)
- **Response (`200 OK`):** `TokenResponse`
- **Errors:** `401 Unauthorized` on invalid email/password or inactive account; `429 Too Many Requests` on rate limit.

#### `GET /api/v1/auth/me`
- **Auth:** Bearer required
- **Response (`200 OK`):** `UserOut` (`id`, `email`, `full_name`, `phone`, `is_active`, `created_at`)

---

### 4.3 Property Search & Detail ([`backend/app/api/v1/search.py`](../backend/app/api/v1/search.py))

#### `POST /api/v1/search`
- **Auth:** Optional (`get_optional_user`)
- **Request:** `SearchRequest`
- **Response (`200 OK`):** `SearchResponse`
```json
{
  "query": "3 bedroom apartment in New Cairo",
  "total": 2,
  "cached": false,
  "properties": []
}
```
- **Caching:** Cached in Redis under `search:v2:<sha256>` for `CACHE_TTL_SECONDS` when `include_live == false`.
- **Errors:** `503 Service Unavailable` if retrieval fails.

#### `GET /api/v1/properties/{property_id}`
- **Auth:** None
- **Response (`200 OK`):** `Property` (fetched from Qdrant scroll by `metadata.property_id`, falling back to `data/processed/property_documents.json`)
- **Errors:** `404 Not Found` if missing; `503 Service Unavailable` on store failure.

---

### 4.4 Chat & Sessions ([`backend/app/api/v1/chat.py`](../backend/app/api/v1/chat.py))

#### `POST /api/v1/chat/stream`
- **Auth:** Optional (`get_optional_user`, rate-limited by `RATE_LIMIT_CHAT_PER_MIN`)
- **Request:** `ChatRequest`
- **Response (`200 OK`):** `text/event-stream` of `ChatEvent` frames
- **Persistence:** Creates `chat_sessions` row if missing (attaching `user_id` if authenticated) and saves user + assistant `chat_messages` rows.
- **Errors:** `403 Forbidden` if the caller does not own the session or provide its guest capability; `429 Too Many Requests` on rate limit.

#### `POST /api/v1/chat`
- **Auth:** Optional (`get_optional_user`, rate-limited by `RATE_LIMIT_CHAT_PER_MIN`)
- **Request:** `ChatRequest`
- **Response (`200 OK`):** `ChatResponse`:
```json
{
  "session_id": "sess_abc12345",
  "answer": "...",
  "properties": [],
  "tool_calls": [],
  "intent": "search"
}
```

#### `GET /api/v1/sessions`
- **Alias:** `GET /api/v1/chat/sessions` (`include_in_schema=False`)
- **Auth:** Bearer required
- **Response (`200 OK`):** `ChatSessionOut[]` (ordered by `updated_at DESC`, includes `message_count`)

#### `GET /api/v1/sessions/{session_id}`
- **Alias:** `GET /api/v1/chat/sessions/{session_id}` (`include_in_schema=False`)
- **Auth:** Bearer required (must own session)
- **Response (`200 OK`):** `ChatSessionDetailOut` (includes ordered `messages: ChatMessageOut[]`)
- **Errors:** `404 Not Found` if missing or owned by another user.

#### `DELETE /api/v1/sessions/{session_id}`
- **Alias:** `DELETE /api/v1/chat/sessions/{session_id}` (`include_in_schema=False`)
- **Auth:** Bearer required (must own session)
- **Response (`204 No Content`):** Removes relational messages and LangGraph checkpoints.
- **Errors:** `404 Not Found` if missing or owned by another user; `503 Service Unavailable` if checkpoint cleanup fails.

---

### 4.5 Buyer Interests ([`backend/app/api/v1/interest.py`](../backend/app/api/v1/interest.py))

Stores non-binding viewing & sales callback inquiries in PostgreSQL (`interests` table), replacing legacy JSON purchase orders.

#### `POST /api/v1/interests`
- **Alias:** `POST /api/v1/interest` (`include_in_schema=False`)
- **Auth:** Optional (`get_optional_user`; attaches `user_id` if authenticated)
- **Request:** `InterestCreateRequest`
  - Required: `property_id` (`1..128`), `buyer_name` (`3..120`), `buyer_phone` (`10..40`, validated against `^(?:\+20|0)1[0125][0-9]{8}$`)
  - Optional: `property_title`, `location`, `price_egp`, `source`, `source_type`, `listing_url`, `source_file`, `chunk_id`, `session_id`, `buyer_email`, `notes`, `payment_plan`
- **Server-Side Verification & Enrichment (`backend/app/services/interest.py`):**
  - Verifies `property_id` via `get_property()`; populates canonical metadata, `down_payment_egp` (10%), and `estimated_monthly_egp` (90% / 96 months).
- **Response (`201 Created`):** `InterestOut`
- **Errors:** `422 Unprocessable Entity` on invalid phone, short buyer name, or unknown `property_id`.

#### `GET /api/v1/interests`
- **Auth:** Bearer required
- **Response (`200 OK`):** `InterestOut[]` (ordered by `created_at DESC` for current user)

#### `PATCH /api/v1/interests/{interest_id}`
- **Auth:** Bearer required (must own interest; `interest_id` is `UUID`)
- **Request:** `InterestUpdateRequest` (`status`: `"pending" | "contacted" | "scheduled" | "closed" | "cancelled"`, `notes`: max `2000`)
- **Response (`200 OK`):** `InterestOut`
- **Errors:** `404 Not Found` if missing or not owned by user.

#### `DELETE /api/v1/interests/{interest_id}`
- **Auth:** Bearer required (must own interest)
- **Response (`204 No Content`)**
- **Errors:** `404 Not Found` if missing or not owned by user.

---

### 4.6 Favorites ([`backend/app/api/v1/favorites.py`](../backend/app/api/v1/favorites.py))

#### `GET /api/v1/favorites`
- **Auth:** Bearer required
- **Response (`200 OK`):** `FavoriteOut[]` (ordered by `created_at DESC`)

#### `POST /api/v1/favorites`
- **Auth:** Bearer required
- **Request:** `FavoriteCreateRequest` (`property_id`, optional `property_data: Property | None`)
  - Resolves authoritative metadata via `get_property(property_id)`, falling back to `property_data` if provided; idempotently updates existing `(user_id, property_id)` row if already saved.
- **Response (`201 Created`):** `FavoriteOut`
- **Errors:** `404 Not Found` if missing in RAG store and `property_data` omitted; `422` if `property_id` blank; `503` if lookup fails without fallback payload.

#### `DELETE /api/v1/favorites/{property_id}`
- **Auth:** Bearer required
- **Response (`204 No Content`)**
- **Errors:** `404 Not Found` if not bookmarked by current user.

---

### 4.7 Market Stats & Fair-Value Evaluator ([`backend/app/api/v1/stats.py`](../backend/app/api/v1/stats.py))

#### `GET /api/v1/stats`
- **Auth:** None
- **Query Params:** `transaction_type` (`sale` or `rent`, default `sale`); sale amounts are one-time EGP and rent amounts are monthly EGP.
- **Response (`200 OK`):** `MarketStatsOut`
  - Fields include transaction type, price cadence, latest source timestamp, sample confidence, `total_properties`, price summaries, sources, property types, and top locations.
- **Caching:** Cached per transaction type in Redis (`stats:market:v2:<sale|rent>`, `CACHE_TTL_SECONDS`).

#### `GET /api/v1/stats/price`
- **Auth:** None
- **Query Params:** `location` (required, `2..120` chars, expanded via bilingual aliases), `property_type` (optional, max `80` chars), `transaction_type` (`sale` or `rent`, default `sale`)
- **Response (`200 OK`):** `LocationPriceStatsOut`
  - Fields include transaction type, price cadence, latest source timestamp, sample confidence, `count`, price summaries, and per-square-metre quantiles.

#### `POST /api/v1/stats/evaluate`
- **Auth:** None
- **Request:** `EvaluatePropertyRequest` (`location: 2..120`, `area_sqm: > 10 and <= 50000`, `asking_price: > 10000`, `transaction_type: sale|rent` (default `sale`), optional `property_type`, optional `bedrooms: 0..50`)
- **Response (`200 OK`):** `EvaluatePropertyOut`
  - Evaluates asking price/m² against district `median_price_per_sqm` (or `avg_price_per_sqm` fallback):
    - `verdict`: `"below_market"` (`deviation_percent <= -10.0`), `"above_market"` (`>= +10.0`), `"fair"` (within `±10%`), or `"insufficient_data"` (`comparable_count == 0`).
    - Returns `asking_price_per_sqm`, `comparable_count`, `market_median_price_per_sqm`, `market_avg_price_per_sqm`, `estimated_fair_price`, `deviation_percent`, and up to 4 closest `comparables: Property[]` ranked by `(bedroom_diff, area_diff, price_diff)`.
