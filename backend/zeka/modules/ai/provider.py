"""The model provider adapter (Task 51, T-01; security amendments SA-T01, SA-T02, SA-T43).

One call, ``chat(cfg, system, messages, max_tokens) -> {"text", "tokens_in", "tokens_out"}``, for an OpenAI-compatible
service (a self-hosted one on the university's own server included), Azure OpenAI and Anthropic. The settings are the
operator's only (``config.json`` → ``llm``, or ``AZTU_LLM_*``): provider, address, key, model; nothing here is read from
the database or set from the web.

How a request leaves (the rules of ``integration/webhooks.py``, made stricter):
- the host is resolved once and every address checked at send time; the connection goes to the checked address (the
  certificate and SNI still name the host), so a second resolution cannot move it elsewhere;
- ``ZEKA_LLM_LOCAL=1`` (a model on the university's own network): every address must be private or loopback, and
  plain ``http`` is allowed only there; otherwise every address must be public (loopback outside prod) over ``https``;
- no proxy (the connection is direct), no redirect (a 3xx is an error), at most 1 MB read, 15 s for the whole call;
- the body carries no ``user`` field, name, address or session; an error says only its kind, never the key, the
  address or what the provider answered.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import os
import socket
import ssl
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path

from ...core import config as zconfig

TIMEOUT_S = 15.0                     # the whole call: resolution, connection, sending and reading
MAX_BODY = 1_000_000                 # bytes read from a provider's answer
LOOPBACK = ("127.0.0.1", "localhost", "::1")
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="llm")
_LOCAL_CACHE: dict[str, tuple[float, bool]] = {}     # host -> (checked at, every address private): a minute


class ProviderError(RuntimeError):
    """A failed call; ``str()`` is its kind only (address, scheme, http, timeout, size, format, network)."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def external_allowed() -> bool:
    """Task 49 (I-32, SA-36): in prod no text leaves for an external AI unless the operator opened it on purpose with
    ZEKA_EXTERNAL_LLM=1; a provider key left in config.json or AZTU_LLM_* is not that decision (off at launch)."""
    return not zconfig.prod() or os.environ.get("ZEKA_EXTERNAL_LLM") == "1"


def local_flag() -> bool:
    """The operator says the model runs on the university's own network (``ZEKA_LLM_LOCAL=1``)."""
    return os.environ.get("ZEKA_LLM_LOCAL") == "1"


def resolve(host: str, port: int) -> list[str]:
    """The host's addresses (a seam for the tests: one resolution per call)."""
    return [str(i[4][0]) for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def _private(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    return (a.is_private or a.is_loopback) and not a.is_unspecified and not a.is_multicast and not a.is_link_local


def _public(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    return a.is_global or (a.is_loopback and not zconfig.prod())


def address_ok(ips: list[str], local: bool) -> bool:
    return bool(ips) and all(_private(ip) if local else _public(ip) for ip in ips)


def local_ok(cfg: dict) -> bool:
    """``ZEKA_LLM_LOCAL=1`` and every address of the configured host is private or loopback (cached for a minute): only
    then is the model "the university's own" (the privacy notice, SA-T02)."""
    if not local_flag():
        return False
    try:
        url = _url(cfg)
        u = urllib.parse.urlsplit(url)
        host, port = u.hostname or "", u.port or (443 if u.scheme == "https" else 80)
    except (ValueError, KeyError):
        return False
    hit = _LOCAL_CACHE.get(host)
    if hit and time.monotonic() - hit[0] < 60:
        return hit[1]
    try:
        ok = address_ok(resolve(host, port), True)
    except OSError:
        ok = False
    _LOCAL_CACHE[host] = (time.monotonic(), ok)
    return ok


def config(path: Path) -> dict:
    """The operator's settings: ``llm`` of config.json, then the non-empty AZTU_LLM_* variables. ``enabled``: a model
    and a key (a local model may have no key) and the deployment's switch (ZEKA_EXTERNAL_LLM in prod, or a local model
    whose every address is private). ``local``: that the model is the university's own."""
    cfg: dict = {}
    if path.exists():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8")).get("llm", {})
        except (OSError, ValueError, AttributeError):
            cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    env = {
        "provider": os.environ.get("AZTU_LLM_PROVIDER"),
        "base_url": os.environ.get("AZTU_LLM_BASE_URL"),
        "api_key": os.environ.get("AZTU_LLM_API_KEY"),
        "model": os.environ.get("AZTU_LLM_MODEL"),
        "vendor": os.environ.get("AZTU_LLM_VENDOR"),       # the service and its country, as the privacy notice names them
        "country": os.environ.get("AZTU_LLM_COUNTRY"),
    }
    cfg.update({k: v for k, v in env.items() if v})
    flag = local_flag()
    cfg["local"] = flag and bool(cfg.get("model")) and local_ok(cfg)
    configured = bool(cfg.get("model") and (cfg.get("api_key") or flag))
    cfg["enabled"] = configured and (cfg["local"] if flag else external_allowed())
    return cfg


def host_of(cfg: dict) -> str | None:
    """The host only (never the path, query or key): what the administrator's screen may show."""
    try:
        return urllib.parse.urlsplit(_url(cfg)).hostname
    except (ValueError, KeyError):
        return None


def _url(cfg: dict) -> str:
    provider = cfg.get("provider") or "openai"
    if provider == "anthropic":
        return (cfg.get("base_url") or "https://api.anthropic.com").rstrip("/") + "/v1/messages"
    if provider == "azure":
        ver = urllib.parse.quote(str(cfg.get("api_version") or "2024-10-21"), safe="-.")
        return f"{cfg['base_url'].rstrip('/')}/openai/deployments/{urllib.parse.quote(cfg['model'], safe='')}/chat/completions?api-version={ver}"
    return (cfg.get("base_url") or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"


def request_of(cfg: dict, system: str, messages: list[dict], max_tokens: int) -> tuple[str, dict, dict]:
    """(url, headers, body) of one call; the body names no person (no ``user`` field)."""
    provider = cfg.get("provider") or "openai"
    msgs = [{"role": m["role"], "content": m["content"]} for m in messages]
    key = cfg.get("api_key") or ""
    if provider == "anthropic":
        body = {"model": cfg["model"], "max_tokens": max_tokens, "system": system, "messages": msgs}
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    elif provider == "azure":
        body = {"messages": [{"role": "system", "content": system}] + msgs, "max_tokens": max_tokens, "temperature": 0.3}
        headers = {"api-key": key}
    else:
        body = {"model": cfg["model"], "messages": [{"role": "system", "content": system}] + msgs,
                "max_tokens": max_tokens, "temperature": 0.3}
        headers = {"Authorization": f"Bearer {key}"} if key else {}
    return _url(cfg), headers, body


def _parse(provider: str, raw: bytes, chars_in: int) -> dict:
    try:
        data = json.loads(raw.decode("utf-8"))
        if provider == "anthropic":
            text = "".join(p.get("text", "") for p in data.get("content", []) if isinstance(p, dict))
            usage = data.get("usage") or {}
            tin, tout = usage.get("input_tokens"), usage.get("output_tokens")
        else:
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            tin, tout = usage.get("prompt_tokens"), usage.get("completion_tokens")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, UnicodeDecodeError):
        raise ProviderError("format") from None
    if not isinstance(text, str):
        raise ProviderError("format")
    ok = lambda n: type(n) is int and 0 <= n < 10 ** 8   # noqa: E731
    return {"text": text, "tokens_in": tin if ok(tin) else max(1, (chars_in + 3) // 4),
            "tokens_out": tout if ok(tout) else max(0, (len(text) + 3) // 4)}


def _send(url: str, headers: dict, payload: bytes, local: bool, deadline: float) -> bytes:
    u = urllib.parse.urlsplit(url)
    if u.username or u.password or not u.hostname or any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise ProviderError("scheme")
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        raise ProviderError("scheme") from None
    host = u.hostname
    plain_ok = local or (host in LOOPBACK and not zconfig.prod())
    if not (u.scheme == "https" or (u.scheme == "http" and plain_ok)):
        raise ProviderError("scheme")
    try:
        ips = resolve(host, port)
    except OSError:
        raise ProviderError("network") from None
    if not address_ok(ips, local):
        raise ProviderError("address")
    ip = ips[0]                                              # the checked address is the one connected to
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ProviderError("timeout")
    try:
        raw = socket.create_connection((ip, port), timeout=remaining)
    except OSError:
        raise ProviderError("network") from None
    conn = resp = None
    try:
        if u.scheme == "https":
            ctx = ssl.create_default_context()               # the certificate must name the host (check_hostname)
            raw = ctx.wrap_socket(raw, server_hostname=host)
        conn = http.client.HTTPConnection(host, port, timeout=remaining)
        conn.sock = raw                                      # never connect() again: no second resolution, no proxy
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        conn.request("POST", path, body=payload, headers={"Content-Type": "application/json", "User-Agent": "Zeka-AI/1", **headers})
        raw.settimeout(max(0.01, deadline - time.monotonic()))
        resp = conn.getresponse()
        if not 200 <= resp.status < 300:                    # a 3xx too: a redirect is never followed
            raise ProviderError("http")
        out = bytearray()
        while True:                                          # one recv per read1: a drip is cut at the deadline
            if deadline - time.monotonic() <= 0:
                raise ProviderError("timeout")
            chunk = resp.read1(65536)
            if not chunk:
                return bytes(out)
            out += chunk
            if len(out) > MAX_BODY:
                raise ProviderError("size")
    except ProviderError:
        raise
    except TimeoutError:
        raise ProviderError("timeout") from None
    except (OSError, http.client.HTTPException, ssl.SSLError):
        raise ProviderError("network") from None
    finally:
        for x in (resp, conn, raw):                         # the response's file holds the socket until it is closed too
            try:
                if x is not None:
                    x.close()
            except OSError:
                pass


def chat(cfg: dict, system: str, messages: list[dict], max_tokens: int = 900) -> dict:
    """One call to the configured provider: ``{"text", "tokens_in", "tokens_out"}``; ProviderError on any failure."""
    if not cfg.get("enabled"):
        raise ProviderError("disabled")
    url, headers, body = request_of(cfg, system, messages, max_tokens)
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    deadline = time.monotonic() + TIMEOUT_S
    try:
        raw = _POOL.submit(_send, url, headers, payload, local_flag(), deadline).result(timeout=TIMEOUT_S + 0.5)
    except FutureTimeout:
        raise ProviderError("timeout") from None
    return _parse(cfg.get("provider") or "openai", raw, len(system) + sum(len(m["content"]) for m in messages))
