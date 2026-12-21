import json

import httpx
from fastapi.testclient import TestClient

from app.server import make_app
from tests.conftest import Recorder, mcp_result

JUDGE_ID = "01MAD0P4720HYTE45J3DBSN0E5"
JUDGE_EV = {"id": "ev1", "evaluator_id": JUDGE_ID, "value": 2, "passed": True, "explanation": "inventou", "annotator": {"kind": "llm"}}


def toqan(evals_seq=None, chat=None):
    evals = iter(evals_seq or [[JUDGE_EV]])

    def handle(request: httpx.Request):
        path = request.url.path
        if path.endswith("/chat/completions"):
            return chat or httpx.Response(
                200,
                json={"choices": [{"message": {"content": "Resposta."}}]},
                headers={"x-toqan-trace-id": "t1", "x-toqan-trace-span-id": "s1"},
            )
        if path.endswith("/mcp"):
            name = json.loads(request.content)["params"]["name"]
            if name == "get_llm_eval":
                return mcp_result({"_id": JUDGE_ID})
            if name == "list_traces":
                return mcp_result({"items": [{"attributes": {"orq": {"evaluations": next(evals)}}}]})
        if path.endswith("/annotation"):
            return httpx.Response(200, json={})
        raise AssertionError(path)

    return Recorder(handle)


def client_for(rec, cfg):
    return TestClient(make_app(cfg, http=rec.client()))


def test_ask_returns_trace_and_link():
    from demo.config import Config

    cfg = Config.load({"TOQAN_API_KEY": "k", "TOQAN_WORKSPACE": "sympla"})
    rec = toqan()
    r = client_for(rec, cfg).post("/api/ask", json={"question": "Quanto tempo para reembolso?"})
    assert r.status_code == 200
    body = r.json()
    assert (body["answer"], body["trace_id"], body["span_id"], body["blocked"]) == ("Resposta.", "t1", "s1", False)
    assert body["toqan_url"].startswith("https://router.toqan.ai/br/sympla/") and "t1" in body["toqan_url"]
    sent = json.loads(rec.requests[0].content)
    assert sent["metadata"]["source"] == "chat-page"


def test_ask_blocked_by_guardrail_is_200_with_blocked_true(cfg):
    rec = toqan(chat=httpx.Response(400, text="blocked by guardrail"))
    r = client_for(rec, cfg).post("/api/ask", json={"question": "Meu CPF é 123"})
    assert r.status_code == 200 and r.json()["blocked"] is True


def test_judge_pending_then_done(cfg):
    rec = toqan(evals_seq=[[], [JUDGE_EV]])
    c = client_for(rec, cfg)
    assert c.get("/api/judge/t1").json()["status"] == "pending"
    done = c.get("/api/judge/t1").json()
    assert done == {"status": "done", "score": 2, "passed": False, "explanation": "inventou", "evaluation_id": "ev1"}


def test_annotate_returns_request_echo(cfg):
    rec = toqan()
    entries = [{"key": "demo-qualidade", "value": "errada"}]
    r = client_for(rec, cfg).post("/api/annotate", json={"trace_id": "t1", "span_id": "s1", "entries": entries})
    assert r.status_code == 200
    req = r.json()["request"]
    assert req["method"] == "POST" and req["path"] == "/v2/traces/t1/spans/s1/annotation"
    assert req["body"]["annotations"] == entries
    assert req["body"]["metadata"] == {"identity_id": "atendente-demo"}
    assert r.json()["status"] == 200


def test_annotate_long_text_is_422(cfg):
    rec = toqan()
    entries = [{"key": "demo-resposta-ideal", "value": "a" * 3001}]
    r = client_for(rec, cfg).post("/api/annotate", json={"trace_id": "t1", "span_id": "s1", "entries": entries})
    assert r.status_code == 422 and "3000" in r.json()["detail"]
    assert not any(q.url.path.endswith("/annotation") for q in rec.requests)


def test_correct_builds_parent_annotation(cfg):
    rec = toqan()
    r = client_for(rec, cfg).post(
        "/api/correct", json={"trace_id": "t1", "span_id": "s1", "evaluation_id": "ev1", "value": 5, "explanation": "ok"}
    )
    assert r.json()["request"]["body"]["annotations"] == [{"parent_annotation_id": "ev1", "value": 5, "explanation": "ok"}]


def test_toqan_error_is_502_with_hint(cfg):
    rec = Recorder(lambda r: httpx.Response(404, json={"error": 'The human review with key "x" was not found'}))
    r = client_for(rec, cfg).post("/api/annotate", json={"trace_id": "t1", "span_id": "s1", "entries": [{"key": "x", "value": "a"}]})
    assert r.status_code == 502 and "UI" in r.json()["detail"]


def test_network_error_is_502_json(cfg):
    def down(request):
        raise httpx.ConnectError("down")

    r = client_for(Recorder(down), cfg).post("/api/ask", json={"question": "oi"})
    assert r.status_code == 502 and "não respondeu" in r.json()["detail"]


def test_judge_toqan_error_is_502(cfg):
    rec = Recorder(lambda r: httpx.Response(500, json={"error": "x"}))
    r = client_for(rec, cfg).get("/api/judge/t1")
    assert r.status_code == 502


def test_examples_cover_every_kind(cfg):
    ex = client_for(toqan(), cfg).get("/api/examples").json()
    kinds = [e["kind"] for e in ex]
    for k in ("na-base", "ambígua", "fora-da-base", "várias-partes", "dado sensível"):
        assert k in kinds
    assert all(kinds.count(k) <= 2 for k in set(kinds))
    assert all(e["question"] for e in ex)


def test_no_workspace_means_no_links(cfg):
    c = client_for(toqan(), cfg)
    assert c.post("/api/ask", json={"question": "oi"}).json()["toqan_url"] is None
    assert c.get("/api/config").json()["links"] is None
