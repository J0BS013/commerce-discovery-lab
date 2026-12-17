SELECT source || ':' || query_id AS query_key, *
FROM {{ source('local_m5', 'fct_search_query') }}
