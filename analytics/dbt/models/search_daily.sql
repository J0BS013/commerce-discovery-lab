WITH totals AS (
    SELECT dataset_version, source, day, strategy,
           count(*) AS queries,
           count(*) FILTER (WHERE result_count = 0) AS zero_results,
           count(*) FILTER (WHERE clicked) AS engaged_queries,
           count(*) FILTER (WHERE added) AS cart_queries,
           count(*) FILTER (WHERE purchased) AS purchase_queries,
           sum(impressions)::BIGINT AS impressions,
           sum(clicked_impressions)::BIGINT AS clicked_impressions,
           sum(revenue_cents)::BIGINT AS revenue_cents
    FROM {{ ref('search_queries') }}
    GROUP BY dataset_version, source, day, strategy
)
SELECT *,
       zero_results / nullif(queries, 0) AS zero_result_rate,
       engaged_queries / nullif(queries, 0) AS query_ctr,
       clicked_impressions / nullif(impressions, 0) AS impression_ctr,
       cart_queries / nullif(queries, 0) AS add_to_cart_rate,
       purchase_queries / nullif(queries, 0) AS conversion_rate,
       revenue_cents / 100.0 / nullif(queries, 0) AS revenue_per_search_usd
FROM totals
