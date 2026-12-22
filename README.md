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

Seis conceitos do Toqan, cada um respondendo a uma pergunta (para acompanhar tudo depois, há também um
[monitor](#depois-da-aula-o-monitor-demo-ciclo-de-qualidade)):

| Conceito | Pergunta que responde | Nesta demo |
|---|---|---|
| **Trace** | O que o bot respondeu, para quem, com qual prompt? | uma conversa = um trace, marcado com `metadata.demo_run` |
| **Avaliador (juiz)** | Essa resposta está boa? | `demo-judge-atendimento`, nota 1–5 (≥ 4 = aprovada); o agente usa o `demo-judge-atendimento-kb` |
| **Fila de anotação** | Quais respostas um humano precisa revisar? | `demo-qualidade-atendimento`, recebe as reprovadas |
| **Anotação** | O que o humano achou, e qual seria a resposta certa? | qualidade, problemas, resposta ideal |
| **Dataset** | Quais casos usamos para medir o bot? | `demo-atendimento-golden`: golden + respostas ideais |
| **Experimento** | A versão nova é melhor? | `demo-bot-v1-vs-v2` (dois prompts) e `demo-codigo-vs-agente` (nosso código × agente) |

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 600}}}%%
flowchart LR
    C([Cliente]) -->|pergunta| B[Bot de atendimento]
    B -->|resposta| C
    B -. vira .-> T[(Trace no Toqan)]
    S([Sistema de chamados]) -. chamado .-> G[Agente de triagem<br/>extra]
    G -. vira .-> T
    T --> J{Juiz<br/>nota 1–5}
    J -->|nota ≥ 4| OK[Aprovada<br/>fica só no trace]
    J -->|nota < 4| Q[[Fila de revisão]]
    Q --> H[Atendente anota<br/>qualidade · problemas · resposta ideal]
    H --> D[(Dataset de referência)]
    D --> E[Experimento<br/>prompt v1 × v2]
    E -->|prompt melhor| B
```

O bot não precisa ser um chat: com um [Agent Deployment](docs/agent-deployments.md), outro sistema chama o agente (entrada "extra" no
desenho). O trace também passa por juiz, fila e anotação, mas para aí: não vai para o dataset, e quem corrige as instruções é uma pessoa.

O ciclo fecha no fim: o que os atendentes corrigem vira o dataset, e o dataset mede se o
próximo prompt é melhor antes de ir para produção.

### O caminho de uma pergunta

O que acontece quando alguém pergunta na página com "Nosso código" (o script `01_traffic.py` faz o mesmo):

```mermaid
sequenceDiagram
    autonumber
    actor U as Cliente (página)
    participant S as Servidor da demo<br/>(app/server.py)
    participant R as Toqan Router<br/>(Responses API)
    participant J as Juiz no Toqan<br/>(evaluate)
    participant Q as Fila de revisão

    U->>S: pergunta
    S->>S: busca 3 trechos na knowledge base do Toqan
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

O juiz roda "por fora" porque, numa chamada direta ao modelo, a Responses API não aplica avaliadores. Existe outro caminho, com um
agente do Toqan: veja [Dois jeitos de montar o ciclo](#dois-jeitos-de-montar-o-ciclo).

### De onde vem o "certo"

São 12 textos curtos, **escritos para a demo** (não são a política oficial da Sympla). Eles ficam na knowledge base
`demo-central-de-ajuda` do Toqan. Para cada pergunta, o código busca nela os 3 textos mais próximos, põe no prompt do bot, e a
página os mostra em "Base usada". A busca sempre traz 3, mesmo quando nenhum responde à pergunta; aí o certo é o bot dizer que não sabe.

O juiz confere a resposta com os mesmos textos; no experimento, também com a resposta esperada do dataset. Ele mede se a
resposta é fiel aos textos, não se eles estão certos nem se a busca trouxe os melhores. Isso quem vê é a pessoa que revisa.

`scripts/00_check.py` cria a knowledge base a partir de `data/kb.jsonl` se ela faltar (precisa do embedding
`openai/text-embedding-3-small` habilitado no workspace). Depois disso, vale o que está no Toqan: mudar o arquivo não muda a base.

A busca roda antes do bot, então a pergunta chega ao modelo de embedding antes de passar pelo guardrail de dados pessoais.

### Onde fica cada coisa

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 600}}}%%
flowchart TB
    subgraph local["Este repositório"]
        direction LR
        P["app/<br/>página de atendimento"] --> DM["demo/<br/>código compartilhado"]
        SC["scripts/00–06<br/>roteiro da chamada"] --> DM
        DM --- DATA["data/ e prompts/<br/>central de ajuda · perguntas<br/>golden · prompt v1 e v2"]
        DM --- RUNS["runs/<br/>registro de cada execução<br/>snapshots do plano B"]
    end
    subgraph toqan["Toqan · Sympla - Stage"]
        direction LR
        REST["Router: modelo + traces<br/>Agentes demo-atendimento-kb e demo-triagem-suporte<br/>Avaliador demo-judge-atendimento<br/>Fila demo-qualidade-atendimento<br/>Knowledge base demo-central-de-ajuda<br/>Definições de anotação demo-*"]
        MCP["Dataset demo-atendimento-golden<br/>Notas gravadas nos traces"]
        UI["Para abrir na UI:<br/>Deployments do demo-triagem-suporte<br/>Experimentos demo-bot-v1-vs-v2 e demo-codigo-vs-agente<br/>Automação demo-reprovadas-kb-para-revisao<br/>Monitor demo-ciclo-de-qualidade"]
    end
    local -->|API REST| REST
    local -->|MCP por HTTP| MCP
```

| Parte | Arquivo | O que faz |
|---|---|---|
| Configuração | `demo/config.py` | lê o `.env` (chave, região, workspace, prefixo `demo-`) |
| Cliente Toqan | `demo/toqan.py` | chamadas REST e MCP, mensagens de erro em português |
| Bot | `demo/bot.py` | busca trechos na knowledge base e chama a Responses API, ou chama o agente |
| Juiz | `demo/judge.py` | roda o avaliador no trace e manda reprovadas para a fila; com o agente, só lê a nota e a fila |
| Triagem | `demo/triage.py` | chama o deployment, valida o JSON, chama o juiz e manda para a fila |
| Anotações | `demo/annotations.py` | valida e envia anotações humanas (com retry) |
| Dataset | `demo/datasets.py` | junta golden + respostas ideais e sincroniza o dataset |
| Experimento | `demo/experiments.py` | monta e roda v1 × v2 (a API recusava em 22/12/2026) |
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
dataset `demo-atendimento-golden`, knowledge base `demo-central-de-ajuda`, agente
`demo-atendimento-kb`, o juiz dele, `demo-judge-atendimento-kb`, e o monitor `demo-ciclo-de-qualidade`. Criados na UI: a automação
`demo-reprovadas-kb-para-revisao` e os dois experimentos. O agente `demo-triagem-suporte` e os deployments dele estão em
[docs/agent-deployments.md](docs/agent-deployments.md). As definições de anotação só a UI cria (feito em 22/12/2026; em outro projeto, repita):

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

## Dois jeitos de montar o ciclo

A pergunta é: quem faz o trabalho, o seu código ou o Toqan? Os scripts usam o primeiro jeito; na página, o seletor ao lado
de "Enviar" escolhe entre os dois.

| | Nosso código | Agente + automação |
|---|---|---|
| Quem chama o modelo | `demo/bot.py`, `POST /v3/router/responses` | o mesmo endpoint, com `model: "agent/demo-atendimento-kb"` |
| Quem busca os textos de ajuda | `demo/bot.py`, na knowledge base (3 textos) | o agente, na mesma knowledge base (5 textos por busca) |
| Quem roda o juiz | `demo/judge.py`, depois de cada resposta | o agente, em 100% das respostas |
| Quem põe na fila se nota < 4 | `demo/judge.py`, pela API | a automação `demo-reprovadas-kb-para-revisao` |
| Nota gravada no trace | não | sim |
| Corrigir a nota do juiz | não dá: a correção precisa da nota no trace | dá |
| Tempo de resposta | cerca de 2 s | 3 a 5 s |
| Bom para | ver e controlar cada passo | ter menos código para manter |

**Nosso código.** Numa chamada direta ao modelo, a Responses API aceita `guardrails` no request mas ignora, e a ação de automação
"Apply Evaluator" ainda está *coming soon*. Então o código chama `POST /v3/traces/{trace}/spans/{span}/evaluate` (com retry enquanto o
span é indexado, 5–20 s) e, se a nota for < 4, `POST /v2/annotation-queues/{id}/items`. Como essa nota não fica no trace, ela não
aciona a automação, e a resposta não entra na fila duas vezes.

**Agente + automação.** Quem chama só manda a pergunta:

```json
{
  "model": "agent/demo-atendimento-kb",
  "input": "Como peço reembolso do meu ingresso?",
  "metadata": {"demo": "true"}
}
```

Para corrigir a nota do juiz, mande para o endpoint de anotação (o mesmo do script 03) o `id` da avaliação:
`{"annotations": [{"parent_annotation_id": "<id>", "value": 3, "explanation": "..."}]}`.

Um agente novo pode vir com busca na web ligada. Desligue, senão ele responde com textos de fora da base.

### Quando o juiz erra: antes e depois

O primeiro juiz do `demo-atendimento-kb` reprovava respostas certas. Ele lia os textos de ajuda só nas instruções, e o agente os recebe
no resultado da ferramenta; sem vê-los, o juiz concluía que o bot inventou. O `demo-judge-atendimento-kb` (`prompts/judge_kb.txt`) lê
também `{{input.retrievals}}` e `{{output.tools_called}}`. Nas mesmas 8 respostas:

| Pergunta (2 vezes cada) | Juiz antigo | Juiz novo |
|---|---|---|
| Reembolso | 2, 3 | 5, 5 |
| Horário dos portões | 2, 4 | 5, 5 |
| Cachorro no show | 2, 2 | 5, 5 |
| Desconto para grupos (não está na base) | 3, 2 | 3, 2 |

O juiz novo não é só mais generoso: continua reprovando o que a base não cobre. A lição: uma pessoa também precisa conferir o juiz.

### Experimento: `demo-codigo-vs-agente`

Compara as duas opções do seletor: mesmo dataset, juiz novo e as três anotações (rodada 1, 22/12/2026):

| | Nosso código (`bot_v1`) | Managed agent (`demo-atendimento-kb`) |
|---|---|---|
| Textos de ajuda | 3, já no dataset | 5 por busca |
| Nota média | 4,53 | 4,87 |
| Aprovadas | 13 de 15 | 15 de 15 |
| Tempo médio | 0,9 s, sem contar a busca | 2,9 s |
| Custo por resposta | US$ 0,00006 | US$ 0,00021 |

A diferença vem de duas linhas em que a base não responde: 10 (criptomoeda) e 13 (taxa em evento adiado). O nosso código afirmou algo que
não está na base; o agente disse que a central não informa. É uma rodada só, com 15 perguntas, e as notas mudam de uma rodada para outra:
use para escolher o que revisar, não para declarar um vencedor.

### Depois da aula: o monitor `demo-ciclo-de-qualidade`

Fica em Sympla - Stage › Monitors e mostra só o tráfego da demo: respostas, notas do juiz, erros, tempo e custo de cada um dos dois jeitos.
Ao ler (ou ao montar o de vocês):

- **Não use "pass rate".** O nosso juiz só dá nota, nunca bloqueia, então o Toqan conta 100% de aprovação. Use a nota média.
- **Os experimentos ficam de fora** do gráfico de notas (`product` diferente de `spreadsheets`), porque puxam a média para cima.
- **Reprovadas só aparecem para o agente**, e só com nota 2 ou 3: o filtro de nota não separa o juiz dos guardrails, que gravam 0 ou 1. No nosso
  código a nota não fica no trace.
- **O tempo do nosso código não inclui a busca** na knowledge base, que é outra chamada; o do agente inclui.
- **Fila e anotações não têm métrica no Toqan.** A página mostra os números no passo "Fila de anotação".

## Roteiro da chamada

**Antes (5 min):** `uv run scripts/00_check.py --reset` (esvazia a fila) e
`uv run app/server.py` (página em http://localhost:8000). Deixe o Toqan aberto em Sympla - Stage.

**Ao vivo:**

| # | O que rodar | O que mostrar |
|---|---|---|
| 1 | Página, com "Nosso código": 2–3 perguntas (uma fora da base, ex. estacionamento) | o ciclo ao lado avança a cada etapa; link do trace; reprovada entra na fila e abre a revisão |
| 2 | `uv run scripts/01_traffic.py` | 10 perguntas viram 10 traces, cada uma julgada; reprovadas vão para a fila |
| 3 | `uv run scripts/02_judge_results.py` | nota, aprovada?, explicação; quais traces estão na fila |
| 4 | UI: abrir a fila, anotar 3–4 itens, "Add to dataset" | o fluxo humano |
| 5 | `uv run scripts/03_annotate_api.py` | o mesmo pela API ("ferramenta da própria Sympla"), com o corpo de cada request |
| 6 | `uv run scripts/04_dataset.py` | golden + respostas ideais da revisão viram o dataset |
| 7 | UI: Experiments › `demo-bot-v1-vs-v2`, já pronto | v1 × v2 no dataset, mesmo juiz; na aba Review, uma pessoa confere o juiz |
| 8 | Página, com "Agente demo-atendimento-kb": repita uma pergunta do passo 1 | mesmo ciclo, mas "Feito por" e "Quem faz" mudam: o Toqan busca, julga e põe na fila |
| 9 | UI: Experiments › `demo-codigo-vs-agente`, já pronto | nosso código × agente nos mesmos casos; linhas 10 e 13 |
| 10 | UI: Monitors › `demo-ciclo-de-qualidade` | como acompanhar depois da aula, e por que "pass rate" engana |
| 11 | `uv run scripts/06_deployment.py --review-all` | Agent Deployment: um sistema manda chamados, o agente devolve JSON, o juiz dá nota e tudo entra na fila. Anote o rascunho que diz "encaminhei seu caso": [roteiro](docs/agent-deployments.md#mostrar-no-toqan-studio) |

**Sobre o passo 7.** Em 22/12/2026 a API do Toqan recusava criar qualquer experimento (`Unavailable`), então ele foi montado na UI.
Não rode o `05` ao vivo sem testar antes.

- Resultado da rodada 2 (3 textos por pergunta): empate, v1 e v2 com média 4,73 e 14 de 15 aprovadas. Na rodada 1 (2 textos), o v2 ganhava
  por 4,53 a 4,27: com os textos certos, a vantagem do v2 sumiu.
  São poucas perguntas e uma rodada de cada: não prova qual prompt é melhor.
- Na aba Review, anote as linhas 13 (evento adiado: v1 levou 2, v2 levou 5) e 10 (criptomoeda: v1 levou 5, v2 levou 3) e compare com a nota do juiz.
  Se a pessoa discorda do juiz, conserte o juiz antes de escolher o prompt.
- Use `demo-qualidade` e `demo-problemas`. Uma resposta ideal escrita no experimento não vai para o dataset: o `04` só lê as
  respostas da página e do `01`.

**Plano B (rede ou Toqan instável):** os passos 3 e 6 aceitam `--snapshot` e mostram o
resultado do ensaio sem rede. Gere no ensaio com `--save-snapshot`.

## O que cada script mostra

- `00_check.py`: fila, juiz, knowledge base, definições de anotação; `--reset` esvazia a fila.
- `01_traffic.py`: `--limit N`, `--all` (25 perguntas), `--prompt v2`. Para cada pergunta: bot, juiz,
  fila se nota < 4. Grava `runs/<id>.jsonl` (com nota e explicação).
- `02_judge_results.py`: mostra as notas do último run e quais traces estão na fila; nota ≥ 4 = aprovada.
- `03_annotate_api.py`: `POST /v2/traces/{trace}/spans/{span}/annotation` com
  `metadata.identity_id = atendente-demo`.
- `04_dataset.py`: substitui as linhas de `demo-atendimento-golden` (rodar de novo não duplica).
- `05_experiment.py`: cria `demo-bot-v1-vs-v2` (duas colunas de prompt, mesmo modelo, mesmos trechos).
  Se a API recusar, imprime os passos para montar na UI. As anotações só dá para adicionar pela UI.
- `06_deployment.py`: manda os chamados de `data/chamados.jsonl` para o deployment `triagem-webhook`; `--limit N`, `--review-all` (todos na
  fila). Grava `runs/<id>.triagem.jsonl`. Detalhes em [docs/agent-deployments.md](docs/agent-deployments.md).
- `app/server.py`: a página de atendimento; o seletor "Nosso código" / "Agente demo-atendimento-kb" muda quem responde, julga e põe na fila
  (com o agente, a página só lê do Toqan a nota e a fila); o painel "O ciclo de qualidade" segue a resposta selecionada,
  "Ver o fluxo ilustrado" mostra para onde vai cada resposta (aprovada, reprovada com ou sem resposta ideal) e
  "Ver request enviado ao Toqan" mostra o corpo da anotação. Perguntas ficam em `runs/<id>.page.jsonl`, e o
  `04_dataset.py` leva as respostas ideais anotadas aqui (ou na fila) para o dataset.

## Como replicar em `qualidade-ia-resposta`

A fila real de vocês já existe, com a automação "Atendimento ao cliente"
(`metadata.usecase is support-chat` → `revisao-qualidade`): só entra trace com esse metadata, e só
tráfego novo (sem backfill). Para filtrar pela nota de um juiz, o juiz precisa gravar a nota no trace,
o que hoje acontece com um agente que tem o juiz ligado, ou via `guardrails` em Chat Completions.
Os dois padrões estão em [Dois jeitos de montar o ciclo](#dois-jeitos-de-montar-o-ciclo).

## Limpeza

```bash
uv run scripts/00_check.py --reset
```

Esvazia a fila da demo. Juiz, fila, dataset, experimento, knowledge base, agentes, deployments, automação e monitor ficam (todos com prefixo `demo-`).

## Testes

```bash
uv run pytest -q
```
