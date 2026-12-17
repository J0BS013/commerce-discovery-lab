# ADR 0007 — Optional dbt contracts for search analytics

**Status** Accepted for local M6 use

**Hypothesis and baseline.** dbt can add executable grain and relationship contracts while reproducing the M5 search mart. The existing DuckDB warehouse and SQL mart are the baseline.

**Decision.** The opt-in project attaches the M5 warehouse read-only and builds query, impression, and daily views separately. It tests non-null and unique keys, the accepted source values, relationships from impressions to queries and products, and full-row parity with the supported M5 daily metrics. The normal CLI and dashboard continue to use the M5 database.

**Measurement.** The local `tiny` build created three views and passed thirteen data tests, including the bidirectional reconciliation with zero differing rows. This validates the covered model grains and metrics on the measured snapshot.

**Verification.** The integration test runs `dbt build` on a fresh generated warehouse when the optional `dbt` group is installed.
