"""Demo judge: run it on the bot's span (evaluate), route failures to the review queue,
and read evaluations stored on a trace (MCP list_traces; REST has no eval values)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from demo.toqan import ToqanAPI, ToqanError

NOT_INDEXED_HINT = "span ainda não indexado no Toqan, tente de novo em alguns segundos"

PASS_SCORE = 4


@dataclass
class Evaluation:
    id: str
    evaluator_id: str
    value: object
    passed: bool | None
    explanation: str | None
    annotator_kind: str
    key: str | None = None  # human annotations: definition key (field name unverified live)


def find_evaluations(api: ToqanAPI, trace_id: str) -> list[Evaluation]:
    since = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = api.mcp("list_traces", {"trace_id": trace_id, "start_time_after": since})
    items = out.get("items") or []
    if not items:
        return []
    raw = ((items[0].get("attributes") or {}).get("orq") or {}).get("evaluations") or []
    return [
        Evaluation(
            e["id"],
            e.get("evaluator_id", ""),
            e.get("value"),
            e.get("passed"),
            e.get("explanation"),
            (e.get("annotator") or {}).get("kind", ""),
            e.get("key"),
        )
        for e in raw
    ]


def passed(ev: Evaluation) -> bool:
    # Score wins: the demo judge never blocks, so Toqan records passed=True whatever the score.
    if isinstance(ev.value, (int, float)) and not isinstance(ev.value, bool):
        return ev.value >= PASS_SCORE
    return bool(ev.passed)


def evaluate(api: ToqanAPI, trace_id: str, span_id: str, judge_id: str,
             retries: int = 10, backoff_s: float = 2.0, sleep=time.sleep) -> Evaluation:
    """Run the judge on the bot's span. The score comes back here but is NOT stored on that trace
    (Toqan /responses ignores per-request guardrails and automations can't apply evaluators yet)."""
    # a fresh span takes 5–20 s to be ready: 404 "trace (span) not found" / "source span payload has expired",
    # 400 "trace has no supported execution to evaluate" — all transient, retried
    for attempt in range(retries + 1):
        try:
            r = api.post(f"/v3/traces/{trace_id}/spans/{span_id}/evaluate", {"evaluator_id": judge_id})
            break
        except ToqanError as e:
            not_ready = e.status == 404 or "no supported execution" in e.body
            if not not_ready or attempt == retries:
                raise ToqanError(e.status, e.body, e.hint or (NOT_INDEXED_HINT if not_ready else None)) from None
            sleep(backoff_s)
    return Evaluation("", r.get("evaluator_id", judge_id), r.get("value"), r.get("passed"), r.get("explanation"), "llm")


def judge_and_route(api: ToqanAPI, trace_id: str, span_id: str, judge_id: str, queue_id: str | None):
    """Judge the answer; failed ones (score < 4) go to the review queue via API. Returns (evaluation, queued)."""
    ev = evaluate(api, trace_id, span_id, judge_id)
    queued = bool(queue_id) and not passed(ev)
    if queued:
        api.add_queue_items(queue_id, [{"trace_id": trace_id, "span_id": span_id}])
    return ev, queued
