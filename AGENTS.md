# Working in Commerce Discovery Lab

Read [SPEC.md](SPEC.md) in full and inspect existing code and tests before changing a milestone. Use English for public documentation, source code, database names, and the interface. Keep each change within the active milestone and verify its acceptance criteria before moving on.

## Invariants and regression checks

- Keep domain, data structures, and ranking algorithms in pure Python. Keep HTTP, SQL, and Streamlit at the boundaries.
- Use synthetic data with explicit seeds, stable IDs, UTC timestamps, integer cents, and reproducible snapshots. Keep generated data and local outputs in the ignored `data/` and `artifacts/` directories.
- Verify equivalent candidate sets when comparing naive and indexed retrieval. Check deterministic tie-breaking and cover empty inputs, Unicode, invalid IDs, and missing data as each component lands.
- Fit feature values and tune parameters against the appropriate temporal windows. Freeze settings before evaluating the held-out test set.
- Keep events idempotent and validate analytical grains, join cardinality, and metric denominators against small fixtures.
- Report only measured benchmark and business metrics. Label synthetic results and document the measurement protocol, provenance, and limitations.

## Development checks

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest -q
```

Version dependency changes in both `pyproject.toml` and `uv.lock`. Run the full suite along with the milestone's smoke test and report actual outcomes. Update the README and relevant decisions when commands or architecture change.

Create one local Git commit at the end of each milestone after its tests and quality checks pass.

## M0 acceptance

The README supports a clean local install. The package and console entry point work from the locked environment. Ruff, mypy, and pytest are configured in GitHub Actions and run without a service account or a paid dependency.

## M1 acceptance

The installed CLI generates a `tiny` snapshot and builds an index from its verified files. The same seed and locked environment reproduce the snapshot. Tests cover foreign keys, event order, temporal boundaries, stock and price filters, Unicode and empty queries, unique IDs, and equality between naive and indexed retrieval.

## M2 acceptance

The installed CLI ranks products and suggests terms from a verified `tiny` snapshot. BM25 scores match a hand-calculated fixture and remain finite. The bounded heap matches full sorting, including ties and limits of zero or above the input size. Autocomplete uses catalog terms and only training queries. Cache tests cover recency, eviction, index replacement, and requests that overlap a replacement.

## M3 acceptance

The installed CLI returns graph recommendations and a category popularity baseline from a verified `tiny` snapshot. Tests cover symmetric edges, deduplicated purchase lines, the basket cap, stock filtering, fallback and cold start, unknown anchors, and exclusion of purchases at or after the validation cutoff. Orders crossing the cutoff are excluded from both popularity and graph weights.

## M4 acceptance

The loopback API and Streamlit demo use the same verified snapshot. Users can complete a query, compare lexical and hybrid results, open a product, and follow a recommendation. API and dashboard smoke tests cover typed contracts, startup readiness, unique query IDs, linked clicks, and durable event idempotence. Keep canonical exposures and demo events in their dedicated JSONL log. Preserve the training snapshot and omit query text from the demo log.

## M5 acceptance

The `evaluate`, `benchmark`, and `analytics-refresh` commands produce dataset-scoped artifacts consumed by the analytical views. Tests verify manual relevance calculations, temporal exclusions, benchmark equivalence, event deduplication, UTC dimensions, and reconciliation of query, impression, and purchase counts. Keep synthetic activity, demo activity, and offline scores separate. Report benchmark timings and evaluation results from saved runs.

## M6 acceptance

Keep the extensions opt-in and retain the M5 baselines. Each extension records its hypothesis, baseline, measurement and verification in an ADR. Keep simulated experiment assignments and outcomes separate from demo activity. Run the complete Python suite with `uv run --locked --group dbt pytest -q` to include dbt reconciliation. Validate the Compose stack on loopback using an isolated project for tests. Public deployment requires a separate user request.
