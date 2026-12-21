from demo.judge import Evaluation, find_evaluations, judge_result, passed, wait_for_judge
from demo.toqan import ToqanAPI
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
    assert (j.evaluator_id, j.value, j.passed, j.annotator_kind) == (JUDGE, 5, True, "llm")
    assert j.explanation == "A resposta está correta."
    args = rec.json_bodies()[0]["params"]
    assert args["name"] == "list_traces" and args["arguments"]["trace_id"] == "t1"


def test_find_evaluations_empty_when_trace_not_indexed(cfg):
    rec = Recorder(lambda r: mcp_result({"items": []}))
    assert find_evaluations(api_for(rec, cfg), "t1") == []


def ev(id, evaluator_id=JUDGE, value=5, passed_=None):
    return Evaluation(id, evaluator_id, value, passed_, None, "llm")


def test_judge_result_filters_by_evaluator():
    evs = [ev("a", "guard", True, True), ev("b", JUDGE, 3), ev("c", JUDGE, 5), ev("d", "guard", True)]
    assert judge_result(evs, JUDGE).id == "c"
    assert judge_result([ev("a", "guard")], JUDGE) is None


def test_passed_uses_score_threshold():
    assert passed(ev("a", value=4)) is True
    assert passed(ev("a", value=3)) is False
    # judge never blocks, so it records passed=True whatever the score (api-notes §6)
    assert passed(ev("a", value=2, passed_=True)) is False
    assert passed(ev("a", value=None, passed_=False)) is False


def test_wait_for_judge_polls_until_present(cfg):
    answers = iter([traces(GUARD), traces(GUARD, JUDGE_EV)])
    rec = Recorder(lambda r: mcp_result(next(answers)))
    sleeps = []
    got = wait_for_judge(api_for(rec, cfg), "t1", JUDGE, sleep=sleeps.append)
    assert got.id == "6cbf4efcdbaf7152"
    assert sleeps == [5]


def test_wait_for_judge_times_out(cfg):
    rec = Recorder(lambda r: mcp_result(traces(GUARD)))
    sleeps = []
    assert wait_for_judge(api_for(rec, cfg), "t1", JUDGE, timeout_s=12, poll_s=5, sleep=sleeps.append) is None
    assert len(rec.requests) == 3 and sleeps == [5, 5]


def test_judge_all_shares_one_deadline(cfg):
    from demo.judge import judge_all

    rec = Recorder(lambda r: mcp_result(traces(GUARD)))
    sleeps = []
    out = judge_all(api_for(rec, cfg), ["t1", "t2", "t3"], JUDGE, timeout_s=10, poll_s=5, sleep=sleeps.append)
    assert out == {"t1": None, "t2": None, "t3": None}
    assert sleeps == [5, 5]  # one 10 s budget for the whole run, not 10 s per row
    assert len(rec.requests) == 5
