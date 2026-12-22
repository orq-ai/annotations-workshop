# Sympla annotations & experiments demo — design

> **Documento histórico (21/12/2026).** Mostra o plano original; várias coisas mudaram depois. O estado atual está no [README](../../../README.md) e em [api-notes](../../api-notes.md).

Date: 2026-12-21
Owner: Arian (orq.ai / Toqan)
Audience: Felipe Corrêa (Sympla) and his team, live call next week

## Intent

Felipe asked for a detailed tutorial on Annotations and Experiments in Toqan Router
("tô apanhando bastante na parte de Annotations e Experiments"). Arian runs a live call.
This repo is the material for that call: numbered Python scripts Arian runs live,
interleaved with UI checkpoints, walking the full human-feedback loop on **the use case
Sympla is already trying to build: judging customer-support (atendimento) answers**.
Afterwards Felipe keeps the repo as a reference to copy from.

## What Sympla has today (workspace `sympla`, read 2026-12-21)

Workspace is in the **BR region**: API base `https://router.toqan.ai/br`. The API key Arian
has is scoped to project `Sympla - Stage` only.

- `Sympla - Stage` (id `01a21dfa-0ebb-748f-a2b0-79d1e4f1704c`) carries ~100k req/week of
  an unrelated **tag & attraction classifier** on `gpt-6-luna`. Not the subject of the demo,
  but it shares the project, which constrains the design (see Constraints).
- `llm_evaluator_teste` (id `01M9TS1P0YNK5DATQM0CYTCQEJ`, Stage, created 14/12 by a Sympla
  user): LLM judge for support answers. Uses `{{input.system_instructions}}`,
  `{{input.user_query}}`, `{{input.retrievals}}`, `{{input.expected_output}}`,
  `{{output.response}}`; scores 1–5; prompt says pass at ≥4 but the configured pass
  threshold is ≥5 (inconsistent). Called 24× via the evaluator-invoke API on 14–16/12 with
  hand-made examples ("Como acompanho meu pedido?" → Meus pedidos → Rastrear entrega).
  Never attached to traffic, never used in an experiment.
- Five other Stage evaluators (`llm_evaluator_tvkv`, `bi7l`, `obnr`, `6zzi`,
  `python_evaluator_mzww`) are untouched templates.
- Queue `qualidade-ia-resposta` ("Qualidade da resposta da IA", Stage, created 18/12 by the
  same user, 0 items). No automation feeds it as far as we can tell.
- Dataset `teste` (Stage, 17/12) is empty. No experiments.
- Queues `revisao-qualidade` (239 items) and `compliance-decisoes` live in `Default Project`;
  out of scope for this demo.

Reading: the team wants "judge support answers → humans review the bad ones → build a
reference dataset → compare variants in experiments", and is stuck between each step.

## Platform facts the design relies on (docs + API, 2026-12-21)

- Router: OpenAI-compatible `/v3/router/chat/completions`; trace and span ids come back in
  headers `x-toqan-trace-id`, `x-toqan-trace-span-id`.
- Annotations API: `POST /v2/traces/{trace_id}/spans/{span_id}/annotation`, headers
  `Authorization: Bearer`, `X-Toqan-Contract: 1`. Entries are `{key, value}` or a correction
  `{parent_annotation_id, value, explanation?}` that overrides an evaluator result.
  Unknown key → 404; span not ingested yet → 404 (retry with backoff).
  `metadata.identity_id` attributes the reviewer.
- Annotation queues API: list/create/patch/delete queues, `GET|POST .../items`,
  `POST .../items/remove`, `DELETE .../clear`.
- Annotation definitions (keys, types, options) are created in the UI, per project.
- Trace Automations: filter on evaluator results / annotations, sampling 0–100, actions
  "Add to Annotation Queue" / "Add to Dataset". No backfill. **No API** — UI only.
- Review screen: J/K navigation; choosing a value saves and marks reviewed; "Add to dataset"
  with optional "Copy annotations"; evaluator results can be corrected there.
- The public OpenAPI spec has **no** endpoints for evaluators, datasets or experiments,
  although the platform has them (the Toqan MCP server can create and run all three).
- Reading back (verified with the Stage key, 2026-12-21): `GET /v3/traces/{trace_id}` and
  `GET /v3/traces/{trace_id}/spans` return 200 but do not include evaluation results.
  `POST /v3/traces/search` exposes filters `evaluator_key`, `eval_passed`, `eval_score`,
  `eval_label` and fields `gen_ai.evaluation.*` / `orq.evaluator.id`. The equivalent MCP
  search returns, per trace, `evaluations[]` with `id`, `evaluator_id`, `value`, `passed`,
  `explanation`, `annotator.kind` — the `id` is what a correction sends as
  `parent_annotation_id`. So 02 reads judge results via `/v3/traces/search`, filtered by
  `demo_run`; 03 takes `parent_annotation_id` from there. (Builder: confirm the REST search
  response carries `evaluations[]` like the MCP one does.)

## Goals

1. Show the loop on a support assistant:
   question → bot answer (trace) → automatic judge → automation → queue → human review
   (including correcting the judge) → programmatic annotation → reference dataset with
   expected answers → experiment comparing two variants, scored by the judge.
2. Reuse and fix Sympla's own judge (`llm_evaluator_teste`) instead of inventing one, so
   the team sees their work completed.
3. Teach the distinction they are missing: on live traffic there is no expected answer;
   expected answers exist only in datasets, which is why experiments need a dataset.
4. Every step is a script Arian runs or an explicit UI checkpoint, in the order it must
   happen. Re-runnable for rehearsal and again right before the call.
5. Felipe can clone it afterwards and follow the README alone.

## Non-goals

- No web app, no notebook (numbered scripts chosen).
- Not a production support bot: tiny knowledge base, naive retrieval, no streaming.
- No tag classifier content.
- No automation-by-API (none exists).

## Anti-goals

- The judge runs on the tag-classifier traffic in Stage (≈100k calls/week → real cost and
  noise). The judge must only score demo traffic.
- Demo items land in Sympla's real queue `qualidade-ia-resposta` or dataset `teste`, or the
  demo edits `llm_evaluator_teste` in place. Use `demo-` copies.
- Queue is empty on stage because the automation was created after the traffic.
- Works only on Arian's machine (hard-coded paths, ids, keys).

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| A. Marimo notebook, PT-BR | Best on-screen narrative; Felipe needs uv/pip to rerun | Not picked |
| **B. Numbered Python scripts + README** | Simplest; closest to code Sympla would write; narrative in README | **Picked by Arian** |
| C. Fake Sympla backoffice web app | Most realistic integration; most build and live risk; skips experiments | Not picked |

UI on top of B (wireframes reviewed 2026-12-21):

| Option | Trade-off | Decision |
|---|---|---|
| A. Scripts only | Cheapest; Felipe only watches | Not picked |
| **B. Support chat page + scripts** | Felipe types live questions, sees judge score and the exact annotation API call; ~½ day extra; replaces 01 + 03 on screen | **Picked by Arian** |
| C. Chat + live loop panel | Whole loop on one screen; duplicates Toqan's queue/dataset/experiment views, most live risk | Not picked |

Use case: customer support (picked by Arian) over the tag classifier, because it is what
the team is building and stuck on, and their judge already exists.

## Design (decided)

Python, OpenAI SDK pointed at the router (as Sympla already does). README, console output
and annotation labels in PT-BR; code identifiers in English. Everything in
`Sympla - Stage`, every created artefact prefixed `demo-`. (Arian's calls.)

### Repo layout

```
README.md               # PT-BR call script: run order, UI checkpoints, talking points
.env.example            # TOQAN_API_KEY, TOQAN_BASE_URL=https://router.toqan.ai/br, TOQAN_PROJECT_ID
pyproject.toml          # openai, httpx, python-dotenv, rich
data/kb.jsonl           # ~12 help-center snippets (Sympla-like: ingressos, reembolso, meia-entrada,
                        #   transferência de ingresso, acompanhar pedido, cancelamento de evento...)
data/questions.jsonl    # ~25 customer questions; some answerable, some ambiguous, some out of KB
data/golden.jsonl       # ~15 question + expected_output pairs (seed for the dataset)
prompts/bot_v1.txt      # support bot system prompt, deliberately weak (e.g. no "say you don't know")
prompts/bot_v2.txt      # improved prompt used in the experiment
prompts/judge.txt       # Sympla's judge prompt, threshold made consistent (pass ≥ 4)
scripts/
  common.py             # config, router client, raw HTTP helpers, run-file helpers
  bot.py                # retrieve top-k snippets by keyword overlap + call the model
  00_check.py
  01_traffic.py
  02_judge_results.py
  03_annotate_api.py
  04_dataset.py
  05_experiment.py
runs/                   # gitignored; trace/span ids per run
```

### The bot

`bot.py`: naive retrieval (keyword overlap over `kb.jsonl`, top 2), then one chat completion
with `bot_v1` as system prompt and the snippets placed so the judge sees them (as
`retrievals` if the router can record them, otherwise inside the system prompt — builder to
check which `{{input.*}}` variables a router trace fills). Model: a cheap model available in
the workspace. Every request carries metadata `demo=true`, `demo_run=<timestamp>`.

`questions.jsonl` is designed so `bot_v1` visibly fails on ~30–40%: questions outside the
KB (bot_v1 invents an answer), multi-part questions, a question needing the meia-entrada
rule. That gives the queue real content.

### UI checkpoints (README, before the script that needs them)

1. Annotation definitions in `Sympla - Stage`:
   - `demo-qualidade` — categorical single: `correta`, `parcial`, `errada`
   - `demo-problemas` — categorical multi: `inventou informação`, `não respondeu`,
     `faltou passo`, `tom inadequado`, `fora da base`
   - `demo-resposta-ideal` — text (what the answer should have been)
2. Judge `demo-judge-atendimento`: copy of `llm_evaluator_teste` with `prompts/judge.txt`
   (pass ≥ 4, consistent), attached to Stage traces **only for demo traffic**
   (filter `demo=true`). For live traces the prompt must tolerate an empty
   `expected_output`.
3. Queue `demo-qualidade-atendimento` in Stage (mirrors `qualidade-ia-resposta`).
4. Automation `demo-reprovadas-para-revisao`: filter `demo-judge-atendimento` failed
   (score < 4), sampling 100%, action Add to Annotation Queue →
   `demo-qualidade-atendimento`. **Must be saved before 01.** This is the automation the
   team is missing for `qualidade-ia-resposta`; README shows how to replicate it there.
5. After review: dataset `demo-atendimento-golden`, filled from the review screen
   ("Add to dataset" + "Copy annotations") and/or by script 04.

### Scripts

- **00_check.py** — loads `.env`, checks the key against the project, lists queues and
  confirms `demo-qualidade-atendimento` exists (creates it via API if missing), checks the
  annotation keys exist (probe), prints a checklist of remaining UI checkpoints with the
  UI path. `--reset` clears the demo queue via API.
- **01_traffic.py** — runs every question through `bot.py` with `bot_v1`; writes
  `runs/<ts>.jsonl` (question id, trace id, span id, answer); prints a table.
- **02_judge_results.py** — polls the run's traces until the judge has scored them (or
  timeout); prints score, pass/fail and explanation per question; then reads the queue
  items via API and shows which traces landed there.
- *UI checkpoint: open the queue, review 3–4 items live, set annotations, correct one
  judge verdict, "Add to dataset" on reviewed items.*
- **03_annotate_api.py** — the programmatic path, framed as "a support agent marks the
  bot's answer in Sympla's own tool": posts `demo-qualidade`, `demo-problemas`,
  `demo-resposta-ideal`, plus one correction overriding a judge verdict with an
  explanation and `metadata.identity_id`. Prints each request body. Retries 404s.
- **04_dataset.py** — builds/updates `demo-atendimento-golden` from `golden.jsonl` plus the
  `demo-resposta-ideal` annotations as `expected_output`; prints the rows. Human
  annotations are read back the same way as judge results (search → `evaluations[]` with
  `annotator.kind` human). If they turn out not to be readable, fall back to the values
  03 itself posted (kept in `runs/<ts>.annotations.jsonl`) — the story "review feeds the
  dataset" stays intact either way. *(Arian's call, settled after the builder check.)*
- **05_experiment.py** — experiment `demo-bot-v1-vs-v2` on the golden dataset: two prompt
  columns (`bot_v1`, `bot_v2`, same model, same retrieved snippets per row), evaluator
  `demo-judge-atendimento` (now with `expected_output` filled); runs it, waits, prints
  per-row scores and pass rate per variant.

### Support chat page (decided by Arian: option B)

Built **after** the scripts work (phase 2); the scripts stay the full fallback.

- Stack *(Arian's call)*: FastAPI + uvicorn serving one `app/index.html` with vanilla JS;
  reuses `scripts/common.py` and `scripts/bot.py`. Run with `uv run app/server.py`, open
  `http://localhost:8000`. No build step, no frontend framework.
- Screen (see wireframe B): title "Atendimento Sympla (demo)", chat thread, question box.
  Per bot answer:
  - trace id + "abrir no Toqan" link to that trace in the UI;
  - judge chip: "avaliando…" then score and aprovada/reprovada with explanation on
    hover (server polls `/v3/traces/search` for that trace; timeout → "sem resultado ainda");
  - buttons `correta` / `parcial` / `errada` (`demo-qualidade`), a multi-select for
    `demo-problemas`, and "resposta ideal" (text → `demo-resposta-ideal`);
  - "corrigir juiz" when the judge result exists (posts a correction with
    `parent_annotation_id`, value, explanation);
  - under each action, the exact request body that was sent (method, path, JSON) and the
    response status. Showing the call is the point of the page.
- Every request from the page carries `demo=true`, `demo_run=<page session id>`,
  `source=chat-page`, so the judge filter and automation treat it like script traffic.
- Annotations posted from the page are also appended to `runs/<session>.annotations.jsonl`
  so `04_dataset.py` can use them (same fallback as 03).
- A sidebar link list to the Toqan queue, dataset and experiment pages (plain links, no
  embedded views).
- Out of scope: auth, multi-user, styling beyond clean defaults, conversation memory
  (each question is single-turn).

### Call flow (decided by Arian: setup before, run live)

- **Before the call:** Arian does every UI checkpoint (definitions, judge, queue,
  automation), runs the full loop once as rehearsal, then `00_check.py --reset`.
  He keeps that rehearsal's output as `runs/snapshot/` (committed) as the fallback.
- **On the call:** walk through the pre-made artefacts in the UI (what each is, why the
  automation must exist before traffic), then run live: `00` (all green) → chat page:
  Arian asks 2–3 prepared questions, then Felipe types his own; judge chips fill in;
  mark a few answers and correct one judge verdict from the page → open the queue in
  Toqan, review there (J/K) → `04` → `05`. Scripts `01`–`03` are the fallback for the
  page (`01 --limit 10`; rehearsal uses all 25).
- **Fallback:** `02`, `04` and `05` accept `--snapshot` to print the rehearsal results if
  the judge, automation or experiment is slow on screen. README marks where to use it.
- `00_check.py` verifies only, except it creates the queue if missing (the only setup item
  with a public API); everything else missing is printed as a UI to-do.

### Re-run / reset

Fresh `demo_run` id per run; `00_check.py --reset` clears the demo queue and removes the
demo dataset's datapoints. Definitions, judge, queue and automation persist across runs.

Felipe after the call *(Arian's call, settled after the builder check)*: artefact names
come from `DEMO_PREFIX` in `.env` (default `demo-`). Felipe can reuse Arian's artefacts as
they are, or set his own prefix and follow the README's "first-time setup" section, which
lists every UI checkpoint in order (automation before traffic). Scripts are idempotent:
look up by name, create only what is missing.

## Left to the builder

- REST shapes for evaluators, datasets/datapoints and experiments (not in the public
  OpenAPI). Find them (Toqan/orq Python SDK, app network calls, or ask the platform team).
  If a step has no usable REST endpoint, turn it into a UI checkpoint with exact clicks.
- How a router trace exposes retrievals to `{{input.retrievals}}`, and how to restrict a
  trace evaluator to `demo=true` traffic. If no filter exists, stop and raise it: the judge
  must not run on the tag-classifier traffic.
- Which model the bot and judge use (cheap, available in the workspace).
- Exact wording of KB, questions, golden answers, `bot_v2` and the judge prompt fix.
- Console formatting.
