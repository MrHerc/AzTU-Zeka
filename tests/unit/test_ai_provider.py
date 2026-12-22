"""The model provider adapter (Task 51, T-01; SA-T01, SA-T02): the request each provider gets, the tokens it reports,
and how a request may leave: the checked address is the one connected to, no proxy, no redirect, at most 1 MB and 15 s,
a "local" model only on private addresses, an error that names its kind only. The provider is tests/aifake.py's."""
import json
import socket
import ssl
import time

import pytest

from tests.aifake import FakeLLM
from zeka.core import config
from zeka.modules.ai import provider

KEY = "sirr-açar-ZX81"


@pytest.fixture
def fake():
    f = FakeLLM()
    yield f
    f.close()


@pytest.fixture
def clean_env(monkeypatch):
    for k in ("ZEKA_LLM_LOCAL", "ZEKA_EXTERNAL_LLM", "HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
        monkeypatch.delenv(k, raising=False)
    provider._LOCAL_CACHE.clear()


def cfg(url, style="openai", **kw):
    return {"enabled": True, "provider": style, "base_url": url, "api_key": KEY, "model": "m", **kw}


@pytest.mark.parametrize("style", ["openai", "azure", "anthropic"])
def test_each_provider_s_request_and_its_token_counts(clean_env, style):
    f = FakeLLM(style)
    try:
        out = provider.chat(cfg(f.url, style), "SYS", [{"role": "user", "content": "Om qanunu nədir?"}], 200)
        assert out == {"text": "Cavab [1]", "tokens_in": 120, "tokens_out": 30}
        body = f.requests[-1]["body"]
        assert "user" not in body and "metadata" not in body, "the body names no person"
        assert body["max_tokens"] == 200
        f.reply["usage"] = False                       # a provider that does not say: about four characters a token
        out = provider.chat(cfg(f.url, style), "S" * 400, [{"role": "user", "content": "q" * 400}], 200)
        assert out["tokens_in"] == 200 and out["tokens_out"] == 3
    finally:
        f.close()


def test_a_redirect_is_never_followed(clean_env, fake):
    other = FakeLLM()
    try:
        fake.reply["redirect"] = other.url + "/chat/completions"
        with pytest.raises(provider.ProviderError) as ex:
            provider.chat(cfg(fake.url), "S", [{"role": "user", "content": "q"}])
        assert ex.value.kind == "http" and other.requests == []
    finally:
        other.close()


def test_the_checked_address_is_the_one_connected_to(clean_env, fake, monkeypatch):
    """SA-T01: one resolution; a resolver that answers a private address the second time is never asked again."""
    monkeypatch.setenv("ZEKA_LLM_LOCAL", "1")
    answers, connected = [["127.0.0.1"], ["10.9.9.9"], ["10.9.9.9"]], []
    monkeypatch.setattr(provider, "resolve", lambda host, port: answers.pop(0))
    real = socket.create_connection
    monkeypatch.setattr(provider.socket, "create_connection", lambda addr, timeout=None: connected.append(addr) or real(addr, timeout))
    out = provider.chat(cfg(f"http://llm.test:{fake.port}/v1"), "S", [{"role": "user", "content": "q"}])
    assert out["text"] == "Cavab [1]" and connected == [("127.0.0.1", fake.port)] and len(answers) == 2
    assert fake.requests[-1]["headers"]["host"].startswith("llm.test")


def test_tls_names_the_host_although_the_connection_goes_to_its_checked_address(clean_env, monkeypatch):
    seen = {}
    real = ssl.create_default_context()                # the real one checks the certificate against the host name
    assert real.check_hostname and real.verify_mode == ssl.CERT_REQUIRED

    class Ctx:
        def wrap_socket(self, sock, server_hostname=None):
            seen["sni"], seen["peer"] = server_hostname, sock.getpeername()[0]
            raise ssl.SSLError("test: no handshake")

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    try:
        monkeypatch.setattr(provider, "resolve", lambda host, port: ["127.0.0.1"])
        monkeypatch.setattr(provider.ssl, "create_default_context", lambda: Ctx())
        with pytest.raises(provider.ProviderError) as ex:
            provider.chat(cfg(f"https://llm.example.org:{srv.getsockname()[1]}/v1"), "S", [{"role": "user", "content": "q"}])
        assert ex.value.kind == "network" and seen == {"sni": "llm.example.org", "peer": "127.0.0.1"}
    finally:
        srv.close()


def test_a_local_model_must_be_on_private_addresses_only(clean_env, fake, monkeypatch):
    """SA-T02: ZEKA_LLM_LOCAL=1 with an address on the Internet: no connection at all."""
    monkeypatch.setenv("ZEKA_LLM_LOCAL", "1")
    connected = []
    monkeypatch.setattr(provider.socket, "create_connection", lambda *a, **k: connected.append(a))
    for ips in (["8.8.8.8"], ["10.0.0.5", "8.8.4.4"]):
        monkeypatch.setattr(provider, "resolve", lambda host, port, ips=ips: ips)
        with pytest.raises(provider.ProviderError) as ex:
            provider.chat(cfg("http://llm.uni.az/v1"), "S", [{"role": "user", "content": "q"}])
        assert ex.value.kind == "address"
    assert connected == []
    assert provider.address_ok(["10.1.2.3", "192.168.0.7", "127.0.0.1", "fd00::5"], True)
    assert not provider.address_ok(["169.254.169.254"], True) and not provider.address_ok([], True)


def test_without_local_a_private_address_or_plain_http_is_refused(clean_env, fake, monkeypatch):
    monkeypatch.setattr(provider, "resolve", lambda host, port: ["10.0.0.5"])
    with pytest.raises(provider.ProviderError) as ex:
        provider.chat(cfg("https://llm.internal/v1"), "S", [{"role": "user", "content": "q"}])
    assert ex.value.kind == "address"
    monkeypatch.setattr(provider, "resolve", lambda host, port: ["93.184.216.34"])
    with pytest.raises(provider.ProviderError) as ex:
        provider.chat(cfg("http://llm.example.org/v1"), "S", [{"role": "user", "content": "q"}])
    assert ex.value.kind == "scheme"
    monkeypatch.setattr(config, "MODE", "prod")       # prod: not even this machine, not even over https
    monkeypatch.setattr(provider, "resolve", lambda host, port: ["127.0.0.1"])
    for url in (fake.url, f"https://localhost:{fake.port}/v1"):
        with pytest.raises(provider.ProviderError) as ex:
            provider.chat(cfg(url), "S", [{"role": "user", "content": "q"}])
        assert ex.value.kind in ("scheme", "address")
    assert fake.requests == []


def test_no_proxy_is_used(clean_env, fake, monkeypatch):
    proxy = FakeLLM()
    try:
        for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
            monkeypatch.setenv(k, f"http://127.0.0.1:{proxy.port}")
        monkeypatch.setenv("ZEKA_LLM_LOCAL", "1")
        assert provider.chat(cfg(fake.url), "S", [{"role": "user", "content": "q"}])["text"] == "Cavab [1]"
        assert proxy.requests == [] and len(fake.requests) == 1
    finally:
        proxy.close()


def test_an_oversized_answer_is_refused(clean_env, fake):
    fake.reply["size"] = 5_000_000
    with pytest.raises(provider.ProviderError) as ex:
        provider.chat(cfg(fake.url), "S", [{"role": "user", "content": "q"}])
    assert ex.value.kind == "size"


def test_a_dripping_answer_is_cut_at_the_deadline(clean_env, fake, monkeypatch):
    monkeypatch.setattr(provider, "TIMEOUT_S", 1.0)    # 15 s in production; the rule is the same
    fake.reply["drip"] = 0.05                          # a hundred and more bytes, one every 50 ms
    t = time.monotonic()
    with pytest.raises(provider.ProviderError) as ex:
        provider.chat(cfg(fake.url), "S", [{"role": "user", "content": "q"}])
    assert ex.value.kind == "timeout" and time.monotonic() - t < 3


def test_an_error_names_its_kind_never_the_key_the_address_or_the_answer(clean_env, fake):
    fake.reply.update(status=401, text=f"invalid key {KEY} for {fake.url}")
    with pytest.raises(provider.ProviderError) as ex:
        provider.chat(cfg(fake.url), "S", [{"role": "user", "content": "q"}])
    assert str(ex.value) == "http" and KEY not in repr(ex.value) and "127.0.0.1" not in repr(ex.value)
    fake.reply.update(status=200, text="x")
    fake.reply["usage"] = True
    fake.answer = lambda r: "not json"
    with pytest.raises(provider.ProviderError) as ex:
        provider.chat(cfg(fake.url), "S", [{"role": "user", "content": "q"}])
    assert str(ex.value) == "format"


def test_the_operator_settings_decide_enabled_and_local(clean_env, tmp_path, monkeypatch, fake):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"llm": {"provider": "openai", "base_url": fake.url, "model": "m"}}), encoding="utf-8")
    assert not provider.config(path)["enabled"], "an external model needs a key"
    monkeypatch.setenv("ZEKA_LLM_LOCAL", "1")
    c = provider.config(path)
    assert c["enabled"] and c["local"], "a model on this machine's own network needs no key"
    monkeypatch.setattr(config, "MODE", "prod")
    assert provider.config(path)["enabled"], "prod: a verified local model needs no ZEKA_EXTERNAL_LLM"
    path.write_text(json.dumps({"llm": {"provider": "openai", "base_url": "https://llm.example.org/v1", "model": "m", "api_key": "k"}}),
                    encoding="utf-8")
    monkeypatch.setattr(provider, "resolve", lambda host, port: ["93.184.216.34"])
    provider._LOCAL_CACHE.clear()
    c = provider.config(path)
    assert not c["enabled"] and not c["local"], "LOCAL=1 with a public address: closed, whatever ZEKA_EXTERNAL_LLM says"
    monkeypatch.setenv("ZEKA_EXTERNAL_LLM", "1")
    assert not provider.config(path)["enabled"]
    monkeypatch.delenv("ZEKA_LLM_LOCAL")
    assert provider.config(path)["enabled"] and provider.host_of(provider.config(path)) == "llm.example.org"
