"""Passo 1 — perguntas de clientes vão para o bot (cada uma vira um trace no Toqan);
o juiz dá nota a cada resposta e as reprovadas (nota < 4) entram na fila de revisão.

uv run scripts/01_traffic.py              # 10 perguntas
uv run scripts/01_traffic.py --limit 3
uv run scripts/01_traffic.py --all        # as 25
uv run scripts/01_traffic.py --prompt v2  # versão melhorada do prompt
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from rich.console import Console
from rich.table import Table

from demo.bot import ask
from demo.checks import judge_key, queue_name
from demo.judge import judge_and_route, passed
from demo.config import Config
from demo.toqan import ToqanAPI, ToqanError, run_cli
from demo.runs import append_jsonl, new_run_id, run_path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--all", action="store_true")
    p.add_argument("--prompt", default="v1", choices=["v1", "v2"])
    args = p.parse_args()

    cfg = Config.load()
    api = ToqanAPI(cfg)
    judge_id = api.mcp("get_llm_eval", {"key": judge_key(cfg)})["_id"]
    queue = api.find_queue(queue_name(cfg))
    rows = [json.loads(line) for line in Path("data/questions.jsonl").read_text().splitlines() if line.strip()]
    rows = rows if args.all else rows[: args.limit]
    run_id = new_run_id()
    out = run_path(run_id)

    table = Table(title=f"run {run_id} — prompt {args.prompt}")
    for col in ("id", "pergunta", "trace", "juiz"):
        table.add_column(col)
    with Console().status("perguntando ao bot e chamando o juiz…"):
        for q in rows:
            try:
                a = ask(q["question"], cfg, run_id, "script", args.prompt)
            except (ToqanError, httpx.HTTPError) as e:  # one bad call must not kill the live run
                table.add_row(q["id"], q["question"][:50], f"✘ {getattr(e, 'hint', None) or str(e)[:40]}")
                continue
            row = {"question_id": q["id"], "question": a.question, "answer": a.answer,
                   "trace_id": a.trace_id, "span_id": a.span_id}
            verdict = "bloqueado" if a.blocked else "—"
            if a.trace_id and a.span_id and not a.blocked:
                try:
                    ev, queued = judge_and_route(api, a.trace_id, a.span_id, judge_id, queue["_id"] if queue else None)
                    row |= {"score": ev.value, "passed": passed(ev), "explanation": ev.explanation, "queued": queued}
                    verdict = f"{ev.value} {'✔' if passed(ev) else '✘ → fila' if queued else '✘'}"
                except (ToqanError, httpx.HTTPError) as e:
                    row["judge_error"] = str(e)[:500]
                    verdict = f"✘ juiz: {getattr(e, 'hint', None) or str(e)[:30]}"
            append_jsonl(out, row)
            table.add_row(q["id"], q["question"][:50], (a.trace_id or "—")[:12], verdict)
    Console().print(table)
    print(f"salvo em {out}  ·  filtro no Toqan: metadata.demo_run = {run_id}")


if __name__ == "__main__":
    run_cli(main)
