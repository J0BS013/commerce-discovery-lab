# Commerce Discovery Lab

Commerce Discovery Lab is a portfolio project about how data structures and ranking strategies affect product discovery. The planned lab uses synthetic e-commerce data to compare result relevance, runtime, and product metrics.

Milestone M1 provides reproducible synthetic datasets and two ways to retrieve matching products. Both a catalog scan and an inverted index match any query token, apply the same filters, and return product IDs in ascending order.

## Local setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, run the following commands. uv creates `.venv` and can provision Python 3.11 as selected by `.python-version`.

```sh
uv sync --locked
uv run --locked commerce-lab --help
```

## Generate and inspect a snapshot

```sh
uv run --locked commerce-lab generate --profile tiny --seed 42
uv run --locked commerce-lab build-index --profile tiny --seed 42
```

The commands share a data root, profile, and seed. The default root is `data/` relative to the working directory. These commands write and then verify `data/tiny/seed-42-s1-g1/`. The index is built in memory for the current process. Use `--data-root` on both commands to select a different directory.

| Profile | Products | Synthetic users | Events |
| --- | ---: | ---: | ---: |
| `tiny` | 100 | 30 | 1,000 |
| `demo` | 10,000 | 5,000 | 150,000 |
| `stress` | 100,000 | 20,000 | 1,000,000 |

To run the two retrieval strategies in Python, open `uv run --locked python` from the repository root.

```python
from pathlib import Path

from commerce_lab.data.repository import read_products
from commerce_lab.engine.filters import SearchFilters
from commerce_lab.engine.search import SearchEngine

engine = SearchEngine(read_products(Path("data/tiny/seed-42-s1-g1")))
filters = SearchFilters(categories=frozenset({"electronics"}), in_stock=True)
naive = engine.search("wireless headphones", filters, strategy="naive")
indexed = engine.search("wireless headphones", filters, strategy="indexed")
assert naive == indexed
print(indexed.product_ids)
```

See the [data dictionary](docs/data_dictionary.md) for the snapshot contents and simulation assumptions, and [algorithms](docs/algorithms.md) for tokenization, filter semantics, and complexity.

Run all development checks with the same commands as CI.

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest -q
```

The pytest smoke test runs the installed CLI from outside the repository. It generates a `tiny` snapshot, verifies the snapshot, and builds its index. The integration suite also checks byte-for-byte reproducibility, relational integrity, and equivalence between retrieval strategies.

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
