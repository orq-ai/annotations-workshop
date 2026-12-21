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
