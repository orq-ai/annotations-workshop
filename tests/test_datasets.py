import json

from demo.datasets import golden_rows, sync_dataset
from demo.toqan import ToqanAPI
from tests.conftest import Recorder, kb_result, mcp_result


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return path


def setup_files(tmp_path):
    golden = write_jsonl(
        tmp_path / "golden.jsonl",
        [
            {"question": "Quanto tempo tenho para pedir reembolso?", "expected_output": "7 dias."},
            {"question": "Como emito a nota fiscal?", "expected_output": "Pelo produtor."},
        ],
    )
    write_jsonl(
        tmp_path / "20261221-1.jsonl",
        [{"question_id": "q1", "question": "quanto tempo tenho para pedir reembolso", "trace_id": "t1", "span_id": "s1"}],
    )
    log = write_jsonl(
        tmp_path / "20261221-1.annotations.jsonl",
        [
            {
                "trace_id": "t1",
                "span_id": "s1",
                "entries": [
                    {"key": "demo-qualidade", "value": "parcial"},
                    {"key": "demo-resposta-ideal", "value": "Até 7 dias, faltando 48 h para o evento."},
                ],
            }
        ],
    )
    return golden, log


def test_review_overrides_golden(tmp_path):
    golden, log = setup_files(tmp_path)
    rows = golden_rows(golden, [log])
    assert len(rows) == 2
    refund = next(r for r in rows if "reembolso" in r["question"].lower())
    assert refund["expected_output"] == "Até 7 dias, faltando 48 h para o evento."
    assert refund["source"] == "revisão"
    assert next(r for r in rows if "nota" in r["question"])["source"] == "golden"


def test_falls_back_to_local_logs(tmp_path, cfg):
    golden, log = setup_files(tmp_path)
    # Toqan has no human resposta-ideal for t1 → local log is used
    rec = Recorder(lambda r: mcp_result({"items": [{"attributes": {"orq": {"evaluations": []}}}]}))
    rows = golden_rows(golden, [log], api=ToqanAPI(cfg, client=rec.client()), run_files=[tmp_path / "20261221-1.jsonl"])
    assert any(r["source"] == "revisão" for r in rows)
    assert len(rec.requests) == 1


def test_reads_human_annotation_from_toqan(tmp_path, cfg):
    golden, _ = setup_files(tmp_path)
    # shapes copied from a real trace (2026-12-22): no key, only human_review_id
    base = {"evaluation_type": "human_review", "annotator": {"kind": "human"}}
    quality = {**base, "id": "h0", "human_review_id": "r0", "output_schema": "categorical", "type": "string_array", "values": ["parcial"]}
    human = {**base, "id": "h1", "human_review_id": "r1", "output_schema": "string", "type": "string", "value": "Da Toqan."}
    fix = {**base, "id": "h2", "parent_annotation_id": "j1", "output_schema": "string", "type": "string", "value": "correção do juiz"}
    rec = Recorder(lambda r: mcp_result({"items": [{"attributes": {"orq": {"evaluations": [quality, human, fix]}}}]}))
    rows = golden_rows(golden, [], api=ToqanAPI(cfg, client=rec.client()), run_files=[tmp_path / "20261221-1.jsonl"])
    refund = next(r for r in rows if "reembolso" in r["question"].lower())
    assert (refund["expected_output"], refund["source"]) == ("Da Toqan.", "revisão")


def test_dedup_normalizes_question(tmp_path):
    golden = write_jsonl(
        tmp_path / "g.jsonl",
        [
            {"question": "Como transfiro meu ingresso?", "expected_output": "a"},
            {"question": "  como TRANSFIRO meu ingresso ", "expected_output": "b"},
        ],
    )
    assert len(golden_rows(golden, [])) == 1


def dataset_handler(existing):
    state = {"datasets": list(existing), "created": [], "deleted": []}

    def handle(request):
        if found := kb_result(request):
            return found
        params = json.loads(request.content)["params"]
        name, args = params["name"], params["arguments"]
        if name == "search_entities":
            return mcp_result({"data": state["datasets"]})
        if name == "create_dataset":
            d = {"_id": "ds1", "display_name": args["display_name"]}
            state["datasets"].append(d)
            return mcp_result(d)
        if name == "list_datapoints":
            return mcp_result({"data": [{"_id": "old1"}], "has_more": False} if not state["deleted"] else {"data": []})
        if name == "delete_datapoints":
            state["deleted"] += args["datapoint_ids"]
            return mcp_result({})
        if name == "create_datapoints":
            state["created"] += args["datapoints"]
            return mcp_result({})
        raise AssertionError(name)

    return state, handle


def test_sync_creates_dataset_once(cfg):
    state, handle = dataset_handler([])
    rec = Recorder(handle)
    api = ToqanAPI(cfg, client=rec.client())
    rows = [{"question": "Quanto tempo tenho para pedir reembolso?", "expected_output": "7 dias.", "source": "golden"}]
    assert sync_dataset(api, cfg, rows) == 1
    assert sync_dataset(api, cfg, rows) == 1
    names = [json.loads(r.content)["params"]["name"] for r in rec.requests if r.url.path.endswith("/mcp")]
    assert names.count("create_dataset") == 1
    assert state["datasets"][0]["display_name"] == "demo-atendimento-golden"
    dp = state["created"][-1]
    assert dp["expected_output"] == "7 dias."
    assert dp["inputs"]["question"] == rows[0]["question"]
    assert "reembolso" in dp["inputs"]["snippets"].lower()
    assert dp["messages"] == [{"role": "user", "content": rows[0]["question"]}]
    assert "old1" in state["deleted"]
