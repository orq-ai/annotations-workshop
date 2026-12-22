import json
from urllib.parse import parse_qs, urlsplit

import pytest

from demo.config import Config


def test_load_defaults():
    cfg = Config.load({"TOQAN_API_KEY": "k", "TOQAN_PROJECT_ID": "p"})
    assert cfg.base_url == "https://router.toqan.ai/br"
    assert cfg.prefix == "demo-"
    assert cfg.model == "openai/gpt-6-luna"
    assert cfg.name("qualidade") == "demo-qualidade"
    assert cfg.mcp_url == "https://router.toqan.ai/br/v2/mcp"


def test_custom_prefix():
    cfg = Config.load({"TOQAN_API_KEY": "k", "TOQAN_PROJECT_ID": "p", "DEMO_PREFIX": "felipe-"})
    assert cfg.name("qualidade-atendimento") == "felipe-qualidade-atendimento"


def test_load_requires_key():
    with pytest.raises(SystemExit):
        Config.load({"TOQAN_PROJECT_ID": "p"})


def test_trailing_slash_stripped():
    cfg = Config.load({"TOQAN_API_KEY": "k", "TOQAN_PROJECT_ID": "p", "TOQAN_BASE_URL": "https://x/br/"})
    assert cfg.base_url == "https://x/br"


def test_dotenv_wins_over_shell_env(tmp_path, monkeypatch):
    # a TOQAN_API_KEY from another workspace in the shell must not hijack the demo
    (tmp_path / ".env").write_text("TOQAN_API_KEY=from-dotenv\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TOQAN_API_KEY", "from-shell")
    assert Config.load().api_key == "from-dotenv"


def test_ui_url_needs_workspace_slug():
    cfg = Config.load({"TOQAN_API_KEY": "k", "TOQAN_WORKSPACE": "sympla"})
    assert cfg.ui_url("/annotation-queues") == "https://router.toqan.ai/br/sympla/annotation-queues"
    assert Config.load({"TOQAN_API_KEY": "k"}).ui_url("/datasets") is None


def test_trace_url_opens_directly():
    t = "75ead918512fde2f5a1e107cfb75a955"
    cfg = Config.load({"TOQAN_API_KEY": "k", "TOQAN_WORKSPACE": "sympla"})
    assert cfg.trace_url(t) == (  # copied from the browser, minus //span:… (400 when opened directly)
        "https://router.toqan.ai/br/sympla/traces/(trace:75ead918512fde2f5a1e107cfb75a955)"
        "?trace_id=75ead918512fde2f5a1e107cfb75a955&traces_oql=fetch%20traces%20%7C%20sort%20end_time%20desc"
        "&traces_range=2592000000&traces_filters=%5B%7B%22field%22:%22trace_id%22,%22op%22:%22eq%22,"
        "%22values%22:%5B%2275ead918512fde2f5a1e107cfb75a955%22%5D%7D%5D"
    )
    assert Config.load({"TOQAN_API_KEY": "k"}).trace_url(t) is None


def test_run_url_filters_by_demo_run():
    cfg = Config.load({"TOQAN_API_KEY": "k", "TOQAN_WORKSPACE": "sympla"})
    url = urlsplit(cfg.run_url("20261222-111641"))
    assert url.path == "/br/sympla/traces"
    assert json.loads(parse_qs(url.query)["traces_filters"][0]) == [
        {"field": "metadata.demo_run", "op": "eq", "values": ["20261222-111641"]}
    ]
