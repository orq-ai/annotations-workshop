"""Dataset de referência: golden.jsonl + respostas ideais vindas da revisão humana."""

from __future__ import annotations

import unicodedata
from pathlib import Path

from demo.bot import format_snippets, search_kb
from demo.config import Config
from demo.judge import find_evaluations
from demo.runs import read_jsonl
from demo.toqan import ToqanAPI

PROJECT_PATH = "Sympla - Stage"
IDEAL_SUFFIX = "resposta-ideal"


def _norm(q: str) -> str:
    q = unicodedata.normalize("NFKD", q).encode("ascii", "ignore").decode().lower()
    return " ".join(q.split()).rstrip("?!. ")


def _run_files(log: Path) -> list[Path]:
    """Where the log's questions are: a script run (X.jsonl) or a chat-page session (X.page.jsonl)."""
    return [log.with_name(log.name.replace(".annotations.jsonl", ext)) for ext in (".jsonl", ".page.jsonl")]


def _questions(run_files) -> dict[str, str]:
    return {r["trace_id"]: r["question"] for f in run_files if f.exists() for r in read_jsonl(f) if r.get("trace_id")}


def _from_toqan(api: ToqanAPI, run_files) -> list[tuple[str, str]]:
    out = []
    for trace_id, question in _questions(run_files).items():
        for e in find_evaluations(api, trace_id):
            # ponytail: demo-resposta-ideal is the project's only text definition; with a second one, map human_review_id
            if e.free_text and isinstance(e.value, str):
                out.append((question, e.value))
    return out


def _from_logs(logs) -> list[tuple[str, str]]:
    out = []
    for log in logs:
        questions = _questions(_run_files(log))
        for row in read_jsonl(log):
            for e in row["entries"]:
                if (e.get("key") or "").endswith(IDEAL_SUFFIX) and row["trace_id"] in questions:
                    out.append((questions[row["trace_id"]], e["value"]))
    return out


def golden_rows(golden_path: Path, annotation_logs: list[Path], api: ToqanAPI | None = None, run_files=()) -> list[dict]:
    rows: dict[str, dict] = {}
    for g in read_jsonl(golden_path):
        rows.setdefault(_norm(g["question"]), {**g, "source": "golden"})
    reviewed = _from_toqan(api, run_files) if api and run_files else []
    # Toqan last, so it wins; the logs cover annotations Toqan has not indexed yet
    for question, ideal in _from_logs(annotation_logs) + reviewed:
        key = _norm(question)
        rows[key] = {"question": rows.get(key, {}).get("question", question), "expected_output": ideal, "source": "revisão"}
    return list(rows.values())


def _dataset_id(api: ToqanAPI, name: str) -> str:
    found = api.mcp("search_entities", {"type": "dataset", "query": name}).get("data") or []
    match = next((d for d in found if d.get("display_name") == name), None)
    return (match or api.mcp("create_dataset", {"display_name": name, "path": PROJECT_PATH}))["_id"]


def sync_dataset(api: ToqanAPI, cfg: Config, rows: list[dict]) -> int:
    """Replace the dataset's rows with `rows` (delete + create keeps reruns idempotent)."""
    ds = _dataset_id(api, cfg.name("atendimento-golden"))
    # before deleting: a failed knowledge base search must not leave the dataset empty
    points = [
        {
            "inputs": {"question": r["question"], "snippets": format_snippets(search_kb(api, cfg, r["question"]))},
            "messages": [{"role": "user", "content": r["question"]}],
            "expected_output": r["expected_output"],
        }
        for r in rows
    ]
    while old := (api.mcp("list_datapoints", {"dataset_id": ds, "limit": 25}).get("data") or []):
        api.mcp("delete_datapoints", {"dataset_id": ds, "datapoint_ids": [d["_id"] for d in old]})
    for i in range(0, len(points), 100):
        api.mcp("create_datapoints", {"dataset_id": ds, "datapoints": points[i : i + 100]})
    return len(points)
