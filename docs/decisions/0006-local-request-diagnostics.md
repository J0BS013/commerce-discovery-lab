# ADR 0006 — Local request diagnostics

**Status** Accepted for local M6 use

**Hypothesis and baseline.** Request counters and recent latency percentiles can help diagnose the local API. The comparison is the same API without diagnostics middleware.

**Decision.** `COMMERCE_DIAGNOSTICS=1` enables `GET /v1/diagnostics`. The collector labels requests by method, route template, and status family. It retains cumulative counts and a rolling window of up to 256 samples per label. The endpoint omits its own requests, raw paths, query parameters, and user identifiers. Counts and samples are process-local and reset when the API restarts.

**Measurement.** The in-process ASGI benchmark alternated 120 health and autocomplete requests per variant and checked equivalent payloads. One local run measured p95 of 2.82 ms with diagnostics disabled and 3.46 ms with diagnostics enabled. These measurements include test-client overhead and describe the local run.

**Verification.** Tests verify opt-in behavior, status and route labels, raw-input omission, and the sample cap. The benchmark reconciles the observed request count.
