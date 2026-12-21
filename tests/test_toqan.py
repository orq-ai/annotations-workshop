import httpx
import pytest

from demo.toqan import ToqanAPI, ToqanError
from tests.conftest import Recorder, mcp_result


def test_headers_sent(cfg):
    rec = Recorder(lambda r: httpx.Response(200, json={"data": []}))
    ToqanAPI(cfg, rec.client()).get("/v2/annotation-queues")
    req = rec.requests[0]
    assert str(req.url) == "https://router.toqan.ai/br/v2/annotation-queues"
    assert req.headers["Authorization"] == "Bearer k"
    assert req.headers["X-Toqan-Contract"] == "1"


def test_401_sets_region_hint(cfg):
    rec = Recorder(lambda r: httpx.Response(401, json={"message": "API key is not valid for this workspace."}))
    with pytest.raises(ToqanError) as e:
        ToqanAPI(cfg, rec.client()).get("/v2/annotation-queues")
    assert e.value.status == 401
    assert "TOQAN_BASE_URL" in e.value.hint


def test_other_errors_have_no_hint(cfg):
    rec = Recorder(lambda r: httpx.Response(500, text="boom"))
    with pytest.raises(ToqanError) as e:
        ToqanAPI(cfg, rec.client()).post("/x", {})
    assert e.value.status == 500 and e.value.hint is None and "boom" in e.value.body


def test_ensure_queue_creates_when_missing(cfg):
    def handler(r):
        if r.method == "GET":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, json={"_id": "q1", "display_name": "demo-fila"})

    rec = Recorder(handler)
    q = ToqanAPI(cfg, rec.client()).ensure_queue("demo-fila", "desc")
    assert q["_id"] == "q1"
    posts = [r for r in rec.requests if r.method == "POST"]
    assert len(posts) == 1
    assert rec.json_bodies()[1] == {"display_name": "demo-fila", "description": "desc", "project_id": "proj"}


def test_ensure_queue_reuses_existing(cfg):
    rec = Recorder(lambda r: httpx.Response(200, json={"data": [{"_id": "q9", "display_name": "demo-fila"}]}))
    q = ToqanAPI(cfg, rec.client()).ensure_queue("demo-fila", "desc")
    assert q["_id"] == "q9"
    assert all(r.method == "GET" for r in rec.requests)


def test_clear_queue_calls_delete(cfg):
    rec = Recorder(lambda r: httpx.Response(200, json={}))
    ToqanAPI(cfg, rec.client()).clear_queue("q1")
    assert rec.requests[0].method == "DELETE"
    assert rec.requests[0].url.path == "/br/v2/annotation-queues/q1/clear"


def test_mcp_call_unwraps_text_json(cfg):
    rec = Recorder(lambda r: mcp_result({"items": [1, 2]}))
    out = ToqanAPI(cfg, rec.client()).mcp("list_traces", {"trace_id": "t"})
    assert out == {"items": [1, 2]}
    body = rec.json_bodies()[0]
    assert body["method"] == "tools/call"
    assert body["params"] == {"name": "list_traces", "arguments": {"trace_id": "t"}}
    assert str(rec.requests[0].url) == "https://router.toqan.ai/br/v2/mcp"


def test_mcp_tool_error_raises(cfg):
    rec = Recorder(
        lambda r: httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "result": {"isError": True, "content": [{"type": "text", "text": "nope"}]}}
        )
    )
    with pytest.raises(ToqanError) as e:
        ToqanAPI(cfg, rec.client()).mcp("x", {})
    assert "nope" in e.value.body


def test_403_gets_key_hint(cfg):
    rec = Recorder(lambda r: httpx.Response(403, json={"message": "Project out of scope"}))
    with pytest.raises(ToqanError) as e:
        ToqanAPI(cfg, rec.client()).post("/v2/annotation-queues", {})
    assert "Sympla - Stage" in e.value.hint


def test_run_cli_turns_errors_into_message():
    from demo.toqan import run_cli

    def toqan_fails():
        raise ToqanError(500, "boom", "dica clara")

    def network_fails():
        raise httpx.ConnectError("down")

    with pytest.raises(SystemExit, match="dica clara"):
        run_cli(toqan_fails)
    with pytest.raises(SystemExit, match="não respondeu"):
        run_cli(network_fails)
