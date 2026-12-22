# Toqan API notes (Task 0, verified 2026-12-21 with the Sympla - Stage key)

Workspace `4158de66-…` is in the **BR region**. Base URL `https://router.toqan.ai/br`.
The key is scoped to project `Sympla - Stage` (`01a21dfa-0ebb-748f-a2b0-79d1e4f1704c`);
calls touching `Default Project` return `Project out of scope for this API key`.
The EU base returns `401 API key is not valid for this workspace`.

## 1. Router call, trace ids, metadata

- `POST /v3/router/chat/completions`, OpenAI-compatible body, `Authorization: Bearer`.
- Response headers: `x-toqan-trace-id`, `x-toqan-trace-span-id` (span = the chat span to annotate).
- Body `metadata` (string values, max 16 keys) is stored on the trace as
  `attributes.metadata` → `{"demo":"true","demo_run":"…","source":"…"}`.
- Model: `openai/gpt-6-luna` (what Sympla already uses; cheap).
- Stage guardrails `sympla-block-payment-data` (input) and `sympla-block-br-pii` (output)
  run on every request in the project.

## 2. Reading traces and evaluations

- REST `POST /v3/traces/search` body `{from, to, filters:[{field, op, values}], limit}`.
  Filters that work: `trace_id`, `metadata.demo_run`, `evaluator_key` + `eval_passed`.
  **The REST result does not include evaluation values, ids or explanations.**
  `GET /v3/traces/{id}` and `/spans` don't either; no `/v2/traces*` route exists.
- The Toqan **MCP server is reachable over plain HTTP with the same key**:
  `POST https://router.toqan.ai/br/v2/mcp`, headers `Authorization: Bearer`,
  `Content-Type: application/json`, `Accept: application/json, text/event-stream`,
  `MCP-Protocol-Version: 2025-06-18`; body JSON-RPC
  `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":…,"arguments":{…}}}`.
  Stateless: no `initialize` needed per call. Result text = `result.content[0].text` (JSON).
- `list_traces` with `{trace_id, start_time_after}` returns
  `items[0].attributes.orq.evaluations[]`, each
  `{id, evaluator_id, evaluator_config_type, value, passed, explanation, annotator:{kind}}`.
  `id` is the `parent_annotation_id` for a correction.

**Ruling:** read judge results via MCP `list_traces`; REST search only for listing a run.

## 3. How the judge sees the help-center snippets

- Snippets go in the **system prompt**; the judge reads them through
  `{{input.system_instructions}}`. Verified: the judge's explanation cites the snippet.
- `{{input.retrievals}}` is not filled on router traces (no knowledge base involved).

## 4. Annotations

- `POST /v2/traces/{trace_id}/spans/{span_id}/annotation` with `X-Toqan-Contract: 1`.
- Definitions `demo-qualidade`, `demo-problemas`, `demo-resposta-ideal` **must be created in
  the UI** (no API / MCP tool). Until then: `404 The human review with key "demo-qualidade"
  for project … was not found.`
- Read-back of human annotations (MCP `list_traces`): `evaluation_type: "human_review"`, `human_review_id`, `output_schema`;
  **the definition key is not returned**. Text comes in `value`, categorical answers in `values`.

## 5. Evaluators, datasets, experiments (no REST; all via MCP tools)

| Need | MCP tool | Key arguments |
|---|---|---|
| create judge | `create_llm_eval` | `key`, `path: "Sympla - Stage"`, `model`, `output_type`, `prompt` |
| datasets | `search_entities(type=dataset, query)`, `create_dataset(display_name, path)` | |
| rows | `create_datapoints(dataset_id, datapoints[{inputs, messages, expected_output}])` (≤100), `list_datapoints`, `delete_datapoints` | |
| experiment | `create_experiment(experiment:{key, dataset:{id}, task:{type:"prompt", models:[…]}, evaluators:[{id}]}, auto_run)` | |
| results | `list_experiment_runs(sheet_id)`, `get_experiment_run(experiment_id, run_id)` | |

## 6. Gate: judge only on demo traffic — PASSED

Chat completions accept a per-request `guardrails: [{id: "<evaluator key>", execute_on: "output"}]`.
Attaching `demo-judge-atendimento` this way runs it **only on requests that ask for it**
(the bot's), so tag-classifier traffic is never scored. No project-wide setting needed.

- Created without `guardrail_config` → it **never blocks** (both probe answers returned 200)
  and records `passed: true` regardless of score. Probe scores: good answer 5, invented
  answer 2. **Ruling:** pass/fail = `value >= 4`, ignore `passed` for this judge.
- `evaluator_config_type` shows as `output_guardrail`.

## 7. Created artefacts

| Artefact | Id |
|---|---|
| Judge `demo-judge-atendimento` (model `openai/gpt-5.6-luna`, number 1–5) | `01MAD0P4720HYTE45J3DBSN0E5` |
| Queue `demo-qualidade-atendimento` (Stage) | `01MAD0RECBVKFY2EXSH30BDA6X` |
| Automation `demo-reprovadas-kb-para-revisao` | created in the UI 2026-12-22 (filter `demo-judge-atendimento-kb` score < 4 → add to queue, sampling 100) |
| Knowledge base `demo-central-de-ajuda` | `01MAENXX49EW1K2ZKKW3N3NANF` |
| Agent `demo-atendimento-kb` | `01MAENYFDM7XQFD30R2QGETG6B` |
| Annotation definitions | created in the UI 2026-12-22; queues show every definition of the project |

Queue items can also be added via API: `POST /v2/annotation-queues/{id}/items`
`{"items":[{"trace_id","span_id"}]}` — fallback if the automation does not fire.

## 8. Responses API and the judge (2026-12-21)

- Bot moved to `POST /v3/router/responses` (`instructions` + `input`; text at
  `output[type=message].content[type=output_text].text`; same `x-toqan-trace-id` headers; `metadata` kept).
- Per-request `guardrails` is a known parameter on `/responses` but the judge **never runs** (checked minutes later).
- Automation action "Apply Evaluator" is *Coming soon* (UI), so automations can't run the judge.
- `POST /v3/traces/{t}/spans/{s}/evaluate {evaluator_id}` → `{value, explanation, passed, trace_id/span_id of its own}`;
  the evaluation is **not** attached to the bot's trace. Fresh spans need 5–20 s: retry 404 "trace (span) not found" /
  "source span payload has expired" and 400 "trace has no supported execution to evaluate".
- `POST /v3/evaluators/{id}/invoke` also exists (standalone, no trace).
- Queue items via API: `POST /v2/annotation-queues/{id}/items {"items":[{trace_id, span_id}]}` → item has `trace_id`, `span_id`.
- **Ruling:** judge via `evaluate` + queue via API; judge corrections dropped (no evaluation on the trace to anchor them).
  Holds for direct model calls only; agents differ, see §9.

## 9. Managed agents and knowledge base (2026-12-22)

- Agents: MCP `create_agent` / `update_agent`; call with `model: "agent/<key>"` on `/v3/router/responses`, `variables` fill `{{…}}`.
- Evaluators in the agent's settings run on every answer and **are stored on the trace**, so the "score < 4 → queue" automation
  fires (score and queue item seen within 15 s) and `parent_annotation_id` corrections work.
- A new agent got `google_search` and `web_scraper` by default; remove them with `update_agent`.
- An agent's `/responses` output has the texts it found: items of type `orq:query_knowledge_base`, field `result`.
- Knowledge base over REST: `POST /v2/knowledge`, `/{id}/datasources`, `/{id}/datasources/{ds}/chunks` (JSON array),
  `/{id}/search`. Needs an embedding model enabled in the workspace, otherwise 403.
- Knowledge base search is approximate: `top_k: 2` is not the first 2 of `top_k: 5`. On our 15 questions, `top_k` 2 missed a needed text in
  2 of them, 3 and 4 in 1; asking for 5 and keeping the best 3 missed none (same result in 3 tries). `search_kb` does that.
- Evaluator prompts can read tool results: `{{output.tools_called}}` and `{{input.retrievals}}`. The judge copy that uses both
  (`demo-judge-atendimento-kb`, `01MAEQG5BKMG84TDKR7GKDHT17`) scores the KB agent correctly; not known which of the two carries the texts.
- An agent that queries the knowledge base through its tools returns the texts in the tool result, not in the instructions. The first judge reads
  only `{{input.system_instructions}}`, so it scored correct answers 2–3 as invented. Searching first and passing the texts in the
  instructions scored 5; so does the second judge (previous item).
- Experiments: MCP `create_experiment` and `list_experiment_runs` answered `Unavailable` for every request (even an empty experiment);
  the UI works. `create_experiment` has no field for annotation definitions: add them in the UI (they work on a finished run too).
- Experiments: `demo-bot-v1-vs-v2` `01MAEPVE8HBPXCZA7NZX11TA1F`, `demo-codigo-vs-agente` `01MAES2YTPC036EDQZHKKARZKJ`
  (one experiment can mix prompt and agent columns).
- `GET /v2/annotation-queues/{id}/items` returns 10 items by default; `limit=50` works.
- Monitor `demo-ciclo-de-qualidade` `monitor_01maesmyz4sd9s3v2e7yad6nm5`, created with MCP `create_monitor`. Metric names and the filters each one accepts:
  `GET /v3/telemetry/capabilities`; try a query with `POST /v3/telemetry/query`.
- `genai.*` metrics don't take `metadata.*` or `eval_score` filters; `trace_count`, `duration_ms`, `cost.total` and `error_count` do. `eval_score` matches any
  evaluation on the trace, guardrails included. No metric covers annotations or queues.
- `/evaluate` runs count in `genai.evaluator.*` even though the score is not stored on the trace.

## 10. Agent Deployments (2026-12-22)

- Call one with `model: "agent/<key>@<deployment key>"` on `/v3/router/responses`. Same trace headers; `metadata` is kept and Toqan adds
  `agent_deployment_id` and `agent_deployment_run_id`.
- `/v3/traces/{t}/spans/{s}/evaluate` works on the returned span (both demo judges scored it).
- From the handoff, not rechecked here: `/v3/deployments` is not routed (HTML with status 200), a paused deployment answers
  `409 deployment_paused`, and keys can't change after creation.
- Agent `demo-triagem-suporte` `01MAFAY3Q0A1XGBV8RP2WEXXD1`; deployments `triagem-webhook` `01MAFAY3YRP80A8J2XMAF46J3Z` and
  `triagem-diaria` `01MAFAY46K2X1QGVEZD36WEB69` (paused).
