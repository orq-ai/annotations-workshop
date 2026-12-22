"""Página de atendimento (demo): pergunta → bot → juiz → anotação humana, tudo visível.

uv run app/server.py   →  http://localhost:8000
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from demo.annotations import build_body, post_annotations
from demo.bot import AGENT_NAME, ask, ask_agent
from demo.checks import judge_key, queue_name
from demo.config import Config
from demo.judge import judge_and_route, passed, wait_agent_judge
from demo.runs import append_jsonl, new_run_id, read_jsonl, run_path
from demo.toqan import ToqanAPI, ToqanError

IDENTITY = "atendente-demo"
INDEX = Path(__file__).with_name("index.html")
# one example per kind of question; the label says what it tests
EXAMPLES = {"q02": "Está na base", "q14": "Fora da base", "q21": "Várias partes", "q09": "Ambígua"}


class AskIn(BaseModel):
    question: str
    mode: Literal["code", "agent"] = "code"  # who does the work: our code or the managed agent


class AnnotateIn(BaseModel):
    trace_id: str
    span_id: str
    entries: list[dict]


def make_app(cfg: Config | None = None, http: httpx.Client | None = None) -> FastAPI:
    cfg = cfg or Config.load()
    api = ToqanAPI(cfg, client=http)
    session = new_run_id()  # run id for everything asked from this page
    log = run_path(session, "annotations")
    asked = run_path(session, "page")  # trace → question, so 04_dataset.py can use answers reviewed from here
    state: dict = {}
    judging: dict = {}  # trace_id → Future[(Evaluation, queued)]
    pool = ThreadPoolExecutor(max_workers=4)
    app = FastAPI(title="Atendimento Sympla (demo)")

    @app.exception_handler(ToqanError)
    def toqan_error(request, e: ToqanError):
        return JSONResponse({"detail": e.hint or e.body[:300]}, status_code=502)

    @app.exception_handler(httpx.HTTPError)
    def network_error(request, e: httpx.HTTPError):
        return JSONResponse({"detail": "Toqan não respondeu, tente de novo"}, status_code=502)

    def judge_id(key: str) -> str:
        if key not in state:
            state[key] = api.mcp("get_llm_eval", {"key": key})["_id"]
        return state[key]

    def queue_id() -> str | None:
        if "queue" not in state:
            q = api.find_queue(queue_name(cfg))
            state["queue"] = q["_id"] if q else None
        return state["queue"]

    def send(trace_id: str, span_id: str, entries: list[dict]) -> dict:
        try:
            build_body(entries, IDENTITY)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        try:
            body, status = post_annotations(api, trace_id, span_id, entries, IDENTITY, log=log)
        except ToqanError as e:
            raise HTTPException(502, e.hint or e.body[:300]) from None
        path = f"/v2/traces/{trace_id}/spans/{span_id}/annotation"
        return {"request": {"method": "POST", "path": path, "body": body}, "status": status}

    @app.get("/")
    def index():
        return FileResponse(INDEX)

    @app.get("/api/config")
    def config():
        links = {
            "run": cfg.run_url(session),
            "queue": cfg.ui_url("/annotation-queues"),
            "dataset": cfg.ui_url("/datasets"),
            "experiment": cfg.ui_url("/experiments"),
            "monitor": cfg.ui_url("/traces/monitors"),
        } if cfg.workspace else None
        return {"links": links, "queue": queue_name(cfg), "dataset": cfg.name("atendimento-golden"),
                "experiment": cfg.name("bot-v1-vs-v2"), "prefix": cfg.prefix, "run": session,
                "agent": cfg.name(AGENT_NAME)}

    @app.get("/api/examples")
    def examples():
        questions = {r["id"]: r["question"] for r in read_jsonl(Path("data/questions.jsonl"))}
        return [{"label": label, "question": questions[id_]} for id_, label in EXAMPLES.items()]

    @app.get("/api/queue")
    def queue():
        """Queue size and how many items a person has reviewed (Toqan has no metric for either)."""
        items = api.queue_items(q) if (q := queue_id()) else []
        return {"items": len(items), "reviewed": sum(bool(i.get("used_human_review_ids")) for i in items)}

    @app.post("/api/ask")
    def ask_(q: AskIn):
        try:
            a = (ask_agent if q.mode == "agent" else ask)(q.question, cfg, session, "chat-page", client=http)
        except ToqanError as e:
            raise HTTPException(502, e.hint or e.body[:300]) from None
        if a.trace_id:
            append_jsonl(asked, {"trace_id": a.trace_id, "span_id": a.span_id, "question": a.question})
        url = cfg.trace_url(a.trace_id) if a.trace_id else None
        if a.trace_id and a.span_id and not a.blocked:
            if q.mode == "agent":  # judge and queue run inside Toqan; running ours too would judge it twice
                judging[a.trace_id] = pool.submit(wait_agent_judge, api, a.trace_id, judge_id(judge_key(cfg) + "-kb"), queue_id())
            else:
                judging[a.trace_id] = pool.submit(judge_and_route, api, a.trace_id, a.span_id, judge_id(judge_key(cfg)), queue_id())
        return {"question": a.question, "answer": a.answer, "trace_id": a.trace_id, "span_id": a.span_id,
                "blocked": a.blocked, "toqan_url": url,
                "snippets": [{"title": s.title, "text": s.text} for s in a.snippets]}

    @app.get("/api/judge/{trace_id}")
    def judge(trace_id: str):
        f = judging.get(trace_id)
        if f is None:
            raise HTTPException(404, "trace não foi perguntado nesta página")
        if not f.done():
            return {"status": "pending", "score": None, "passed": None, "explanation": None, "queued": None}
        ev, queued = f.result()  # Toqan errors → 502 via the handlers above
        return {"status": "done", "score": ev.value, "passed": passed(ev), "explanation": ev.explanation, "queued": queued}

    @app.post("/api/annotate")
    def annotate(a: AnnotateIn):
        return send(a.trace_id, a.span_id, a.entries)

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(make_app(), host="127.0.0.1", port=8000)
