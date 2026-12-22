"""Cliente HTTP mínimo para a API do Toqan Router.

Duas superfícies:
- REST (`get`/`post`/`delete`): filas de anotação, anotações, busca de traces.
- MCP sobre HTTP (`mcp`): o que não tem REST público — avaliações de um trace,
  juízes, datasets e experimentos. Mesma chave, endpoint `/v2/mcp`.
"""

from __future__ import annotations

import json

import httpx

from demo.config import Config

REGION_HINT = (
    "Chave recusada. Confira TOQAN_BASE_URL (o workspace da Sympla fica em "
    "https://router.toqan.ai/br) e se a chave é do projeto Sympla - Stage."
)


class ToqanError(Exception):
    def __init__(self, status: int, body: str, hint: str | None = None):
        self.status, self.body, self.hint = status, body, hint
        super().__init__(f"Toqan {status}: {body[:300]}" + (f" — {hint}" if hint else ""))


class ToqanAPI:
    def __init__(self, cfg: Config, client: httpx.Client | None = None):
        self.cfg = cfg
        self.http = client or httpx.Client(timeout=60)
        self.headers = {"Authorization": f"Bearer {cfg.api_key}", "X-Toqan-Contract": "1"}

    def _send(self, method: str, url: str, **kw) -> dict:
        r = self.http.request(method, url, headers={**self.headers, **kw.pop("headers", {})}, **kw)
        if r.status_code >= 400:
            raise ToqanError(r.status_code, r.text, REGION_HINT if r.status_code in (401, 403) else None)
        return r.json() if r.content else {}

    def get(self, path: str, params: dict | None = None) -> dict:
        return self._send("GET", self.cfg.base_url + path, params=params)

    def post(self, path: str, json: dict) -> dict:  # noqa: A002 - mirrors httpx
        return self._send("POST", self.cfg.base_url + path, json=json)

    def delete(self, path: str, json: dict | None = None) -> dict:  # noqa: A002
        return self._send("DELETE", self.cfg.base_url + path, json=json)

    # --- MCP over HTTP -------------------------------------------------

    def mcp(self, tool: str, arguments: dict):
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
        out = self._send(
            "POST",
            self.cfg.mcp_url,
            json=body,
            headers={"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"},
        )
        if "error" in out:
            raise ToqanError(500, json.dumps(out["error"]))
        result = out.get("result", {})
        text = "".join(c.get("text", "") for c in result.get("content", []))
        if result.get("isError"):
            raise ToqanError(400, text)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    # --- annotation queues ----------------------------------------------

    def list_queues(self) -> list[dict]:
        return self.get("/v2/annotation-queues").get("data", [])

    def find_queue(self, display_name: str) -> dict | None:
        return next((q for q in self.list_queues() if q.get("display_name") == display_name), None)

    def ensure_queue(self, display_name: str, description: str) -> dict:
        return self.find_queue(display_name) or self.post(
            "/v2/annotation-queues",
            {"display_name": display_name, "description": description, "project_id": self.cfg.project_id},
        )

    def queue_items(self, queue_id: str) -> list[dict]:
        # ponytail: first 50 items (default is 10), follow has_more if the demo queue outgrows it
        return self.get(f"/v2/annotation-queues/{queue_id}/items", {"limit": 50}).get("data", [])

    def add_queue_items(self, queue_id: str, items: list[dict]) -> None:
        self.post(f"/v2/annotation-queues/{queue_id}/items", {"items": items})

    def clear_queue(self, queue_id: str) -> None:
        self.delete(f"/v2/annotation-queues/{queue_id}/clear")


def run_cli(main):
    """Run a script's main(); predictable Toqan/network errors end with one PT-BR line, not a traceback."""
    try:
        return main()
    except ToqanError as e:
        raise SystemExit(f"✘ Toqan {e.status}: {e.hint or e.body[:200]}") from None
    except httpx.HTTPError as e:
        raise SystemExit(f"✘ Toqan não respondeu ({type(e).__name__}); tente de novo ou use --snapshot") from None
