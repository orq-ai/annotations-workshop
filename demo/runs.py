"""Arquivos de execução (runs/) e snapshots do ensaio (runs/snapshot/)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

RUNS = Path("runs")
SNAPSHOTS = RUNS / "snapshot"


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def run_path(run_id: str, kind: str = "") -> Path:
    return RUNS / (f"{run_id}.{kind}.jsonl" if kind else f"{run_id}.jsonl")


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def latest_run(base: Path = RUNS) -> Path | None:
    files = sorted(p for p in base.glob("*.jsonl") if p.name.count(".") == 1)
    return files[-1] if files else None


def save_snapshot(name: str, data, base: Path = SNAPSHOTS) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_snapshot(name: str, base: Path = SNAPSHOTS):
    path = base / f"{name}.json"
    if not path.exists():
        raise SystemExit(f"sem snapshot {path} — no ensaio, rode o script com --save-snapshot")
    return json.loads(path.read_text(encoding="utf-8"))
