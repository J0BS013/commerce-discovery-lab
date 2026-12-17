import json
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from commerce_lab.api.app import create_app
from commerce_lab.api.dependencies import Settings
from commerce_lab.data.events import EventStore, Exposure
from commerce_lab.data.generator import generate_snapshot


@pytest.fixture(scope="module")
def snapshot_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("api-snapshot")
    generate_snapshot("tiny", 42, root)
    return root


@pytest.fixture
def settings(snapshot_root: Path, tmp_path: Path) -> Settings:
    return Settings(data_root=snapshot_root, event_log=tmp_path / "demo.jsonl")


def test_ready_search_autocomplete_product_and_recommendations(
    settings: Settings,
) -> None:
    with TestClient(create_app(settings)) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ready"
        config = client.get("/v1/config").json()
        assert config["dataset_version"] == health.json()["dataset_version"]
        assert {"lexical_v1", "hybrid_v1", "popularity_v1"} == set(
            config["search_strategies"]
        )
        assert client.get("/v1/autocomplete", params={"prefix": ""}).json() == {
            "suggestions": []
        }
        suggestions = client.get(
            "/v1/autocomplete", params={"prefix": "WÍRE", "limit": 2}
        ).json()
        assert len(suggestions["suggestions"]) == 2
        assert all(
            item["term"].startswith("wire") for item in suggestions["suggestions"]
        )

        params: dict[str, str | int | list[str]] = {
            "q": "wireless headphones",
            "strategy": "hybrid_v1",
            "limit": 3,
            "category": ["electronics", "outdoors"],
            "in_stock": "true",
            "session_id": "s_demo",
        }
        first = client.get("/v1/search", params=params)
        assert first.status_code == 200
        result = first.json()
        second = client.get("/v1/search", params=params).json()
        assert result["query_id"] != second["query_id"]
        assert result["results"] == second["results"]
        assert result["latency_ms"] >= 0.0
        assert result["index_version"] == config["index_version"]
        assert len(result["results"]) == 3
        for position, hit in enumerate(result["results"], start=1):
            assert hit["rank"] == position
            assert hit["in_stock"]
            assert hit["category"] in {"electronics", "outdoors"}
            components = hit["score_breakdown"]
            assert hit["score"] == pytest.approx(
                0.8 * components["lexical_norm"] + 0.2 * components["popularity_norm"]
            )
        product_id = result["results"][0]["product_id"]
        details = client.get(f"/v1/products/{product_id}").json()
        assert details["product_id"] == product_id
        assert details["price_cents"] == result["results"][0]["price_cents"]
        related = client.get(
            "/v1/products/p_0000019/recommendations", params={"limit": 3}
        )
        assert related.status_code == 200
        recommendations = related.json()
        assert recommendations["results"][0]["rationale"] == "shared_training_baskets"
        assert len(recommendations["results"]) == 3
        empty = client.get("/v1/search", params={"q": "!!!"}).json()
        assert empty["results"] == []
        assert empty["reason"] == "empty_query"

    events = [json.loads(line) for line in settings.event_log.read_text().splitlines()]
    assert {record["source"] for record in events} == {"demo"}
    assert "wireless headphones" not in settings.event_log.read_text()
    canonical = events[0]
    assert canonical["kind"] == "exposure"
    assert canonical["exposure"]["exposure_id"] == result["query_id"]
    assert canonical["details"]["result_count"] == 3
    assert [item["rank"] for item in canonical["details"]["impressions"]] == [1, 2, 3]


def test_invalid_routes_params_and_unavailable_snapshot(
    settings: Settings, tmp_path: Path
) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.get("/v1/products/missing").status_code == 404
        assert client.get("/v1/products/missing/recommendations").status_code == 404
        assert (
            client.get("/v1/products/p_0000019/recommendations?limit=51").status_code
            == 422
        )
        assert (
            client.get("/v1/autocomplete", params={"prefix": "a" * 101}).status_code
            == 422
        )
        assert client.get("/v1/search", params={"q": "a" * 201}).status_code == 422
        assert client.get("/v1/search?q=wire&strategy=unknown").status_code == 422
        assert client.get("/v1/search?q=wire&limit=0").status_code == 422
        assert (
            client.get(
                "/v1/search?q=wire&min_price_cents=100&max_price_cents=99"
            ).status_code
            == 400
        )
    for unavailable in (
        replace(settings, data_root=tmp_path / "absent"),
        replace(settings, max_products=1),
    ):
        with TestClient(create_app(unavailable)) as client:
            health = client.get("/health")
            assert health.status_code == 503
            assert health.json()["index_version"] is None
            assert client.get("/v1/search?q=wire").status_code == 503


def test_event_idempotence_conflicts_reference_checks_and_restart(
    settings: Settings,
) -> None:
    with TestClient(create_app(settings)) as client:
        search = client.get("/v1/search?q=wireless&session_id=s_demo&limit=1").json()
        click = {
            "event_id": "e_search_click",
            "session_id": "s_demo",
            "query_id": search["query_id"],
            "product_id": search["results"][0]["product_id"],
            "event_type": "click",
            "timestamp": datetime.now(UTC).isoformat(),
        }
        with ThreadPoolExecutor(max_workers=2) as workers:
            statuses = workers.map(
                lambda _: client.post("/v1/events", json=click).status_code, range(2)
            )
            assert sorted(statuses) == [200, 201]
        assert (
            client.post(
                "/v1/events", json={**click, "product_id": "changed"}
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/v1/events",
                json={**click, "event_id": "wrong_session", "session_id": "other"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/v1/events",
                json={**click, "event_id": "missing_query", "query_id": None},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/v1/events",
                json={
                    **click,
                    "event_id": "bad_time",
                    "timestamp": "2025-01-01T00:00:00",
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/v1/events",
                json={**click, "event_id": "purchase", "event_type": "purchase"},
            ).status_code
            == 422
        )

        related = client.get(
            "/v1/products/p_0000019/recommendations?session_id=s_demo"
        ).json()
        recommendation_click = {
            "event_id": "e_recommendation_click",
            "session_id": "s_demo",
            "recommendation_id": related["recommendation_id"],
            "product_id": related["results"][0]["product_id"],
            "event_type": "recommendation_click",
            "timestamp": datetime.now(UTC).isoformat(),
        }
        assert client.post("/v1/events", json=recommendation_click).status_code == 201
        assert (
            client.post(
                "/v1/events",
                json={
                    **recommendation_click,
                    "event_id": "wrong_link",
                    "recommendation_id": search["query_id"],
                },
            ).status_code
            == 422
        )

    with TestClient(create_app(settings)) as restarted:
        assert restarted.post("/v1/events", json=click).status_code == 200
        assert (
            restarted.post(
                "/v1/events", json={**click, "event_id": "e_fresh"}
            ).status_code
            == 201
        )
    rows = [json.loads(line) for line in settings.event_log.read_text().splitlines()]
    recorded = [row["event"]["event_id"] for row in rows if row["kind"] == "event"]
    assert recorded == ["e_search_click", "e_recommendation_click", "e_fresh"]
    assert {row["reason"] for row in rows if row["kind"] == "rejection"} == {
        "event_id_conflict",
        "invalid_reference",
        "invalid_payload",
    }


def test_second_api_writer_is_unavailable(settings: Settings) -> None:
    with (
        TestClient(create_app(settings)) as first,
        TestClient(create_app(settings)) as second,
    ):
        assert first.get("/health").status_code == 200
        assert second.get("/health").status_code == 503


def test_log_write_error_returns_sanitized_500(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_write(
        store: EventStore, exposure: Exposure, details: dict[str, object]
    ) -> None:
        raise OSError("Internal path should stay server-side")

    monkeypatch.setattr(EventStore, "record_exposure", fail_write)
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        response = client.get("/v1/search?q=wire")
        assert response.status_code == 500
        assert response.json() == {"detail": "Internal server error"}


def test_partial_jsonl_fails_readiness(settings: Settings) -> None:
    settings.event_log.write_bytes(b'{"kind":"event"')
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").status_code == 503
    assert settings.event_log.read_bytes() == b'{"kind":"event"'


def test_dashboard_comparison_and_linked_clicks(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(create_app(settings)) as client:

        def get(
            url: str,
            params: httpx.QueryParams
            | Mapping[str, str | int | list[str]]
            | None = None,
            **_options: object,
        ) -> httpx.Response:
            response = client.get(urlsplit(url).path, params=params)
            return httpx.Response(
                response.status_code,
                content=response.content,
                request=httpx.Request("GET", url),
            )

        def post(
            url: str, json: dict[str, object], **_options: object
        ) -> httpx.Response:
            response = client.post(urlsplit(url).path, json=json)
            return httpx.Response(
                response.status_code,
                content=response.content,
                request=httpx.Request("POST", url),
            )

        monkeypatch.setattr(httpx, "get", get)
        monkeypatch.setattr(httpx, "post", post)
        demo_path = Path(__file__).resolve().parents[2] / "dashboard/app.py"
        demo = AppTest.from_file(demo_path, default_timeout=20).run()
        assert not demo.exception
        for term in (
            "wireless headphones",
            "USB-C hub",
            "coffee grinder",
            "trail backpack",
        ):
            assert demo.button(key=f"example_{term}").label
        demo.button(key="example_trail backpack").click().run()
        assert demo.text_input(key="query").value == "trail backpack"
        [example_result] = demo.session_state.search_results
        assert any("Trail Backpack" in hit.title for hit in example_result.results)
        demo.text_input(key="query").input("wire").run()
        assert any(button.label == "wireless headphones" for button in demo.button)
        demo.checkbox[0].check().run()
        demo.button(key="suggest_wireless headphones").click().run()
        assert not demo.exception
        assert {item.value for item in demo.subheader} == {
            "Lexical · BM25",
            "Hybrid · BM25 + popularity",
        }
        assert (
            len({result.query_id for result in demo.session_state.search_results}) == 2
        )
        view = next(button for button in demo.button if button.label == "View product")
        view.click().run()
        assert not demo.exception
        assert demo.radio(key="page").value == "Product & Recommendations"
        related = next(
            button for button in demo.button if button.label == "View related product"
        )
        related.click().run()
        assert not demo.exception
    records = [json.loads(line) for line in settings.event_log.read_text().splitlines()]
    actions = [
        record["event"]["event_type"] for record in records if record["kind"] == "event"
    ]
    assert actions == ["click", "recommendation_click"]
