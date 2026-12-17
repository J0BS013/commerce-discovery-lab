# DuckDB warehouse

`analytics-refresh` rebuilds a dataset-scoped warehouse from verified Parquet, completed offline runs, and a bounded prefix of each supplied demo log. It validates demo exposure, session, product, timestamp, and event links. Identical event-ID retries collapse. Conflicting IDs and malformed or rejected lines are recorded with log filename, line number, and reason in `load_rejections`. Events from a different dataset version stay outside the selected warehouse.

A refresh lock allows one builder per destination. DuckDB writes to a new file, validates grains and reconciles served impressions, then closes the file before replacing the published database. Dashboard reads use read-only connections. If a live reader prevents replacement, the previous warehouse remains available and the refresh can be retried. Demo JSONL files are never modified by the builder.

## Grains and joins

Each warehouse holds one dataset version. Rows with activity carry a source of `synthetic` or `demo`. Catalog IDs identify synthetic products for both sources.

| Model | Grain and join rules |
| --- | --- |
| `stg_products`, `dim_product` | One row per product ID within the dataset. Activity to product is many-to-one. |
| `dim_date` | One row per UTC calendar day across loaded activity. |
| `stg_sessions` | One row per source and session ID. Demo bounds come from requests and actions with a session ID. |
| `stg_queries`, `fct_search_query` | One row per source and query ID. Only synthetic queries carry stored text. Query facts join to exposures and outcomes preaggregated on the same key. |
| `stg_impressions`, `fct_search_impression` | One row per source, query ID, and rank. Products are unique within a query. Many impressions join to one query. Click flags use distinct exposed query/product pairs. |
| `stg_events`, `fct_interaction` | One valid row per source and event ID. Attributed search events use the explicit query ID. |
| `fct_purchase_line` | One row per source, order ID, and product ID. The first valid event by UTC time and ID represents that line. The current schema has no quantity or separate line identifier. |
| `mart_search_daily`, `mart_search_funnel` | One row per source, UTC day, search strategy, and dataset version. The funnel includes query counts and mutually exclusive session counts. A session associated with multiple strategies contributes to the query counts but is excluded from strategy-level session counts. |
| `stg_recommendation_impressions`, `mart_recommendation_daily` | One row per exposure ID and rank in staging, aggregated by source, UTC day, and recommendation strategy. Clicks are deduplicated by exposure and product. |
| `mart_product_daily` | One row per source and UTC purchase day. Includes purchases without search attribution. |
| `evaluation_runs`, `mart_offline_quality` | One row per run, task, strategy, split, and K. Task separates search from recommendation quality. |
| `benchmark_runs`, `mart_benchmark` | One row per run, operation, size, strategy, and phase. |

## Metric denominators

Search engagement, add-to-cart, conversion, and zero-result rates use the count of valid queries. Impression CTR uses the count of canonically served search impressions. Recommendation CTR uses canonically served recommendation impressions. Audit impression events do not increase either denominator. The session conversion denominator counts sessions with a single strategy on the specified UTC day. Query stage counts describe individual outcomes tied to the same query.

Revenue per search sums attributable purchase lines in integer cents, divides by valid queries, and converts to USD. Unattributed purchase lines remain in overall product activity. Query conversion counts each query once regardless of items purchased. A zero denominator yields SQL NULL. Latency percentiles use measured search latencies only. Synthetic data has no request timing.

The dashboard keeps sources separate and shows the warehouse refresh timestamp. Search filters select UTC days and strategy. Overall purchase activity and recommendation CTR have separate denominators. All revenue, conversion, and interaction metrics are simulation or local demo observations.
