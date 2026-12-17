# ADR 0001 — Pure Python core and local-first stack

**Status** Accepted for M0

The lab compares search and recommendation algorithms with reproducible synthetic inputs. Direct Python implementations make data-structure invariants, algorithmic costs, and baseline comparisons visible in code and tests. Python 3.11 is the minimum supported interpreter.

The domain and algorithm packages will use the standard library. The planned FastAPI and Pydantic boundary will validate and serialize HTTP contracts. Parquet and DuckDB will support local snapshots and analytics, and Streamlit will provide the demonstration interface. These dependencies will enter the lockfile when their respective components need them.

The development workflow uses uv and a versioned lockfile. M0 uses pytest, Ruff, and mypy and needs no runtime dependencies. Local data and artifacts will live under `data/` and `artifacts/`. The design trades distributed capacity for a reproducible development and evaluation loop on a single machine. Memory and concurrency limits will be documented alongside the relevant implementations.
