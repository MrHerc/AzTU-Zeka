"""Task 52 (UI-01, MSA-31): a message's Markdown (frontend/js/mdlite.js) run in Node. Markup, script, event handlers,
``javascript:``, ``[text](address)`` and a plain ``http://`` stay text; only a bare ``https://`` address with a host becomes
a link, its text the whole address, opened in a new tab without the opener or the referrer."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "frontend" / "js" / "mdlite.js"

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")


def render(*texts: str) -> list[str]:
    code = (f"import({json.dumps(MODULE.as_uri())}).then((m) => console.log(JSON.stringify("
            f"{json.dumps(list(texts))}.map((x) => m.mdLite(x).__html))))")
    run = subprocess.run([shutil.which("node"), "--input-type=module", "-e", code], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def tags(out: str) -> set[str]:
    return {m.lower() for m in re.findall(r"<([a-zA-Z][a-zA-Z0-9]*)", out)}


SAFE = {"div", "p", "br", "strong", "em", "code", "pre", "ul", "ol", "li", "a"}


@pytest.mark.parametrize("text", [
    "<script>window.__x=1</script>",
    '"><img src=x onerror=window.__x=1>',
    "<svg onload=window.__x=1>",
    "[bura bax](javascript:alert(1))",
    "javascript:alert(1)",
    "[x](http://evil.example)",
    "http://evil.example/a",
    "# Başlıq",
    "> sitat",
])
def test_hostile_text_stays_text(text):
    out = render(text)[0]
    assert tags(out) <= SAFE - {"a"}, out
    assert "<img" not in out and "<script" not in out and "<svg" not in out and "href=" not in out, out


@pytest.mark.parametrize("text", ['<a href="https://a.az">x</a>', "![şəkil](https://a.az/x.png)", "[saxta](https://evil.example)"])
def test_markup_around_an_address_gives_no_image_and_no_other_link_text(text):
    out = render(text)[0]
    assert tags(out) <= SAFE and "<img" not in out, out
    links = re.findall(r'<a href="([^"]*)"[^>]*>([^<]*)</a>', out)
    assert len(links) == 1 and links[0][0] == links[0][1], out          # the text of a link is its address, never «x» or «saxta»


def test_a_bare_https_address_is_a_safe_link_named_by_itself():
    out = render("Bax: https://aztu.edu.az/x?a=1&b=2.")[0]
    assert ('<a href="https://aztu.edu.az/x?a=1&amp;b=2" target="_blank" rel="noopener noreferrer nofollow">'
            "https://aztu.edu.az/x?a=1&amp;b=2</a>.") in out, out


def test_an_address_with_a_quote_or_a_user_part_cannot_hide_or_break_out():
    quoted, user, bare = render('https://a" onmouseover="x', "https://a.az@evil.example", "https://")
    assert 'href="https://a"' in quoted and "onmouseover=&quot;x" in quoted and quoted.count("<a ") == 1, quoted
    assert ">https://a.az@evil.example</a>" in user, user              # the reader sees the whole address
    assert "<a " not in bare, bare


def test_direction_and_control_characters_are_dropped_or_shown():
    out = render("abc\u0001def\u202e")[0]
    assert "\u0001" not in out and "abcdef" in out


def test_the_formatting_that_is_allowed():
    bold, code, lists, lines, fence = render("**qalın** və *kursiv*", "`kod <b>`", "- bir\n- iki\n\n1. a\n2. b", "bir\niki",
                                             "```\n<b>x</b>\n```")
    assert "<strong>qalın</strong>" in bold and "<em>kursiv</em>" in bold
    assert "<code>kod &lt;b&gt;</code>" in code
    assert "<ul><li>bir</li><li>iki</li></ul>" in lists and "<ol><li>a</li><li>b</li></ol>" in lists
    assert "<p>bir<br>iki</p>" in lines
    assert "<pre><code>&lt;b&gt;x&lt;/b&gt;</code></pre>" in fence


def test_core_js_re_exports_it():
    assert 'export { mdLite } from "./mdlite.js";' in (ROOT / "frontend" / "js" / "core.js").read_text(encoding="utf-8")
