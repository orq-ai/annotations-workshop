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
- Read-back of human annotations: pending UI definitions (check in Task 5 live step).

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
| Automation `demo-reprovadas-para-revisao` | **UI to-do** (filter `demo-judge-atendimento` score < 4 → add to queue, sampling 100) |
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
