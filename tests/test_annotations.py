import json

import httpx
import pytest

from demo.annotations import build_body, correction, post_annotations, standard
from demo.toqan import ToqanAPI, ToqanError
from tests.conftest import Recorder

ENTRY = [{"key": "demo-qualidade", "value": "errada"}]
NOT_INDEXED = httpx.Response(404, json={"error": "span not found"})
NO_DEFINITION = httpx.Response(404, json={"error": 'The human review with key "demo-qualidade" was not found.'})


def test_standard_and_correction_shapes():
    assert standard("demo-qualidade", "errada") == {"key": "demo-qualidade", "value": "errada"}
    assert correction("ev1", False, "x") == {"parent_annotation_id": "ev1", "value": False, "explanation": "x"}
    assert correction("ev1", 2) == {"parent_annotation_id": "ev1", "value": 2}


def test_build_body_adds_identity():
    assert build_body(ENTRY, "atendente-demo") == {"annotations": ENTRY, "metadata": {"identity_id": "atendente-demo"}}
    assert build_body(ENTRY) == {"annotations": ENTRY}


def test_build_body_rejects_long_text():
    with pytest.raises(ValueError):
        build_body([standard("demo-resposta-ideal", "a" * 3001)])
    with pytest.raises(ValueError):
        build_body([correction("ev1", 2, "a" * 3001)])
    build_body([standard("demo-resposta-ideal", "a" * 3000)])


def test_build_body_rejects_empty_entries():
    with pytest.raises(ValueError):
        build_body([])


def test_build_body_rejects_eleven_entries():
    with pytest.raises(ValueError):
        build_body(ENTRY * 11)
    build_body(ENTRY * 10)


def test_build_body_rejects_empty_multi_select():  # live API: 400 COMMON_INVALID_BODY
    with pytest.raises(ValueError):
        build_body([standard("demo-problemas", [])])


def test_build_body_rejects_key_and_parent():
    with pytest.raises(ValueError):
        build_body([{"key": "k", "parent_annotation_id": "p", "value": 1}])


def responder(*responses):
    it = iter(responses)
    return Recorder(lambda r: next(it))


def test_post_retries_404_then_succeeds(cfg, tmp_path):
    rec = responder(NOT_INDEXED, NOT_INDEXED, httpx.Response(200, json={}))
    sleeps = []
    body, status = post_annotations(
        ToqanAPI(cfg, client=rec.client()), "t1", "s1", ENTRY, sleep=sleeps.append, log=tmp_path / "a.jsonl"
    )
    assert status == 200 and sleeps == [2.0, 2.0]
    assert body == {"annotations": ENTRY}
    assert rec.requests[0].url.path.endswith("/v2/traces/t1/spans/s1/annotation")
    assert rec.requests[0].headers["X-Toqan-Contract"] == "1"


def test_post_gives_up_after_retries(cfg):
    rec = Recorder(lambda r: NOT_INDEXED)
    with pytest.raises(ToqanError) as e:
        post_annotations(ToqanAPI(cfg, client=rec.client()), "t1", "s1", ENTRY, sleep=lambda s: None)
    assert "span ainda não indexado" in e.value.hint
    assert len(rec.requests) == 6


def test_post_does_not_retry_missing_definition(cfg):
    rec = Recorder(lambda r: NO_DEFINITION)
    with pytest.raises(ToqanError) as e:
        post_annotations(ToqanAPI(cfg, client=rec.client()), "t1", "s1", ENTRY, sleep=lambda s: None)
    assert len(rec.requests) == 1
    assert "UI" in e.value.hint


def test_post_appends_local_log(cfg, tmp_path):
    rec = Recorder(lambda r: httpx.Response(200, json={}))
    log = tmp_path / "run.annotations.jsonl"
    post_annotations(ToqanAPI(cfg, client=rec.client()), "t1", "s1", ENTRY, "atendente-demo", log=log)
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert rows == [{"trace_id": "t1", "span_id": "s1", "entries": ENTRY}]
