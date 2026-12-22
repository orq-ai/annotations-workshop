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

    @staticmethod
    def _traces_query(field: str, value: str) -> str:
        """Query string of the Toqan traces list: last 30 days, one filter (same shape as POST /v3/traces/search)."""
        filters = json.dumps([{"field": field, "op": "eq", "values": [value]}], separators=(",", ":"))
        return (
            f"traces_oql={quote('fetch traces | sort end_time desc')}"
            f"&traces_range=2592000000&traces_filters={quote(filters, safe=':,')}"
        )

    def trace_url(self, trace_id: str) -> str | None:
        """Opens the trace over a list filtered to it.

        No span: the UI writes `(trace:X//span:Y)`, but Toqan answers 400 to `//` when that URL is opened directly.
        """
        return self.ui_url(f"/traces/(trace:{trace_id})?trace_id={trace_id}&{self._traces_query('trace_id', trace_id)}")

    def run_url(self, run_id: str) -> str | None:
        """Traces list with everything asked in one run."""
        return self.ui_url(f"/traces?{self._traces_query('metadata.demo_run', run_id)}")

    @property
    def mcp_url(self) -> str:
        return self.base_url + "/v2/mcp"
