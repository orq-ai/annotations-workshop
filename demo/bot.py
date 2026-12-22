"""Bot de atendimento da demo: busca trechos da central de ajuda e chama o Toqan Router."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from demo.config import Config
from demo.toqan import REGION_HINT, ToqanAPI, ToqanError

KB_NAME = "central-de-ajuda"
AGENT_NAME = "atendimento-kb"
BLOCKED_ANSWER = "Pedido bloqueado pela política de dados (guardrail). Não envie CPF, cartão ou dados pessoais no chat."


@dataclass
class Snippet:
    title: str
    text: str


@dataclass
class BotAnswer:
    question: str
    answer: str
    trace_id: str | None
    span_id: str | None
    snippets: list[Snippet] = field(default_factory=list)
    blocked: bool = False


def load_kb(path: Path = Path("data/kb.jsonl")) -> list[Snippet]:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [Snippet(r["title"], r["text"]) for r in rows]


def find_kb(api: ToqanAPI, cfg: Config) -> dict | None:
    bases = api.get("/v2/knowledge", {"limit": 50}).get("data", [])
    return next((b for b in bases if b.get("key") == cfg.name(KB_NAME)), None)


def search_kb(api: ToqanAPI, cfg: Config, question: str, k: int = 3) -> list[Snippet]:
    """The k help texts closest to the question, from the Toqan knowledge base."""
    kb = find_kb(api, cfg)
    if kb is None:
        name = cfg.name(KB_NAME)
        raise ToqanError(404, f"knowledge base {name} não existe", f"Falta a knowledge base {name}: rode scripts/00_check.py")
    out = []
    # Toqan's search is approximate: a small top_k can skip a closer text, so ask for more and keep the best k
    body = {"query": question, "top_k": max(k, 5)}
    for m in api.post(f"/v2/knowledge/{kb['_id']}/search", body).get("matches", [])[:k]:
        title, _, text = m["text"].partition("\n")  # chunk = title, newline, text (demo.checks.create_kb)
        out.append(Snippet(title, text))
    return out


def agent_snippets(resp: dict) -> list[Snippet]:
    """The help texts a managed agent found: results of its knowledge base queries, without repeats."""
    chunks = [c["text"] for o in resp.get("output") or [] if o.get("type") == "orq:query_knowledge_base"
              for c in o.get("result") or []]
    return [Snippet(title, text) for title, _, text in (c.partition("\n") for c in dict.fromkeys(chunks))]


def format_snippets(snippets: list[Snippet]) -> str:
    return "\n\n".join(f"[{s.title}]\n{s.text}" for s in snippets) or "(nenhum trecho encontrado)"


def system_prompt(version: str, snippets: list[Snippet]) -> str:
    base = Path(f"prompts/bot_{version}.txt").read_text()
    return f"{base}\n\nTrechos da central de ajuda:\n{format_snippets(snippets)}"


def output_text(resp: dict) -> str:
    """Responses API text: message items → output_text parts (Toqan sends no `output_text` shortcut)."""
    return "".join(
        c.get("text", "")
        for o in resp.get("output") or []
        if o.get("type") == "message"
        for c in o.get("content") or []
        if c.get("type") == "output_text"
    )


def ask(
    question: str,
    cfg: Config,
    run_id: str,
    source: str,
    prompt_version: str = "v1",
    client: httpx.Client | None = None,
) -> BotAnswer:
    http = client or httpx.Client(timeout=60)
    snippets = search_kb(ToqanAPI(cfg, http), cfg, question)
    body = {
        "model": cfg.model,
        "instructions": system_prompt(prompt_version, snippets),
        "input": question,
        "metadata": {"demo": "true", "demo_run": run_id, "source": source, "prompt_version": prompt_version},
        # no per-request guardrails: /responses accepts but ignores them; demo.judge.evaluate runs the judge
    }
    return _respond(http, cfg, body, snippets)


def ask_agent(question: str, cfg: Config, run_id: str, source: str, client: httpx.Client | None = None,
              agent: str = AGENT_NAME) -> BotAnswer:
    """Same endpoint, but the managed agent in Toqan has the prompt and searches the knowledge base.
    `agent` can point at a deployment: "<agent>@<deployment key>"."""
    body = {
        "model": "agent/" + cfg.name(agent),
        "input": question,
        "metadata": {"demo": "true", "demo_run": run_id, "source": source},
    }
    return _respond(client or httpx.Client(timeout=60), cfg, body)


def _respond(http: httpx.Client, cfg: Config, body: dict, snippets: list[Snippet] | None = None) -> BotAnswer:
    """Call the Responses API; without `snippets`, take the texts from the agent's own searches."""
    question = body["input"]
    r = http.post(
        cfg.base_url + "/v3/router/responses",
        json=body,
        headers={"Authorization": f"Bearer {cfg.api_key}"},
    )
    ids = r.headers.get("x-toqan-trace-id"), r.headers.get("x-toqan-trace-span-id")
    if r.status_code >= 400 and r.status_code != 401 and any(w in r.text.lower() for w in ("guardrail", "block")):
        return BotAnswer(question, BLOCKED_ANSWER, *ids, snippets or [], blocked=True)
    if r.status_code >= 400:
        raise ToqanError(r.status_code, r.text, REGION_HINT if r.status_code in (401, 403) else None)
    resp = r.json()
    return BotAnswer(question, output_text(resp), *ids, agent_snippets(resp) if snippets is None else snippets)
