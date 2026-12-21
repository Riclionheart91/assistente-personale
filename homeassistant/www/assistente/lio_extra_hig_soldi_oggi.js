/* Lio - allineamento HIG iOS delle schermate Oggi e Soldi (solo aspetto e aria, nessuna logica).
   CSS: regole che sovrascrivono quelle di panel_main.js, limitate alle due pagine.
   installa(p, W): aggiunge ruoli e aria-label dinamici (MutationObserver sul shadow root). */

const AMBITI = [".page:has(> .pratica-fondo)", ".page:has([aria-label=\"Apri le bollette\"])"];
const REGOLE = [
  [":scope", "padding:12px 16px calc(var(--fondo-barra,0px) + 16px);gap:20px"],
  [".dec:empty,.sec:empty", "display:none"],
  /* titoli di sezione: piccoli, maiuscoli, grigi, sopra il gruppo */
  [".sec > .eyebrow,.dec > .eyebrow", "font-size:calc(12px * var(--ts,1));font-weight:600;letter-spacing:.04em;line-height:16px;color:var(--sub);text-transform:uppercase;padding:0 var(--sp-4)"],
  [".sec,.dec", "gap:6px"],
  [".head .eyebrow", "font-size:calc(12px * var(--ts,1));font-weight:600;letter-spacing:.04em"],
  [".kv", "font-size:calc(13px * var(--ts,1));line-height:18px;padding-left:16px;padding-right:16px"],
  /* gruppi inset, raggio da token */
  [".list,.tabella,.card,.adesso,.avviso", "border-radius:var(--r-card)"],
  [".card,.adesso", "padding:var(--sp-4) var(--sp-5)"],
  [".list .row", "padding:11px 16px;gap:12px;min-height:44px"],
  [".list .row .tt", "font-size:calc(17px * var(--ts,1));line-height:22px;font-weight:400"],
  [".list .row .ss", "font-size:calc(13px * var(--ts,1));line-height:18px"],
  /* filetto che parte dopo l'icona (tile 40 + gap 12 + margine 16) */
  [".row:not(:last-child)::after", "left:16px;right:0;height:.5px;background:var(--sep)"],
  [".row:has(.tile):not(:last-child)::after", "left:68px"],
  /* le righe di "Poi" stanno in piu' contenitori: si leggono come un solo gruppo */
  [".sec > .list:empty", "display:none"],
  [".sec > .list[data-pos=\"primo\"]", "border-bottom-left-radius:0;border-bottom-right-radius:0;margin-bottom:-6px"],
  [".sec > .list[data-pos=\"mezzo\"]", "border-radius:0;margin-bottom:-6px"],
  [".sec > .list[data-pos=\"ultimo\"]", "border-top-left-radius:0;border-top-right-radius:0"],
  [".sec > .list[data-pos=\"mezzo\"] .row:last-child::after,.sec > .list[data-pos=\"primo\"] .row:last-child::after", "content:\"\";display:block;left:16px;right:0;height:.5px;background:var(--sep)"],
  [".sec > .list[data-pos=\"mezzo\"] .row:has(.tile):last-child::after,.sec > .list[data-pos=\"primo\"] .row:has(.tile):last-child::after", "left:68px"],
  [".row:last-child::after,.row.fine::after", "display:none"],
  [".row .ora", "min-width:56px;font-variant-numeric:tabular-nums"],
  /* importi a destra, cifre tabulari */
  [".row .imp,.big,.trow .n", "font-variant-numeric:tabular-nums;font-feature-settings:\"tnum\" 1"],
  [".row .imp", "margin-left:auto;text-align:right;white-space:nowrap;font-size:calc(17px * var(--ts,1));font-weight:400;color:var(--sub)"],
  [".big", "font-size:calc(22px * var(--ts,1));font-weight:600;letter-spacing:0"],
  [".card .lbl,.adesso .eb", "font-size:calc(13px * var(--ts,1));font-weight:400;letter-spacing:.01em;color:var(--sub)"],
  /* tabella Spese per voce */
  [".tabella", "padding:2px 16px"],
  [".trow", "min-height:44px;border-bottom:.5px solid var(--sep);font-size:calc(15px * var(--ts,1))"],
  [".trow.th", "min-height:32px;font-size:calc(12px * var(--ts,1));font-weight:400;letter-spacing:.02em"],
  [".trow.tot", "border-top:.5px solid var(--sep)"],
  /* controllo segmentato standard */
  [".seg", "display:flex;flex-wrap:nowrap;gap:0;padding:2px;border-radius:var(--r-pill);background:var(--chip);align-self:stretch"],
  [".seg .pill", "flex:1 1 0;min-height:40px;border-radius:var(--r-pill);background:transparent;color:var(--text);font-size:calc(14px * var(--ts,1));font-weight:500;padding:0 8px;overflow:hidden;text-overflow:ellipsis"],
  [".seg .pill[aria-pressed=\"true\"]", "background:var(--card);color:var(--text);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.12)"],
  /* bersagli >= 44 */
  [".link,.btn,.search,.blocco-h,.icon-btn,.row", "min-height:44px"],
  [".btn,.search", "border-radius:var(--r-ctl)"],
  [".search", "border-radius:var(--r-ctl)"],
  [".blocco-h", "padding:4px 16px;font-size:calc(17px * var(--ts,1))"],
  [".link", "padding:0 16px"],
  /* stati vuoti ed errore */
  [".msg", "padding:var(--sp-6) var(--sp-4);font-size:calc(15px * var(--ts,1));line-height:21px"],
  [".msg.err", "background:var(--danger-bg);border-radius:var(--r-card);font-weight:500"],
  [".avviso", "padding:var(--sp-3) var(--sp-4);gap:12px"],
];

const un = (a, sel) => sel.split(",").map((s) => (s.startsWith(":scope") ? a + s.slice(6) : a + " " + s)).join(",");
export const CSS = AMBITI.length ? REGOLE.map(([sel, corpo]) => AMBITI.map((a) => un(a, sel)).join(",") + "{" + corpo + "}").join("\n") + "\n" : "";

/* ruoli e aria dove mancano; non cambia testi ne' logica */
export function applicaAria(root) {
  if (!root || !root.querySelectorAll) return;
  for (const sec of root.querySelectorAll(".sec")) {
    const ls = [...sec.children].filter((c) => c.classList.contains("list") && c.children.length);
    ls.forEach((l, i) => { const v = ls.length === 1 ? "solo" : i === 0 ? "primo" : i === ls.length - 1 ? "ultimo" : "mezzo"; if (l.dataset.pos !== v) l.dataset.pos = v; });
  }
  for (const e of root.querySelectorAll(".page .eyebrow:not([role])")) { e.setAttribute("role", "heading"); e.setAttribute("aria-level", "2"); }
  for (const e of root.querySelectorAll(".trow:not([role])")) e.setAttribute("role", e.getAttribute("role") || "row");
  for (const t of root.querySelectorAll(".tabella")) {
    if (!t.getAttribute("aria-label")) t.setAttribute("aria-label", "Spese per voce");
    for (const r of t.querySelectorAll(".trow")) {
      const th = r.classList.contains("th");
      r.querySelectorAll(":scope > span:not([role])").forEach((c, i) => c.setAttribute("role", th ? "columnheader" : i === 0 ? "rowheader" : "cell"));
    }
  }
  for (const l of root.querySelectorAll(".list:not([role]):not([aria-label])")) {
    const prima = l.parentElement && l.parentElement.querySelector(":scope > .eyebrow");
    if (prima && prima.textContent) { l.setAttribute("role", "group"); l.setAttribute("aria-label", prima.textContent.trim()); }
  }
  for (const c of root.querySelectorAll(".card:not([role]):not([aria-label])")) {
    const lbl = c.querySelector(".lbl");
    const big = c.querySelector(".big");
    if (lbl && big) { c.setAttribute("role", "group"); c.setAttribute("aria-label", lbl.textContent.trim() + ": " + big.textContent.trim()); }
  }
  for (const b of root.querySelectorAll("button.row:not([aria-label])")) {
    const tt = b.querySelector(".tt"), ss = b.querySelector(".ss"), im = b.querySelector(".imp");
    const t = [tt, ss, im].filter((x) => x && x.textContent.trim()).map((x) => x.textContent.trim()).join(", ");
    if (t) b.setAttribute("aria-label", t);
  }
  for (const i of root.querySelectorAll("input.search:not([aria-label])")) i.setAttribute("aria-label", i.getAttribute("placeholder") || "Cerca");
}

export function installa(p, W) {
  const root = p && p.shadowRoot;
  if (!root) return null;
  let t = null;
  const giro = () => { t = null; try { applicaAria(root); } catch (e) { /* ignora */ } };
  giro();
  const Obs = (W && W.MutationObserver) || (typeof MutationObserver !== "undefined" ? MutationObserver : null);
  if (!Obs) return null;
  const mo = new Obs(() => { if (t === null) t = setTimeout(giro, 60); });
  mo.observe(root, { childList: true, subtree: true });
  return mo;
}
