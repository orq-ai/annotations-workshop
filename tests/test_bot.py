import json
from collections import Counter

import httpx

from demo.bot import Snippet, ask, load_kb, retrieve
from tests.conftest import Recorder

KB = [
    Snippet("reembolso", "Reembolso", "O reembolso é feito em até 7 dias."),
    Snippet("transferencia", "Transferência de ingresso", "Para transferir o ingresso, abra Meus ingressos."),
    Snippet("nota", "Nota fiscal", "A nota fiscal é emitida pelo produtor."),
]

# Shape copied from a live Toqan /v3/router/responses call: reasoning item, then the message.
OK = {"output": [{"type": "reasoning", "encrypted_content": "x"},
                 {"type": "message", "content": [{"type": "output_text", "text": "Olá!"}]}]}
HEADERS = {"x-toqan-trace-id": "t1", "x-toqan-trace-span-id": "s1"}


def test_retrieve_ranks_by_overlap():
    assert retrieve("como transferir meu ingresso", KB)[0].id == "transferencia"


def test_retrieve_ignores_accents():
    assert retrieve("REEMBOLSO", KB)[0].id == "reembolso"
    assert retrieve("transferencia", KB)[0].id == "transferencia"


def test_retrieve_no_overlap_returns_empty():
    assert retrieve("xyz qwerty", KB) == []


def test_ask_reads_trace_headers(cfg):
    rec = Recorder(lambda r: httpx.Response(200, json=OK, headers=HEADERS))
    a = ask("reembolso?", cfg, "run1", "script", client=rec.client())
    assert (a.trace_id, a.span_id, a.answer, a.blocked) == ("t1", "s1", "Olá!", False)


def test_ask_sends_demo_metadata(cfg):
    rec = Recorder(lambda r: httpx.Response(200, json=OK, headers=HEADERS))
    ask("reembolso?", cfg, "run1", "chat-page", client=rec.client())
    body = rec.json_bodies()[0]
    assert body["metadata"] == {"demo": "true", "demo_run": "run1", "source": "chat-page", "prompt_version": "v1"}
    assert "guardrails" not in body  # ignored by /responses; the judge runs separately (demo.judge.evaluate)
    assert rec.requests[0].url.path == "/br/v3/router/responses"
    assert body["input"] == "reembolso?"


def test_ask_puts_snippets_in_system_prompt(cfg):
    rec = Recorder(lambda r: httpx.Response(200, json=OK, headers=HEADERS))
    a = ask("reembolso", cfg, "run1", "script", client=rec.client())
    assert "7 dias" in rec.json_bodies()[0]["instructions"]
    assert a.snippets[0].id == "reembolso"


def test_ask_guardrail_block_returns_blocked_answer(cfg):
    body = {"error": {"message": "Request blocked by guardrail sympla-block-br-pii"}}
    rec = Recorder(lambda r: httpx.Response(400, json=body, headers=HEADERS))
    a = ask("meu cpf é 123.456.789-00", cfg, "run1", "script", client=rec.client())
    assert a.blocked is True and "bloqueado" in a.answer


def test_questions_file_has_all_kinds():
    rows = [json.loads(line) for line in open("data/questions.jsonl")]
    kinds = Counter(r["kind"] for r in rows)
    assert set(kinds) == {"na-base", "ambígua", "fora-da-base", "várias-partes"}
    assert min(kinds.values()) >= 2
    assert len({r["id"] for r in rows}) == len(rows)


def test_kb_loads():
    assert len(load_kb()) >= 12


def test_ask_block_without_word_guardrail_still_friendly(cfg):
    rec = Recorder(lambda r: httpx.Response(400, json={"error": {"message": "Request blocked by policy"}}, headers=HEADERS))
    assert ask("meu cartão 4111", cfg, "run1", "script", client=rec.client()).blocked is True


def test_ask_joins_all_output_text_parts(cfg):
    out = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "a"}, {"type": "output_text", "text": "b"}]}]}
    rec = Recorder(lambda r: httpx.Response(200, json=out, headers=HEADERS))
    assert ask("x", cfg, "run1", "script", client=rec.client()).answer == "ab"
