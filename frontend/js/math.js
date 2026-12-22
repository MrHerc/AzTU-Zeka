// A small LaTeX subset to MathML (Task 51, T-31; SA-T31). Pure: no DOM, no import, so node tests it as it is.
// tex(src, block) -> a MathML string, or null when the formula is not one this reads (the caller shows it as text).
// Only the elements of TAGS are written; no attribute ever comes from the input (only <math display="block">); every
// text node is escaped; a command not in the lists below is shown as its own text. A formula over MAX characters or
// DEPTH levels of nesting is not read (a 10 000-level \frac would freeze a browser's layout).

export const MAX = 2000;
export const DEPTH = 20;
export const TAGS = ["math", "mrow", "mi", "mn", "mo", "mtext", "mfrac", "msqrt", "mroot", "msub", "msup", "msubsup", "munder", "mover", "munderover"];

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const GREEK = {
  alpha: "α", beta: "β", gamma: "γ", delta: "δ", epsilon: "ε", varepsilon: "ε", zeta: "ζ", eta: "η", theta: "θ", vartheta: "ϑ",
  iota: "ι", kappa: "κ", lambda: "λ", mu: "μ", nu: "ν", xi: "ξ", pi: "π", rho: "ρ", sigma: "σ", tau: "τ", upsilon: "υ",
  phi: "φ", varphi: "φ", chi: "χ", psi: "ψ", omega: "ω",
  Gamma: "Γ", Delta: "Δ", Theta: "Θ", Lambda: "Λ", Xi: "Ξ", Pi: "Π", Sigma: "Σ", Phi: "Φ", Psi: "Ψ", Omega: "Ω",
};
const OPS = {
  cdot: "·", times: "×", div: "÷", pm: "±", mp: "∓", leq: "≤", le: "≤", geq: "≥", ge: "≥", neq: "≠", ne: "≠", approx: "≈",
  equiv: "≡", sim: "∼", propto: "∝", infty: "∞", to: "→", rightarrow: "→", leftarrow: "←", Rightarrow: "⇒", Leftrightarrow: "⇔",
  partial: "∂", nabla: "∇", circ: "∘", degree: "°", ldots: "…", cdots: "⋯", in: "∈", notin: "∉", subset: "⊂", cup: "∪", cap: "∩",
  angle: "∠", perp: "⊥", parallel: "∥", forall: "∀", exists: "∃", cdotp: "·", ast: "∗", star: "⋆", prime: "′",
  "{": "{", "}": "}", "|": "‖", lbrace: "{", rbrace: "}", langle: "⟨", rangle: "⟩",
};
const BIG = { sum: "∑", prod: "∏", int: "∫", oint: "∮", iint: "∬", lim: "lim", max: "max", min: "min" };
const UNDER = new Set(["sum", "prod", "lim", "max", "min"]);        // limits below and above; an integral's beside it
const FUNCS = new Set(["sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "log", "ln", "lg", "exp", "det", "dim"]);
const ACCENTS = { vec: "→", overrightarrow: "→", hat: "^", bar: "¯", overline: "¯", dot: "˙", tilde: "~" };
const SPACES = new Set([",", ";", ":", "!", " ", "quad", "qquad"]);
const IGNORED = new Set(["left", "right", "displaystyle", "limits", "big", "Big", "bigl", "bigr", "Bigl", "Bigr"]);

class Stop extends Error {}

function tokens(src) {
  const out = [];
  const re = /\\([A-Za-z]+|.)|(\d+(?:[.,]\d+)?)|(\s+)|([\s\S])/gy;
  let m;
  while ((m = re.exec(src))) {
    if (m[1] !== undefined) out.push({ t: "cmd", v: m[1] });
    else if (m[2] !== undefined) out.push({ t: "num", v: m[2] });
    else if (m[3] === undefined) out.push({ t: "ch", v: m[4] });
  }
  return out;
}

const el = (tag, ...kids) => `<${tag}>${kids.join("")}</${tag}>`;
const text = (tag, s) => `<${tag}>${esc(s)}</${tag}>`;
const row = (kids) => (kids.length === 1 ? kids[0] : el("mrow", ...kids));

function parser(toks) {
  let i = 0;
  const peek = () => toks[i];
  const next = () => toks[i++];

  function group(depth) {                     // { ... } or one atom: the argument of a command or a script
    const t = peek();
    if (!t) throw new Stop();
    if (t.t === "ch" && t.v === "{") {
      next();
      const kids = list(depth + 1, "}");
      next();
      return row(kids);
    }
    return atom(depth + 1);
  }

  function rawGroup() {                       // \text{...}: the characters as written
    const t = next();
    if (!t || t.t !== "ch" || t.v !== "{") throw new Stop();
    let s = "", level = 1;
    for (let u = next(); u; u = next()) {
      if (u.t === "ch" && u.v === "{") level++;
      if (u.t === "ch" && u.v === "}" && --level === 0) return s;
      s += u.t === "cmd" ? (/^[A-Za-z]/.test(u.v) ? "\\" + u.v : u.v) : u.v;
    }
    throw new Stop();
  }

  function atom(depth) {
    if (depth > DEPTH) throw new Stop();
    const t = next();
    if (!t) throw new Stop();
    if (t.t === "num") return text("mn", t.v);
    if (t.t === "ch") {
      if (t.v === "{") { const kids = list(depth + 1, "}"); next(); return row(kids); }
      if (t.v === "}") throw new Stop();
      if (t.v === "^" || t.v === "_") throw new Stop();
      return /\p{L}/u.test(t.v) ? text("mi", t.v) : text("mo", t.v);
    }
    const c = t.v;
    if (c === "frac" || c === "dfrac" || c === "tfrac") { const a = group(depth); const b = group(depth); return el("mfrac", a, b); }
    if (c === "sqrt") {
      const o = peek();
      if (o && o.t === "ch" && o.v === "[") {
        next();
        const kids = list(depth + 1, "]");
        next();
        const body = group(depth);
        return el("mroot", body, row(kids));
      }
      return el("msqrt", group(depth));
    }
    if (c in ACCENTS) return el("mover", group(depth), text("mo", ACCENTS[c]));
    if (c === "text" || c === "mathrm" || c === "textrm" || c === "operatorname") return text("mtext", rawGroup());
    if (c === "mathbf" || c === "mathit" || c === "boldsymbol") return group(depth);
    if (c in GREEK) return text("mi", GREEK[c]);
    if (c in OPS) return text("mo", OPS[c]);
    if (c in BIG) return text("mo", BIG[c]);
    if (FUNCS.has(c)) return text("mi", c);
    if (SPACES.has(c) || c === "\\") return text("mtext", " ");
    if (IGNORED.has(c)) return null;
    return text("mtext", /^[A-Za-z]/.test(c) ? "\\" + c : c);        // a command this does not know: its own text
  }

  function scripted(depth) {
    const start = peek();
    const base = atom(depth);
    if (base === null) return null;
    let sub = null, sup = null;
    for (let t = peek(); t && t.t === "ch" && (t.v === "_" || t.v === "^"); t = peek()) {
      next();
      if (t.v === "_") { if (sub !== null) throw new Stop(); sub = group(depth); }
      else { if (sup !== null) throw new Stop(); sup = group(depth); }
    }
    const under = start && start.t === "cmd" && UNDER.has(start.v);
    if (sub !== null && sup !== null) return el(under ? "munderover" : "msubsup", base, sub, sup);
    if (sub !== null) return el(under ? "munder" : "msub", base, sub);
    if (sup !== null) return el(under ? "mover" : "msup", base, sup);
    return base;
  }

  function list(depth, end) {
    if (depth > DEPTH) throw new Stop();
    const kids = [];
    for (let t = peek(); t; t = peek()) {
      if (end && t.t === "ch" && t.v === end) return kids;
      if (!end && t.t === "ch" && t.v === "}") throw new Stop();
      const k = scripted(depth);
      if (k !== null) kids.push(k);
    }
    if (end) throw new Stop();
    return kids;
  }

  return () => {
    const kids = list(0, null);
    if (i !== toks.length) throw new Stop();
    return kids;
  };
}

export function tex(src, block = false) {
  const s = String(src ?? "");
  if (!s.trim() || s.length > MAX) return null;
  try {
    const kids = parser(tokens(s))();
    if (!kids.length) return null;
    return `<math${block ? ' display="block"' : ""}>${row(kids)}</math>`;
  } catch (e) {
    if (e instanceof Stop || e instanceof RangeError) return null;
    throw e;
  }
}
