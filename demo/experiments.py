"""Experimento: prompt v1 vs v2 no dataset de referência, julgado pelo mesmo juiz."""

from __future__ import annotations

import time
from pathlib import Path

from demo.config import Config
from demo.toqan import ToqanAPI

DONE = {"completed", "failed", "cancelled", "error"}


def experiment_spec(cfg: Config, dataset_id: str, judge_id: str) -> dict:
    def column(version: str) -> dict:
        base = Path(f"prompts/bot_{version}.txt").read_text()
        # same snippets per row for both variants: they come from the datapoint inputs
        return {"model": cfg.model, "instructions": f"{base}\n\nTrechos da central de ajuda:\n{{{{snippets}}}}", "input": "{{question}}"}

    return {
        "key": cfg.name("bot-v1-vs-v2"),
        "dataset": {"id": dataset_id},
        "task": {"type": "prompt", "models": [column("v1"), column("v2")]},
        "evaluators": [{"id": judge_id}],
    }


def run_experiment(api: ToqanAPI, spec: dict, timeout_s: float = 600, poll_s: float = 10, sleep=time.sleep) -> dict:
    exp = api.mcp("create_experiment", {"experiment": spec, "auto_run": True})
    exp_id = exp.get("_id") or exp.get("id")
    waited = 0.0
    while True:
        runs = api.mcp("list_experiment_runs", {"sheet_id": exp_id}).get("data") or []
        run = runs[0] if runs else {}
        if str(run.get("status", "")).lower() in DONE or waited + poll_s > timeout_s:
            break
        sleep(poll_s)
        waited += poll_s
    run_id = run.get("_id") or run.get("id")
    detail = api.mcp("get_experiment_run", {"experiment_id": exp_id, "run_id": run_id}) if run_id else {}
    return {"experiment_id": exp_id, "run": detail}
