CREATE TABLE dim_product AS SELECT * FROM stg_products;

CREATE TABLE dim_date AS
WITH days AS (
    SELECT requested_at::DATE AS day FROM stg_queries
    UNION ALL SELECT timestamp::DATE FROM stg_events
    UNION ALL SELECT shown_at::DATE FROM stg_recommendation_impressions
)
SELECT CAST(calendar AS DATE) AS day
FROM generate_series(
    (SELECT min(day) FROM days), (SELECT max(day) FROM days), INTERVAL 1 DAY
) t(calendar);

CREATE TABLE fct_interaction AS SELECT * FROM stg_events;

-- Explicit order/product grain prevents repeated purchase events from inflating value.
CREATE TABLE fct_purchase_line AS
SELECT * FROM fct_interaction WHERE event_type = 'purchase'
QUALIFY row_number() OVER (
    PARTITION BY source, order_id, product_id ORDER BY timestamp, event_id
) = 1;

CREATE TABLE fct_search_impression AS
WITH clicked AS (
    SELECT DISTINCT source, query_id, product_id
    FROM fct_interaction WHERE event_type = 'click' AND query_id IS NOT NULL
)
SELECT i.*, c.product_id IS NOT NULL AS clicked
FROM stg_impressions i LEFT JOIN clicked c USING (source, query_id, product_id);

CREATE TABLE fct_search_query AS
WITH exposure AS (
    SELECT source, query_id, count(*) AS impressions,
           count(*) FILTER (WHERE clicked) AS clicked_impressions
    FROM fct_search_impression GROUP BY source, query_id
), interactions AS (
    SELECT source, query_id, bool_or(event_type = 'add_to_cart') AS added
    FROM fct_interaction WHERE query_id IS NOT NULL GROUP BY source, query_id
), purchases AS (
    SELECT source, query_id, count(*) AS purchased_lines, sum(amount_cents) AS amount_cents
    FROM fct_purchase_line WHERE query_id IS NOT NULL GROUP BY source, query_id
)
SELECT q.*, q.requested_at::DATE AS day, coalesce(e.impressions, 0) AS impressions,
       coalesce(e.clicked_impressions, 0) AS clicked_impressions,
       coalesce(e.clicked_impressions, 0) > 0 AS clicked,
       coalesce(i.added, false) AS added, coalesce(p.purchased_lines, 0) > 0 AS purchased,
       coalesce(p.amount_cents, 0) AS revenue_cents
FROM stg_queries q
LEFT JOIN exposure e USING (source, query_id)
LEFT JOIN interactions i USING (source, query_id)
LEFT JOIN purchases p USING (source, query_id);

CREATE TABLE mart_search_daily AS
WITH daily AS (
    SELECT dataset_version, source, day, strategy,
       count(*) AS queries, count(*) FILTER (WHERE result_count = 0) AS zero_results,
       count(*) FILTER (WHERE clicked) AS engaged_queries,
       count(*) FILTER (WHERE added) AS cart_queries,
       count(*) FILTER (WHERE purchased) AS purchase_queries,
       sum(impressions)::BIGINT AS impressions, sum(clicked_impressions)::BIGINT AS clicked_impressions,
       sum(revenue_cents)::BIGINT AS revenue_cents,
       count(latency_ms) AS measured_queries,
       quantile_cont(latency_ms, 0.50) AS p50_ms, quantile_cont(latency_ms, 0.95) AS p95_ms,
       quantile_cont(latency_ms, 0.99) AS p99_ms
    FROM fct_search_query GROUP BY dataset_version, source, day, strategy
)
SELECT *,
       zero_results / nullif(queries, 0) AS zero_result_rate,
       engaged_queries / nullif(queries, 0) AS query_ctr,
       clicked_impressions / nullif(impressions, 0) AS impression_ctr,
       cart_queries / nullif(queries, 0) AS add_to_cart_rate,
       purchase_queries / nullif(queries, 0) AS conversion_rate,
       revenue_cents / 100.0 / nullif(queries, 0) AS revenue_per_search_usd
FROM daily;

-- A session with multiple strategies has no exclusive session-level attribution.
CREATE TABLE mart_search_funnel AS
WITH exclusive_sessions AS (
    SELECT source, session_id FROM fct_search_query WHERE session_id IS NOT NULL
    GROUP BY source, session_id HAVING count(DISTINCT strategy) = 1
), session_days AS (
    SELECT q.source, q.day, q.strategy, q.session_id, bool_or(q.clicked) AS clicked,
           bool_or(q.added) AS added, bool_or(q.purchased) AS purchased
    FROM fct_search_query q JOIN exclusive_sessions e USING (source, session_id)
    GROUP BY q.source, q.day, q.strategy, q.session_id
), counts AS (
    SELECT source, day, strategy, count(*) AS sessions, count(*) FILTER (WHERE clicked) AS engaged_sessions,
           count(*) FILTER (WHERE added) AS cart_sessions, count(*) FILTER (WHERE purchased) AS purchase_sessions
    FROM session_days GROUP BY source, day, strategy
)
SELECT d.dataset_version, d.source, d.day, d.strategy, d.queries, d.engaged_queries, d.cart_queries,
       d.purchase_queries, coalesce(c.sessions, 0) AS sessions,
       coalesce(c.engaged_sessions, 0) AS engaged_sessions, coalesce(c.cart_sessions, 0) AS cart_sessions,
       coalesce(c.purchase_sessions, 0) AS purchase_sessions,
       c.purchase_sessions / nullif(c.sessions, 0) AS session_conversion_rate
FROM mart_search_daily d LEFT JOIN counts c USING (source, day, strategy);

CREATE TABLE mart_recommendation_daily AS
WITH clicked AS (
    SELECT DISTINCT source, recommendation_id, product_id
    FROM fct_interaction WHERE event_type = 'recommendation_click'
)
SELECT i.dataset_version, i.source, i.shown_at::DATE AS day, i.strategy, count(*) AS impressions,
       count(c.product_id) AS clicked_impressions,
       clicked_impressions / nullif(impressions, 0) AS recommendation_ctr
FROM stg_recommendation_impressions i LEFT JOIN clicked c USING (source, recommendation_id, product_id)
GROUP BY i.dataset_version, i.source, day, i.strategy;

CREATE TABLE mart_product_daily AS
SELECT dataset_version, source, timestamp::DATE AS day, count(*) AS purchase_lines,
       count(DISTINCT order_id) AS orders, sum(amount_cents)::BIGINT AS revenue_cents,
       coalesce(sum(amount_cents) FILTER (WHERE query_id IS NULL), 0)::BIGINT AS unattributed_revenue_cents
FROM fct_purchase_line GROUP BY dataset_version, source, day;

CREATE TABLE mart_offline_quality AS SELECT * FROM evaluation_runs;
CREATE TABLE mart_benchmark AS SELECT * FROM benchmark_runs;
