"""Read the demo judge's score for a trace (via MCP list_traces; REST has no eval values)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from demo.toqan import ToqanAPI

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


def judge_result(evals: list[Evaluation], judge_id: str) -> Evaluation | None:
    mine = [e for e in evals if e.evaluator_id == judge_id]
    return mine[-1] if mine else None  # ids are random hex; API lists by started_at


def passed(ev: Evaluation) -> bool:
    # Score wins: the demo judge never blocks, so Toqan records passed=True whatever the score.
    if isinstance(ev.value, (int, float)) and not isinstance(ev.value, bool):
        return ev.value >= PASS_SCORE
    return bool(ev.passed)


def wait_for_judge(api, trace_id, judge_id, timeout_s: float = 120, poll_s: float = 5, sleep=time.sleep):
    # ponytail: counts sleep time only, not request latency; fine for a 2-minute demo wait
    waited = 0.0
    while True:
        ev = judge_result(find_evaluations(api, trace_id), judge_id)
        if ev or waited + poll_s > timeout_s:
            return ev
        sleep(poll_s)
        waited += poll_s


def judge_all(api, trace_ids, judge_id, timeout_s: float = 120, poll_s: float = 5, sleep=time.sleep) -> dict:
    """One wait budget for the whole run: after it is spent, each remaining trace gets a single look."""
    slept = [0.0]

    def counting(s):
        slept[0] += s
        sleep(s)

    return {t: wait_for_judge(api, t, judge_id, max(0.0, timeout_s - slept[0]), poll_s, counting) for t in trace_ids}
