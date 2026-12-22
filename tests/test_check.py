import json

import httpx

from demo.checks import check, reset
from demo.toqan import ToqanAPI
from tests.conftest import Recorder, mcp_result

REVIEW_MISSING = (404, {"code": 5, "message": "No human reviews found for keys [demo-qualidade] in project p"})
REVIEW_PRESENT = (200, {})
PROBE = {"trace_id": "t-probe", "span_id": "s-probe"}


def make_handler(queues=None, judge_found=True, review=REVIEW_MISSING, probe=PROBE, kbs=()):
    queues = queues if queues is not None else []
    kbs = list(kbs)

    def handler(r: httpx.Request):
        if r.url.path.endswith("/v2/mcp"):
            if judge_found:
                return mcp_result({"_id": "j1", "display_name": "demo-judge-atendimento"})
            return httpx.Response(
                200, json={"result": {"isError": True, "content": [{"type": "text", "text": "not found"}]}}
            )
        if r.url.path.endswith("/v3/traces/search"):
            return httpx.Response(200, json={"data": [probe] if probe else []})
        if r.url.path.endswith("/annotation"):
            return httpx.Response(review[0], json=review[1])
        if "/v2/knowledge" in r.url.path:
            return httpx.Response(200, json={"data": kbs} if r.method == "GET" else {"_id": "new"})
        if r.method == "GET":
            return httpx.Response(200, json={"data": queues})
        if r.method == "POST":
            return httpx.Response(200, json={"_id": "q1", "display_name": json.loads(r.content)["display_name"]})
        return httpx.Response(200, json={})

    return handler


def by_name(items):
    return {i.name: i for i in items}


def test_check_creates_queue_if_missing(cfg):
    rec = Recorder(make_handler())
    items = by_name(check(ToqanAPI(cfg, rec.client()), cfg))
    assert items["fila"].ok is True
    assert "criada" in items["fila"].detail


def test_check_existing_queue_not_recreated(cfg):
    rec = Recorder(make_handler(queues=[{"_id": "q9", "display_name": "demo-qualidade-atendimento"}]))
    items = by_name(check(ToqanAPI(cfg, rec.client()), cfg))
    assert items["fila"].ok is True and "criada" not in items["fila"].detail
    assert not [r for r in rec.requests if r.method == "POST" and r.url.path.endswith("annotation-queues")]


def test_check_creates_kb_only_if_missing(cfg):
    rec = Recorder(make_handler())
    assert "criada" in by_name(check(ToqanAPI(cfg, rec.client()), cfg))["knowledge base"].detail
    chunks = next(json.loads(r.content) for r in rec.requests if r.url.path.endswith("/chunks"))
    assert len(chunks) == 12 and all("\n" in c["text"] for c in chunks)
    rec = Recorder(make_handler(kbs=[{"_id": "kb1", "key": "demo-central-de-ajuda"}]))
    assert "criada" not in by_name(check(ToqanAPI(cfg, rec.client()), cfg))["knowledge base"].detail
    assert not [r for r in rec.requests if r.method == "POST" and "/v2/knowledge" in r.url.path]


def test_check_reports_missing_definitions(cfg):
    rec = Recorder(make_handler(review=REVIEW_MISSING))
    items = by_name(check(ToqanAPI(cfg, rec.client()), cfg))
    assert items["anotação demo-qualidade"].ok is False
    assert "UI" in items["anotação demo-qualidade"].detail


def test_check_definition_present(cfg):
    rec = Recorder(make_handler(review=REVIEW_PRESENT))
    items = by_name(check(ToqanAPI(cfg, rec.client()), cfg))
    assert items["anotação demo-qualidade"].ok is True


def test_definition_probe_never_writes_annotations(cfg):
    # the probe span is a real trace: a POST would leave a junk annotation on it
    rec = Recorder(make_handler(review=REVIEW_PRESENT))
    check(ToqanAPI(cfg, rec.client()), cfg)
    hits = [r for r in rec.requests if r.url.path.endswith("/annotation")]
    assert hits and {r.method for r in hits} == {"DELETE"}
    assert hits[0].url.path.endswith("/v2/traces/t-probe/spans/s-probe/annotation")


def test_definitions_unknown_without_probe_trace(cfg):
    rec = Recorder(make_handler(probe=None))
    items = by_name(check(ToqanAPI(cfg, rec.client()), cfg))
    assert items["anotação demo-qualidade"].ok is None


def test_check_missing_judge(cfg):
    rec = Recorder(make_handler(judge_found=False))
    items = by_name(check(ToqanAPI(cfg, rec.client()), cfg))
    assert items["juiz"].ok is False


def test_no_automation_item(cfg):
    # failed answers reach the queue via API (demo.judge.judge_and_route), no UI automation needed
    items = by_name(check(ToqanAPI(cfg, Recorder(make_handler()).client()), cfg))
    assert "automação" not in items


def test_check_explains_401(cfg):
    rec = Recorder(lambda r: httpx.Response(401, json={"message": "API key is not valid for this workspace."}))
    items = check(ToqanAPI(cfg, rec.client()), cfg)
    assert len(items) == 1 and items[0].ok is False
    assert "TOQAN_BASE_URL" in items[0].detail


def test_reset_clears_queue(cfg):
    rec = Recorder(make_handler(queues=[{"_id": "q9", "display_name": "demo-qualidade-atendimento"}]))
    reset(ToqanAPI(cfg, rec.client()), cfg)
    deletes = [r for r in rec.requests if r.method == "DELETE"]
    assert [d.url.path for d in deletes] == ["/br/v2/annotation-queues/q9/clear"]


def test_check_wrong_project_key_is_item_not_traceback(cfg):
    def handler(r):
        if r.method == "GET":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(403, json={"message": "Project out of scope"})

    items = check(ToqanAPI(cfg, Recorder(handler).client()), cfg)
    assert len(items) == 1 and items[0].ok is False
    assert "Sympla - Stage" in items[0].detail
