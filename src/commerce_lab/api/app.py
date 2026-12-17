"""Local discovery API, with typed routes and single-snapshot readiness."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, datetime
from time import perf_counter_ns
from typing import Annotated
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from filelock import Timeout
from starlette.middleware.base import RequestResponseEndpoint

from commerce_lab.api.dependencies import (
    Runtime,
    Settings,
    load_runtime,
    require_runtime,
    runtime_or_none,
)
from commerce_lab.api.diagnostics import RequestDiagnostics, RequestMeasurement
from commerce_lab.api.schemas import (
    AutocompleteResponse,
    ConfigResponse,
    EventInput,
    EventReceipt,
    HealthResponse,
    ProductResponse,
    RecommendationHitResponse,
    RecommendationsResponse,
    SearchHit,
    SearchParams,
    SearchResponse,
    SuggestionResponse,
)
from commerce_lab.data.events import (
    DemoEvent,
    EventConflictError,
    EventReferenceError,
    Exposure,
)
from commerce_lab.domain.models import Product
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.recommendations import (
    RecommendationStrategy,
    UnknownProductError,
)
from commerce_lab.engine.search import SEARCH_STRATEGIES

LOGGER = logging.getLogger(__name__)
api = APIRouter(prefix="/v1")
Ready = Annotated[Runtime, Depends(require_runtime)]
ProductId = Annotated[
    str, Path(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
]
SessionParam = Annotated[
    str | None, Query(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
]


def _product(runtime: Runtime, product_id: str) -> Product:
    product = runtime.catalog.get_product(product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@api.get("/search")
def search(params: Annotated[SearchParams, Query()], runtime: Ready) -> SearchResponse:
    started_at = datetime.now(UTC)
    start = perf_counter_ns()
    try:
        filters = SearchFilters(
            categories=frozenset(params.category),
            min_price_cents=params.min_price_cents,
            max_price_cents=params.max_price_cents,
            in_stock=params.in_stock,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    versioned = runtime.search.rank(
        params.q, filters, limit=params.limit, strategy=params.strategy
    )
    ranking = versioned.ranking
    results: list[SearchHit] = []
    for rank, hit in enumerate(ranking.hits, start=1):
        product = _product(runtime, hit.item_id)
        breakdown: dict[str, float] = {}
        if hit.lexical is not None:
            breakdown["lexical_norm" if params.strategy == "hybrid_v1" else "bm25"] = (
                hit.lexical
            )
        if hit.popularity is not None:
            breakdown["popularity_norm"] = hit.popularity
        results.append(
            SearchHit(
                product_id=product.product_id,
                title=product.title,
                category=product.category,
                price_cents=product.price_cents,
                in_stock=product.in_stock,
                rank=rank,
                score=hit.score,
                score_breakdown=breakdown,
                reason={
                    "lexical_v1": "lexical_match",
                    "popularity_v1": "lexical_match_ranked_by_training_purchases",
                    "hybrid_v1": "lexical_match_plus_popularity",
                }[params.strategy],
            )
        )
    latency_ms = (perf_counter_ns() - start) / 1_000_000
    query_id = f"q_{uuid4().hex}"
    runtime.events.record_exposure(
        Exposure(
            query_id,
            "search",
            params.session_id,
            runtime.dataset_version,
            started_at.isoformat(),
            tuple(hit.product_id for hit in results),
        ),
        {
            "strategy": params.strategy,
            "index_version": versioned.index_version,
            "latency_ms": latency_ms,
            "result_count": len(results),
            "total_candidates": ranking.total_candidates,
            "reason": ranking.reason,
            "zeroed_components": ranking.zeroed_components,
            "filters": {
                "categories": sorted(
                    filters.categories.intersection(runtime.categories)
                ),
                "min_price_cents": params.min_price_cents,
                "max_price_cents": params.max_price_cents,
                "in_stock": params.in_stock,
            },
            "impressions": [
                {"product_id": hit.product_id, "rank": hit.rank, "score": hit.score}
                for hit in results
            ],
        },
    )
    return SearchResponse(
        query_id=query_id,
        query=params.q,
        strategy=params.strategy,
        index_version=versioned.index_version,
        latency_ms=latency_ms,
        total_candidates=ranking.total_candidates,
        results=results,
        reason=ranking.reason,
        zeroed_components=ranking.zeroed_components,
    )


@api.get("/autocomplete")
def autocomplete(
    runtime: Ready,
    prefix: Annotated[str, Query(max_length=100)],
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> AutocompleteResponse:
    return AutocompleteResponse(
        suggestions=[
            SuggestionResponse(term=item.term, score=item.score)
            for item in runtime.search.suggest(prefix, limit)
        ]
    )


@api.get("/products/{product_id}/recommendations")
def recommendations(
    runtime: Ready,
    product_id: ProductId,
    strategy: RecommendationStrategy = "cooccurrence_v1",
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    session_id: SessionParam = None,
) -> RecommendationsResponse:
    try:
        related = runtime.recommendations.recommend(
            product_id, strategy=strategy, limit=limit
        )
    except UnknownProductError as error:
        raise HTTPException(status_code=404, detail="Product not found") from error
    results = []
    for rank, hit in enumerate(related.hits, start=1):
        product = _product(runtime, hit.product_id)
        results.append(
            RecommendationHitResponse(
                product_id=hit.product_id,
                title=product.title,
                price_cents=product.price_cents,
                rank=rank,
                score=hit.score,
                rationale=hit.rationale,
                strategy_id=hit.strategy_id,
            )
        )
    recommendation_id = f"r_{uuid4().hex}"
    runtime.events.record_exposure(
        Exposure(
            recommendation_id,
            "recommendations",
            session_id,
            runtime.dataset_version,
            datetime.now(UTC).isoformat(),
            tuple(hit.product_id for hit in results),
        ),
        {
            "anchor_product_id": product_id,
            "strategy": strategy,
            "impressions": [
                hit.model_dump(exclude={"title", "price_cents"}) for hit in results
            ],
        },
    )
    return RecommendationsResponse(
        recommendation_id=recommendation_id,
        product_id=product_id,
        strategy=strategy,
        results=results,
    )


@api.get("/products/{product_id}")
def product_details(runtime: Ready, product_id: ProductId) -> ProductResponse:
    product = _product(runtime, product_id)
    return ProductResponse(
        product_id=product.product_id,
        title=product.title,
        description=product.description,
        brand=product.brand,
        category=product.category,
        attributes=dict(product.attributes),
        price_cents=product.price_cents,
        in_stock=product.in_stock,
        created_at=product.created_at,
    )


@api.post("/events", status_code=201, responses={200: {"model": EventReceipt}})
def record_event(
    payload: EventInput, runtime: Ready, response: Response
) -> EventReceipt:
    event = DemoEvent(
        payload.event_id,
        payload.event_type,
        payload.timestamp.isoformat(),
        payload.session_id,
        product_id=payload.product_id,
        query_id=payload.query_id,
        recommendation_id=payload.recommendation_id,
        order_id=payload.order_id,
        amount_cents=payload.amount_cents,
    )
    try:
        created = runtime.events.record_event(
            event,
            known_product=payload.product_id is not None
            and runtime.catalog.get_product(payload.product_id) is not None,
            dataset_version=runtime.dataset_version,
        )
    except EventConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except EventReferenceError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if not created:
        response.status_code = 200
    return EventReceipt(
        event_id=payload.event_id, status="created" if created else "duplicate"
    )


@api.get("/config")
def config(runtime: Ready) -> ConfigResponse:
    return ConfigResponse(
        search_strategies=SEARCH_STRATEGIES,
        recommendation_strategies=("cooccurrence_v1", "category_popularity_v1"),
        index_version=runtime.index_version,
        dataset_version=runtime.dataset_version,
        profile=runtime.profile,
        categories=runtime.categories,
        loaded_at=runtime.loaded_at,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.runtime = None
        with ExitStack() as stack:
            try:
                application.state.runtime = stack.enter_context(
                    load_runtime(settings or Settings.from_environment())
                )
            except (OSError, ValueError, Timeout):
                LOGGER.exception("Discovery index startup failed")
            try:
                yield
            finally:
                application.state.runtime = None

    application = FastAPI(title="Commerce Discovery Lab", lifespan=lifespan)
    application.include_router(api)
    enabled = (
        settings.diagnostics
        if settings is not None
        else os.getenv("COMMERCE_DIAGNOSTICS") == "1"
    )
    if enabled:
        _enable_diagnostics(application)

    @application.get("/health", responses={503: {"model": HealthResponse}})
    def health(request: Request, response: Response) -> HealthResponse:
        runtime = runtime_or_none(request)
        if runtime is None:
            response.status_code = 503
            return HealthResponse(status="unavailable")
        return HealthResponse(
            status="ready",
            index_version=runtime.index_version,
            dataset_version=runtime.dataset_version,
        )

    @application.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        runtime = runtime_or_none(request)
        if request.url.path == "/v1/events" and runtime is not None:
            runtime.events.reject("invalid_payload")
        errors = [
            {key: item[key] for key in ("loc", "msg", "type")}
            for item in error.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": errors})

    @application.exception_handler(Exception)
    async def internal_error(_request: Request, _error: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500, content={"detail": "Internal server error"}
        )

    return application


def _enable_diagnostics(application: FastAPI) -> None:
    collector = RequestDiagnostics()

    @application.middleware("http")
    async def measure(request: Request, call_next: RequestResponseEndpoint) -> Response:
        start = perf_counter_ns()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "(unmatched)")
            if route != "/v1/diagnostics":
                collector.record(
                    request.method,
                    route,
                    status,
                    (perf_counter_ns() - start) / 1_000_000,
                )

    @application.get("/v1/diagnostics")
    def diagnostics() -> tuple[RequestMeasurement, ...]:
        return collector.snapshot()


app = create_app()
