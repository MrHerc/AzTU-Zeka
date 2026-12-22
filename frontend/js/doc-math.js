// The formulas of a printed teaching document (Task 53, C-25; F12): each [data-tex] element's TeX drawn as MathML by the
// tutor's own whitelisted subset (math.js: only its elements, no attribute of the input, every text escaped). A formula
// it does not read stays as its TeX text, as the page was served; the page runs no other script but print.js.
import { tex } from "./math.js";

for (const el of document.querySelectorAll("[data-tex]")) {
  const out = tex(el.getAttribute("data-tex") || "", true);
  if (out) el.innerHTML = out;
}
