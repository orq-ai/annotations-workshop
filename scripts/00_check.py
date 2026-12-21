"""Passo 0 — confere se tudo que a demo precisa existe no Toqan.

uv run scripts/00_check.py          # verifica (e cria a fila se faltar)
uv run scripts/00_check.py --reset  # esvazia a fila e o dataset da demo
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console
from rich.table import Table

from demo.checks import check, reset
from demo.config import Config
from demo.toqan import ToqanAPI, run_cli


def main(argv: list[str]) -> int:
    cfg = Config.load()
    api = ToqanAPI(cfg)
    console = Console()
    if "--reset" in argv:
        for line in reset(api, cfg):
            console.print(f"[green]✔[/] {line}")
        return 0

    table = Table(title="Setup da demo — Sympla - Stage")
    table.add_column("")
    table.add_column("item")
    table.add_column("detalhe")
    items = check(api, cfg)
    for i in items:
        mark = {True: "[green]✔[/]", False: "[red]✘[/]", None: "[yellow]?[/]"}[i.ok]
        table.add_row(mark, i.name, i.detail)
    console.print(table)
    return 1 if any(i.ok is False for i in items) else 0


if __name__ == "__main__":
    raise SystemExit(run_cli(lambda: main(sys.argv[1:])))
