# Sympla Annotations Demo Implementation Plan

> **Documento histórico (21/12/2026).** Mostra o plano original; várias coisas mudaram depois. O estado atual está no [README](../../../README.md) e em [api-notes](../../api-notes.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A demo repo, in PT-BR, of Toqan's human-feedback loop on a support bot: a support chat page plus numbered scripts that show judge → automation → queue → annotations → dataset → experiment.

**Architecture:** One small Python package (`demo/`) holds config, a thin Toqan HTTP client, the bot, judge-result lookup, annotation helpers and snapshots. Numbered scripts in `scripts/` and a FastAPI chat page in `app/` are thin shells over it. Toqan UI does everything that has no API (definitions, judge attach, automation, review).

**Tech Stack:** Python 3.12, uv, `openai`, `httpx`, `python-dotenv`, `rich`, `fastapi`, `uvicorn`, `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-21-annotations-demo-design.md`

## Global Constraints

- API base `https://router.toqan.ai/br` (workspace is BR region); every Toqan call sends `Authorization: Bearer <key>` and `X-Toqan-Contract: 1`.
- Everything lives in project `Sympla - Stage` (`01a21dfa-0ebb-748f-a2b0-79d1e4f1704c`); every created artefact name starts with `DEMO_PREFIX` (default `demo-`).
- Never write to `qualidade-ia-resposta`, dataset `teste`, `llm_evaluator_teste`, or anything in `Default Project`.
- The judge must score only traffic with metadata `demo=true`. If that cannot be configured, stop and report (Task 0 gate).
- Every bot request carries metadata `demo=true`, `demo_run=<run id>`, `source=<script|chat-page>`.
- Annotation keys: `demo-qualidade` (single: `correta`, `parcial`, `errada`), `demo-problemas` (multi: `inventou informação`, `não respondeu`, `faltou passo`, `tom inadequado`, `fora da base`), `demo-resposta-ideal` (text). Keys are built as `prefix + "qualidade"` etc.
- Annotation request: 1–10 entries; text values ≤ 3000 chars; correction = `{parent_annotation_id, value, explanation?}`.
- Judge pass rule: score ≥ 4.
- README, console output and UI copy in PT-BR; code identifiers in English.
- No secrets or absolute local paths committed; `.env` is gitignored.

## Review Focus

1. Annotation posted seconds after the answer → span not ingested yet → 404. Expect retry with backoff, then a clear PT-BR message, never a traceback (Task 5 test `test_post_retries_404_then_succeeds`, `test_post_gives_up_after_retries`).
2. Judge never scores a trace (filter wrong, slow pipeline) → expect timeout returning `None`, shown as "sem resultado ainda", script/page keeps going (Task 4 `test_wait_for_judge_times_out`).
3. Felipe types a question containing a CPF/card number → output/input guardrail blocks the request (non-200). Expect a friendly "bloqueado pelo guardrail" answer on the page, not a 500 (Task 3 `test_ask_guardrail_block_returns_blocked_answer`).
4. Wrong key or region → `401 "API key is not valid for this workspace"`. Expect `00_check` to say to check `TOQAN_BASE_URL` (`/br`) and the key's project (Task 2 `test_check_explains_401`).
5. "Resposta ideal" longer than 3000 chars, or empty → rejected before sending with a PT-BR message (Task 5 `test_build_body_rejects_long_text`, `test_build_body_rejects_empty_entries`).

---

## File Structure

```
pyproject.toml, .env.example, .gitignore
demo/__init__.py
demo/config.py        Config, artefact names
demo/toqan.py         ToqanAPI (httpx), ToqanError, queue helpers
demo/runs.py          run ids, jsonl read/write, snapshots
demo/bot.py           KB load, retrieval, ask()
demo/judge.py         Evaluation, find_evaluations(), wait_for_judge()
demo/annotations.py   entry builders, build_body(), post_annotations()
demo/datasets.py      dataset build (REST or UI fallback, per Task 0 notes)
demo/experiments.py   experiment create/run/read (REST or UI fallback)
data/kb.jsonl, data/questions.jsonl, data/golden.jsonl
prompts/bot_v1.txt, prompts/bot_v2.txt, prompts/judge.txt
scripts/00_check.py … 05_experiment.py
app/server.py, app/index.html
docs/api-notes.md     output of Task 0
runs/ (gitignored), runs/snapshot/ (committed)
tests/test_*.py
README.md
```

Tests use `httpx.MockTransport` everywhere: `ToqanAPI` and the OpenAI client both accept an injected `httpx.Client`.

---

### Task 0: API discovery (spike, gate)

No TDD; this task produces facts the later tasks consume. Use the Stage key (file path given out of band) via env var only; never write it to a file in the repo. GET/search only, plus the single write in step 4 on a demo trace.

**Files:**
- Create: `docs/api-notes.md`

- [ ] **Step 1:** Send one chat completion through `https://router.toqan.ai/br/v3/router/chat/completions` (cheap model from `GET /v3/router/models`) with metadata `demo=true`; record the headers `x-toqan-trace-id`, `x-toqan-trace-span-id` and how metadata must be passed (body `metadata` vs header). Record the chosen model id.
- [ ] **Step 2:** `POST /v3/traces/search` filtering by that trace id and by metadata `demo_run`; record the request shape and whether results contain `evaluations[]` with `id`, `evaluator_id`, `value`, `passed`, `explanation`, `annotator.kind`.
- [ ] **Step 3:** Find how to send snippets so the judge sees them as `{{input.retrievals}}` on a router trace; if impossible, record "snippets go in system prompt" and confirm `{{input.system_instructions}}` is filled.
- [ ] **Step 4:** In the UI create the three annotation definitions (Global Constraints), post one standard annotation to the step-1 span, then search again: record whether human annotations come back in `evaluations[]` and with which `annotator.kind`.
- [ ] **Step 5:** Find REST endpoints for evaluators, datasets/datapoints and experiments (try `GET /v2/datasets`, `/v2/evaluators`, `/v2/experiments`, `/v2/sheets`, and the orq/Toqan Python SDK source). For each: endpoint + body, or "UI only".
- [ ] **Step 6 (gate):** In the UI, check whether a trace evaluator can be limited to metadata `demo=true`. Record yes/no and the exact setting. **If no: stop the plan and report to Arian.**
- [ ] **Step 7:** Write `prompts/judge.txt`: Sympla's `llm_evaluator_teste` prompt with the pass rule made consistent ("nota ≥ 4", threshold setting 4) and a line telling the judge to grade without `expected_output` when it is empty. Create judge `demo-judge-atendimento` from it (REST if step 5 found one, else UI), limited to `demo=true`, then queue `demo-qualidade-atendimento` and automation `demo-reprovadas-para-revisao` (judge failed → add to queue, sampling 100). Record their ids; the judge id goes in `.env` as `DEMO_JUDGE_ID`.
- [ ] **Step 8:** Write `docs/api-notes.md` with one section per step: request, response excerpt, decision, created ids. Later tasks read it.
- [ ] **Step 9: Commit**

```bash
git init && git add docs/ prompts/judge.txt && git commit -m "docs: design, plan and API notes for annotations demo"
```

---

### Task 1: Scaffold, config, client, runs

**Files:**
- Create: `pyproject.toml`, `.env.example`, `.gitignore`, `demo/__init__.py`, `demo/config.py`, `demo/toqan.py`, `demo/runs.py`
- Test: `tests/test_config.py`, `tests/test_toqan.py`, `tests/test_runs.py`

**Interfaces:**
- Produces:
  - `Config` (frozen dataclass): `api_key: str`, `base_url: str`, `project_id: str`, `prefix: str`, `model: str`, `ui_base_url: str`; `Config.load(env: Mapping[str,str] | None = None) -> Config` (reads `.env` + env; `TOQAN_API_KEY` required; defaults `TOQAN_BASE_URL=https://router.toqan.ai/br`, `DEMO_PREFIX=demo-`, `DEMO_MODEL` from Task 0).
  - `Config.name(suffix: str) -> str` → `prefix + suffix` (e.g. `name("qualidade")`).
  - `ToqanError(Exception)`: `status: int`, `body: str`, `hint: str | None`.
  - `ToqanAPI(cfg: Config, client: httpx.Client | None = None)`: `get(path, params=None) -> dict`, `post(path, json) -> dict`, `delete(path, json=None) -> dict`; non-2xx raises `ToqanError`; 401 sets `hint` = PT-BR text pointing at `TOQAN_BASE_URL` region and the key's project.
  - `ToqanAPI.find_queue(display_name) -> dict | None`, `ensure_queue(display_name, description) -> dict`, `queue_items(queue_id) -> list[dict]`, `clear_queue(queue_id) -> None`.
  - `runs.new_run_id() -> str` (`YYYYmmdd-HHMMSS`), `runs.append_jsonl(path: Path, row: dict)`, `runs.read_jsonl(path) -> list[dict]`, `runs.latest_run(kind: str = "") -> Path | None`, `runs.save_snapshot(name: str, data) -> Path`, `runs.load_snapshot(name: str)`. Run files live in `runs/`, snapshots in `runs/snapshot/`.

- [ ] **Step 1: Write failing tests**

```python
def test_load_defaults():
    cfg = Config.load({"TOQAN_API_KEY": "k", "TOQAN_PROJECT_ID": "p"})
    assert cfg.base_url == "https://router.toqan.ai/br"
    assert cfg.prefix == "demo-"
    assert cfg.name("qualidade") == "demo-qualidade"

def test_load_requires_key():
    with pytest.raises(SystemExit): Config.load({})

def test_headers_sent():  # MockTransport captures request
    assert req.headers["Authorization"] == "Bearer k"
    assert req.headers["X-Toqan-Contract"] == "1"

def test_401_sets_region_hint():
    # transport returns 401 {"message":"API key is not valid for this workspace..."}
    with pytest.raises(ToqanError) as e: api.get("/v2/annotation-queues")
    assert "TOQAN_BASE_URL" in e.value.hint

def test_ensure_queue_creates_only_when_missing():  # list returns [] → one POST; list returns match → zero POST
def test_jsonl_roundtrip(tmp_path):
def test_snapshot_roundtrip(tmp_path):
```

- [ ] **Step 2:** Run `uv run pytest -q` → FAIL (modules missing).
- [ ] **Step 3:** Implement the interfaces above. `.gitignore`: `.env`, `runs/*` except `runs/snapshot/`, `.venv`, `__pycache__`.
- [ ] **Step 4:** Run `uv run pytest -q` → all pass.
- [ ] **Step 5: Commit** `git commit -m "feat: config, Toqan client and run files"`

---

### Task 2: 00_check.py

**Files:**
- Create: `scripts/00_check.py`
- Test: `tests/test_check.py`

**Interfaces:**
- Consumes: `Config`, `ToqanAPI` (queue helpers), `ToqanError.hint`.
- Produces: `check(api, cfg) -> list[CheckItem]` where `CheckItem(name: str, ok: bool, detail: str)`; `main(argv)` with `--reset` (clears demo queue, then dataset per `docs/api-notes.md`).

- [ ] **Step 1: Failing tests**

```python
def test_check_creates_queue_if_missing():   # item "fila" ok=True, detail contains "criada"
def test_check_lists_ui_todos():              # definitions/judge/automation not verifiable → ok=False with UI path text
def test_check_explains_401():                # ToqanError 401 → single item ok=False, detail includes hint
def test_reset_clears_queue():                # DELETE .../annotation-queues/{id}/clear called once
```

- [ ] **Step 2:** `uv run pytest tests/test_check.py -q` → FAIL.
- [ ] **Step 3:** Implement. Queue name `cfg.name("qualidade-atendimento")`, description "Respostas reprovadas pelo juiz de atendimento (demo)". UI to-dos (exact PT-BR paths from `docs/api-notes.md`): definições de anotação, juiz `cfg.name("judge-atendimento")` (filtro `demo=true`), automação `cfg.name("reprovadas-para-revisao")` (salva antes do tráfego). Print with `rich` table: ✔/✘, item, detalhe.
- [ ] **Step 4:** Tests pass; run once live: `uv run scripts/00_check.py` → table, queue exists.
- [ ] **Step 5: Commit** `git commit -m "feat: 00_check setup verifier"`

---

### Task 3: Bot, content and 01_traffic.py

**Files:**
- Create: `demo/bot.py`, `data/kb.jsonl`, `data/questions.jsonl`, `data/golden.jsonl`, `prompts/bot_v1.txt`, `prompts/bot_v2.txt`, `scripts/01_traffic.py`
- Test: `tests/test_bot.py`

**Interfaces:**
- Consumes: `Config`, `runs.*`, Task 0 notes (model, metadata shape, retrievals vs system prompt).
- Produces:
  - `Snippet(id: str, title: str, text: str)`; `load_kb(path=Path("data/kb.jsonl")) -> list[Snippet]`
  - `retrieve(question: str, kb: list[Snippet], k: int = 2) -> list[Snippet]` — lowercase, strip accents, token overlap count, ties by kb order, drop zero-overlap.
  - `BotAnswer(question, answer, trace_id: str | None, span_id: str | None, snippets: list[Snippet], blocked: bool)`
  - `ask(question: str, cfg: Config, run_id: str, source: str, prompt_version: str = "v1", client: httpx.Client | None = None) -> BotAnswer` — reads ids from raw response headers (`with_raw_response`).
  - `01_traffic.py --limit N` (default 10; `--all` for 25) writes `runs/<run_id>.jsonl` rows `{question_id, question, answer, trace_id, span_id}`.

Content (Arian's calls in the spec): ~12 KB snippets on ingressos, transferência, reembolso, meia-entrada, acompanhar pedido, cancelamento de evento, troca de titularidade, nota fiscal, acessibilidade, ingresso não chegou, alterar dados, contato com produtor. ~25 questions in `questions.jsonl` (`{id, question, kind}` with kind `na-base|ambígua|fora-da-base|várias-partes`), ~15 `golden.jsonl` rows `{question, expected_output}`. `bot_v1` lacks "se não souber, diga que não sabe" and step-by-step instructions; `bot_v2` adds both and "cite só o que está nos trechos".

- [ ] **Step 1: Failing tests**

```python
def test_retrieve_ranks_by_overlap():          # "transferir ingresso" → transferência snippet first
def test_retrieve_ignores_accents():           # "reembolso" matches "Reembolso"; "não" == "nao"
def test_retrieve_no_overlap_returns_empty():
def test_ask_reads_trace_headers():            # mock returns x-toqan-trace-id/x-toqan-trace-span-id
def test_ask_sends_demo_metadata():            # request body/headers carry demo=true, demo_run, source
def test_ask_guardrail_block_returns_blocked_answer():  # mock 4xx guardrail → blocked=True, answer mentions "bloqueado"
def test_questions_file_has_all_kinds():       # each kind present at least twice
```

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement `bot.py`, write content files, implement `01_traffic.py` (rich table: id, pergunta curta, trace curto).
- [ ] **Step 4:** Tests pass; live: `uv run scripts/01_traffic.py --limit 3` → 3 rows with trace ids; check in Toqan UI they carry `demo=true`.
- [ ] **Step 5: Commit** `git commit -m "feat: support bot, content and 01_traffic"`

---

### Task 4: Judge lookup and 02_judge_results.py

**Files:**
- Create: `demo/judge.py`, `scripts/02_judge_results.py`
- Test: `tests/test_judge.py`

**Interfaces:**
- Consumes: `ToqanAPI`, search shape from `docs/api-notes.md`, `runs.latest_run`, `runs.save_snapshot/load_snapshot`.
- Produces:
  - `Evaluation(id: str, evaluator_id: str, value, passed: bool | None, explanation: str | None, annotator_kind: str)`
  - `find_evaluations(api, trace_id: str) -> list[Evaluation]`
  - `judge_result(evals: list[Evaluation], judge_id: str) -> Evaluation | None` (latest by id order)
  - `wait_for_judge(api, trace_id, judge_id, timeout_s: float = 120, poll_s: float = 5, sleep=time.sleep) -> Evaluation | None`
  - `passed(ev: Evaluation) -> bool` → `ev.passed` if set else `float(ev.value) >= 4`
  - `02_judge_results.py [--run PATH] [--snapshot]`: table pergunta / nota / aprovada? / explicação; then queue items count and which run traces are in the queue. `--snapshot` prints `runs/snapshot/judge.json` instead. After a live run it saves the snapshot when `--save-snapshot` is given.

- [ ] **Step 1: Failing tests**

```python
def test_find_evaluations_parses_search():     # fixture copied from Task 0 response
def test_judge_result_filters_by_evaluator():  # guardrail evals ignored
def test_passed_uses_score_threshold():        # value 4 → True, 3 → False, passed=False overrides
def test_wait_for_judge_polls_until_present(): # first search empty, second has judge → returns it, sleep called once
def test_wait_for_judge_times_out():           # never present → None, no exception
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Tests pass; live on the Task 3 run → scores appear (or "sem resultado ainda" after timeout).
- [ ] **Step 5: Commit** `git commit -m "feat: judge lookup and 02_judge_results"`

---

### Task 5: Annotations and 03_annotate_api.py

**Files:**
- Create: `demo/annotations.py`, `scripts/03_annotate_api.py`
- Test: `tests/test_annotations.py`

**Interfaces:**
- Consumes: `ToqanAPI`, `Config.name`, `judge.find_evaluations/judge_result`, `runs.append_jsonl`.
- Produces:
  - `standard(key: str, value: str | int | float | bool | list[str]) -> dict`
  - `correction(parent_annotation_id: str, value, explanation: str | None = None) -> dict`
  - `build_body(entries: list[dict], identity_id: str | None = None) -> dict` — raises `ValueError` (PT-BR message) on 0 or >10 entries, any string value or explanation > 3000 chars, entry with both `key` and `parent_annotation_id`.
  - `post_annotations(api, trace_id, span_id, entries, identity_id=None, retries: int = 5, backoff_s: float = 2.0, sleep=time.sleep) -> tuple[dict, int]` → (body sent, final status); retries only on 404; after retries raises `ToqanError` with hint "span ainda não indexado, tente de novo em alguns segundos".
  - Every successful post appends `{trace_id, span_id, entries}` to `runs/<run_id>.annotations.jsonl`.
  - `03_annotate_api.py [--run PATH]`: for 3 rows of the run posts qualidade + problemas + resposta-ideal (identity `atendente-demo`), and for the first row with a judge result posts one correction flipping it with an explanation. Prints each method, path and JSON body.

- [ ] **Step 1: Failing tests**

```python
def test_standard_and_correction_shapes():
    assert standard("demo-qualidade", "errada") == {"key": "demo-qualidade", "value": "errada"}
    assert correction("ev1", False, "x") == {"parent_annotation_id": "ev1", "value": False, "explanation": "x"}
def test_build_body_adds_identity():          # {"annotations":[...], "metadata":{"identity_id":"atendente-demo"}}
def test_build_body_rejects_long_text():      # 3001 chars → ValueError
def test_build_body_rejects_empty_entries():
def test_build_body_rejects_eleven_entries():
def test_post_retries_404_then_succeeds():    # 404, 404, 200 → status 200, sleep called twice
def test_post_gives_up_after_retries():       # always 404 → ToqanError with hint
def test_post_appends_local_log(tmp_path):
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Tests pass; live `uv run scripts/03_annotate_api.py` → 200s; annotations visible on the traces in Toqan.
- [ ] **Step 5: Commit** `git commit -m "feat: annotation helpers and 03_annotate_api"`

---

### Task 6: 04_dataset.py

**Files:**
- Create: `demo/datasets.py`, `scripts/04_dataset.py`
- Test: `tests/test_datasets.py`

**Interfaces:**
- Consumes: `docs/api-notes.md` (dataset REST or UI only), `judge.find_evaluations`, `runs.read_jsonl`, snapshots.
- Produces:
  - `golden_rows(golden_path, annotation_logs: list[Path], api=None) -> list[dict]` rows `{question, expected_output, source}`; `source` is `golden` or `revisão`. Human `resposta-ideal` from Toqan search (`annotator_kind` human) when readable, else from local annotation logs. Dedup by normalized question; review wins over golden.
  - `sync_dataset(api, cfg, rows) -> int` when REST exists (create dataset `cfg.name("atendimento-golden")` if missing, upsert rows); otherwise write `runs/dataset.csv` in the UI import format and print the exact UI steps.
  - `04_dataset.py [--snapshot]` prints the rows table.

- [ ] **Step 1: Failing tests** `test_review_overrides_golden`, `test_falls_back_to_local_logs`, `test_dedup_normalizes_question`, plus `test_sync_creates_dataset_once` (REST path) or `test_writes_import_csv` (UI path) — whichever Task 0 decided.
- [ ] **Step 2–4:** FAIL → implement → pass; live run shows golden + reviewed rows.
- [ ] **Step 5: Commit** `git commit -m "feat: golden dataset builder"`

---

### Task 7: 05_experiment.py

**Files:**
- Create: `demo/experiments.py`, `scripts/05_experiment.py`
- Test: `tests/test_experiments.py`

**Interfaces:**
- Consumes: `docs/api-notes.md`, dataset from Task 6, prompts v1/v2, `Config.name`, `DEMO_JUDGE_ID`.
- Produces:
  - `experiment_spec(cfg, dataset_id, judge_id) -> dict`: key `cfg.name("bot-v1-vs-v2")`, two prompt columns (`bot_v1`, `bot_v2`, same model, snippets per row as in Task 0 notes), evaluator judge.
  - `run_experiment(api, spec, timeout_s=600) -> dict` (REST) or printed UI steps; `summarize(results) -> dict[str, float]` pass rate per variant using `judge.passed` rule.
  - `05_experiment.py [--snapshot]`: per-row table + pass rate per variant.

- [ ] **Step 1: Failing tests** `test_spec_has_two_columns_and_judge`, `test_summarize_pass_rate` (scores [5,3,4] → 0.67), `test_summarize_ignores_missing_scores`.
- [ ] **Step 2–4:** FAIL → implement → pass; live: experiment runs (or UI steps printed), v2 pass rate visible.
- [ ] **Step 5: Commit** `git commit -m "feat: experiment v1 vs v2"`

---

### Task 8: Support chat page

**Files:**
- Create: `app/server.py`, `app/index.html`
- Test: `tests/test_server.py`

**Interfaces:**
- Consumes: `bot.ask`, `judge.wait_for_judge/find_evaluations/judge_result`, `annotations.*`, `Config`.
- Produces (JSON API used by `index.html`):
  - `POST /api/ask {question}` → `{question, answer, trace_id, span_id, blocked, toqan_url}`; source `chat-page`, run id = server session id.
  - `GET /api/judge/{trace_id}` → `{status: "pending"|"done"|"timeout", score, passed, explanation, evaluation_id}` (single search, no server-side long wait; page polls every 3 s up to 120 s).
  - `POST /api/annotate {trace_id, span_id, entries}` and `POST /api/correct {trace_id, span_id, evaluation_id, value, explanation}` → `{request: {method, path, body}, status}`; validation errors → 422 with PT-BR `detail`.
  - `GET /` serves `index.html`.
- `index.html` (vanilla JS, no build): layout of wireframe B — title "Atendimento Sympla (demo)", thread, input + "Enviar"; per answer: trace id + "abrir no Toqan", judge chip (avaliando… → "nota N · aprovada/reprovada", explanation in `title`), buttons correta/parcial/errada, checkboxes for problemas, "resposta ideal" textarea (counter /3000), "corrigir juiz" once a judge result exists, and a `<pre>` with the last request sent + status. Sidebar links to queue, dataset and experiment in Toqan (`cfg.ui_base_url`).

- [ ] **Step 1: Failing tests** (FastAPI `TestClient`, `ToqanAPI`/OpenAI mocked)

```python
def test_ask_returns_trace_and_link():
def test_ask_blocked_by_guardrail_is_200_with_blocked_true():
def test_judge_pending_then_done():
def test_annotate_returns_request_echo():      # response.request.path == f"/v2/traces/{t}/spans/{s}/annotation"
def test_annotate_long_text_is_422():
def test_correct_builds_parent_annotation():
```

- [ ] **Step 2–4:** FAIL → implement → pass.
- [ ] **Step 5:** Live: `uv run app/server.py`, open `http://localhost:8000`, ask 2 questions, see judge chip fill, annotate one, correct one, open link in Toqan and confirm the annotation is there and the failed one is in the queue.
- [ ] **Step 6: Commit** `git commit -m "feat: support chat page"`

---

### Task 9: README (call script) and rehearsal snapshot

**Files:**
- Create: `README.md`, `runs/snapshot/*` (from rehearsal)

- [ ] **Step 1:** Write `README.md` in PT-BR with sections: O que é; Pré-requisitos (`uv`, `.env`); Primeira configuração (UI checkpoints in order, automation **antes** do tráfego, exact names from `Config.name`); Roteiro da chamada (antes / ao vivo / plano B with `--snapshot`); O que cada script mostra; Como replicar em `qualidade-ia-resposta` (the missing automation on their real queue); Limpeza (`00_check.py --reset`).
- [ ] **Step 2:** Rehearsal: `00` → page with 5 questions → `01 --all` → `02 --save-snapshot` → `03` → `04 --save-snapshot` → `05 --save-snapshot`; fix whatever breaks (fixes go to the owning task's module with a test).
- [ ] **Step 3:** `uv run scripts/00_check.py --reset`; confirm queue empty.
- [ ] **Step 4:** Verify `--snapshot` on 02, 04, 05 prints the rehearsal results with no network (`TOQAN_API_KEY=x uv run scripts/02_judge_results.py --snapshot`).
- [ ] **Step 5:** `uv run pytest -q` all green; `git grep -n "toqan-sympla-annotation-key\|/Users/"` → no matches.
- [ ] **Step 6: Commit** `git commit -m "docs: PT-BR call script and rehearsal snapshot"`
