import gzip
import json
from pathlib import Path

import pytest

from custom_components.fermentation_timelapse import (
    _iter_all_log_lines,
    _iter_jsonl_reverse,
    _log_matches,
)


def test_log_filters_apply_all_dimensions_and_normalize_timezones():
    row = {
        "timestamp": "2026-11-25T09:00:00+01:00",
        "level": "ERROR",
        "session_id": "s-1",
        "operation_id": "capture-3",
        "component": "capture",
        "result": "error",
        "message": "Camera image unavailable",
    }
    assert _log_matches(
        row,
        {
            "level": "error",
            "session_id": "s-1",
            "operation_id": "capture-3",
            "component": "capture",
            "query": "IMAGE UNAVAILABLE",
            "start": "2026-11-25T07:59:59Z",
            "end": "2026-11-25T08:00:01Z",
        },
    )
    assert not _log_matches(row, {"session_id": "other"})
    assert not _log_matches(row, {"level": "INFO"})
    assert _log_matches(row, {"result": "error"})
    assert not _log_matches(row, {"result": "success"})
    assert not _log_matches(row, {"start": "2026-11-25T08:00:01Z"})
    with pytest.raises(ValueError, match="ISO-8601"):
        _log_matches(row, {"start": "not-a-date"})


def test_reverse_jsonl_iteration_handles_chunk_boundaries(tmp_path: Path):
    path = tmp_path / "integration.jsonl"
    path.write_text("".join(json.dumps({"index": i}) + "\n" for i in range(25)))
    rows = [json.loads(line) for line in _iter_jsonl_reverse(path, chunk_size=13)]
    assert [row["index"] for row in rows] == list(reversed(range(25)))


def test_reverse_jsonl_iteration_handles_final_line_without_newline(tmp_path: Path):
    path = tmp_path / "integration.jsonl"
    path.write_text('{"index":0}\n{"index":1}')
    assert [json.loads(line)["index"] for line in _iter_jsonl_reverse(path, chunk_size=5)] == [1, 0]


def test_log_iteration_includes_compressed_rotations_in_both_orders(tmp_path: Path):
    path = tmp_path / "integration.jsonl"
    for index in (1, 2):
        with gzip.open(tmp_path / f"integration.jsonl.{3-index}.gz", "wt") as stream:
            stream.write(json.dumps({"index": index}) + "\n")
    path.write_text(json.dumps({"index": 3}) + "\n")

    oldest_first = [
        json.loads(line)["index"] for line in _iter_all_log_lines(path, newest_first=False)
    ]
    newest_first = [
        json.loads(line)["index"] for line in _iter_all_log_lines(path, newest_first=True)
    ]
    assert oldest_first == [1, 2, 3]
    assert newest_first == [3, 2, 1]
