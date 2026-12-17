"""Typed public contracts for the local discovery API."""

from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from commerce_lab.engine.recommendations import RecommendationStrategy
from commerce_lab.engine.search import EmptyReason, StandardSearchStrategy

Identifier = Annotated[
    str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
]
EventType = Literal[
    "search",
    "impression",
    "click",
    "add_to_cart",
    "purchase",
    "recommendation_impression",
    "recommendation_click",
]


class SearchParams(BaseModel):
    q: str = Field(max_length=200)
    strategy: StandardSearchStrategy = "lexical_v1"
    limit: int = Field(default=10, ge=1, le=100)
    category: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        default_factory=list, max_length=20
    )
    min_price_cents: int | None = Field(default=None, ge=0)
    max_price_cents: int | None = Field(default=None, ge=0)
    in_stock: bool | None = None
    session_id: Identifier | None = None


class ProductResponse(BaseModel):
    product_id: str
    title: str
    description: str
    brand: str
    category: str
    attributes: dict[str, str]
    price_cents: int
    in_stock: bool
    created_at: datetime


class SearchHit(BaseModel):
    product_id: str
    title: str
    category: str
    price_cents: int
    in_stock: bool
    rank: int
    score: float
    score_breakdown: dict[str, float]
    reason: str


class SearchResponse(BaseModel):
    query_id: str
    query: str
    strategy: StandardSearchStrategy
    index_version: str
    latency_ms: float
    total_candidates: int
    results: list[SearchHit]
    reason: EmptyReason | None
    zeroed_components: tuple[str, ...]


class SuggestionResponse(BaseModel):
    term: str
    score: float


class AutocompleteResponse(BaseModel):
    suggestions: list[SuggestionResponse]


class RecommendationHitResponse(BaseModel):
    product_id: str
    title: str
    price_cents: int
    rank: int
    score: float
    rationale: str
    strategy_id: RecommendationStrategy


class RecommendationsResponse(BaseModel):
    recommendation_id: str
    product_id: str
    strategy: RecommendationStrategy
    results: list[RecommendationHitResponse]


class HealthResponse(BaseModel):
    status: Literal["ready", "unavailable"]
    index_version: str | None = None
    dataset_version: str | None = None


class ConfigResponse(BaseModel):
    search_strategies: tuple[StandardSearchStrategy, ...]
    recommendation_strategies: tuple[RecommendationStrategy, ...]
    index_version: str
    dataset_version: str
    profile: str
    categories: tuple[str, ...]
    loaded_at: datetime


class EventInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: Identifier
    session_id: Identifier
    event_type: EventType
    timestamp: AwareDatetime
    query_id: Identifier | None = None
    recommendation_id: Identifier | None = None
    product_id: Identifier | None = None
    order_id: Identifier | None = None
    amount_cents: int | None = Field(default=None, ge=0, strict=True)

    @model_validator(mode="after")
    def validate_links(self) -> Self:
        self.timestamp = self.timestamp.astimezone(UTC)
        if self.event_type == "search":
            if not self.query_id or self.product_id is not None:
                raise ValueError("Search audit requires a query ID and no product")
        elif self.product_id is None:
            raise ValueError("A product ID is required")
        if self.event_type.startswith("recommendation_"):
            if not self.recommendation_id or self.query_id:
                raise ValueError(
                    "Recommendation events require only a recommendation exposure ID"
                )
        elif self.recommendation_id is not None:
            raise ValueError(
                "Recommendation exposure IDs are reserved for recommendation events"
            )
        if self.event_type in ("click", "impression") and not self.query_id:
            raise ValueError("Search exposure ID is required for this event")
        if self.event_type == "purchase":
            if self.order_id is None or self.amount_cents is None:
                raise ValueError("Purchase requires order ID and amount in cents")
        elif self.order_id is not None or self.amount_cents is not None:
            raise ValueError("Order ID and amount are reserved for purchases")
        return self


class EventReceipt(BaseModel):
    event_id: str
    status: Literal["created", "duplicate"]
