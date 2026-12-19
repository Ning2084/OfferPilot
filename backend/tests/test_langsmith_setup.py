"""LangSmith configure: no key ⇒ tracing off; with key + flag ⇒ on."""

from __future__ import annotations

import offerpilot.observability.langsmith_setup as ls


def _reset_ls() -> None:
    ls._CONFIGURED = False
    ls._ENABLED = False


def test_configure_off_without_key(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "")
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    monkeypatch.setenv("LANGSMITH_PROJECT", "offerpilot-test")
    from offerpilot.config import get_settings

    get_settings.cache_clear()
    _reset_ls()
    status = ls.configure_langsmith()
    assert status["enabled"] is False
    assert status["configured"] is True
    assert ls.is_langsmith_enabled() is False
    assert ls.graph_run_config("tid-1") == {"configurable": {"thread_id": "tid-1"}}


def test_configure_on_with_key(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "lsv2_test_key_for_unit")
    monkeypatch.setenv("LANGSMITH_PROJECT", "offerpilot-unit")
    from offerpilot.config import get_settings

    get_settings.cache_clear()
    _reset_ls()
    status = ls.configure_langsmith()
    assert status["enabled"] is True
    assert status["project"] == "offerpilot-unit"
    assert ls.is_langsmith_enabled() is True
    cfg = ls.graph_run_config(
        "tid-2",
        run_name="chat",
        tags=["offerpilot", "chat"],
        metadata={"user_id": "u1"},
    )
    assert cfg["configurable"]["thread_id"] == "tid-2"
    assert cfg["run_name"] == "chat"
    assert "chat" in cfg["tags"]
    assert cfg["metadata"]["user_id"] == "u1"

    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    get_settings.cache_clear()
    _reset_ls()
    ls.configure_langsmith()
