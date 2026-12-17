WITH baseline AS (
    SELECT dataset_version, source, day, strategy, queries, zero_results, engaged_queries,
           cart_queries, purchase_queries, impressions, clicked_impressions, revenue_cents,
           zero_result_rate, query_ctr, impression_ctr, add_to_cart_rate, conversion_rate,
           revenue_per_search_usd
    FROM {{ source('local_m5', 'mart_search_daily') }}
), replacement AS (
    SELECT * FROM {{ ref('search_daily') }}
)
SELECT * FROM (SELECT * FROM baseline EXCEPT ALL SELECT * FROM replacement)
UNION ALL
SELECT * FROM (SELECT * FROM replacement EXCEPT ALL SELECT * FROM baseline)
