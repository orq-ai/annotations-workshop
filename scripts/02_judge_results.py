"""Passo 2 — o que o juiz (LLM-as-a-judge) achou de cada resposta, e o que caiu na fila.

uv run scripts/02_judge_results.py                   # último run
uv run scripts/02_judge_results.py --run runs/X.jsonl
uv run scripts/02_judge_results.py --save-snapshot   # guarda o resultado para o plano B
uv run scripts/02_judge_results.py --snapshot        # plano B: mostra o resultado guardado, sem rede
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console
from rich.table import Table

from demo.checks import judge_key, queue_name
from demo.config import Config
from demo.judge import judge_all, passed
from demo.runs import latest_run, load_snapshot, read_jsonl, save_snapshot
from demo.toqan import ToqanAPI, run_cli


def collect(run: Path) -> dict:
    cfg = Config.load()
    api = ToqanAPI(cfg)
    judge_id = api.mcp("get_llm_eval", {"key": judge_key(cfg)})["_id"]
    rows = []
    run_rows = read_jsonl(run)
    with Console().status("esperando o juiz (até 2 min no total)…"):
        found = judge_all(api, [r["trace_id"] for r in run_rows if r.get("trace_id")], judge_id)
        for r in run_rows:
            ev = found.get(r.get("trace_id"))
            rows.append(
                {
                    "question": r["question"],
                    "trace_id": r.get("trace_id"),
                    "value": ev.value if ev else None,
                    "passed": passed(ev) if ev else None,
                    "explanation": ev.explanation if ev else None,
                }
            )
    q = api.find_queue(queue_name(cfg))
    items = api.queue_items(q["_id"]) if q else []
    in_queue = {i.get("trace_id") for i in items}
    return {"run": run.name, "rows": rows, "queue": queue_name(cfg), "queue_count": len(items),
            "in_queue": [r["trace_id"] for r in rows if r["trace_id"] in in_queue]}


def show(data: dict) -> None:
    t = Table(title=f"juiz — {data['run']}")
    for col in ("pergunta", "nota", "aprovada?", "explicação"):
        t.add_column(col)
    for r in data["rows"]:
        ok = {True: "[green]sim[/]", False: "[red]não[/]", None: "sem resultado ainda"}[r["passed"]]
        t.add_row(r["question"][:45], str(r["value"] if r["value"] is not None else "—"), ok, (r["explanation"] or "")[:90])
    c = Console()
    c.print(t)
    c.print(f"fila {data['queue']}: {data['queue_count']} itens · deste run: {len(data['in_queue'])}")
    for tid in data["in_queue"]:
        c.print(f"  • {tid}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", type=Path)
    p.add_argument("--snapshot", action="store_true")
    p.add_argument("--save-snapshot", action="store_true")
    args = p.parse_args()
    if args.snapshot:
        return show(load_snapshot("judge"))
    run = args.run or latest_run()
    if not run:
        sys.exit("nenhum run em runs/ — rode scripts/01_traffic.py primeiro")
    data = collect(run)
    show(data)
    if args.save_snapshot:
        print(f"snapshot salvo em {save_snapshot('judge', data)}")


if __name__ == "__main__":
    run_cli(main)
