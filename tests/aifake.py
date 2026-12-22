"""A model provider on this machine for the AI module's tests (Task 51): no test reaches a real provider.

``FakeLLM`` is an HTTP server on 127.0.0.1 (a free port, never 5500–5509) that answers like an OpenAI-compatible
service, Azure or Anthropic and records every request (path, headers, JSON body). Its ``reply`` decides the answer:
the text, the status, a delay, a drip (one byte at a time), an oversized body or a redirect. ``configure`` points the
operator's settings (``AZTU_LLM_*``, ``ZEKA_LLM_LOCAL``) at it; ``open_ai`` sets the administrator's AI settings.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from zeka.legacy import store
from zeka.modules.ai import provider


class FakeLLM:
    def __init__(self, style: str = "openai"):
        self.style = style
        self.requests: list[dict] = []
        self.reply = {"text": "Cavab [1]", "status": 200, "delay": 0.0, "drip": 0.0, "size": 0, "redirect": None,
                      "usage": True}
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n)
                fake.requests.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()},
                                      "body": json.loads(body or b"{}"), "raw": body})
                r = fake.reply
                if r["delay"]:
                    time.sleep(r["delay"])
                if r["redirect"]:
                    self.send_response(302)
                    self.send_header("Location", r["redirect"])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                data = fake.answer(r).encode()
                if r["size"]:
                    data = b'{"pad": "' + b"x" * r["size"] + b'"}'
                self.send_response(r["status"])
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    if r["drip"]:
                        for i in range(len(data)):
                            self.wfile.write(data[i:i + 1])
                            self.wfile.flush()
                            time.sleep(r["drip"])
                    else:
                        self.wfile.write(data)
                except OSError:
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}" + ("/v1" if self.style == "openai" else "")

    def answer(self, r) -> str:
        text = r["text"]
        if self.style == "anthropic":
            out = {"content": [{"type": "text", "text": text}]}
            if r["usage"]:
                out["usage"] = {"input_tokens": 120, "output_tokens": 30}
        else:
            out = {"choices": [{"message": {"content": text}}]}
            if r["usage"]:
                out["usage"] = {"prompt_tokens": 120, "completion_tokens": 30}
        return json.dumps(out, ensure_ascii=False)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def configure(monkeypatch, fake: FakeLLM, local: bool = True, key: str = "sirr-açar-123", **extra):
    """The operator's settings pointing at the fake (``local``: ZEKA_LLM_LOCAL=1, the university's own server)."""
    env = {"AZTU_LLM_PROVIDER": fake.style, "AZTU_LLM_BASE_URL": fake.url, "AZTU_LLM_API_KEY": key, "AZTU_LLM_MODEL": "fake-model",
           **{f"AZTU_LLM_{k.upper()}": v for k, v in extra.items()}}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    if local:
        monkeypatch.setenv("ZEKA_LLM_LOCAL", "1")
    else:
        monkeypatch.delenv("ZEKA_LLM_LOCAL", raising=False)
    provider._LOCAL_CACHE.clear()


OPEN = {"llm_enabled": True, "monthly_budget": 100.0, "price_in": 2.0, "price_out": 6.0}


def open_ai(**settings):
    """The administrator's AI settings (the defaults keep the model closed): open, with a budget and prices."""
    c = store.connect()
    try:
        store.set_setting(c, "ai", {**OPEN, **settings})
        c.commit()
    finally:
        c.close()


def close_ai():
    c = store.connect()
    try:
        c.execute("DELETE FROM settings WHERE key='ai'")
        c.execute("DELETE FROM ai_usage WHERE channel='*' OR provider<>''")
        c.execute("DELETE FROM reminders_sent WHERE kind='ai'")
        c.commit()
    finally:
        c.close()
