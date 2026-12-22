import json

import httpx
from fastapi.testclient import TestClient

from app.server import make_app
from tests.conftest import Recorder, kb_result, mcp_result

JUDGE_ID = "01MAD0P4720HYTE45J3DBSN0E5"
EVALUATE = {"type": "number", "value": 2, "evaluator_id": JUDGE_ID, "passed": True, "explanation": "inventou"}


def toqan(score=2, chat=None, gate=None, kb=True):

    def handle(request: httpx.Request):
        path = request.url.path
        if path.endswith("/router/responses"):
            return chat or httpx.Response(
                200,
                json={"output": [{"type": "message", "content": [{"type": "output_text", "text": "Resposta."}]}]},
                headers={"x-toqan-trace-id": "t1", "x-toqan-trace-span-id": "s1"},
            )
        if path.endswith("/mcp"):
            name = json.loads(request.content)["params"]["name"]
            if name == "get_llm_eval":
                return mcp_result({"_id": JUDGE_ID})

        if found := kb_result(request):
            return found if kb else httpx.Response(200, json={"data": []})
        if path.endswith("/annotation"):
            return httpx.Response(200, json={})
        if path.endswith("/evaluate"):
            if gate:
                gate.wait(5)
            return httpx.Response(200, json={**EVALUATE, "value": score})
        if path.endswith("/annotation-queues") and request.method == "GET":
            return httpx.Response(200, json={"data": [{"_id": "q1", "display_name": "demo-qualidade-atendimento"}]})
        if path.endswith("/annotation-queues/q1/items"):
            return httpx.Response(200, json=[{"_id": "i1"}])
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
    assert body["toqan_url"].startswith("https://router.toqan.ai/br/sympla/traces/(trace:t1)?")
    assert "Reembolso" in [s["title"] for s in body["snippets"]]
    sent = next(json.loads(r.content) for r in rec.requests if r.url.path.endswith("/router/responses"))
    assert all(s["text"] in sent["instructions"] for s in body["snippets"])  # what the page shows is what the bot got
    assert sent["metadata"]["source"] == "chat-page"


def test_ask_without_kb_says_what_to_do(cfg):
    r = client_for(toqan(kb=False), cfg).post("/api/ask", json={"question": "Reembolso?"})
    assert r.status_code == 502 and "00_check.py" in r.json()["detail"]


def test_ask_blocked_by_guardrail_is_200_with_blocked_true(cfg):
    rec = toqan(chat=httpx.Response(400, text="blocked by guardrail"))
    r = client_for(rec, cfg).post("/api/ask", json={"question": "Meu CPF é 123"})
    assert r.status_code == 200 and r.json()["blocked"] is True


def test_judge_pending_then_done_and_queued(cfg):
    import threading
    import time

    gate = threading.Event()
    rec = toqan(score=2, gate=gate)
    c = client_for(rec, cfg)
    t = c.post("/api/ask", json={"question": "Quanto tempo para reembolso?"}).json()["trace_id"]
    assert c.get(f"/api/judge/{t}").json()["status"] == "pending"
    gate.set()
    for _ in range(100):
        done = c.get(f"/api/judge/{t}").json()
        if done["status"] == "done":
            break
        time.sleep(0.01)
    assert done == {"status": "done", "score": 2, "passed": False, "explanation": "inventou", "queued": True}
    items = [json.loads(r.content) for r in rec.requests if r.url.path.endswith("/items")]
    assert items == [{"items": [{"trace_id": "t1", "span_id": "s1"}]}]


def test_judge_unknown_trace_is_404(cfg):
    assert client_for(toqan(), cfg).get("/api/judge/nope").status_code == 404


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



def test_toqan_error_is_502_with_hint(cfg):
    rec = Recorder(lambda r: httpx.Response(404, json={"error": 'The human review with key "x" was not found'}))
    r = client_for(rec, cfg).post("/api/annotate", json={"trace_id": "t1", "span_id": "s1", "entries": [{"key": "x", "value": "a"}]})
    assert r.status_code == 502 and "UI" in r.json()["detail"]


def test_network_error_is_502_json(cfg):
    def down(request):
        raise httpx.ConnectError("down")

    r = client_for(Recorder(down), cfg).post("/api/ask", json={"question": "oi"})
    assert r.status_code == 502 and "não respondeu" in r.json()["detail"]



def test_examples_have_label_and_question(cfg):
    ex = client_for(toqan(), cfg).get("/api/examples").json()
    assert [e["label"] for e in ex] == ["Está na base", "Fora da base", "Várias partes", "Ambígua"]
    assert all(e["question"] for e in ex)


def test_page_annotation_reaches_dataset(cfg, tmp_path):
    from demo.datasets import golden_rows
    from demo.runs import latest_run

    c = client_for(toqan(), cfg)
    c.post("/api/ask", json={"question": "Que horas abre o portão?"})
    entries = [{"key": "demo-resposta-ideal", "value": "Varia por evento."}]
    c.post("/api/annotate", json={"trace_id": "t1", "span_id": "s1", "entries": entries})
    base = tmp_path / "runs"
    rows = golden_rows(tmp_path / "no-golden.jsonl", list(base.glob("*.annotations.jsonl")))
    assert rows == [{"question": "Que horas abre o portão?", "expected_output": "Varia por evento.", "source": "revisão"}]
    assert latest_run(base) is None  # a page session never becomes the scripts' "último run"


def test_no_workspace_means_no_links(cfg):
    c = client_for(toqan(), cfg)
    assert c.post("/api/ask", json={"question": "oi"}).json()["toqan_url"] is None
    assert c.get("/api/config").json()["links"] is None


def test_judge_toqan_error_is_502(cfg):
    import time

    base = toqan()

    def handle(r):
        if r.url.path.endswith("/evaluate"):
            return httpx.Response(500, json={"error": "x"})
        return base.handler(r)

    c = client_for(Recorder(handle), cfg)
    t = c.post("/api/ask", json={"question": "oi"}).json()["trace_id"]
    for _ in range(100):
        r = c.get(f"/api/judge/{t}")
        if r.status_code != 200:
            break
        time.sleep(0.01)
    assert r.status_code == 502


def test_agent_mode_leaves_judge_and_queue_to_toqan(cfg):
    rec = toqan()
    r = client_for(rec, cfg).post("/api/ask", json={"question": "Reembolso?", "mode": "agent"})
    assert r.status_code == 200 and r.json()["trace_id"] == "t1"
    sent = next(json.loads(q.content) for q in rec.requests if q.url.path.endswith("/router/responses"))
    assert sent["model"] == "agent/demo-atendimento-kb"
    assert not any(q.url.path.endswith(("/evaluate", "/items", "/search")) for q in rec.requests)


def test_queue_counts_items_and_reviews(cfg):
    def handle(r):
        if r.url.path.endswith("/items"):
            return httpx.Response(200, json={"data": [{"used_human_review_ids": ["h1"]}, {"used_human_review_ids": []}]})
        return httpx.Response(200, json={"data": [{"_id": "q1", "display_name": "demo-qualidade-atendimento"}]})

    assert client_for(Recorder(handle), cfg).get("/api/queue").json() == {"items": 2, "reviewed": 1}
