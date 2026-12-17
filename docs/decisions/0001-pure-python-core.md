# ADR 0001 — Pure Python core and local-first stack

**Status** Accepted for M0

The lab compares search and recommendation algorithms with reproducible synthetic inputs. Direct Python implementations make data-structure invariants, algorithmic costs, and baseline comparisons visible in code and tests. Python 3.11 is the minimum supported interpreter.

The domain and algorithm packages will use the standard library. The planned FastAPI and Pydantic boundary will validate and serialize HTTP contracts. Parquet and DuckDB will support local snapshots and analytics, and Streamlit will provide the demonstration interface. These dependencies will enter the lockfile when their respective components need them.

The development workflow uses uv and a versioned lockfile, with pytest, Ruff, and mypy as development dependencies. M1 uses PyArrow to read and write Parquet in the data layer. Windows installs the IANA time zone database through `tzdata` for UTC timestamp conversion. Retrieval operates on immutable Python product records, independently of Parquet. Local data and artifacts live under `data/` and `artifacts/`. The design trades distributed capacity for a reproducible development and evaluation loop on a single machine.
