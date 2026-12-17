# Commerce Discovery Lab

Commerce Discovery Lab is a portfolio project about how data structures and ranking strategies affect product discovery. The planned lab uses synthetic e-commerce data to compare result relevance, runtime, and product metrics.

Milestone M3 adds item recommendations from a cooccurrence graph and a category popularity baseline. The lab also supports reproducible synthetic datasets, lexical BM25 ranking, and trie-based autocomplete.

## Local setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, run the following commands. uv creates `.venv` and can provision Python 3.11 as selected by `.python-version`.

```sh
uv sync --locked
uv run --locked commerce-lab --help
```

## Generate and search a snapshot

```sh
uv run --locked commerce-lab generate --profile tiny --seed 42
uv run --locked commerce-lab build-index --profile tiny --seed 42
uv run --locked commerce-lab search "wireless headphones" --profile tiny --in-stock --limit 5
uv run --locked commerce-lab autocomplete "wire" --profile tiny --limit 5
```

The commands share a data root, profile, and seed. The default root is `data/` relative to the working directory. The example writes and then verifies `data/tiny/seed-42-s1-g2/`. Each CLI invocation builds its indexes in memory. Use `--data-root` on each command to select a different directory. If only a generator-v1 snapshot exists, read commands can still use it. Generate a v2 snapshot to get multi-item purchases for the graph.

Search returns scored product IDs in JSON, with the index version, strategy, and eligible candidate count. Autocomplete returns normalized terms and their frequencies. For repeated in-process requests, construct a `SearchService` from `load_search_index(directory, profile, seed)` and reuse it to benefit from its bounded cache.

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

engine = SearchEngine(read_products(Path("data/tiny/seed-42-s1-g2")))
filters = SearchFilters(categories=frozenset({"electronics"}), in_stock=True)
naive = engine.search("wireless headphones", filters, strategy="naive")
indexed = engine.search("wireless headphones", filters, strategy="indexed")
assert naive == indexed
print(indexed.product_ids)
```

## Recommend related products

```sh
uv run --locked commerce-lab recommend p_0000019 --profile tiny --limit 5
uv run --locked commerce-lab recommend p_0000019 --profile tiny --limit 5 --strategy category_popularity_v1
```

The default strategy puts in-stock graph neighbors first and fills remaining slots with in-stock products from the anchor's category. Graph scores count shared training orders. Category scores count training orders that contain the candidate. The response labels each item's rationale and strategy. A valid product with no graph history receives category fallback. An unknown product ID returns a CLI error.

See the [data dictionary](docs/data_dictionary.md) for the snapshot contents and simulation assumptions, and [algorithms](docs/algorithms.md) for scoring and complexity.

Run all development checks with the same commands as CI.

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest -q
```

The pytest smoke test runs the installed CLI from outside the repository. It generates a `tiny` snapshot, builds the search indexes, retrieves ranked results, completes a prefix, and retrieves related products. The suite also checks that recommendation training excludes orders outside the training window.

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
