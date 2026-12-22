"""Triagem de chamados: outro sistema chama um Agent Deployment do Toqan e recebe JSON, sem ninguém no chat."""

from __future__ import annotations

import json

import httpx

from demo.bot import BotAnswer, ask_agent
from demo.config import Config
from demo.judge import evaluate, passed
from demo.toqan import ToqanAPI, ToqanError

DEPLOYMENT = "triagem-suporte@triagem-webhook"  # <agent>@<deployment key>; the demo- prefix comes from cfg.name
JUDGE = "judge-atendimento-kb"  # reads the agent's knowledge base results
LABELS = {
    "categoria": {"ingresso", "reembolso", "pagamento", "conta", "evento", "outro"},
    "urgencia": {"baixa", "media", "alta"},
    "fila": {"autoatendimento", "atendente", "produtor"},
}
HINTS = {
    "deployment_paused": "o deployment está em pausa: no Toqan Studio, abra Chamado novo e reative",
    "429": "limite do deployment atingido (3 ao mesmo tempo, 60 por hora); espere ou aumente no Toqan Studio",
}


def parse_triage(text: str) -> dict | None:
    """The agent's JSON, or None. Only its instructions ask for JSON (no schema), so check it before using it."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("rascunho_resposta"), str):
        return None
    ok = all(isinstance(data.get(k), str) and data[k] in allowed for k, allowed in LABELS.items())
    return data if ok else None


def triage(ticket: str, cfg: Config, run_id: str, client: httpx.Client | None = None) -> tuple[BotAnswer, dict | None]:
    try:
        a = ask_agent(ticket, cfg, run_id, "helpdesk", client or httpx.Client(timeout=120), agent=DEPLOYMENT)
    except ToqanError as e:
        hint = next((h for k, h in HINTS.items() if k in e.body or k == str(e.status)), e.hint)
        raise ToqanError(e.status, e.body, hint) from None
    return a, parse_triage(a.answer)


def run_case(case: dict, api: ToqanAPI, cfg: Config, run_id: str, judge_id: str, queue_id: str | None,
             review_all: bool = False) -> dict:
    """Triage one ticket, judge it and queue it for a person if it failed. Never raises on Toqan/network errors."""
    # "ticket", not "question": scripts 03 and 04 are for chat answers and must not pick these up
    row = {"id": case["id"], "ticket": case["ticket"], "expected": {k: case[k] for k in LABELS}}
    try:
        a, data = triage(case["ticket"], cfg, run_id, api.http)
        row |= {"answer": a.answer, "triage": data, "trace_id": a.trace_id, "span_id": a.span_id}
        if a.blocked or not (a.trace_id and a.span_id):
            return row | {"error": "bloqueado pelo guardrail" if a.blocked else "sem trace"}
        ok = False  # invalid JSON fails without asking the judge
        if data is not None:
            ev = evaluate(api, a.trace_id, a.span_id, judge_id)
            ok = passed(ev)
            row |= {"score": ev.value, "passed": ok, "explanation": ev.explanation}
        if queue_id and (review_all or not ok):
            api.add_queue_items(queue_id, [{"trace_id": a.trace_id, "span_id": a.span_id}])
            row["queued"] = True
    except (ToqanError, httpx.HTTPError) as e:  # one bad call must not kill the live run
        row["error"] = getattr(e, "hint", None) or str(e)[:200]
    return row
