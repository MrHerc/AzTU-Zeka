"""The push client (Task 50, CW-06; security amendments SA-15, SA-30, SA-34, SA-42): the service worker served from the
root, the web manifest and its icons, and the notification settings page in a real browser (tests/e2e/push.js, one node
run: the browser tests are skipped without node and Playwright, the static ones always run).
"""
import json
import re
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from tests.integration.pushfake import q, run
from zeka.core import web

ROOT = Path(__file__).resolve().parents[2]
SW = ROOT / "frontend" / "sw.js"
PUSH_JS = ROOT / "frontend" / "js" / "push.js"
SCRIPT = ROOT / "tests" / "e2e" / "push.js"
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'")


# ---------------------------------------------------------------- static
def test_the_service_worker_listens_to_push_clicks_and_renewals_only():
    src = SW.read_text(encoding="utf-8")
    assert set(re.findall(r"addEventListener\(\s*[\"'](\w+)[\"']", src)) == {"push", "notificationclick", "pushsubscriptionchange"}
    for banned in ("importScripts", "onfetch", "onmessage", "caches", "eval(", "Function("):
        assert banned not in src, banned
    assert "openFromNotification(event.notification.data)" in src
    assert "url.origin === self.location.origin" in src, "a notification opens a page of the portal only"


def test_the_settings_script_puts_no_text_into_raw_markup_and_asks_only_on_the_button():
    src = PUSH_JS.read_text(encoding="utf-8")
    assert not re.search(r"\braw\(", src)
    asks = [m.start() for m in re.finditer(r"Notification\.requestPermission", src)]
    start = src.index('on(el, "click", "#push-on"')
    assert len(asks) == 1 and start < asks[0] < src.index("on(el,", start + 1)


def test_sw_js_is_the_fixed_file_from_the_root_revalidated_on_each_load(app_db):
    r = app_db.client().get("/sw.js")
    assert r.status == 200 and r.body == SW.read_bytes()
    assert r.headers["Content-Type"].startswith("text/javascript") and r.headers["Cache-Control"] == "no-cache"
    assert r.headers["Content-Security-Policy"] == CSP and dict(web.SECURITY_HEADERS)["Content-Security-Policy"] == CSP
    assert app_db.client().get("/sw.js?x=<script>").body == SW.read_bytes(), "nothing of the request enters it"


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", data[16:24])


def test_the_manifest_makes_the_portal_installable(app_db):
    r = app_db.client().get("/static/manifest.webmanifest")
    assert r.status == 200 and r.headers["Content-Type"] == "application/manifest+json"
    m = json.loads(r.body)
    assert m["start_url"] == "/" and m["scope"] == "/" and m["display"] == "standalone" and m["name"] and m["short_name"]
    have = set()
    for icon in m["icons"]:
        path = ROOT / "frontend" / icon["src"].removeprefix("/static/")
        w, h = _png_size(path)
        assert icon["sizes"] == f"{w}x{h}" and icon["type"] == "image/png", icon
        have.add((icon["sizes"], icon["purpose"]))
    assert {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= have
    page = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert '<link rel="manifest" href="/static/manifest.webmanifest">' in page and 'rel="apple-touch-icon"' in page


def test_no_route_but_sw_js_answers_with_a_script(app_db):
    """SA-15: outside /static/, the one answer with a JavaScript type is /sw.js."""
    matrix = json.loads((ROOT / "tests" / "security" / "matrix.json").read_text(encoding="utf-8"))
    paths = sorted(k.split(" ", 1)[1] for k, v in matrix.items() if k.startswith("GET ") and "{" not in k and not v["slow"])
    anon, admin = app_db.client(), app_db.client("admin")
    scripts = set()
    for path in paths:
        for who in (anon,) if matrix[f"GET {path}"]["demo"] else (anon, admin):      # a demo route would sign the admin out
            ctype = who.get(path).headers.get("Content-Type", "")
            if "javascript" in ctype or "ecmascript" in ctype:
                scripts.add(path)
    assert scripts == {"/sw.js"}, scripts


# ---------------------------------------------------------------- in the browser
def _playwright() -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30, cwd=SCRIPT.parent).returncode == 0


browser = pytest.mark.skipif(not _playwright(), reason="node with Playwright is not installed")


@pytest.fixture(scope="module")
def seen(app_db):
    run("DELETE FROM push_outbox")
    run("DELETE FROM push_subscriptions")
    n0 = len(app_db.errors)
    out = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url], capture_output=True, text=True, timeout=300)
    assert not app_db.errors[n0:], "the server logged an exception during the browser run:\n" + "\n".join(app_db.errors[n0:])
    assert out.stdout.strip(), out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert "fatal" not in res, res["fatal"]
    return res


def got(seen, key):
    assert "error" not in seen[key], seen[key]["error"]
    return seen[key]


@browser
def test_the_worker_covers_the_portal_and_nothing_asks_before_the_button(seen, app_db):
    w = got(seen, "worker")
    assert w["scope"] == app_db.url + "/"
    assert w["before"] == {"asks": 0, "subscribes": 0, "unsubscribes": 0} and w["devices"] == 0
    assert seen["errors"] == []


@browser
def test_the_button_asks_once_subscribes_and_lists_this_device(seen):
    e = got(seen, "enable")
    assert e["after"]["asks"] == 1 and e["after"]["subscribes"] == 1 and e["devices"] == 1 and e["listed"] == 1
    assert e["current"] == ["Bu cihaz"]


@browser
def test_a_delivered_push_shows_its_title_text_and_page(seen):
    d = got(seen, "deliver")
    [n] = d["first"]
    assert n["title"] == "Son tarix sabah 09:00: Laboratoriya işi 3" and n["body"] == "Fizika" and n["link"] == "/student/schedule"
    assert n["icon"].endswith("/static/img/brand/icon-192.png")
    assert any(x["title"] == "Zəka" and x["link"] == "/" for x in d["both"]), "a broken payload still shows a notice"


@browser
def test_a_click_opens_the_portal_s_page_and_never_another_site(seen, app_db):
    c = got(seen, "click")
    assert c["own"] == app_db.url + "/#/student/schedule"
    assert all(u.startswith(app_db.url + "/#/") and "evil" not in u for u in c["seen"]), c["seen"]
    assert all(u.startswith(app_db.url) for u in c["pages"])


@browser
def test_the_settings_save_a_kind_and_the_quiet_hours(seen):
    s = got(seen, "settings")
    assert s == {"news": True, "quiet": {"from": "23:30", "to": "07:15"}, "focus": True}


@browser
def test_signing_out_unsubscribes_and_the_same_person_is_subscribed_again_without_a_prompt(seen, app_db):
    lo = got(seen, "logout")
    assert lo["after"]["unsubscribes"] == 1 and lo["left"] == 0, "the server dropped the session's subscription"
    assert lo["again"]["devices"] == 1 and lo["again"]["counts"]["asks"] == 0
    assert lo["teacher"]["devices"] == 0 and lo["teacher"]["counts"]["subscribes"] == lo["again"]["counts"]["subscribes"]
    student = app_db.client("student").user["id"]
    assert not q("SELECT 1 FROM push_subscriptions WHERE user_id=?", (student,)), "another person's sign-in on the browser dropped them"


@browser
def test_the_portal_is_installable(seen, app_db):
    i = got(seen, "installable")
    assert i["url"] == app_db.url + "/static/manifest.webmanifest" and i["errors"] == []
    assert set(i["installability"]) <= {"in-incognito"}, i["installability"]       # every Playwright context is a private window


@browser
def test_without_a_grant_the_browser_is_not_asked_by_itself(seen):
    p = got(seen, "prompt")
    assert p["state"] == "default" and p["before"]["asks"] == 0
