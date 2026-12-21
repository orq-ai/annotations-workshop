# Demo: anotações, fila de revisão, dataset e experimento no Toqan

Projeto de referência para mostrar à Sympla, numa chamada, o ciclo completo de qualidade de um
bot de atendimento:

```
pergunta do cliente → bot responde (trace) → juiz dá nota (1–5)
  → reprovadas (nota < 4) caem na fila → atendente anota / corrige o juiz
  → "resposta ideal" vira dataset → experimento compara prompt v1 × v2
```

Tudo roda no projeto **Sympla - Stage**. Nada toca `qualidade-ia-resposta`, o dataset `teste`,
`llm_evaluator_teste` nem o Default Project. Todos os artefatos da demo começam com `demo-`.

## Pré-requisitos

- [`uv`](https://docs.astral.sh/uv/) instalado.
- `.env` na raiz (copie de `.env.example`) com a chave de API do projeto Sympla - Stage em
  `TOQAN_API_KEY`. O `.env` vale mais que variáveis do shell (útil se o shell tiver chave de outro workspace).
- Workspace na região BR: `TOQAN_BASE_URL=https://router.toqan.ai/br` (padrão).
- `TOQAN_WORKSPACE=<slug>`: o trecho depois de `/br/` na URL do Toqan. A chave do projeto não consegue ler
  esse nome pela API (403 "requires the workspace read permission"), então ele vai no `.env`; sem ele a página não mostra links.

## Primeira configuração (uma vez, na UI)

Já existem, criados por API: juiz `demo-judge-atendimento`, fila `demo-qualidade-atendimento`,
dataset `demo-atendimento-golden`. Falta o que só a UI cria, **nesta ordem**:

1. **Definições de anotação** (Sympla - Stage › Annotations):
   - `demo-qualidade`: categórica, uma opção: `correta`, `parcial`, `errada`
   - `demo-problemas`: categórica, várias opções: `inventou informação`, `não respondeu`,
     `faltou passo`, `tom inadequado`, `fora da base`
   - `demo-resposta-ideal`: texto
   - adicione as três à fila `demo-qualidade-atendimento`
2. **Automação** `demo-reprovadas-para-revisao`: filtro "avaliação `demo-judge-atendimento` < 4"
   → adicionar à fila `demo-qualidade-atendimento`, amostragem 100%.
   **Crie antes de gerar tráfego**: automações não olham traces antigos (sem backfill).
3. Confira:

```bash
uv run scripts/00_check.py
```

Tudo ✔ (a linha "automação" fica `?` porque só dá para conferir na UI).

## Roteiro da chamada

**Antes (5 min):** `uv run scripts/00_check.py --reset` (esvazia a fila) e
`uv run app/server.py` (página em http://localhost:8000). Deixe o Toqan aberto em Sympla - Stage.

**Ao vivo:**

| # | O que rodar | O que mostrar |
|---|---|---|
| 1 | Página: 2–3 perguntas (uma fora da base, ex. estacionamento) | trace por pergunta, chip do juiz enchendo sozinho |
| 2 | `uv run scripts/01_traffic.py` | 10 perguntas viram 10 traces, filtro `metadata.demo_run` |
| 3 | `uv run scripts/02_judge_results.py` | nota, aprovada?, explicação; quais traces foram para a fila |
| 4 | UI: abrir a fila, anotar 3–4 itens, corrigir uma nota do juiz, "Add to dataset" | o fluxo humano |
| 5 | `uv run scripts/03_annotate_api.py` | o mesmo pela API ("ferramenta da própria Sympla"), com o corpo de cada request |
| 6 | `uv run scripts/04_dataset.py` | golden + respostas ideais da revisão viram o dataset |
| 7 | `uv run scripts/05_experiment.py` | v1 × v2 no dataset, mesmo juiz; taxa de aprovação na UI |

**Plano B (rede ou Toqan instável):** os passos 3, 4 e 7 aceitam `--snapshot` e mostram o
resultado do ensaio sem rede. Gere no ensaio com `--save-snapshot`.

## O que cada script mostra

- `00_check.py`: fila, juiz, definições de anotação; `--reset` esvazia a fila.
- `01_traffic.py`: `--limit N`, `--all` (25 perguntas), `--prompt v2`. Grava `runs/<id>.jsonl`.
- `02_judge_results.py`: lê as avaliações do trace (MCP `list_traces`); nota ≥ 4 = aprovada.
- `03_annotate_api.py`: `POST /v2/traces/{trace}/spans/{span}/annotation` com
  `metadata.identity_id = atendente-demo`; correção usa `parent_annotation_id` = id da avaliação do juiz.
- `04_dataset.py`: substitui as linhas de `demo-atendimento-golden` (rodar de novo não duplica).
- `05_experiment.py`: cria `demo-bot-v1-vs-v2` (duas colunas de prompt, mesmo modelo, mesmos trechos).
  Se a API recusar, imprime os passos para montar na UI.
- `app/server.py`: a página de atendimento; o `<pre>` mostra o último request enviado ao Toqan.

## Como replicar em `qualidade-ia-resposta`

A fila real de vocês já existe; o que faltava era a **automação** que coloca traces nela.
Mesma receita do passo 2 acima, trocando o juiz pelo de vocês e a fila por `qualidade-ia-resposta`,
no projeto onde o tráfego real chega. Lembre: só entra tráfego novo, depois da automação salva.

## Limpeza

```bash
uv run scripts/00_check.py --reset
```

Esvazia a fila da demo. Juiz, fila, dataset e experimento ficam (todos com prefixo `demo-`).

## Testes

```bash
uv run pytest -q
```
