"""Passo 5 — experimento: prompt v1 vs v2 no dataset de referência, julgados pelo mesmo juiz.

uv run scripts/05_experiment.py              # cria e roda demo-bot-v1-vs-v2 (até 10 min)
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console

from demo.checks import ANNOTATION_KEYS, judge_key
from demo.config import Config
from demo.experiments import experiment_spec, run_experiment
from demo.runs import RUNS
from demo.toqan import ToqanAPI, ToqanError, run_cli

UI_STEPS = """Não deu para criar pela API ({err}). Pela UI (Sympla - Stage):
  1. Experiments › New experiment › dataset {dataset}
  2. Coluna 1: modelo {model}, system = prompts/bot_v1.txt + "Trechos da central de ajuda:\\n{{{{snippets}}}}", user = {{{{question}}}}
  3. Coluna 2: igual, com prompts/bot_v2.txt
  4. Evaluator: {judge}
  5. Annotations: {annotations} · Run, depois aba Review"""


def main() -> None:
    cfg = Config.load()
    api = ToqanAPI(cfg)
    name = cfg.name("atendimento-golden")
    found = api.mcp("search_entities", {"type": "dataset", "query": name}).get("data") or []
    ds = next((d for d in found if d.get("display_name") == name), None)
    if not ds:
        sys.exit(f"dataset {name} não existe — rode scripts/04_dataset.py primeiro")
    judge_id = api.mcp("get_llm_eval", {"key": judge_key(cfg)})["_id"]
    spec = experiment_spec(cfg, ds["_id"], judge_id)
    try:
        with Console().status("rodando o experimento (até 10 min)…"):
            out = run_experiment(api, spec)
    except ToqanError as e:
        sys.exit(UI_STEPS.format(err=e.body[:120], dataset=name, model=cfg.model, judge=judge_key(cfg),
                                 annotations=", ".join(cfg.name(k) for k in ANNOTATION_KEYS)))
    raw = RUNS / f"experiment-{spec['key']}.json"
    raw.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    # ponytail: run-cell shape not verified yet (service was down when built); UI shows pass rate per column
    print(f"experimento {spec['key']} ({out['experiment_id']}): status {out['run'].get('status', '?')}")
    print(f"resultado bruto em {raw} · taxa de aprovação por coluna: Toqan › Experiments › {spec['key']}")


if __name__ == "__main__":
    run_cli(main)
