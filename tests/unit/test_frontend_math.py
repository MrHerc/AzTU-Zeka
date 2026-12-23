"""The tutor's formulas and code blocks in the browser's renderer (Task 51, T-31; SA-T31), run with node.

``frontend/js/math.js`` turns a LaTeX subset into MathML: only its own elements, no attribute of the input, every text
escaped, an unknown command as text, a formula too long or too deep not read at all, each in well under 100 ms.
``core.md`` keeps links and images as text (F20), labels a code block only with a safe language name and copies the
code's own text.
"""
import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "frontend" / "js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

GOOD = [
    (r"\frac{a}{b}", "<mfrac><mi>a</mi><mi>b</mi></mfrac>"),
    (r"x^2", "<msup><mi>x</mi><mn>2</mn></msup>"),
    (r"x_i", "<msub><mi>x</mi><mi>i</mi></msub>"),
    (r"x_i^2", "<msubsup><mi>x</mi><mi>i</mi><mn>2</mn></msubsup>"),
    (r"\sqrt{2}", "<msqrt><mn>2</mn></msqrt>"),
    (r"\sqrt[3]{x}", "<mroot><mi>x</mi><mn>3</mn></mroot>"),
    (r"\alpha + \beta", "<mi>α</mi><mo>+</mo><mi>β</mi>"),
    (r"\Omega", "<mi>Ω</mi>"),
    (r"\sum_{i=1}^{n} i", "<munderover><mo>∑</mo>"),
    (r"\int_0^1 f(x)\,dx", "<msubsup><mo>∫</mo><mn>0</mn><mn>1</mn></msubsup>"),
    (r"\lim_{x \to 0} \frac{\sin x}{x}", "<munder><mo>lim</mo>"),
    (r"\vec{F} = m\vec{a}", "<mover><mi>F</mi><mo>→</mo></mover>"),
    (r"I = \frac{U}{R}", "<mi>I</mi><mo>=</mo><mfrac><mi>U</mi><mi>R</mi></mfrac>"),
    (r"P = I^2 R", "<msup><mi>I</mi><mn>2</mn></msup>"),
    (r"U_{eff} = \frac{U_m}{\sqrt{2}}", "<msqrt><mn>2</mn></msqrt>"),
    (r"\tau = RC", "<mi>τ</mi>"),
    (r"X_L = 2\pi f L", "<mi>π</mi>"),
    (r"a \cdot b", "<mo>·</mo>"),
    (r"a \times b", "<mo>×</mo>"),
    (r"x \leq 5", "<mo>≤</mo>"),
    (r"x \neq 0", "<mo>≠</mo>"),
    (r"\Delta t", "<mi>Δ</mi>"),
    (r"\text{sm}", "<mtext>sm</mtext>"),
    (r"3{,}14", "<mn>3</mn>"),
    (r"\left( a + b \right)^2", "<mo>(</mo>"),
    (r"e^{-t/\tau}", "<msup><mi>e</mi>"),
    (r"\sin^2 x + \cos^2 x = 1", "<msup><mi>sin</mi><mn>2</mn></msup>"),
    (r"\frac{\partial f}{\partial x}", "<mo>∂</mo>"),
    (r"\infty", "<mo>∞</mo>"),
    (r"2,5 \cdot 10^{3}", "<mn>2,5</mn>"),
]
HOSTILE = [
    r"\href{javascript:alert(1)}{x}", r"\class{x}{y}", r"\style{color:red}{x}", r"\unicode{x41}", r"\html{<img src=x onerror=1>}",
    "<maction actiontype='statusline'>x</maction>", "<script>alert(1)</script>", "x<img src=x onerror=alert(1)>",
    r"\text{<script>alert(1)</script>}", r"\mathrm{\" onclick=\"x}", r"\frac{a\" onmouseover=\"x}{b}", r"\text{&lt;b&gt;}",
    r"\href{https://example.com}{\text{bas}}", r"\toggle{a}{b}", r"\mathtip{a}{b}", r"\require{action}", r"\def\x{y}",
    r"\newcommand{\a}{b}", r"\input{/etc/passwd}", r"\url{javascript:x}", r"\includegraphics{x.png}", r"\color{red}{x}",
    r"\bbox[onclick='x']{y}", r"\cssId{x}{y}", r"\tag{<b>}", r"\verb|<b>|", "\u202e\\frac{1}{2}", r"{\left(}\right)",
    "x\" onload=\"alert(1)", "' onfocus='x", r"\text{}}}}", r"\frac{{{{{a}}}}}{b}", "a^^b", "a__b", r"\sqrt[", r"\sqrt[3",
    "{" * 10000 + "x" + "}" * 10000, r"\frac" * 5000 + "1" * 10000, "x" * 3000, "$" * 500,
]


def node(script: str) -> dict:
    # the script goes in by stdin: Windows takes at most 32 767 characters of a command line
    run = subprocess.run(["node", "--input-type=module"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert run.returncode == 0, run.stderr[-3000:]
    return json.loads(run.stdout)


def tex_all(cases: list[str]) -> list[dict]:
    script = f"""
import {{ tex, TAGS }} from {json.dumps((JS / "math.js").as_uri())};
const out = [];
for (const [src, block] of {json.dumps([[c, i % 2 == 1] for i, c in enumerate(cases)])}) {{
  // the best of three: a formula that is slow is slow each time, a busy machine's pause is not
  let html, ms = Infinity;
  for (let i = 0; i < 3; i++) {{ const t0 = performance.now(); html = tex(src, block); ms = Math.min(ms, performance.now() - t0); }}
  out.push({{ html, ms }});
}}
console.log(JSON.stringify({{ out, tags: TAGS }}));
"""
    return node(script)


def check_markup(html: str, tags: list[str]):
    """Only the renderer's own elements; no attribute but <math display="block">."""
    for _close, tag, attrs in re.findall(r"<(/?)([A-Za-z][\w-]*)([^>]*)>", html):
        assert tag in tags, (tag, html[:200])
        assert attrs in ("", ' display="block"') and (not attrs or tag == "math"), (tag, attrs)


def test_thirty_formulas_render_as_mathml():
    res = tex_all([src for src, _ in GOOD])
    for (src, want), got in zip(GOOD, res["out"], strict=True):
        assert got["html"] and got["html"].startswith("<math"), src
        assert want in got["html"], (src, got["html"])
        check_markup(got["html"], res["tags"])


def test_hostile_and_random_input_never_becomes_markup():
    rng = random.Random(51)
    alphabet = list("\\{}^_[]$<>\"'&=/ abcxyz0123") + ["\\frac", "\\sqrt", "\\text", "\\href", "\\alpha", "\\left", "\\right", "<", "on"]
    random_cases = ["".join(rng.choice(alphabet) for _ in range(rng.randint(1, 60))) for _ in range(500)]
    res = tex_all(HOSTILE + random_cases)
    for src, got in zip(HOSTILE + random_cases, res["out"], strict=True):
        assert got["ms"] < 100, (src[:60], got["ms"])
        html = got["html"]
        if html is None:
            continue
        check_markup(html, res["tags"])
        markup = re.sub(r">[^<]*<", "><", html)          # the tags alone: a text may say "onclick", escaped
        for bad in ("<script", "<img", "<maction", "onerror", "onclick", "href", "style", "class"):
            assert bad not in markup, (src[:60], html[:200])


def test_a_formula_too_deep_or_too_long_is_not_read():
    res = tex_all(["{" * 30 + "x" + "}" * 30, "x" * 2001, r"\frac{1}{2}"])
    assert res["out"][0]["html"] is None and res["out"][1]["html"] is None and res["out"][2]["html"]


MD_STUBS = """
const store = new Map();
Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: (k) => store.delete(k) } });
globalThis.location = { search: "", hash: "", href: "http://x/" };
Object.defineProperty(globalThis, "navigator", { value: { language: "az" }, configurable: true });
globalThis.window = { matchMedia: () => ({ matches: false, addEventListener() {} }), addEventListener() {}, location: globalThis.location };
globalThis.document = { documentElement: { dataset: {}, lang: "az" }, addEventListener() {}, querySelector: () => null, body: {} };
globalThis.fetch = async () => ({ ok: false, json: async () => ({}) });
"""


def md_all(cases: list[str]) -> list[str]:
    script = MD_STUBS + f"""
const {{ md }} = await import({json.dumps((JS / "core.js").as_uri())});
console.log(JSON.stringify({json.dumps(cases)}.map((s) => md(s).__html)));
"""
    return node(script)


def test_md_keeps_links_images_and_html_as_text_and_renders_formulas_and_code():
    out = md_all([
        "![x](http://evil.example/a.png)", "[x](javascript:alert(1))", "<img src=x onerror=alert(1)>",
        "Om qanunu: $I = \\frac{U}{R}$ [1]", "$$P = I^2 R$$", "Qiymət $5 və $10 olur.",
        "```python\nprint('<b>')\n```", "```<img onerror=1>\nx\n```", "```\nx = 1\n```", "`$x$` kodu",
        " ".join(["$x$"] * 60),
    ])
    for html in out[:3]:
        assert "<img" not in html and "<a " not in html and "href" not in html, html
    assert "![x](http://evil.example/a.png)" in out[0] and "&lt;img src=x onerror=alert(1)&gt;" in out[2]
    assert "<math><mrow><mi>I</mi><mo>=</mo><mfrac>" in out[3] and 'data-cite="1"' in out[3]
    assert '<math display="block">' in out[4] and 'class="formula-block" tabindex="0" role="region"' in out[4]
    assert "<math" not in out[5] and "$5 və $10" in out[5], "SA-T31: a price is not a formula"
    assert '<span class="code-lang">python</span>' in out[6] and "print(&#39;&lt;b&gt;&#39;)" in out[6]
    assert 'tabindex="0" role="region"' in out[6] and "data-code-copy" in out[6] and 'aria-label="Kodu kopyala"' in out[6]
    assert "onerror" not in out[7] and '<span class="code-lang">Kod</span>' in out[7], "an unsafe language label is dropped"
    assert '<span class="code-lang">Kod</span>' in out[8]
    assert "<code>$x$</code>" in out[9] and "<math" not in out[9], "a formula inside inline code stays code"
    assert out[10].count("<math") == 50, "at most 50 formulas in one text"


def _lum(hexc: str) -> float:
    ch = [int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in ch]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def test_a_code_block_s_focus_ring_is_inside_the_block_and_visible_on_its_dark_ground():
    """A11Y-T1 (WCAG 2.4.7, 1.4.11): the block clips what is outside it, so the scrollable <pre>'s ring is inset, and its
    colour is a fixed one at 3:1 at least on the block (#0b1330) and its header (#162042) in both themes."""
    css = (ROOT / "frontend" / "css" / "m-student.css").read_text(encoding="utf-8")
    rules = dict(re.findall(r"([^{}]*?pre:focus-visible[^{}]*)\{([^{}]*)\}", css))
    body = " ".join(rules.values())
    colour = re.search(r"outline:\s*2px solid (#[0-9a-fA-F]{6})", body)
    assert colour, body
    offset = re.search(r"outline-offset:\s*(-?\d+)px", body)
    assert offset and int(offset.group(1)) < 0, "inset: an outer ring is clipped by the block's overflow"
    for ground in ("#0b1330", "#162042"):
        a, b = sorted((_lum(colour.group(1)), _lum(ground)), reverse=True)
        assert (a + 0.05) / (b + 0.05) >= 3, (colour.group(1), ground)


@pytest.mark.parametrize("zone", ("America/Los_Angeles", "UTC", "Asia/Baku", "Pacific/Auckland"))
def test_a_bare_day_is_shown_as_that_day_in_every_time_zone(monkeypatch, zone):
    monkeypatch.setenv("TZ", zone)
    got = node(MD_STUBS + f"""
const c = await import({json.dumps((JS / "core.js").as_uri())});
console.log(JSON.stringify([c.fmtDate("2026-12-01"), c.fmtDayMonth("2026-12-01"), c.fmtMonthYear("2026-12-01"), c.fmtDateTime("2026-12-01T10:05"), c.fmtDate("2026-13-01"), c.fmtDate(null)]));
""")
    assert got[0] == "01.12.2026" and got[1].startswith("1 ") and "2026" in got[2] and got[3:] == ["01.12.2026 10:05", "—", "—"]
