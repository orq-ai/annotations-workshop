"""Extra — Agent Deployment: o sistema de chamados chama o agente, sem ninguém no chat.
O juiz dá nota a cada triagem; nota < 4 ou JSON inválido entra na mesma fila de revisão.

uv run scripts/06_deployment.py             # os 5 chamados de data/chamados.jsonl
uv run scripts/06_deployment.py --limit 1
uv run scripts/06_deployment.py --review-all  # todas entram na fila, para uma pessoa conferir também o juiz
"""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console
from rich.table import Table

from demo.checks import queue_name
from demo.config import Config
from demo.runs import append_jsonl, new_run_id, read_jsonl, run_path
from demo.toqan import ToqanAPI, run_cli
from demo.triage import DEPLOYMENT, JUDGE, LABELS, run_case


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int)
    p.add_argument("--review-all", action="store_true")
    args = p.parse_args()

    cfg = Config.load()
    api = ToqanAPI(cfg)
    c = Console()
    judge_id = api.mcp("get_llm_eval", {"key": cfg.name(JUDGE)})["_id"]
    queue = api.find_queue(queue_name(cfg))
    cases = read_jsonl(Path("data/chamados.jsonl"))[: args.limit]
    run_id = new_run_id()
    out = run_path(run_id, "triagem")  # not a chat run: 02, 03 and 04 leave it alone

    with c.status(f"mandando {len(cases)} chamados para {cfg.name(DEPLOYMENT)}…"):
        with ThreadPoolExecutor(3) as pool:  # the deployment accepts 3 at a time
            queue_id = queue["_id"] if queue else None
            rows = list(pool.map(lambda x: run_case(x, api, cfg, run_id, judge_id, queue_id, args.review_all), cases))

    t = Table(title=f"triagem — run {run_id}")
    for col in ("chamado", *LABELS, "juiz"):
        t.add_column(col)
    for r in rows:
        append_jsonl(out, r)
        got = r.get("triage") or {}
        labels = [f"{got.get(k, '—')}" + ("" if got.get(k) == r["expected"][k] else f" [yellow](esperado: {r['expected'][k]})[/]")
                  for k in LABELS]
        verdict = f"✘ {r['error']}" if "error" in r else "JSON inválido" if r["triage"] is None else f"{r['score']} {'✔' if r['passed'] else '✘'}"
        t.add_row(r["ticket"].partition("\n")[2][:45], *labels, verdict + (" → fila" if r.get("queued") else ""))
    c.print(t)
    for r in rows:
        if r.get("triage"):
            c.print(f"[bold]{r['id']}[/] rascunho: {r['triage']['rascunho_resposta']}")
    print(f"salvo em {out}  ·  filtro no Toqan: metadata.demo_run = {run_id}")


if __name__ == "__main__":
    run_cli(main)
