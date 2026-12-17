# ADR 0008 — Local Docker Compose demo

**Status** Accepted for local M6 use

**Hypothesis and baseline.** A local image built from the locked dependencies can reproduce the native Python tiny flow across a separate Linux environment.

**Decision.** The optional Compose stack starts a snapshot generator, FastAPI, and Streamlit. The API becomes ready before Streamlit starts, uses a single event writer, and reads the snapshot from a shared volume. Published host ports bind only to loopback. The process runs as a non-root user. Source and dependency manifests form the build context; data and demo logs live in named volumes. The runtime uses pinned base images and the default dependency group without dbt development tooling.

**Measurement.** A local cached-image run reached readiness and completed the parity checks in 11.57 seconds. The Linux stack returned the same tiny dataset fingerprint, first three product IDs, and scores for `wireless headphones` as the native Python demo. The dashboard health endpoint returned 200, and the containerized analytics refresh produced a DuckDB database.

**Verification.** Compose configuration validation, a cold named-volume startup, API readiness and query checks, dashboard health, and an analytics refresh exercised the local build. Image push and external hosting require a separate request.
