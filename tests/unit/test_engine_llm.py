"""engine.py — the optional LLM provider's configuration and client, now a thin pass-through to modules/ai (Task 51);
the network is a fake provider on this machine (tests/aifake.py)."""
import json

import pytest

from tests.aifake import FakeLLM
from zeka.legacy import engine
from zeka.modules.ai import provider


@pytest.fixture
def cfg_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "ROOT", tmp_path)
    for k in ("AZTU_LLM_PROVIDER", "AZTU_LLM_BASE_URL", "AZTU_LLM_API_KEY", "AZTU_LLM_MODEL", "ZEKA_LLM_LOCAL"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def test_llm_disabled_without_config(cfg_dir):
    c = engine.llm_config()
    assert c["enabled"] is False
    assert engine.engine_info()["mode"] == "demo"
    with pytest.raises(RuntimeError):
        engine.llm_chat("sys", [{"role": "user", "content": "hi"}])


def test_llm_config_from_file_and_env_override(cfg_dir, monkeypatch):
    (cfg_dir / "config.json").write_text(json.dumps({"llm": {"provider": "openai", "api_key": "k", "model": "gpt-4o-mini", "timeout": 5}}), encoding="utf-8")
    c = engine.llm_config()
    assert c["enabled"] is True and c["model"] == "gpt-4o-mini" and c["timeout"] == 5
    assert engine.engine_info() == {"mode": "llm", "label": "openai · gpt-4o-mini"}
    monkeypatch.setenv("AZTU_LLM_MODEL", "other-model")
    monkeypatch.setenv("AZTU_LLM_API_KEY", "")           # empty values do not override
    c = engine.llm_config()
    assert c["model"] == "other-model" and c["api_key"] == "k"


def test_llm_config_tolerates_broken_file(cfg_dir):
    (cfg_dir / "config.json").write_text("{not json", encoding="utf-8")
    assert engine.llm_config()["enabled"] is False
    (cfg_dir / "config.json").write_text('{"llm": [1, 2]}', encoding="utf-8")
    assert engine.llm_config()["enabled"] is False


@pytest.mark.parametrize("style, path, header", [
    ("openai", "/v1/chat/completions", ("authorization", "Bearer secret")),
    ("azure", "/openai/deployments/dep/chat/completions?api-version=2024-10-21", ("api-key", "secret")),
    ("anthropic", "/v1/messages", ("x-api-key", "secret")),
])
def test_llm_chat_builds_provider_specific_requests(cfg_dir, style, path, header):
    fake = FakeLLM(style)
    try:
        model = "dep" if style == "azure" else "m1"
        (cfg_dir / "config.json").write_text(json.dumps({"llm": {"provider": style, "base_url": fake.url, "api_key": "secret",
                                                                 "model": model}}), encoding="utf-8")
        fake.reply["text"] = "OK [1]"
        assert engine.llm_chat("SYSTEM", [{"role": "user", "content": "Salam"}], max_tokens=33) == "OK [1]"
        seen = fake.requests[-1]
        assert seen["path"] == path and seen["headers"][header[0]] == header[1]
        body = seen["body"]
        assert body["max_tokens"] == 33 and "user" not in body
        if style == "anthropic":
            assert body["system"] == "SYSTEM" and body["messages"] == [{"role": "user", "content": "Salam"}]
            assert seen["headers"]["anthropic-version"] == "2023-06-01"
        else:
            assert body["messages"][0] == {"role": "system", "content": "SYSTEM"} and body["messages"][-1]["content"] == "Salam"
        assert provider.TIMEOUT_S == 15.0                 # the cap of Task 6: a stuck provider cannot hold a slot for long
    finally:
        fake.close()
