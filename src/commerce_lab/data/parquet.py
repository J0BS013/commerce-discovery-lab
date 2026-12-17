"""Typed Parquet schemas for synthetic source tables."""

import pyarrow as pa

TEXT = pa.string()
INT = pa.int64()
BOOL = pa.bool_()
REAL = pa.float64()
UTC_TIME = pa.timestamp("us", tz="UTC")

SCHEMAS = {
    "products": pa.schema(
        [
            ("product_id", TEXT),
            ("title", TEXT),
            ("description", TEXT),
            ("brand", TEXT),
            ("category", TEXT),
            ("attributes_json", TEXT),
            ("price_cents", INT),
            ("in_stock", BOOL),
            ("created_at", UTC_TIME),
        ]
    ),
    "users": pa.schema(
        [("user_id", TEXT), ("segment", TEXT), ("created_at", UTC_TIME)]
    ),
    "sessions": pa.schema(
        [
            ("session_id", TEXT),
            ("user_id", TEXT),
            ("started_at", UTC_TIME),
            ("ended_at", UTC_TIME),
        ]
    ),
    "queries": pa.schema(
        [
            ("query_id", TEXT),
            ("session_id", TEXT),
            ("query_text", TEXT),
            ("normalized_query", TEXT),
            ("requested_at", UTC_TIME),
            ("strategy", TEXT),
            ("filters_json", TEXT),
            ("index_version", TEXT),
            ("latency_ms", REAL),
            ("result_count", INT),
        ]
    ),
    "impressions": pa.schema(
        [
            ("query_id", TEXT),
            ("product_id", TEXT),
            ("rank", INT),
            ("score", REAL),
            ("shown_at", UTC_TIME),
        ]
    ),
    "events": pa.schema(
        [
            ("event_id", TEXT),
            ("timestamp", UTC_TIME),
            ("event_type", TEXT),
            ("session_id", TEXT),
            ("user_id", TEXT),
            ("query_id", TEXT),
            ("product_id", TEXT),
            ("source", TEXT),
            ("order_id", TEXT),
            ("amount_cents", INT),
        ]
    ),
}
