"""Streamlit views over saved offline runs and the read-only warehouse."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import streamlit as st

from commerce_lab.analytics.warehouse import read_rows
from commerce_lab.evaluation.artifacts import dataset_artifacts


def _reports(paths: list[Path]) -> list[dict[str, Any]]:
    return sorted(
        (json.loads(path.read_text(encoding="utf-8")) for path in paths),
        key=lambda report: report["created_at"],
        reverse=True,
    )


def ranking_page(root: Path, version: str, profile: str) -> None:
    st.header("Ranking Evaluation")
    st.caption("Offline quality · synthetic judgments and future purchases")
    reports = _reports(
        list((dataset_artifacts(root, version) / "evaluation").glob("*/run.json"))
    )
    if not reports:
        st.info("Generate an evaluation run for this snapshot.")
        st.code(
            f"uv run --locked commerce-lab evaluate --profile {profile} --split test"
        )
        return
    split = st.selectbox(
        "Split", list(dict.fromkeys(report["split"] for report in reports))
    )
    choices = [report for report in reports if report["split"] == split]
    selection = st.selectbox(
        "Evaluation run",
        range(len(choices)),
        format_func=lambda index: (
            f"{choices[index]['created_at'][:19]} UTC · {choices[index]['run_id'][:8]}"
        ),
    )
    report = choices[selection]
    k = st.selectbox("K", report["config"]["k"])
    task = st.radio("Task", ("Search", "Recommendations"), horizontal=True)
    task_key = {"Search": "search", "Recommendations": "recommendations"}[task]
    rows = [
        row for row in report["metrics"] if row["task"] == task_key and row["k"] == k
    ]
    st.dataframe(
        [
            {key: value for key, value in row.items() if key not in ("task", "k")}
            for row in rows
        ]
    )
    metric = "ndcg" if task == "Search" else "hit_rate"
    chart = [row for row in rows if row[metric] is not None]
    if chart:
        st.bar_chart(chart, x="strategy", y=metric)
    if task == "Search":
        details = [row for row in report["search_cases"] if row["k"] == k]
        if not details:
            st.info("This split has no judged query templates.")
            return
        st.caption(
            "Missing judgments count as zero gain. Queries without positives are excluded from macro Recall and NDCG."
        )
        query = st.selectbox(
            "Query example", list(dict.fromkeys(row["query_text"] for row in details))
        )
        for row in (row for row in details if row["query_text"] == query):
            st.subheader(row["strategy"])
            st.caption(
                f"{row['relevant']} relevant products · {row['total_candidates']} eligible results"
            )
            if row["results"]:
                st.dataframe(row["results"])
            else:
                st.info("No results for this query.")
    else:
        details = [row for row in report["recommendation_cases"] if row["k"] == k]
        if not details:
            st.info("This split has no sessions with an eligible next purchase.")
            return
        session = st.selectbox(
            "Recommendation example",
            list(dict.fromkeys(row["session_id"] for row in details)),
        )
        st.dataframe([row for row in details if row["session_id"] == session])


def benchmark_page(root: Path, profile: str) -> None:
    st.header("Performance Benchmarks")
    st.caption(
        "Local measurements over fixed inputs. Compare matching operations and cache phases."
    )
    reports = _reports(list((root / "runs").glob("*/benchmark/*/run.json")))
    if not reports:
        st.info("Run a benchmark to populate the performance view.")
        st.code(f"uv run --locked commerce-lab benchmark --profile {profile}")
        return
    selections = st.multiselect(
        "Benchmark runs",
        range(len(reports)),
        default=[0],
        format_func=lambda index: (
            f"{reports[index]['profile']} · {reports[index]['created_at'][:19]} UTC · "
            f"{reports[index]['run_id'][:8]}"
        ),
    )
    operation = st.selectbox(
        "Operation", ("retrieval", "top_k", "autocomplete", "rank_cache")
    )
    phase = st.radio("Phase", ("warm", "cold"), horizontal=True)
    rows: list[dict[str, Any]] = []
    for selection in selections:
        report = reports[selection]
        rows.extend(
            {
                **{key: value for key, value in row.items() if key != "cases"},
                "profile": report["profile"],
                "run": report["run_id"][:8],
            }
            for row in report["metrics"]
            if row["operation"] == operation and row["phase"] == phase
        )
    if rows:
        st.dataframe(rows)
        st.bar_chart(
            [
                {
                    **row,
                    "series": f"{row['profile']} · {row['strategy']} · {row['run']}",
                }
                for row in rows
            ],
            x="series",
            y="p95_ms",
        )
    for selection in selections:
        report = reports[selection]
        with st.expander(
            f"{report['profile']} · {report['run_id'][:8]} hardware, inputs, and case results"
        ):
            st.json(report["hardware"], expanded=False)
            st.json(report["config"], expanded=False)
            for row in report["metrics"]:
                if row["operation"] == operation and row["phase"] == phase:
                    st.caption(row["strategy"])
                    st.dataframe(
                        [
                            {"case": case, **values}
                            for case, values in row["cases"].items()
                        ]
                    )


def product_analytics_page(root: Path, version: str, profile: str) -> None:
    st.header("Product Analytics")
    st.caption("Synthetic and demo measures · not production evidence")
    database = dataset_artifacts(root, version) / "analytics.duckdb"
    if not database.is_file():
        st.info("Refresh analytics to load snapshot activity and the local demo log.")
        st.code(f"uv run --locked commerce-lab analytics-refresh --profile {profile}")
        return
    try:
        _product_analytics(database)
    except duckdb.Error:
        st.info(
            "The warehouse is unavailable. Try again after the local refresh completes."
        )


def _product_analytics(database: Path) -> None:
    refresh = read_rows(database, "SELECT loaded_at FROM refresh_info")[0]
    st.caption(f"Warehouse refreshed {refresh['loaded_at']:%Y-%m-%d %H:%M:%S} UTC")
    source = st.selectbox("Source", ("synthetic", "demo"))
    bounds = read_rows(
        database,
        """
        SELECT min(day) AS starts, max(day) AS ends FROM (
            SELECT day FROM mart_search_daily WHERE source = ?
            UNION ALL SELECT day FROM mart_product_daily WHERE source = ?
            UNION ALL SELECT day FROM mart_recommendation_daily WHERE source = ?
        )
    """,
        [source] * 3,
    )[0]
    if bounds["starts"] is None:
        st.info("No activity is loaded for this source.")
        return
    left, right = st.columns(2)
    start = left.date_input(
        "From (UTC)",
        bounds["starts"],
        min_value=bounds["starts"],
        max_value=bounds["ends"],
    )
    stop = right.date_input(
        "Through (UTC)",
        bounds["ends"],
        min_value=bounds["starts"],
        max_value=bounds["ends"],
    )
    if not isinstance(start, date) or not isinstance(stop, date) or start > stop:
        st.info("Choose an ordered UTC date range.")
        return
    strategies = read_rows(
        database,
        "SELECT DISTINCT strategy FROM mart_search_daily WHERE source = ? ORDER BY 1",
        [source],
    )
    strategy = st.selectbox(
        "Search strategy", ["All", *(row["strategy"] for row in strategies)]
    )
    params = [source, start, stop, strategy, strategy]
    rows = read_rows(
        database,
        """
        SELECT * FROM mart_search_daily WHERE source = ? AND day BETWEEN ? AND ?
        AND (? = 'All' OR strategy = ?) ORDER BY day, strategy
    """,
        params,
    )
    funnel = read_rows(
        database,
        """
        SELECT * FROM mart_search_funnel WHERE source = ? AND day BETWEEN ? AND ?
        AND (? = 'All' OR strategy = ?) ORDER BY day, strategy
    """,
        params,
    )
    if rows:
        totals = {
            column: sum(row[column] for row in rows)
            for column in (
                "queries",
                "zero_results",
                "engaged_queries",
                "cart_queries",
                "purchase_queries",
                "impressions",
                "clicked_impressions",
                "revenue_cents",
            )
        }
        metrics = st.columns(4)
        for slot, label, numerator, denominator in zip(
            metrics,
            ("Queries", "Zero-result rate", "Query CTR", "Search purchase rate"),
            ("queries", "zero_results", "engaged_queries", "purchase_queries"),
            (None, "queries", "queries", "queries"),
            strict=True,
        ):
            value = totals[numerator]
            slot.metric(
                label,
                str(value)
                if denominator is None
                else f"{value / totals[denominator]:.1%}",
            )
        st.bar_chart(
            [
                {"stage": label, "queries": totals[key]}
                for label, key in (
                    ("1 · Search", "queries"),
                    ("2 · Click", "engaged_queries"),
                    ("3 · Add to cart", "cart_queries"),
                    ("4 · Purchase", "purchase_queries"),
                )
            ],
            x="stage",
            y="queries",
        )
        st.caption(
            "Each query stage counts unique queries with the corresponding event."
        )
        st.dataframe(rows)
        with st.expander("Query and exclusive session denominators"):
            st.dataframe(funnel)
    else:
        st.info("No matching search activity for these filters.")
    st.subheader("Recommendation impressions")
    recommendations = read_rows(
        database,
        """
        SELECT * FROM mart_recommendation_daily WHERE source = ? AND day BETWEEN ? AND ? ORDER BY day, strategy
    """,
        params[:3],
    )
    if recommendations:
        st.dataframe(recommendations)
    else:
        st.info("No recommendation impressions for these dates.")
    st.subheader("Overall purchase activity")
    purchases = read_rows(
        database,
        """
        SELECT * FROM mart_product_daily WHERE source = ? AND day BETWEEN ? AND ? ORDER BY day
    """,
        params[:3],
    )
    if purchases:
        st.caption(
            "Includes purchases without a query ID. Search strategy filtering applies to the search tables."
        )
        st.dataframe(purchases)
    else:
        st.info("No purchase activity for these dates.")
