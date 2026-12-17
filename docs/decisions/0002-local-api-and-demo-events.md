# ADR 0002 — Local API and demo event log

**Status** Accepted for M4

FastAPI loads one verified snapshot when the process starts. The search and recommendation services share its product records and train exclusively on its historical slice. Streamlit uses HTTP for every discovery operation and displays the profile, dataset version, and load timestamp returned by the API. The demo is served on loopback without user accounts.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `COMMERCE_PROFILE` | `tiny` | Active synthetic profile |
| `COMMERCE_SEED` | `42` | Active snapshot seed |
| `COMMERCE_DATA_ROOT` | `data` | Snapshot root |
| `COMMERCE_EVENT_LOG` | `artifacts/demo/events.jsonl` | One JSONL log per API instance |
| `COMMERCE_MAX_PRODUCTS` | `100000` | Startup limit for catalog rows |
| `COMMERCE_MAX_SNAPSHOT_BYTES` | `268435456` | Startup limit for total Parquet file bytes |
| `COMMERCE_API_URL` | `http://127.0.0.1:8000` | Dashboard's API origin |

Snapshot limits bound input size. Decoded catalogs, indexes, and graph structures use additional memory. An unavailable, oversized, or invalid snapshot yields HTTP 503. A process restart loads a different snapshot or retries startup after a failure. Search latency measures filtering, ranking, and response assembly in the API process before log writes.

## Demo instrumentation

Every successful search returns a unique query ID. Its exposure record contains the dataset and index versions, session ID when supplied, strategy, applied filters, latency, counts, and a canonical list of products served with ranks and scores. Recommendation responses similarly have a recommendation exposure ID. These lists record the responses served by the API. The dashboard reports clicks when a user follows a product link. In compare mode, lexical and hybrid each receive their own query ID and link their clicks to the corresponding exposure.

Event requests use synthetic identifiers and timezone-aware timestamps. A click references a previously served exposure and product. The API checks the dataset, session when present, and timestamp. Purchase requests carry an order ID and an integer amount in cents. A newly committed event returns HTTP 201. The same event ID and canonical payload return HTTP 200 after retry or restart. A different payload with the same ID returns HTTP 409. The log records rejection categories and timestamps without retaining malformed request bodies.

The JSONL writer holds an exclusive file lock during the process lifetime. It serializes appends and synchronizes each complete record before acknowledging it. A restart rebuilds the in-memory exposure and event-ID indexes from the log. The log grows with demo use, as do these indexes. A partial line fails readiness to preserve the log for inspection. Run one worker per log path. Keep Uvicorn access logging disabled via the documented command so query parameters stay out of server access logs.

The demo log uses source `demo` and is separate from the generated `synthetic` Parquet tables. Raw search text and normalized query text are used for retrieval and omitted from the log. Search and recommendation exposure records are the source for served impressions. Any impression events submitted separately are audit records. The M5 [warehouse refresh](../analytics.md) validates and loads these records in a separate process.
