"""Passo 3 — anotar pela API: o atendente revisa respostas na ferramenta da própria Sympla.

uv run scripts/03_annotate_api.py                 # último run
uv run scripts/03_annotate_api.py --run runs/X.jsonl

Anota 3 respostas (qualidade + problemas + resposta ideal) e corrige uma nota do juiz.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console

from demo.annotations import correction, post_annotations, standard
from demo.checks import judge_key
from demo.config import Config
from demo.judge import find_evaluations, judge_result, passed
from demo.runs import latest_run, read_jsonl
from demo.toqan import ToqanAPI, ToqanError, run_cli

IDENTITY = "atendente-demo"
# Exemplo do que um atendente marcaria; numa integração real vem da tela do atendente.
SAMPLES = [
    ("correta", [], None),
    ("parcial", ["faltou passo"], "Explicar também onde fica o botão e o prazo para o destinatário aceitar."),
    ("errada", ["inventou informação", "fora da base"], "Não sei responder isso; fale com o produtor do evento pela página do evento."),
]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", type=Path)
    args = p.parse_args()
    run = args.run or latest_run()
    if not run:
        sys.exit("nenhum run em runs/ — rode scripts/01_traffic.py primeiro")

    cfg = Config.load()
    api = ToqanAPI(cfg)
    c = Console()
    log = run.with_suffix(".annotations.jsonl")
    rows = [r for r in read_jsonl(run) if r.get("trace_id") and r.get("span_id")]

    def send(row, entries, title):
        path = f"/v2/traces/{row['trace_id']}/spans/{row['span_id']}/annotation"
        try:
            body, status = post_annotations(api, row["trace_id"], row["span_id"], entries, IDENTITY, log=log)
        except ToqanError as e:
            c.print(f"[red]✘ {title}: {e.status}[/] {e.hint or e.body[:200]}")
            return False
        c.print(f"[bold]{title}[/]  POST {path} → {status}")
        c.print_json(json.dumps(body, ensure_ascii=False))
        return True

    for row, (quality, problems, ideal) in zip(rows, SAMPLES):
        entries = [standard(cfg.name("qualidade"), quality)]
        if problems:
            entries.append(standard(cfg.name("problemas"), problems))
        if ideal:
            entries.append(standard(cfg.name("resposta-ideal"), ideal))
        send(row, entries, f"anotação · {row['question'][:50]}")

    judge_id = api.mcp("get_llm_eval", {"key": judge_key(cfg)})["_id"]
    for row in rows:
        ev = judge_result(find_evaluations(api, row["trace_id"]), judge_id)
        if not ev:
            continue
        flipped = 2 if passed(ev) else 5
        why = f"Atendente discorda do juiz (nota {ev.value} → {flipped}): revisão humana da resposta."
        send(row, [correction(ev.id, flipped, why)], f"correção do juiz · {row['question'][:50]}")
        break
    else:
        c.print("nenhum resultado do juiz ainda — rode de novo em alguns segundos para a correção")
    print(f"log local: {log}")


if __name__ == "__main__":
    run_cli(main)
