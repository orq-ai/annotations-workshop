"""Passo 1 — manda perguntas de clientes para o bot (cada uma vira um trace no Toqan).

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
from demo.config import Config
from demo.toqan import ToqanError, run_cli
from demo.runs import append_jsonl, new_run_id, run_path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--all", action="store_true")
    p.add_argument("--prompt", default="v1", choices=["v1", "v2"])
    args = p.parse_args()

    cfg = Config.load()
    rows = [json.loads(line) for line in Path("data/questions.jsonl").read_text().splitlines() if line.strip()]
    rows = rows if args.all else rows[: args.limit]
    run_id = new_run_id()
    out = run_path(run_id)

    table = Table(title=f"run {run_id} — prompt {args.prompt}")
    for col in ("id", "pergunta", "trace"):
        table.add_column(col)
    with Console().status("perguntando ao bot…"):
        for q in rows:
            try:
                a = ask(q["question"], cfg, run_id, "script", args.prompt)
            except (ToqanError, httpx.HTTPError) as e:  # one bad call must not kill the live run
                table.add_row(q["id"], q["question"][:50], f"✘ {getattr(e, 'hint', None) or str(e)[:40]}")
                continue
            append_jsonl(
                out,
                {
                    "question_id": q["id"],
                    "question": a.question,
                    "answer": a.answer,
                    "trace_id": a.trace_id,
                    "span_id": a.span_id,
                },
            )
            table.add_row(q["id"], q["question"][:50], (a.trace_id or "—")[:12] + ("  (bloqueado)" if a.blocked else ""))
    Console().print(table)
    print(f"salvo em {out}  ·  filtro no Toqan: metadata.demo_run = {run_id}")


if __name__ == "__main__":
    run_cli(main)
