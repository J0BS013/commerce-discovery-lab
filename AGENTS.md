# Working in Commerce Discovery Lab

Read [SPEC.md](SPEC.md) in full and inspect existing code and tests before changing a milestone. Use English for public documentation, source code, database names, and the interface. Keep each change within the active milestone and verify its acceptance criteria before moving on.

## Invariants and regression checks

- Keep domain, data structures, and ranking algorithms in pure Python. Keep HTTP, SQL, and Streamlit at the boundaries.
- Use synthetic data with explicit seeds, stable IDs, UTC timestamps, integer cents, and reproducible snapshots. Keep generated data and local outputs in the ignored `data/` and `artifacts/` directories.
- Verify equivalent candidate sets when comparing naive and indexed retrieval. Check deterministic tie-breaking and cover empty inputs, Unicode, invalid IDs, and missing data as each component lands.
- Fit feature values and tune parameters against the appropriate temporal windows. Freeze settings before evaluating the held-out test set.
- Keep events idempotent and validate analytical grains, join cardinality, and metric denominators against small fixtures.
- Report only measured benchmark and business metrics. Label synthetic results and document the measurement protocol, provenance, and limitations.

## Development checks

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest -q
```

Version dependency changes in both `pyproject.toml` and `uv.lock`. Run the full suite along with the milestone's smoke test and report actual outcomes. Update the README and relevant decisions when commands or architecture change.

Create one local Git commit at the end of each milestone after its tests and quality checks pass.

## M0 acceptance

The README supports a clean local install. The package and console entry point work from the locked environment. Ruff, mypy, and pytest pass, including the installed CLI smoke test with the `tiny` command profile. The same checks are configured in GitHub Actions. All checks run without a service account or a paid dependency.
