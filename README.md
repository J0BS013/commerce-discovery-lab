# Commerce Discovery Lab

[![CI](https://github.com/J0BS013/commerce-discovery-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/J0BS013/commerce-discovery-lab/actions/workflows/ci.yml)

Commerce Discovery Lab is a portfolio project about how data structures and ranking strategies affect product discovery. The planned lab uses synthetic e-commerce data to compare result relevance, runtime, and product metrics.

The MVP includes a local FastAPI service and Streamlit demo for discovery, offline ranking evaluation, computational benchmarks, and product analytics. Demo interactions are stored separately from the synthetic training snapshot.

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

Open [the demo](http://127.0.0.1:8501). In Search Playground, select an example above the search field or enter `wire` and press Enter to see completions. Enable **Compare lexical and hybrid**, run a search, and open a result with **View product**. Related products show their training-order count and indicate category fallback when used.

[Search Playground screenshot](docs/screenshots/search-playground.png) · [Product and recommendations screenshot](docs/screenshots/product-recommendations.png)

<details>
<summary>Catalog banner image provenance</summary>

The [illustrative catalog photograph](dashboard/static/catalog-still-life.png) was generated with the built-in ImageGen tool.

> Use case: product-mockup. Asset type: photographic accent in the right half of a search-lab hero. Wide 3:2 premium editorial still life for a fictional e-commerce catalog. Three different unbranded products: matte black wireless over-ear headphones in front-left, a muted lavender travel coffee tumbler in front-center, and a compact indigo ripstop hiking daypack behind them at right. Clean seamless midnight-indigo studio backdrop and floor, a subtle periwinkle directional highlight, restrained contrast and realistic shadows. Objects arranged tightly as a cohesive group with breathing room around the exterior, strongest visual interest at center-right, camera at product height, natural detailed textures. Dark edges suitable for blending into a dark website. No text, logos, people, or watermarks.

</details>

The dashboard reads the active snapshot from the API. [API readiness](http://127.0.0.1:8000/health) reports its dataset and index versions, and [OpenAPI docs](http://127.0.0.1:8000/docs) provide interactive requests. The demo appends exposures and actions to `artifacts/demo/events.jsonl`. See the [local API and event log decision](docs/decisions/0002-local-api-and-demo-events.md) for environment variables and log contracts.

## Reproduce evaluation and analytics

```sh
uv run --locked commerce-lab generate --profile tiny --seed 42
uv run --locked commerce-lab evaluate --profile tiny --split validation
uv run --locked commerce-lab evaluate --profile tiny --split test
uv run --locked commerce-lab benchmark --profile tiny
uv run --locked commerce-lab analytics-refresh --profile tiny
```

Use `--profile demo` on all commands for the 10,000-product snapshot. If the API is running, restart it with `COMMERCE_PROFILE=demo` to show those evaluation and product analytics artifacts. Use `--artifact-root` to change the CLI output directory and set `COMMERCE_ARTIFACT_ROOT` to that path when starting Streamlit. Rerun `analytics-refresh` after generating demo interactions. Use `--event-log` once per log to include events from custom API instances.

Artifacts are grouped by dataset version under `artifacts/runs/`. Evaluation runs contain a JSON report and Parquet judgments. Benchmark runs contain JSON timing, allocation, hardware, and equivalence results. The refresh materializes the DuckDB warehouse and its rejection table for that dataset version.

[Ranking Evaluation screenshot](docs/screenshots/ranking-evaluation.png) · [Performance Benchmarks screenshot](docs/screenshots/performance-benchmarks.png) · [Product Analytics screenshot](docs/screenshots/product-analytics.png)

### Local results

The held-out test contained 11 distinct query templates in both profiles, including one with no relevant products and two returning zero results. On the `tiny` test, lexical and hybrid each measured **0.900 NDCG@10**. Purchase popularity measured **0.790**. Each recommendation strategy found a held-out item in **1 of 7** eligible `tiny` sessions at K=10. On the `demo` test, neither strategy found a held-out item in its first 10 recommendations across **577** eligible sessions.

The table reports warm p95 latency on the local Windows host with Python 3.11.18 and 12 logical CPUs. Each demo series used 100 probes per repeat and two repeats. The compared outputs passed equivalence checks. Timings depend on the workload and host.

| Demo operation | Baseline p95 | Comparison p95 |
| --- | ---: | ---: |
| Retrieval | Naive 205.274 ms | Inverted index 2.089 ms |
| Top-K | Full sort 3.302 ms | Heap 6.263 ms |
| Autocomplete | Term scan 0.109 ms | Trie 0.014 ms |
| Repeated ranking | Cache off 9.520 ms | LRU 0.008 ms |

The heap used about 1 KiB of peak Python allocation in its untimed pass while the full sort used about 908 KiB. These measurements describe allocations during requests with prebuilt inputs. The synthetic catalog repeats a small set of product types, simulated exposures favor some items, and the test templates recur across time windows. See the [evaluation protocol](docs/evaluation_protocol.md) and [warehouse model](docs/analytics.md) for denominators and limitations.

## Optional M6 extensions

The local A/B simulator writes assignment, exposure, outcome, and analysis artifacts under the dataset's `experiment/` directory. The opt-in search evaluation writes paired baseline and experimental results to `search-extensions/`.

```sh
uv run --locked commerce-lab experiment --profile demo
uv run --locked commerce-lab evaluate-extensions --profile demo --split test
uv run --locked commerce-lab search "wireles hedfones" --profile tiny --strategy fuzzy_v1
uv run --locked commerce-lab search "wireless" --profile tiny --strategy personalized_v1 --synthetic-user-id u_0000000
```

The seed-42 `demo` A/B measured 12.07% conversion in control and 12.25% in treatment, a simulated difference of +0.17 percentage points with a 95% interval spanning zero. The typo slice improved from 0.500 to 0.812 NDCG@10 with fuzzy rewriting, while category affinity tied hybrid at 0.897 among cases with purchase history. The search report also shows unjudged results introduced by fuzzy rewrites. [Experiment protocol](docs/decisions/0003-simulated-experiment.md) · [Fuzzy decision](docs/decisions/0004-opt-in-fuzzy-search.md) · [Personalization decision](docs/decisions/0005-opt-in-category-affinity.md)

Set `COMMERCE_DIAGNOSTICS=1` before starting Uvicorn to enable the local `/v1/diagnostics` endpoint. Repeat the middleware comparison with `uv run --locked python scripts/benchmark_diagnostics.py`. [Diagnostics decision](docs/decisions/0006-local-request-diagnostics.md)

For dbt, first refresh a warehouse and set `COMMERCE_DBT_WAREHOUSE` to its absolute path. The optional dependency group attaches that warehouse read-only. For example, from PowerShell after refreshing the default `tiny` profile:

```powershell
$warehouse = uv run --locked commerce-lab analytics-refresh --profile tiny
$env:COMMERCE_DBT_WAREHOUSE = (Resolve-Path -LiteralPath $warehouse).Path
uv run --locked --group dbt dbt build --project-dir analytics/dbt --profiles-dir analytics/dbt
```

Use the actual path printed by `analytics-refresh` for other profiles or seeds. Set `COMMERCE_DBT_OUTPUT` to persist the dbt output in a separate database. [dbt decision](docs/decisions/0007-dbt-reconciliation.md)

To run the stack in local containers:

```sh
docker compose config --quiet
docker compose build api
docker compose up -d --no-build --wait
docker compose run --rm --no-deps lab commerce-lab analytics-refresh --profile tiny
docker compose down
```

Open [the local dashboard](http://127.0.0.1:8501). Change the host ports with `COMMERCE_API_PORT` and `COMMERCE_UI_PORT`. The containers preserve their local data and artifacts in named volumes. [Compose decision](docs/decisions/0008-local-compose.md)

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

The pytest suite generates fresh `tiny` snapshots for CLI and API smoke tests. It drives Streamlit through autocomplete, rank comparison, product navigation, linked clicks, and the analytical views. Tests check ranking formulas, benchmark equivalence, time cutoffs, and reconciliation of warehouse counts and revenue.

## Architecture

```mermaid
flowchart LR
    Generator["Synthetic data generator"] --> Snapshots["Local Parquet snapshots"]
    Snapshots --> Core["Pure Python discovery engine"]
    Core --> API["FastAPI"]
    API --> UI["Streamlit"]
    API --> Events["Local event log"]
    Events --> Analytics["DuckDB analytics"]
    Snapshots --> Analytics
    Snapshots --> Evaluation["Offline evaluation and benchmarks"]
    Core --> Evaluation
```

The package lives in `src/commerce_lab/` and the Streamlit entry point lives in `dashboard/`. Local snapshots under `data/` and outputs under `artifacts/` are Git-ignored. See the [specification](SPEC.md) and [stack decision](docs/decisions/0001-pure-python-core.md).
