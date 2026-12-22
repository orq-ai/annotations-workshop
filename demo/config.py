"""Configuração da demo, lida do .env e do ambiente."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import quote

from dotenv import dotenv_values


@dataclass(frozen=True)
class Config:
    api_key: str
    base_url: str
    project_id: str
    prefix: str
    model: str
    ui_base_url: str
    workspace: str = ""  # UI slug: router.toqan.ai/br/<workspace>/...; the project key can't read it

    @classmethod
    def load(cls, env: Mapping[str, str] | None = None) -> Config:
        if env is None:
            env = {**os.environ, **dotenv_values(".env")}  # .env wins: shell may hold another workspace key
        key = (env.get("TOQAN_API_KEY") or "").strip()
        if not key:
            sys.exit("Defina TOQAN_API_KEY no .env (chave do projeto Sympla - Stage).")
        base = (env.get("TOQAN_BASE_URL") or "https://router.toqan.ai/br").rstrip("/")
        return cls(
            api_key=key,
            base_url=base,
            project_id=env.get("TOQAN_PROJECT_ID") or "01a21dfa-0ebb-748f-a2b0-79d1e4f1704c",
            prefix=env.get("DEMO_PREFIX") or "demo-",
            model=env.get("DEMO_MODEL") or "openai/gpt-6-luna",
            ui_base_url=(env.get("TOQAN_UI_URL") or base).rstrip("/"),
            workspace=(env.get("TOQAN_WORKSPACE") or "").strip("/ "),
        )

    def name(self, suffix: str) -> str:
        return self.prefix + suffix

    def ui_url(self, path: str) -> str | None:
        return f"{self.ui_base_url}/{self.workspace}{path}" if self.workspace else None

    def trace_url(self, trace_id: str, span_id: str | None = None) -> str | None:
        """Opens the trace (and span) over a list filtered to it, last 30 days; same URL the Toqan UI produces."""
        only_this = json.dumps([{"field": "trace_id", "op": "eq", "values": [trace_id]}], separators=(",", ":"))
        opened = f"/(trace:{trace_id}//span:{span_id})" if span_id else ""
        return self.ui_url(
            f"/traces{opened}?trace_id={trace_id}&traces_oql={quote('fetch traces | sort end_time desc')}"
            f"&traces_range=2592000000&traces_filters={quote(only_this, safe=':,')}"
        )

    @property
    def mcp_url(self) -> str:
        return self.base_url + "/v2/mcp"
