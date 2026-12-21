// The safe Markdown of a message (Task 52, UI-01; decision 7, MSA-31). Pure, no imports: core.js re-exports it and
// tests/unit/test_mdlite.py runs it in Node. Everything is escaped first; then only **bold**, *italic*, `code`, fenced
// code, "- " and "1. " lists, line breaks, and a bare https:// address made a link whose text is the address itself.
// No heading, quote, image, HTML or [text](address): those stay text as typed. The server keeps the raw text only.
const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
// an address runs to a space, a quote, a bracket of markup or a backtick; trailing punctuation is the sentence's
const URL_RX = /https:\/\/[^\s<>"'`]+/g;
const TRAIL = /[.,!?:;)\]}*_]+$/;
// \u0001 and \u0002 mark a link's place while the text around it is formatted; the server refuses control characters,
// so a message cannot hold them, and any that come anyway are dropped first
const MARK = /\u0001(\d+)\u0002/g;

function link(addr) {
  let u;
  try { u = new URL(addr); } catch { return null; }
  if (u.protocol !== "https:" || !u.hostname) return null;
  return `<a href="${esc(addr)}" target="_blank" rel="noopener noreferrer nofollow">${esc(addr)}</a>`;
}

function inline(s, links) {
  const raw = s.replace(URL_RX, (m) => {
    const tail = (m.match(TRAIL) || [""])[0];
    const addr = tail ? m.slice(0, -tail.length) : m;
    const a = link(addr);
    if (!a) return m;
    links.push(a);
    return `\u0001${links.length - 1}\u0002${tail}`;
  });
  let x = esc(raw);
  x = x.replace(/`([^`]+)`/g, "<code>$1</code>");
  x = x.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  x = x.replace(/(^|[\s(])\*([^*\s][^*]*?)\*(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>");
  return x.replace(MARK, (_, n) => links[+n]);
}

export function mdLite(src) {
  const text = String(src ?? "").replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, "");
  const links = [], out = [], blocks = [];
  const body = text.replace(/```[^\n]*\n([\s\S]*?)```/g, (_, code) => {
    blocks.push(`<pre><code>${esc(code.replace(/\n$/, ""))}</code></pre>`);
    return `\n\u0003${blocks.length - 1}\u0003\n`;
  });
  let list = null, para = [];
  const fp = () => { if (para.length) { out.push(`<p>${para.map((l) => inline(l, links)).join("<br>")}</p>`); para = []; } };
  const fl = () => { if (list) { out.push(`<${list.t}>${list.items.map((i) => `<li>${inline(i, links)}</li>`).join("")}</${list.t}>`); list = null; } };
  for (const line of body.split("\n")) {
    const l = line.trimEnd();
    let m;
    if ((m = l.match(/^\u0003(\d+)\u0003$/))) { fp(); fl(); out.push(blocks[+m[1]]); continue; }
    if (!l.trim()) { fp(); fl(); continue; }
    if ((m = l.match(/^\s*[-*]\s+(.*)/))) { fp(); if (!list || list.t !== "ul") { fl(); list = { t: "ul", items: [] }; } list.items.push(m[1]); continue; }
    if ((m = l.match(/^\s*\d+[.)]\s+(.*)/))) { fp(); if (!list || list.t !== "ol") { fl(); list = { t: "ol", items: [] }; } list.items.push(m[1]); continue; }
    fl(); para.push(l);
  }
  fp(); fl();
  return { __html: `<div class="md md-lite">${out.join("")}</div>` };
}
