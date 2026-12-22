"""Verificação do setup da demo (usado por scripts/00_check.py)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from demo.bot import KB_NAME, find_kb, load_kb
from demo.config import Config
from demo.toqan import ToqanAPI, ToqanError

ANNOTATION_KEYS = ("qualidade", "problemas", "resposta-ideal")
EMBEDDING = "openai/text-embedding-3-small"  # must be enabled in the workspace
QUEUE_DESCRIPTION = "Respostas reprovadas pelo juiz de atendimento (demo)"


@dataclass
class CheckItem:
    name: str
    ok: bool | None  # None = só dá para conferir na UI
    detail: str


def queue_name(cfg: Config) -> str:
    return cfg.name("qualidade-atendimento")


def judge_key(cfg: Config) -> str:
    return cfg.name("judge-atendimento")


PROBE_RUN = "probe-0"  # trace da demo criado no Task 0 (docs/api-notes.md)


def _probe_span(api: ToqanAPI) -> tuple[str, str] | None:
    """Acha um span real da demo para testar as definições de anotação."""
    now = datetime.now(timezone.utc)
    body = {
        "from": (now - timedelta(days=30)).isoformat(),
        "to": now.isoformat(),
        "filters": [{"field": "metadata.demo_run", "op": "eq", "values": [PROBE_RUN]}],
        "limit": 1,
    }
    data = api.post("/v3/traces/search", body).get("data", [])
    return (data[0]["trace_id"], data[0]["span_id"]) if data else None


def _definition_exists(api: ToqanAPI, span: tuple[str, str], key: str) -> bool:
    """Não há API que liste definições. DELETE de uma chave num span da demo:
    se a definição não existe a API responde "No human reviews found for keys".
    DELETE e não POST: o probe nunca grava anotação. # ponytail: apaga anotações
    dessa chave no trace probe-0, que é só da demo."""
    trace_id, span_id = span
    try:
        api.delete(f"/v2/traces/{trace_id}/spans/{span_id}/annotation", {"keys": [key]})
    except ToqanError as e:
        return not (e.status == 404 and "No human reviews found" in e.body)
    return True


def create_kb(api: ToqanAPI, cfg: Config) -> dict:
    name = cfg.name(KB_NAME)
    kb = api.post("/v2/knowledge", {"type": "internal", "key": name, "path": "Sympla - Stage", "embedding_model": EMBEDDING,
                                    "description": "Demo: textos da central de ajuda, escritos para a demo"})
    ds = api.post(f"/v2/knowledge/{kb['_id']}/datasources", {"display_name": name})
    chunks = [{"text": f"{s.title}\n{s.text}"} for s in load_kb()]
    api.post(f"/v2/knowledge/{kb['_id']}/datasources/{ds['_id']}/chunks", chunks)
    return kb


def check(api: ToqanAPI, cfg: Config) -> list[CheckItem]:
    try:
        existing = api.find_queue(queue_name(cfg))
    except ToqanError as e:
        return [CheckItem("chave/região", False, e.hint or str(e))]

    items: list[CheckItem] = []
    if existing:
        items.append(CheckItem("fila", True, f"{queue_name(cfg)} ({existing['_id']})"))
    else:
        try:
            q = api.ensure_queue(queue_name(cfg), QUEUE_DESCRIPTION)
        except ToqanError as e:  # e.g. 403: key from another project
            return [CheckItem("chave/região", False, e.hint or str(e))]
        items.append(CheckItem("fila", True, f"{queue_name(cfg)} criada ({q['_id']})"))

    try:
        j = api.mcp("get_llm_eval", {"key": judge_key(cfg)})
        items.append(CheckItem("juiz", True, f"{judge_key(cfg)} ({j.get('_id', '?')})"))
    except ToqanError:
        items.append(
            CheckItem("juiz", False, f"Crie o juiz {judge_key(cfg)} com prompts/judge.txt (UI: Evaluators > Create)")
        )

    kb_name = cfg.name(KB_NAME)
    try:
        kb = find_kb(api, cfg)
        detail = f"{kb_name} ({kb['_id']})" if kb else f"{kb_name} criada ({create_kb(api, cfg)['_id']})"
        items.append(CheckItem("knowledge base", True, detail))
    except ToqanError as e:
        items.append(CheckItem("knowledge base", False, f"{kb_name}: {e.hint or e.body[:200]}"))

    span = _probe_span(api)
    for suffix in ANNOTATION_KEYS:
        key = cfg.name(suffix)
        if span is None:
            items.append(CheckItem(f"anotação {key}", None, f"Sem trace {PROBE_RUN} para testar; confira {key} na UI"))
            continue
        ok = _definition_exists(api, span, key)
        detail = key if ok else f"Crie a definição {key} na UI: Sympla - Stage > Annotations"
        items.append(CheckItem(f"anotação {key}", ok, detail))

    return items


def reset(api: ToqanAPI, cfg: Config) -> list[str]:
    done = []
    q = api.find_queue(queue_name(cfg))
    if q:
        api.clear_queue(q["_id"])
        done.append(f"fila {queue_name(cfg)} esvaziada")
    return done
