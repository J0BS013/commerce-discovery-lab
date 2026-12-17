"""Loopback demo for search, strategy comparison, and product recommendations."""

import os
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import TypeVar
from uuid import uuid4

import httpx
import streamlit as st
from pydantic import BaseModel

from commerce_lab.analytics.views import (
    benchmark_page,
    product_analytics_page,
    ranking_page,
)
from commerce_lab.api.schemas import (
    AutocompleteResponse,
    ConfigResponse,
    EventInput,
    ProductResponse,
    RecommendationsResponse,
    SearchResponse,
)

Model = TypeVar("Model", bound=BaseModel)
API_URL = os.getenv("COMMERCE_API_URL", "http://127.0.0.1:8000").rstrip("/")
EXAMPLE_SEARCHES = (
    ("Wireless headphones", "wireless headphones"),
    ("USB-C hub", "USB-C hub"),
    ("Coffee grinder", "coffee grinder"),
    ("Trail backpack", "trail backpack"),
)
SEARCH_LABELS = {
    "lexical_v1": "Lexical · BM25",
    "hybrid_v1": "Hybrid · BM25 + popularity",
    "popularity_v1": "Purchase popularity",
}
RECOMMENDATION_LABELS = {
    "cooccurrence_v1": "Purchased together",
    "category_popularity_v1": "Category popularity",
}
RATIONALE_LABELS = {
    "shared_training_baskets": "Orders shared with this product",
    "category_popularity_fallback": "Category fallback · training orders",
    "category_popularity": "Training orders in this category",
}


def get(
    model: type[Model],
    path: str,
    params: dict[str, str | int | list[str]] | None = None,
) -> Model:
    response = httpx.get(API_URL + path, params=params, timeout=5, trust_env=False)
    response.raise_for_status()
    return model.model_validate(response.json())


def show_error(error: httpx.HTTPError) -> None:
    if isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 400:
        st.error(error.response.json()["detail"])
    elif isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 404:
        st.error("This product is unavailable in the active snapshot.")
    else:
        st.error(
            "The local API could not complete the request. Check that it is running and ready."
        )


def send_click(event: EventInput) -> None:
    response = httpx.post(
        f"{API_URL}/v1/events",
        json=event.model_dump(mode="json"),
        timeout=5,
        trust_env=False,
    )
    response.raise_for_status()


def open_product(
    product_id: str,
    *,
    query_id: str | None = None,
    recommendation_id: str | None = None,
) -> None:
    event = EventInput(
        event_id=f"e_{uuid4().hex}",
        session_id=st.session_state.session_id,
        timestamp=datetime.now(UTC),
        product_id=product_id,
        query_id=query_id,
        recommendation_id=recommendation_id,
        event_type="click" if query_id else "recommendation_click",
    )
    try:
        send_click(event)
    except httpx.RequestError:
        st.session_state.pending_clicks.append(event)
    except httpx.HTTPStatusError:
        st.session_state.click_rejected = True
    st.session_state.active_product = product_id
    st.session_state.page = "Product & Recommendations"
    st.session_state.pop("recommendations", None)


def apply_suggestion(term: str) -> None:
    st.session_state.query = term
    st.session_state.search_now = True


def result_list(result: SearchResponse) -> None:
    st.subheader(SEARCH_LABELS[result.strategy])
    st.caption(
        f"{result.total_candidates} eligible products · {result.latency_ms:.2f} ms"
    )
    if result.reason == "empty_query":
        st.info("Enter a product term to begin.")
    elif result.reason == "no_matches":
        st.info("No products match this query and its filters.")
    if result.zeroed_components:
        st.caption(
            "Equal scores among eligible products set "
            + " and ".join(
                name.removesuffix("_norm") for name in result.zeroed_components
            )
            + " to zero."
        )
    for hit in result.results:
        with st.container(key=f"search_hit_{result.query_id}_{hit.product_id}"):
            components = " · ".join(
                f"{name.replace('_norm', '').upper()} {score:.3f}"
                for name, score in hit.score_breakdown.items()
            )
            stock = "In stock" if hit.in_stock else "Out of stock"
            st.html(
                f'<div class="lab-hit__top"><span class="lab-hit__title">{hit.rank}. '
                f'{escape(hit.title)}</span><span class="lab-hit__price">${hit.price_cents / 100:,.2f}</span></div>'
                f'<p class="lab-hit__meta">{escape(hit.category.title())} · {stock}</p>'
                f'<p class="lab-hit__score">Score {hit.score:.3f} · {escape(components)}</p>'
            )
            st.button(
                "View product",
                key=f"open_{result.query_id}_{hit.product_id}",
                on_click=open_product,
                args=(hit.product_id,),
                kwargs={"query_id": result.query_id},
            )


def search_page(config: ConfigResponse) -> None:
    st.html(
        """
        <section class="catalog-hero" aria-labelledby="catalog-heading">
          <img src="app/static/catalog-still-life.png" alt="" fetchpriority="high">
          <div class="catalog-hero__copy">
            <h2 id="catalog-heading">Explore the<br>catalog</h2>
            <p>Search across electronics, kitchen essentials, and outdoor gear.
            Compare how lexical and hybrid ranking order the results.</p>
          </div>
        </section>
        """
    )
    with st.container(key="catalog_controls"):
        st.html('<p class="catalog-control-label">Try an example</p>')
        with st.container(key="example_searches", horizontal=True, gap="xsmall"):
            for label, term in EXAMPLE_SEARCHES:
                st.button(
                    label,
                    key=f"example_{term}",
                    on_click=apply_suggestion,
                    args=(term,),
                )
        search_input, submit = st.columns([7, 1], vertical_alignment="bottom")
        query = search_input.text_input(
            "Search products",
            placeholder="Search by product, category, or model",
            max_chars=200,
            key="query",
        )
        search = submit.button(
            "Search", type="primary", key="run_search", width="stretch"
        )
        if 0 < len(query.strip()) <= 100:
            try:
                suggestions = get(
                    AutocompleteResponse,
                    "/v1/autocomplete",
                    {"prefix": query, "limit": 5},
                )
                terms = [
                    item.term for item in suggestions.suggestions if item.term != query
                ]
                if terms:
                    st.caption("Query suggestions")
                    with st.container(
                        key="autocomplete_terms", horizontal=True, gap="xsmall"
                    ):
                        for term in terms:
                            st.button(
                                term,
                                key=f"suggest_{term}",
                                on_click=apply_suggestion,
                                args=(term,),
                            )
            except httpx.HTTPError as error:
                show_error(error)
        row = st.columns([3, 2], vertical_alignment="bottom")
        compare = row[1].checkbox("Compare lexical and hybrid")
        strategy = row[0].selectbox(
            "Ranking strategy",
            config.search_strategies,
            format_func=SEARCH_LABELS.__getitem__,
            disabled=compare,
        )
        with st.expander("Filters"):
            categories = st.multiselect("Categories", config.categories)
            minimum, maximum, stock = st.columns(3)
            min_price = minimum.number_input(
                "Minimum price (USD)", min_value=0.0, value=None, step=1.0
            )
            max_price = maximum.number_input(
                "Maximum price (USD)", min_value=0.0, value=None, step=1.0
            )
            in_stock = stock.checkbox("In stock only")
    search_now = st.session_state.pop("search_now", False)
    if search or search_now:
        st.session_state.pop("search_results", None)
        params: dict[str, str | int | list[str]] = {
            "q": query,
            "limit": 10,
            "session_id": st.session_state.session_id,
        }
        if categories:
            params["category"] = categories
        if min_price is not None:
            params["min_price_cents"] = round(min_price * 100)
        if max_price is not None:
            params["max_price_cents"] = round(max_price * 100)
        if in_stock:
            params["in_stock"] = "true"
        strategies = ("lexical_v1", "hybrid_v1") if compare else (strategy,)
        try:
            st.session_state.search_results = [
                get(SearchResponse, "/v1/search", {**params, "strategy": selected})
                for selected in strategies
            ]
        except httpx.HTTPError as error:
            show_error(error)
    results: list[SearchResponse] = st.session_state.get("search_results", [])
    if results:
        st.html(
            f'<p class="catalog-control-label">Results for “{escape(results[0].query)}”</p>'
        )
        if len(results) == 2:
            for column, result in zip(st.columns(2), results, strict=True):
                with column:
                    result_list(result)
        else:
            result_list(results[0])


def product_page(config: ConfigResponse) -> None:
    st.header("Product & Recommendations")
    product_id = st.session_state.get("active_product")
    if not product_id:
        st.info(
            "Choose a product from the Search Playground to see its details and related items."
        )
        return
    try:
        product = get(ProductResponse, f"/v1/products/{product_id}")
        attributes = " · ".join(
            f"{key.title()} {value}" for key, value in product.attributes.items()
        )
        stock = "In stock" if product.in_stock else "Out of stock"
        st.html(
            '<section class="lab-product">'
            f'<p class="lab-hit__meta">{escape(product.brand)} · {escape(product.category.title())}</p>'
            f'<div class="lab-product__details"><h3>{escape(product.title)}</h3>'
            f'<span class="lab-hit__price">${product.price_cents / 100:,.2f}</span></div>'
            f"<p>{escape(product.description)}</p>"
            f'<p class="lab-hit__meta">{stock} · {escape(attributes)}</p></section>'
        )
        st.subheader("Related products")
        strategy = st.selectbox(
            "Recommendation strategy",
            config.recommendation_strategies,
            format_func=RECOMMENDATION_LABELS.__getitem__,
        )
        key = (product_id, strategy)
        saved: tuple[tuple[str, str], RecommendationsResponse] | None = (
            st.session_state.get("recommendations")
        )
        if saved is None or saved[0] != key:
            recommendations = get(
                RecommendationsResponse,
                f"/v1/products/{product_id}/recommendations",
                {
                    "strategy": strategy,
                    "session_id": st.session_state.session_id,
                    "limit": 5,
                },
            )
            st.session_state.recommendations = (key, recommendations)
        else:
            recommendations = saved[1]
        if not recommendations.results:
            st.info("No in-stock recommendations are available for this product.")
        for hit in recommendations.results:
            with st.container(
                key=f"related_hit_{recommendations.recommendation_id}_{hit.product_id}"
            ):
                st.html(
                    f'<div class="lab-hit__top"><span class="lab-hit__title">{escape(hit.title)}</span>'
                    f'<span class="lab-hit__price">${hit.price_cents / 100:,.2f}</span></div>'
                    f'<p class="lab-hit__meta">{escape(RATIONALE_LABELS[hit.rationale])} · {hit.score:g}</p>'
                )
                st.button(
                    "View related product",
                    key=f"related_{recommendations.recommendation_id}_{hit.product_id}",
                    on_click=open_product,
                    args=(hit.product_id,),
                    kwargs={"recommendation_id": recommendations.recommendation_id},
                )
    except httpx.HTTPError as error:
        show_error(error)


def main() -> None:
    st.set_page_config(page_title="Commerce Discovery Lab", layout="wide")
    st.html(Path(__file__).with_name("style.css"))
    if "session_id" not in st.session_state:
        st.session_state.session_id = f"s_{uuid4().hex}"
        st.session_state.pending_clicks = []
    try:
        config = get(ConfigResponse, "/v1/config")
    except httpx.HTTPError:
        st.title("Commerce Discovery Lab")
        st.error(
            "No snapshot is ready. Generate the tiny profile and start the local API."
        )
        st.code(
            "uv run commerce-lab generate --profile tiny --seed 42\n"
            "uv run uvicorn commerce_lab.api.app:app --host 127.0.0.1 --port 8000 --no-access-log"
        )
        return
    if st.session_state.get("dataset") != config.dataset_version:
        st.session_state.dataset = config.dataset_version
        for key in ("active_product", "search_results", "recommendations"):
            st.session_state.pop(key, None)
    st.html(
        '<header class="lab-masthead"><h1>Commerce Discovery Lab</h1>'
        f'<span class="lab-snapshot">Synthetic {escape(config.profile)} snapshot · '
        f"{escape(config.dataset_version[:12])} · Loaded "
        f"{config.loaded_at.astimezone(UTC):%Y-%m-%d %H:%M} UTC</span></header>"
    )
    if st.session_state.pop("click_rejected", False):
        st.warning(
            "The API rejected a demo click. Run the search again to refresh the exposure."
        )
    if st.session_state.pending_clicks:
        st.warning("Some demo clicks have not reached the local event log.")
        if st.button("Retry pending clicks"):
            pending: list[EventInput] = st.session_state.pending_clicks
            st.session_state.pending_clicks = []
            for event in pending:
                try:
                    send_click(event)
                except httpx.RequestError:
                    st.session_state.pending_clicks.append(event)
                except httpx.HTTPStatusError:
                    st.session_state.click_rejected = True
            st.rerun()
    with st.container(key="lab_navigation"):
        page = st.radio(
            "Page",
            (
                "Search Playground",
                "Product & Recommendations",
                "Ranking Evaluation",
                "Performance Benchmarks",
                "Product Analytics",
            ),
            horizontal=True,
            label_visibility="collapsed",
            key="page",
        )
    if page == "Search Playground":
        search_page(config)
    elif page == "Product & Recommendations":
        product_page(config)
    else:
        artifact_root = Path(os.getenv("COMMERCE_ARTIFACT_ROOT", "artifacts"))
        if page == "Ranking Evaluation":
            ranking_page(artifact_root, config.dataset_version, config.profile)
        elif page == "Performance Benchmarks":
            benchmark_page(artifact_root, config.profile)
        else:
            product_analytics_page(
                artifact_root, config.dataset_version, config.profile
            )


if __name__ == "__main__":
    main()
