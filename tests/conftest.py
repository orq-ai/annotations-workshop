import json

import httpx
import pytest

from demo.config import Config


@pytest.fixture
def cfg():
    return Config.load({"TOQAN_API_KEY": "k", "TOQAN_PROJECT_ID": "proj"})


class Recorder:
    """Collects requests and answers them from a handler function."""

    def __init__(self, handler):
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self))

    def json_bodies(self) -> list[dict]:
        return [json.loads(r.content) if r.content else {} for r in self.requests]


def mcp_result(payload) -> httpx.Response:
    """JSON-RPC response as the Toqan MCP server returns it."""
    return httpx.Response(
        200,
        json={"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": json.dumps(payload)}]}},
    )
