SELECT source || ':' || query_id AS query_key,
       source || ':' || query_id || ':' || rank AS impression_key, *
FROM {{ source('local_m5', 'fct_search_impression') }}
