"""Anotações humanas via API: padrão (key de uma definição) ou correção (de uma avaliação do juiz)."""

from __future__ import annotations

import time
from pathlib import Path

from demo.runs import append_jsonl
from demo.toqan import ToqanAPI, ToqanError

MAX_ENTRIES = 10
MAX_TEXT = 3000
NOT_INDEXED_HINT = "span ainda não indexado, tente de novo em alguns segundos"
NO_DEFINITION_HINT = "definição de anotação não existe no projeto — crie na UI (Annotations) e rode de novo"


def standard(key: str, value) -> dict:
    return {"key": key, "value": value}


def correction(parent_annotation_id: str, value, explanation: str | None = None) -> dict:
    entry = {"parent_annotation_id": parent_annotation_id, "value": value}
    if explanation is not None:
        entry["explanation"] = explanation
    return entry


def build_body(entries: list[dict], identity_id: str | None = None) -> dict:
    if not 1 <= len(entries) <= MAX_ENTRIES:
        raise ValueError(f"mande de 1 a {MAX_ENTRIES} anotações por vez (recebi {len(entries)})")
    for e in entries:
        if "key" in e and "parent_annotation_id" in e:
            raise ValueError("uma anotação tem `key` (padrão) ou `parent_annotation_id` (correção), não os dois")
        if e.get("value") == []:
            raise ValueError("lista vazia não vale; para 'nenhum problema' simplesmente não mande essa anotação")
        for text in (e.get("value"), e.get("explanation")):
            if isinstance(text, str) and len(text) > MAX_TEXT:
                raise ValueError(f"texto com {len(text)} caracteres; o limite é {MAX_TEXT}")
    body = {"annotations": entries}
    if identity_id:
        body["metadata"] = {"identity_id": identity_id}
    return body


def post_annotations(
    api: ToqanAPI,
    trace_id: str,
    span_id: str,
    entries: list[dict],
    identity_id: str | None = None,
    retries: int = 5,
    backoff_s: float = 2.0,
    sleep=time.sleep,
    log: Path | None = None,
) -> tuple[dict, int]:
    body = build_body(entries, identity_id)
    path = f"/v2/traces/{trace_id}/spans/{span_id}/annotation"
    for attempt in range(retries + 1):
        try:
            api.post(path, body)
            break
        except ToqanError as e:
            if e.status != 404:
                raise
            if "human review" in e.body.lower():
                raise ToqanError(404, e.body, NO_DEFINITION_HINT) from None
            if attempt == retries:
                raise ToqanError(404, e.body, NOT_INDEXED_HINT) from None
            sleep(backoff_s)
    if log:
        append_jsonl(log, {"trace_id": trace_id, "span_id": span_id, "entries": entries})
    return body, 200
