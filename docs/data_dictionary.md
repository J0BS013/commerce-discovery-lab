# Synthetic snapshot data dictionary

All timestamps are UTC. USD amounts are integer cents. The supplied seed drives the catalog and all synthetic activity. The manifest records the generator and schema versions, seed and profile, UTC observation window and split cutoffs, and the row count and SHA-256 of each Parquet file. Its dataset version is a hash of that metadata. Byte-level reproducibility is verified within the same locked environment.

| Table | Grain and relationships |
| --- | --- |
| `products` | One row per `product_id`. Includes a fictional brand, category, title, description, JSON attributes, price, stock flag, and creation time. |
| `users` | One row per synthetic `user_id` with a segment and creation time. |
| `sessions` | One row per `session_id`. References a synthetic user when available and records inclusive start and end timestamps. |
| `queries` | One query per generated session, keyed by `query_id`. Holds original and normalized text, filters, index version, and displayed result count. Latency is null because the simulation does not time individual queries. |
| `impressions` | One displayed product per `query_id` and 1-based rank. Each displayed product appears at most once per query. Score is null because these rows describe simulated exposures. |
| `events` | One row per `event_id`. Each generated session starts with search and may produce click, add-to-cart, and purchase events in order. Product interactions reference an impression for that query. Each purchase row carries the product's line amount and an order ID shared by all rows in the same order. All other events leave both fields null. |

The observation window runs from 2025-01-01 inclusive to 2025-02-01 exclusive. Time cutoffs divide it 60/20/20 for training, validation, and test. A generated session stays within one split. Product and user creation precede the window.

The generator uses controlled English vocabularies and a small fixed set of query templates, including ambiguous queries, typos, and queries with no matches. It samples up to five distinct in-stock lexical candidates per query. The first click targets the displayed product with the lowest ID. Generator v2 sometimes adds a second displayed item to a completed purchase when there are enough event slots before the next split. Both products are clicked and added to the cart before either is purchased. Generator v1 snapshots have single-item orders and can still supply the category popularity baseline. The event schema is the same in both versions.

These exposure and purchase choices deliberately skew synthetic popularity toward lower IDs and products displayed together in the same query. Treat the resulting counts as synthetic activity, with no inference about real customer behavior.
