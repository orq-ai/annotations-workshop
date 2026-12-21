import re

from demo import runs


def test_new_run_id_format():
    assert re.fullmatch(r"\d{8}-\d{6}", runs.new_run_id())


def test_jsonl_roundtrip(tmp_path):
    p = tmp_path / "a.jsonl"
    runs.append_jsonl(p, {"a": 1, "txt": "ação"})
    runs.append_jsonl(p, {"a": 2})
    assert runs.read_jsonl(p) == [{"a": 1, "txt": "ação"}, {"a": 2}]


def test_read_missing_file_is_empty(tmp_path):
    assert runs.read_jsonl(tmp_path / "nope.jsonl") == []


def test_latest_run_ignores_annotation_logs(tmp_path):
    (tmp_path / "20261221-100000.jsonl").write_text("{}\n")
    (tmp_path / "20261221-110000.jsonl").write_text("{}\n")
    (tmp_path / "20261221-120000.annotations.jsonl").write_text("{}\n")
    assert runs.latest_run(tmp_path).name == "20261221-110000.jsonl"


def test_latest_run_none_when_empty(tmp_path):
    assert runs.latest_run(tmp_path) is None


def test_snapshot_roundtrip(tmp_path):
    runs.save_snapshot("judge", [{"score": 5}], base=tmp_path)
    assert runs.load_snapshot("judge", base=tmp_path) == [{"score": 5}]


def test_load_missing_snapshot_exits_with_message(tmp_path):
    import pytest

    from demo.runs import load_snapshot

    with pytest.raises(SystemExit, match="--save-snapshot"):
        load_snapshot("experiment", base=tmp_path)
