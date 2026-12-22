import json
from pathlib import Path

import httpx
import pytest

from demo.runs import read_jsonl
from demo.toqan import ToqanAPI, ToqanError
from demo.triage import LABELS, parse_triage, run_case, triage
from tests.conftest import Recorder

GOOD = {"categoria": "ingresso", "urgencia": "alta", "fila": "atendente", "motivo": "hoje",
        "rascunho_resposta": "Sinto muito!", "artigos": ["Ingresso não chegou"]}


def reply(text):
    return httpx.Response(200, json={"output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]},
                          headers={"x-toqan-trace-id": "t1", "x-toqan-trace-span-id": "s1"})


def test_triage_calls_the_deployment(cfg):
    rec = Recorder(lambda r: reply(json.dumps(GOOD)))
    a, data = triage("Chamado #1", cfg, "run1", client=rec.client())
    body = rec.json_bodies()[0]
    assert rec.requests[0].url.path == "/br/v3/router/responses"
    assert body["model"] == "agent/demo-triagem-suporte@triagem-webhook"
    assert body["metadata"] == {"demo": "true", "demo_run": "run1", "source": "helpdesk"}
    assert (a.trace_id, a.span_id, data) == ("t1", "s1", GOOD)


@pytest.mark.parametrize("text", ["não sei", "[]", "{}", json.dumps({**GOOD, "fila": "chefe"}),
                                  json.dumps({**GOOD, "fila": ["atendente"]}), json.dumps({**GOOD, "rascunho_resposta": None})])
def test_parse_rejects_what_a_system_cannot_use(text):
    assert parse_triage(text) is None


@pytest.mark.parametrize("status, body, word", [(409, '{"code":"deployment_paused"}', "pausa"), (429, "{}", "limite")])
def test_deployment_errors_say_what_to_do(cfg, status, body, word):
    rec = Recorder(lambda r: httpx.Response(status, text=body))
    with pytest.raises(ToqanError) as e:
        triage("oi", cfg, "run1", client=rec.client())
    assert word in e.value.hint


def test_ticket_file_uses_valid_labels():
    cases = read_jsonl(Path("data/chamados.jsonl"))
    assert len(cases) == 5
    assert all(c[k] in allowed for c in cases for k, allowed in LABELS.items())


@pytest.mark.parametrize("text, score, review_all, queued", [
    (json.dumps(GOOD), 5, False, False),
    (json.dumps(GOOD), 2, False, True),
    (json.dumps(GOOD), 5, True, True),
    ("não sei", None, False, True),  # invalid JSON: a person sees it, the judge is not asked
])
def test_run_case_queues_what_a_person_must_see(cfg, text, score, review_all, queued):
    def handle(r):
        if r.url.path.endswith("/responses"):
            return reply(text)
        if r.url.path.endswith("/evaluate"):
            assert score is not None
            return httpx.Response(200, json={"value": score, "explanation": "x"})
        assert json.loads(r.content) == {"items": [{"trace_id": "t1", "span_id": "s1"}]}
        return httpx.Response(200, json=[])

    rec = Recorder(handle)
    case = {"id": "c1", "ticket": "oi", "categoria": "ingresso", "urgencia": "alta", "fila": "atendente"}
    row = run_case(case, ToqanAPI(cfg, client=rec.client()), cfg, "run1", "j1", "q1", review_all)
    assert "error" not in row
    assert row.get("queued", False) is queued
    assert any(r.url.path.endswith("/items") for r in rec.requests) is queued


def test_run_case_keeps_going_when_paused(cfg):
    rec = Recorder(lambda r: httpx.Response(409, text="deployment_paused"))
    case = {"id": "c1", "ticket": "oi", "categoria": "ingresso", "urgencia": "alta", "fila": "atendente"}
    assert "pausa" in run_case(case, ToqanAPI(cfg, client=rec.client()), cfg, "run1", "j1", "q1")["error"]
