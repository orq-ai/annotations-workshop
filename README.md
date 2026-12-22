# Demo: anotações, fila de revisão, dataset e experimento no Toqan

Projeto de referência para mostrar à Sympla, numa chamada, o ciclo completo de qualidade de um
bot de atendimento:

```
pergunta do cliente → bot responde (Responses API, trace) → juiz dá nota (1–5)
  → reprovadas (nota < 4) entram na fila → atendente anota
  → "resposta ideal" vira dataset → experimento compara prompt v1 × v2
```

Tudo roda no projeto **Sympla - Stage**. Nada toca `qualidade-ia-resposta`, o dataset `teste`,
`llm_evaluator_teste` nem o Default Project. Todos os artefatos da demo começam com `demo-`.

## Arquitetura

### Visão geral: o ciclo de qualidade

Seis conceitos do Toqan, cada um respondendo a uma pergunta:

| Conceito | Pergunta que responde | Nesta demo |
|---|---|---|
| **Trace** | O que o bot respondeu, para quem, com qual prompt? | uma conversa = um trace, marcado com `metadata.demo_run` |
| **Avaliador (juiz)** | Essa resposta está boa? | `demo-judge-atendimento`, nota 1–5 (≥ 4 = aprovada) |
| **Fila de anotação** | Quais respostas um humano precisa revisar? | `demo-qualidade-atendimento`, recebe as reprovadas |
| **Anotação** | O que o humano achou, e qual seria a resposta certa? | qualidade, problemas, resposta ideal |
| **Dataset** | Quais casos usamos para medir o bot? | `demo-atendimento-golden`: golden + respostas ideais |
| **Experimento** | A versão nova do prompt é melhor? | `demo-bot-v1-vs-v2`: v1 × v2 no dataset, mesmo juiz |

```mermaid
flowchart LR
    C([Cliente]) -->|pergunta| B[Bot de atendimento]
    B -->|resposta| C
    B -. vira .-> T[(Trace no Toqan)]
    T --> J{Juiz<br/>nota 1–5}
    J -->|nota ≥ 4| OK[Aprovada<br/>fica só no trace]
    J -->|nota < 4| Q[[Fila de revisão]]
    Q --> H[Atendente anota<br/>qualidade · problemas · resposta ideal]
    H --> D[(Dataset de referência)]
    D --> E[Experimento<br/>prompt v1 × v2]
    E -->|prompt melhor| B
```

O ciclo fecha no fim: o que os atendentes corrigem vira o dataset, e o dataset mede se o
próximo prompt é melhor antes de ir para produção.

### O caminho de uma pergunta

O que acontece quando alguém pergunta na página (o script `01_traffic.py` faz o mesmo):

```mermaid
sequenceDiagram
    autonumber
    actor U as Cliente (página)
    participant S as Servidor da demo<br/>(app/server.py)
    participant R as Toqan Router<br/>(Responses API)
    participant J as Juiz no Toqan<br/>(evaluate)
    participant Q as Fila de revisão

    U->>S: pergunta
    S->>S: busca 2 trechos da central de ajuda (data/kb.jsonl)
    S->>R: POST /v3/router/responses<br/>instructions = prompt + trechos · metadata.demo = true
    R-->>S: resposta + x-toqan-trace-id / span-id
    S-->>U: resposta, trace, link "abrir no Toqan"
    Note over S,J: em segundo plano
    loop até o trace ficar pronto (5–20 s)
        S->>J: POST /v3/traces/{trace}/spans/{span}/evaluate
    end
    J-->>S: nota + explicação
    alt nota < 4
        S->>Q: POST /v2/annotation-queues/{fila}/items
    end
    U->>S: pergunta pela nota (a cada 3 s)
    S-->>U: "nota 3 · reprovada → fila de revisão" + porquê
```

Por que o juiz roda "por fora": na Responses API o Toqan ainda não aplica avaliadores por request,
e a automação "Apply Evaluator" está *coming soon*. Detalhes em
[Como o juiz roda](#como-o-juiz-roda-e-por-que-não-há-automação).

### Onde fica cada coisa

```mermaid
flowchart TB
    subgraph local["Seu computador · este repositório"]
        direction LR
        P["app/<br/>página de atendimento"] --> DM["demo/<br/>código compartilhado"]
        SC["scripts/00–05<br/>roteiro da chamada"] --> DM
        DM --- DATA["data/ e prompts/<br/>central de ajuda · perguntas<br/>golden · prompt v1 e v2"]
        DM --- RUNS["runs/<br/>registro de cada execução<br/>snapshots do plano B"]
    end
    subgraph toqan["Toqan · workspace sympla · projeto Sympla - Stage"]
        direction LR
        REST["Router: modelo + traces<br/>Avaliador demo-judge-atendimento<br/>Fila demo-qualidade-atendimento<br/>Definições de anotação demo-*"]
        MCP["Dataset demo-atendimento-golden<br/>Experimento demo-bot-v1-vs-v2"]
    end
    local -->|API REST| REST
    local -->|MCP por HTTP| MCP
```

| Parte | Arquivo | O que faz |
|---|---|---|
| Configuração | `demo/config.py` | lê o `.env` (chave, região, workspace, prefixo `demo-`) |
| Cliente Toqan | `demo/toqan.py` | chamadas REST e MCP, mensagens de erro em português |
| Bot | `demo/bot.py` | busca trechos na central de ajuda e chama a Responses API |
| Juiz | `demo/judge.py` | roda o avaliador no trace e manda reprovadas para a fila |
| Anotações | `demo/annotations.py` | valida e envia anotações humanas (com retry) |
| Dataset | `demo/datasets.py` | junta golden + respostas ideais e sincroniza o dataset |
| Experimento | `demo/experiments.py` | monta e roda v1 × v2, calcula a taxa de aprovação |
| Verificação | `demo/checks.py` | confere o que precisa existir no Toqan antes da chamada |

Dataset e experimento usam o **servidor MCP do Toqan por HTTP** (mesma chave), porque não têm
API REST pública; o resto usa REST.

## Pré-requisitos

- [`uv`](https://docs.astral.sh/uv/) instalado.
- `.env` na raiz (copie de `.env.example`) com a chave de API do projeto Sympla - Stage em
  `TOQAN_API_KEY`. O `.env` vale mais que variáveis do shell (útil se o shell tiver chave de outro workspace).
- Workspace na região BR: `TOQAN_BASE_URL=https://router.toqan.ai/br` (padrão).
- `TOQAN_WORKSPACE=<slug>`: o trecho depois de `/br/` na URL do Toqan. A chave do projeto não consegue ler
  esse nome pela API (403 "requires the workspace read permission"), então ele vai no `.env`; sem ele a página não mostra links.

## Primeira configuração (uma vez, na UI)

Já existem, criados por API: juiz `demo-judge-atendimento`, fila `demo-qualidade-atendimento`,
dataset `demo-atendimento-golden`. As definições de anotação só a UI cria (feito em 22/12/2026; em outro projeto, repita):

1. **Definições de anotação** (Sympla - Stage › Annotations):
   - `demo-qualidade`: categórica, uma opção: `correta`, `parcial`, `errada`
   - `demo-problemas`: categórica, várias opções: `inventou informação`, `não respondeu`,
     `faltou passo`, `tom inadequado`, `fora da base`
   - `demo-resposta-ideal`: texto
   - a fila mostra as três sozinha, junto com as outras definições do projeto
2. Confira:

```bash
uv run scripts/00_check.py
```

Tudo ✔.

### Como o juiz roda (e por que não há automação)

O bot usa a **Responses API** (`POST /v3/router/responses`). Nela, o `guardrails` por request é
aceito mas ignorado, e a ação de automação "Apply Evaluator" ainda está *coming soon*. Então o
nosso código roda o juiz logo depois de cada resposta
(`POST /v3/traces/{trace}/spans/{span}/evaluate`, com retry enquanto o span é indexado, 5–20 s)
e, se a nota for < 4, coloca o trace na fila pela API (`POST /v2/annotation-queues/{id}/items`).

Consequência: a nota aparece nos scripts e na página, mas **não fica gravada no trace** no Toqan,
e por isso não há "corrigir o juiz" (a correção precisa da avaliação no trace). Quando "Apply
Evaluator" sair, troca-se isso por uma automação "metadata.demo = true → Apply Evaluator".

## Roteiro da chamada

**Antes (5 min):** `uv run scripts/00_check.py --reset` (esvazia a fila) e
`uv run app/server.py` (página em http://localhost:8000). Deixe o Toqan aberto em Sympla - Stage.

**Ao vivo:**

| # | O que rodar | O que mostrar |
|---|---|---|
| 1 | Página: 2–3 perguntas (uma fora da base, ex. estacionamento) | o ciclo ao lado avança a cada etapa; link do trace; reprovada entra na fila e abre a revisão |
| 2 | `uv run scripts/01_traffic.py` | 10 perguntas viram 10 traces, cada uma julgada; reprovadas vão para a fila |
| 3 | `uv run scripts/02_judge_results.py` | nota, aprovada?, explicação; quais traces estão na fila |
| 4 | UI: abrir a fila, anotar 3–4 itens, "Add to dataset" | o fluxo humano |
| 5 | `uv run scripts/03_annotate_api.py` | o mesmo pela API ("ferramenta da própria Sympla"), com o corpo de cada request |
| 6 | `uv run scripts/04_dataset.py` | golden + respostas ideais da revisão viram o dataset |
| 7 | `uv run scripts/05_experiment.py` | v1 × v2 no dataset, mesmo juiz; taxa de aprovação na UI |

**Plano B (rede ou Toqan instável):** os passos 3, 4 e 7 aceitam `--snapshot` e mostram o
resultado do ensaio sem rede. Gere no ensaio com `--save-snapshot`.

## O que cada script mostra

- `00_check.py`: fila, juiz, definições de anotação; `--reset` esvazia a fila.
- `01_traffic.py`: `--limit N`, `--all` (25 perguntas), `--prompt v2`. Para cada pergunta: bot, juiz,
  fila se nota < 4. Grava `runs/<id>.jsonl` (com nota e explicação).
- `02_judge_results.py`: mostra as notas do último run e quais traces estão na fila; nota ≥ 4 = aprovada.
- `03_annotate_api.py`: `POST /v2/traces/{trace}/spans/{span}/annotation` com
  `metadata.identity_id = atendente-demo`.
- `04_dataset.py`: substitui as linhas de `demo-atendimento-golden` (rodar de novo não duplica).
- `05_experiment.py`: cria `demo-bot-v1-vs-v2` (duas colunas de prompt, mesmo modelo, mesmos trechos).
  Se a API recusar, imprime os passos para montar na UI.
- `app/server.py`: a página de atendimento; o painel "O ciclo de qualidade" segue a resposta selecionada,
  "Ver o fluxo ilustrado" mostra para onde vai cada resposta (aprovada, reprovada com ou sem resposta ideal) e
  "Ver request enviado ao Toqan" mostra o corpo da anotação. Perguntas ficam em `runs/<id>.page.jsonl`, e o
  `04_dataset.py` leva as respostas ideais anotadas aqui (ou na fila) para o dataset.

## Como replicar em `qualidade-ia-resposta`

A fila real de vocês já existe, com a automação "Atendimento ao cliente"
(`metadata.usecase is support-chat` → `revisao-qualidade`): só entra trace com esse metadata, e só
tráfego novo (sem backfill). Para filtrar pela nota de um juiz, o juiz precisa gravar a nota no trace,
o que hoje só acontece via `guardrails` em Chat Completions (ou quando "Apply Evaluator" sair).
Com a Responses API, use o mesmo padrão desta demo: `evaluate` + adicionar à fila pela API.

## Limpeza

```bash
uv run scripts/00_check.py --reset
```

Esvazia a fila da demo. Juiz, fila, dataset e experimento ficam (todos com prefixo `demo-`).

## Testes

```bash
uv run pytest -q
```
