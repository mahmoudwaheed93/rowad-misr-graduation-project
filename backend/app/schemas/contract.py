from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class Property(BaseModel):
    """Canonical real-estate property representation shared across RAG, agent, API, and UI."""

    model_config = ConfigDict(from_attributes=True)

    property_id: str
    title: str
    transaction_type: Literal["sale", "rent", "unknown"] = "unknown"
    price_period: Literal["one_time", "monthly", "unknown"] = "unknown"
    property_type: str | None = None
    location: str | None = None
    price: float | None = None
    area_sqm: float | None = None
    bedrooms: int | None = None
    bathrooms: int | None = None
    payment_method: str | None = None
    amenities: list[str] = Field(default_factory=list)
    description: str | None = None
    url: str | None = None
    source: str = "Unknown"
    source_type: Literal["csv", "website"] | None = None
    source_file: str | None = None
    chunk_id: str | None = None
    chunk_text: str | None = None
    relevance_score: float | None = None
    scraped_at: datetime | None = None
    price_per_sqm: float | None = None

    @field_validator("amenities", mode="before")
    @classmethod
    def _normalize_amenities(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    @model_validator(mode="after")
    def _compute_price_per_sqm(self) -> Property:
        if self.price_per_sqm is None and self.price and self.area_sqm and self.area_sqm > 0:
            self.price_per_sqm = round(self.price / self.area_sqm, 2)
        return self


class SearchRequest(BaseModel):
    """Property search filter request across Qdrant and optional live portals."""

    query: str = Field(min_length=2, max_length=500)
    transaction_type: Literal["sale", "rent"] | None = None
    min_price: float | None = Field(default=None, ge=0)
    max_price: float | None = Field(default=None, ge=0)
    min_bedrooms: int | None = Field(default=None, ge=0, le=50)
    min_area: float | None = Field(default=None, ge=0)
    location_keyword: str | None = Field(default=None, max_length=120)
    property_type: str | None = Field(default=None, max_length=80)
    sources: list[str] | None = None
    include_live: bool = False
    k: int = Field(6, ge=1, le=20)

    @model_validator(mode="after")
    def _validate_price_range(self) -> SearchRequest:
        if self.min_price is not None and self.max_price is not None and self.max_price < self.min_price:
            raise ValueError("max_price must be greater than or equal to min_price")
        return self


class SearchResponse(BaseModel):
    """Paginated/summarized property search response."""

    query: str
    total: int = 0
    cached: bool = False
    properties: list[Property] = Field(default_factory=list)


class ChatRequest(BaseModel):
    """User message sent to the conversational LangGraph real-estate assistant."""

    message: str = Field(min_length=1, max_length=1500)
    session_id: str = Field(pattern=r"^[A-Za-z0-9_-]{6,64}$")
    session_token: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class ChatEvent(BaseModel):
    """Server-Sent Event payload emitted on /api/v1/chat/stream."""

    type: Literal["token", "tool", "properties", "done", "error"]
    data: Any = None


class ChatMessageOut(BaseModel):
    """Persisted message inside a chat session."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: str
    role: Literal["user", "assistant", "system", "tool"]
    content: str
    properties: list[Property] = Field(
        default_factory=list,
        validation_alias=AliasChoices("properties", "properties_json"),
    )
    tool_calls: list[dict[str, Any]] = Field(
        default_factory=list,
        validation_alias=AliasChoices("tool_calls", "tool_calls_json"),
    )
    created_at: datetime

    @field_validator("properties", "tool_calls", mode="before")
    @classmethod
    def _default_list(cls, value: Any) -> list[Any]:
        if value is None:
            return []
        return list(value)


class ChatSessionOut(BaseModel):
    """Summary metadata for a user's chat session."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: UUID | None = None
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ChatSessionDetailOut(ChatSessionOut):
    """Detailed chat session including ordered message history."""

    messages: list[ChatMessageOut] = Field(default_factory=list)


class InterestCreateRequest(BaseModel):
    """Buyer interest / viewing inquiry payload replacing legacy file-based orders."""

    property_id: str = Field(min_length=1, max_length=128)
    transaction_type: Literal["sale", "rent", "unknown"] = "unknown"
    price_period: Literal["one_time", "monthly", "unknown"] = "unknown"
    property_title: str | None = Field(default=None, max_length=300)
    location: str | None = Field(default=None, max_length=255)
    price_egp: float | None = Field(default=None, ge=0)
    source: str = Field(default="Unknown", max_length=64)
    source_type: Literal["csv", "website"] | None = None
    listing_url: str | None = None
    source_file: str | None = Field(default=None, max_length=512)
    chunk_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{6,64}$")
    buyer_name: str = Field(min_length=3, max_length=120)
    buyer_phone: str = Field(min_length=10, max_length=40)
    buyer_email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=2000)
    payment_plan: str | None = Field(default=None, max_length=120)


class InterestUpdateRequest(BaseModel):
    """Status/notes update for an existing buyer interest."""

    status: Literal["pending", "contacted", "scheduled", "closed", "cancelled"] | None = None
    notes: str | None = Field(default=None, max_length=2000)


class InterestOut(BaseModel):
    """Persisted buyer property interest / reservation inquiry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID | None = None
    session_id: str | None = None
    property_id: str
    property_title: str
    transaction_type: Literal["sale", "rent", "unknown"] = "unknown"
    price_period: Literal["one_time", "monthly", "unknown"] = "unknown"
    location: str | None = None
    price_egp: float | None = None
    source: str = "Unknown"
    source_type: Literal["csv", "website"] | None = None
    listing_url: str | None = None
    source_file: str | None = None
    chunk_id: str | None = None
    buyer_name: str
    buyer_phone: str
    buyer_email: str | None = None
    notes: str | None = None
    down_payment_egp: float | None = None
    estimated_monthly_egp: float | None = None
    payment_plan: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime


class FavoriteCreateRequest(BaseModel):
    """Request to bookmark/save a property to the authenticated user's favorites."""

    property_id: str = Field(min_length=1, max_length=128)
    property_data: Property | None = None


class FavoriteOut(BaseModel):
    """Saved favorite property record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    property_id: str
    property_data: Property
    created_at: datetime


class UserRegisterRequest(BaseModel):
    """Account registration payload."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=40)


class UserLoginRequest(BaseModel):
    """Account login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    """Authenticated user public profile."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    phone: str | None = None
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT access token response paired with the user profile."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class HealthResponse(BaseModel):
    """Service readiness & dependency status."""

    status: Literal["ok", "degraded"]
    service: str
    version: str
    env: str
    database: Literal["connected", "unavailable"]
    qdrant: Literal["connected", "unavailable"]
    redis: Literal["connected", "unavailable"]


class ReadyResponse(BaseModel):
    """Qdrant & infrastructure readiness probe."""

    status: Literal["ready", "empty_index", "degraded"]
    points: int = 0
    database: Literal["connected", "unavailable"] = "unavailable"
    redis: Literal["connected", "unavailable"] = "unavailable"
    error: str | None = None


class LocationStatsSummary(BaseModel):
    """Summary price metrics for one location."""

    location: str
    count: int
    avg_price: float | None = None
    median_price: float | None = None
    avg_price_per_sqm: float | None = None
    median_price_per_sqm: float | None = None


class MarketStatsOut(BaseModel):
    """Overall indexed property dataset statistics."""

    total_properties: int = 0
    transaction_type: Literal["sale", "rent"] = "sale"
    price_period: Literal["one_time", "monthly"] = "one_time"
    latest_data_at: datetime | None = None
    avg_price: float | None = None
    median_price: float | None = None
    avg_price_per_sqm: float | None = None
    median_price_per_sqm: float | None = None
    sources: dict[str, int] = Field(default_factory=dict)
    property_types: dict[str, int] = Field(default_factory=dict)
    top_locations: list[LocationStatsSummary] = Field(default_factory=list)


class LocationPriceStatsOut(BaseModel):
    """Detailed price distribution for a queried Egyptian location."""

    location: str
    transaction_type: Literal["sale", "rent"] = "sale"
    price_period: Literal["one_time", "monthly"] = "one_time"
    latest_data_at: datetime | None = None
    sample_confidence: Literal["insufficient", "low", "moderate", "high"] = "insufficient"
    property_type: str | None = None
    count: int = 0
    min_price: float | None = None
    max_price: float | None = None
    avg_price: float | None = None
    median_price: float | None = None
    min_price_per_sqm: float | None = None
    max_price_per_sqm: float | None = None
    avg_price_per_sqm: float | None = None
    median_price_per_sqm: float | None = None
    p25_price_per_sqm: float | None = None
    p75_price_per_sqm: float | None = None


class EvaluatePropertyRequest(BaseModel):
    """Input to evaluate whether an asking price is fair for a district."""

    location: str = Field(min_length=2, max_length=120)
    transaction_type: Literal["sale", "rent"] = "sale"
    area_sqm: float = Field(gt=10, le=50000)
    asking_price: float = Field(gt=10000)
    property_type: str | None = Field(default=None, max_length=80)
    bedrooms: int | None = Field(default=None, ge=0, le=50)


class EvaluatePropertyOut(BaseModel):
    """Objective fair-value property assessment derived from real indexed listings."""

    location: str
    transaction_type: Literal["sale", "rent"] = "sale"
    price_period: Literal["one_time", "monthly"] = "one_time"
    latest_data_at: datetime | None = None
    sample_confidence: Literal["insufficient", "low", "moderate", "high"] = "insufficient"
    area_sqm: float
    asking_price: float
    asking_price_per_sqm: float
    comparable_count: int = 0
    market_median_price_per_sqm: float | None = None
    market_avg_price_per_sqm: float | None = None
    estimated_fair_price: float | None = None
    deviation_percent: float | None = None
    verdict: Literal["fair", "below_market", "above_market", "insufficient_data"]
    comparables: list[Property] = Field(default_factory=list)
