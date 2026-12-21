import json

import pytest

from demo.experiments import experiment_spec, run_experiment, summarize
from demo.toqan import ToqanAPI, ToqanError
from tests.conftest import Recorder, mcp_result


def test_spec_has_two_columns_and_judge(cfg):
    spec = experiment_spec(cfg, "ds1", "judge1")
    assert spec["key"] == "demo-bot-v1-vs-v2"
    assert spec["dataset"] == {"id": "ds1"}
    assert spec["evaluators"] == [{"id": "judge1"}]
    v1, v2 = spec["task"]["models"]
    assert spec["task"]["type"] == "prompt"
    assert v1["model"] == v2["model"] == cfg.model
    assert v1["instructions"] != v2["instructions"]
    for col in (v1, v2):
        assert col["input"] == "{{question}}"
        assert col["instructions"].endswith("Trechos da central de ajuda:\n{{snippets}}")


def test_summarize_pass_rate():
    rows = [{"bot_v1": 5, "bot_v2": 5}, {"bot_v1": 3, "bot_v2": 4}, {"bot_v1": 4, "bot_v2": 5}]
    out = summarize(rows)
    assert out["bot_v1"] == pytest.approx(0.67, abs=0.01)
    assert out["bot_v2"] == 1.0


def test_summarize_ignores_missing_scores():
    assert summarize([{"bot_v1": 5, "bot_v2": None}, {"bot_v1": 2}]) == {"bot_v1": 0.5, "bot_v2": None}


def test_run_experiment_polls_until_done(cfg):
    runs = iter([{"data": [{"_id": "r1", "status": "running"}]}, {"data": [{"_id": "r1", "status": "completed"}]}])

    def handle(request):
        name = json.loads(request.content)["params"]["name"]
        if name == "create_experiment":
            return mcp_result({"_id": "exp1"})
        if name == "list_experiment_runs":
            return mcp_result(next(runs))
        if name == "get_experiment_run":
            return mcp_result({"status": "completed", "rows": []})
        raise AssertionError(name)

    rec = Recorder(handle)
    sleeps = []
    out = run_experiment(ToqanAPI(cfg, client=rec.client()), {"key": "k"}, sleep=sleeps.append)
    assert out["experiment_id"] == "exp1" and out["run"]["status"] == "completed"
    assert sleeps == [10]
    create = json.loads(rec.requests[0].content)["params"]["arguments"]
    assert create == {"experiment": {"key": "k"}, "auto_run": True}


def test_run_experiment_raises_when_service_unavailable(cfg):
    rec = Recorder(lambda r: _error())
    with pytest.raises(ToqanError):
        run_experiment(ToqanAPI(cfg, client=rec.client()), {"key": "k"}, sleep=lambda s: None)


def _error():
    import httpx

    return httpx.Response(
        200,
        json={"jsonrpc": "2.0", "id": 1, "result": {"isError": True, "content": [{"type": "text", "text": "Failed to create experiment: Unavailable: "}]}},
    )
