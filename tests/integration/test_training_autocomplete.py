from datetime import timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from commerce_lab.data.profiles import TEST_START, VALIDATION_START
from commerce_lab.data.repository import read_training_queries
from commerce_lab.domain.tokenizer import Tokenizer
from commerce_lab.engine.autocomplete import Autocomplete, Suggestion


def test_autocomplete_history_uses_only_queries_before_validation(
    tmp_path: Path,
) -> None:
    times = [
        VALIDATION_START - timedelta(microseconds=2),
        VALIDATION_START - timedelta(microseconds=1),
        VALIDATION_START,
        TEST_START,
    ]
    schema = pa.schema(
        [("query_text", pa.string()), ("requested_at", pa.timestamp("us", tz="UTC"))]
    )
    rows = [
        {"query_text": text, "requested_at": timestamp}
        for text, timestamp in zip(
            ["model train", "Model Train", "model validation", "model test"],
            times,
            strict=True,
        )
    ]
    pq.write_table(
        pa.Table.from_pylist(rows, schema=schema), tmp_path / "queries.parquet"
    )
    autocomplete = Autocomplete(
        [("model", 1)], read_training_queries(tmp_path), Tokenizer().normalize
    )
    assert autocomplete.suggest("model") == (
        Suggestion("model train", 2),
        Suggestion("model", 1),
    )
