"""Passo 4 — a revisão humana vira dataset: golden.jsonl + "resposta ideal" dos atendentes.

uv run scripts/04_dataset.py                  # monta e envia para o dataset demo-atendimento-golden
uv run scripts/04_dataset.py --save-snapshot  # guarda as linhas para o plano B
uv run scripts/04_dataset.py --snapshot       # plano B: mostra as linhas guardadas, sem rede
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console
from rich.table import Table

from demo.config import Config
from demo.datasets import golden_rows, sync_dataset
from demo.runs import RUNS, latest_run, load_snapshot, save_snapshot
from demo.toqan import ToqanAPI, run_cli


def show(rows: list[dict]) -> None:
    t = Table(title=f"dataset — {len(rows)} linhas")
    for col in ("origem", "pergunta", "resposta esperada"):
        t.add_column(col)
    for r in sorted(rows, key=lambda r: r["source"] != "revisão"):
        t.add_row("[magenta]revisão[/]" if r["source"] == "revisão" else "golden", r["question"][:50], r["expected_output"][:80])
    Console().print(t)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--snapshot", action="store_true")
    p.add_argument("--save-snapshot", action="store_true")
    args = p.parse_args()
    if args.snapshot:
        return show(load_snapshot("dataset"))

    cfg = Config.load()
    api = ToqanAPI(cfg)
    logs = sorted(RUNS.glob("*.annotations.jsonl"))
    # chat-page sessions too: their answers can be annotated on the page or in the Toqan queue
    run_files = set(RUNS.glob("*.page.jsonl")) | {log.with_name(log.name.replace(".annotations.jsonl", ".jsonl")) for log in logs}
    if latest := latest_run():
        run_files.add(latest)
    with Console().status("lendo anotações humanas no Toqan…"):
        rows = golden_rows(Path("data/golden.jsonl"), logs, api=api, run_files=sorted(run_files))
    show(rows)
    with Console().status("enviando para o dataset…"):
        n = sync_dataset(api, cfg, rows)
    print(f"{n} linhas em {cfg.name('atendimento-golden')} (Sympla - Stage › Datasets)")
    if args.save_snapshot:
        print(f"snapshot salvo em {save_snapshot('dataset', rows)}")


if __name__ == "__main__":
    run_cli(main)
