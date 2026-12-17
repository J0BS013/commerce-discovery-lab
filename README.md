# Commerce Discovery Lab

Commerce Discovery Lab is a portfolio project about how data structures and ranking strategies affect product discovery. The planned lab uses synthetic e-commerce data to compare result relevance, runtime, and product metrics.

Milestone M4 exposes the discovery engine through a local FastAPI service and a Streamlit demo. The demo supports autocomplete, lexical and hybrid ranking comparisons, and product recommendations. It records demo interactions separately from the training snapshot.

## Local setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). From the repository root, run the following commands. uv creates `.venv` and can provision Python 3.11 as selected by `.python-version`.

```sh
uv sync --locked
uv run --locked commerce-lab --help
```

## Run the local demo

Generate the synthetic snapshot and start the API from the repository root.

```sh
uv run --locked commerce-lab generate --profile tiny --seed 42
uv run --locked uvicorn commerce_lab.api.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

Start the demo in a second terminal from the same directory.

```sh
uv run --locked streamlit run dashboard/app.py --server.address 127.0.0.1
```

Open [the demo](http://127.0.0.1:8501). In Search Playground, enter `wire` and press Enter to see completions. Enable **Compare lexical and hybrid**, choose a completion, and open a result with **View product**. Related products show their training-order count and indicate category fallback when used.

[Search Playground screenshot](docs/screenshots/search-playground.png) · [Product and recommendations screenshot](docs/screenshots/product-recommendations.png)

The dashboard reads the active snapshot from the API. [API readiness](http://127.0.0.1:8000/health) reports its dataset and index versions, and [OpenAPI docs](http://127.0.0.1:8000/docs) provide interactive requests. The demo appends exposures and actions to `artifacts/demo/events.jsonl`. See the [local API and event log decision](docs/decisions/0002-local-api-and-demo-events.md) for environment variables and log contracts.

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

The pytest suite generates a fresh `tiny` snapshot for CLI and API smoke tests. It also drives the Streamlit widgets through autocomplete, rank comparison, product navigation, and linked clicks. API tests check typed validation, readiness, exposure attribution, and idempotence across concurrent requests and restarts.

## Architecture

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

The package lives in `src/commerce_lab/` and the Streamlit entry point lives in `dashboard/`. Local snapshots under `data/` and logs under `artifacts/` are Git-ignored. The offline evaluation, benchmarks, and analytics in the diagram belong to later milestones. See the [specification](SPEC.md) and [stack decision](docs/decisions/0001-pure-python-core.md).
