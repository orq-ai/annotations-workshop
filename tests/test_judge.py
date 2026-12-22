import httpx
import pytest

from demo.judge import Evaluation, evaluate, find_evaluations, judge_and_route, passed, wait_agent_judge
from demo.toqan import ToqanAPI, ToqanError
from tests.conftest import Recorder, mcp_result

JUDGE = "01MAD0P4720HYTE45J3DBSN0E5"

# Shape copied from a live MCP list_traces response (Task 3 run).
GUARD = {
    "id": "4249ceee83212901",
    "evaluator_id": "01M7TJTJQ85ERABZPYV3GPEVEA",
    "evaluator_config_type": "output_guardrail",
    "passed": True,
    "annotator": {"kind": "code"},
    "value": True,
}
JUDGE_EV = {
    "id": "6cbf4efcdbaf7152",
    "evaluator_id": JUDGE,
    "evaluator_config_type": "output_guardrail",
    "passed": True,
    "annotator": {"kind": "llm"},
    "explanation": "A resposta está correta.",
    "value": 5,
}


def traces(*evals):
    return {"items": [{"trace_id": "t1", "attributes": {"orq": {"evaluations": list(evals)}}}]}


def api_for(rec, cfg):
    return ToqanAPI(cfg, client=rec.client())


def test_find_evaluations_parses_search(cfg):
    rec = Recorder(lambda r: mcp_result(traces(GUARD, JUDGE_EV)))
    evs = find_evaluations(api_for(rec, cfg), "t1")
    assert [e.id for e in evs] == ["4249ceee83212901", "6cbf4efcdbaf7152"]
    j = evs[1]
    assert (j.value, j.passed) == (5, True)
    assert j.explanation == "A resposta está correta."
    args = rec.json_bodies()[0]["params"]
    assert args["name"] == "list_traces" and args["arguments"]["trace_id"] == "t1"


def test_find_evaluations_empty_when_trace_not_indexed(cfg):
    rec = Recorder(lambda r: mcp_result({"items": []}))
    assert find_evaluations(api_for(rec, cfg), "t1") == []


def ev(id, value=5, passed_=None):
    return Evaluation(id, value, passed_, None)



def test_passed_uses_score_threshold():
    assert passed(ev("a", value=4)) is True
    assert passed(ev("a", value=3)) is False
    # judge never blocks, so it records passed=True whatever the score (api-notes §6)
    assert passed(ev("a", value=2, passed_=True)) is False
    assert passed(ev("a", value=None, passed_=False)) is False





EVALUATE = {"type": "number", "value": 2, "trace_id": "own", "span_id": "own-s", "evaluator_id": JUDGE,
            "passed": True, "explanation": "inventou um prazo"}  # live shape of /v3/traces/{t}/spans/{s}/evaluate


def judge_handler(score):
    def handle(r):
        if r.url.path.endswith("/evaluate"):
            return httpx.Response(200, json={**EVALUATE, "value": score})
        if r.url.path.endswith("/items"):
            return httpx.Response(200, json=[{"_id": "i1"}])
        raise AssertionError(r.url.path)
    return handle


def test_evaluate_posts_to_span(cfg):
    rec = Recorder(judge_handler(2))
    ev = evaluate(api_for(rec, cfg), "t1", "s1", JUDGE)
    assert rec.requests[0].url.path == "/br/v3/traces/t1/spans/s1/evaluate"
    assert rec.json_bodies()[0] == {"evaluator_id": JUDGE}
    assert (ev.value, ev.explanation, passed(ev)) == (2, "inventou um prazo", False)


def test_judge_and_route_queues_failed_answer(cfg):
    rec = Recorder(judge_handler(2))
    ev, queued = judge_and_route(api_for(rec, cfg), "t1", "s1", JUDGE, "q1")
    assert queued is True
    assert rec.requests[1].url.path == "/br/v2/annotation-queues/q1/items"
    assert rec.json_bodies()[1] == {"items": [{"trace_id": "t1", "span_id": "s1"}]}


def test_judge_and_route_leaves_passed_answer(cfg):
    rec = Recorder(judge_handler(5))
    ev, queued = judge_and_route(api_for(rec, cfg), "t1", "s1", JUDGE, "q1")
    assert queued is False and len(rec.requests) == 1


def test_evaluate_retries_until_span_indexed(cfg):
    answers = iter([httpx.Response(404, json={"code": 5, "message": "trace span not found"})] * 2
                   + [httpx.Response(200, json=EVALUATE)])
    rec = Recorder(lambda r: next(answers))
    sleeps = []
    ev = evaluate(api_for(rec, cfg), "t1", "s1", JUDGE, sleep=sleeps.append)
    assert ev.value == 2 and sleeps == [2.0, 2.0]


def test_evaluate_gives_up_with_hint(cfg):
    import pytest

    from demo.toqan import ToqanError

    rec = Recorder(lambda r: httpx.Response(404, json={"code": 5, "message": "trace span not found"}))
    with pytest.raises(ToqanError) as e:
        evaluate(api_for(rec, cfg), "t1", "s1", JUDGE, retries=3, sleep=lambda s: None)
    assert "indexado" in e.value.hint and len(rec.requests) == 4


def test_evaluate_retries_execution_not_ready(cfg):
    answers = iter([httpx.Response(400, json={"code": 3, "message": "trace has no supported execution to evaluate"}),
                    httpx.Response(200, json=EVALUATE)])
    rec = Recorder(lambda r: next(answers))
    assert evaluate(api_for(rec, cfg), "t1", "s1", JUDGE, sleep=lambda s: None).value == 2


def test_evaluate_other_400_is_not_retried(cfg):
    import pytest

    from demo.toqan import ToqanError

    rec = Recorder(lambda r: httpx.Response(400, json={"code": 3, "message": "evaluator not found"}))
    with pytest.raises(ToqanError):
        evaluate(api_for(rec, cfg), "t1", "s1", JUDGE, sleep=lambda s: None)
    assert len(rec.requests) == 1


def test_wait_agent_judge_reads_score_and_queue(cfg):
    reads = {"traces": 0, "queue": 0}

    def reply(r):
        assert not r.url.path.endswith("/evaluate") and "items" not in r.content.decode()  # never judges or queues
        if r.url.path.endswith("/mcp"):
            reads["traces"] += 1
            return mcp_result(traces(GUARD, *([{**JUDGE_EV, "value": 2}] if reads["traces"] > 1 else [])))
        reads["queue"] += 1
        return httpx.Response(200, json={"data": [{"trace_id": "t1"}] if reads["queue"] > 1 else []})

    ev, queued = wait_agent_judge(api_for(Recorder(reply), cfg), "t1", JUDGE, "q1", sleep=lambda s: None)
    assert (ev.value, queued, reads) == (2, True, {"traces": 2, "queue": 2})


def test_wait_agent_judge_gives_up_without_score(cfg):
    api = api_for(Recorder(lambda r: mcp_result(traces(GUARD))), cfg)
    with pytest.raises(ToqanError, match="não apareceu"):
        wait_agent_judge(api, "t1", JUDGE, "q1", retries=2, sleep=lambda s: None)
