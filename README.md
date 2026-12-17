# Commerce Discovery Lab

Commerce Discovery Lab is a portfolio project about how data structures and ranking strategies affect product discovery. The planned lab uses synthetic e-commerce data to compare result relevance, runtime, and product metrics.

Milestone M0 provides the installable package, CLI scaffold, and development checks. The CLI advertises the planned commands and reports that their operations are unavailable. Dataset generation starts in M1.

## Local setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, run the following commands. uv creates `.venv` and can provision Python 3.11 as selected by `.python-version`.

```sh
uv sync --locked
uv run --locked commerce-lab --help
uv run --locked commerce-lab generate --help
```

Run all development checks with the same commands as CI.

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest -q
```

The pytest smoke test runs the installed CLI from outside the repository. It checks that the CLI recognizes the `tiny` profile and exits with an explicit error when asked to generate data in M0.

## Planned architecture

```mermaid
flowchart LR
    Generator["Synthetic data generator"] --> Snapshots["Local Parquet snapshots"]
    Snapshots --> Core["Pure Python discovery engine"]
    Core --> API["FastAPI"]
    API --> UI["Streamlit"]
    API --> Events["Local event log"]
    Events --> Analytics["DuckDB analytics"]
    Snapshots --> Evaluation["Offline evaluation and benchmarks"]
    Core --> Evaluation
```

The package lives in `src/commerce_lab/`, with tests in `tests/`. The future workflows will store snapshots under `data/` and evaluation outputs under `artifacts/`. Both paths are Git-ignored. See the [specification](SPEC.md) and [stack decision](docs/decisions/0001-pure-python-core.md).
