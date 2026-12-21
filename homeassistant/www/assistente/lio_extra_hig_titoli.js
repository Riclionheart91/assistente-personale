/* Lio - HIG: titolo grande che si riduce in barra compatta + menu a pressione lunga sulle righe.
   Modulo ES facoltativo: ogni parte e' in try/catch e non blocca mai l'app. installa(p, W) dopo la creazione del pannello. */

export const CSS = `
.hig-bar{position:sticky;top:0;z-index:30;height:0;overflow:visible;pointer-events:none}
.hig-bar>div{height:44px;display:flex;align-items:center;justify-content:center;padding:0 56px;
  background:color-mix(in srgb,var(--bg) 72%,transparent);-webkit-backdrop-filter:saturate(180%) blur(20px);backdrop-filter:saturate(180%) blur(20px);
  border-bottom:.5px solid var(--sep);opacity:0;transform:translateY(-6px);transition:opacity .18s ease,transform .18s ease}
.hig-bar.on>div{opacity:1;transform:none}
.hig-bar span{font-size:17px;font-weight:600;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hig-menu{position:fixed;z-index:60;min-width:200px;max-width:260px;background:var(--card);color:var(--text);border-radius:var(--r-ctl);
  box-shadow:0 8px 30px rgba(0,0,0,.28);border:.5px solid var(--sep);overflow:hidden;padding:4px 0}
.hig-menu button{display:block;width:100%;min-height:44px;padding:0 16px;text-align:left;background:none;border:0;border-bottom:.5px solid var(--sep);
  font:inherit;font-size:17px;color:var(--text);cursor:pointer}
.hig-menu button:last-child{border-bottom:0}
.hig-menu button.danger{color:var(--danger-fg)}
.hig-menu button:active{background:var(--bg)}
`;

const prova = (f) => { try { return f(); } catch (e) { return undefined; } };
const DISTRUTTIVE = new Set([]);
const MS = 450, TOLLERANZA = 10;

/* Titolo compatto. Ritorna { aggiorna, el } per i test. */
function titoli(p, W) {
  const doc = W.document || globalThis.document;
  const radice = p.shadowRoot || p._app;
  const cont = p._content;
  if (!doc || !cont || !radice) return null;
  const bar = doc.createElement("div"); bar.className = "hig-bar"; bar.setAttribute("aria-hidden", "true");
  const inner = doc.createElement("div"); const sp = doc.createElement("span");
  inner.appendChild(sp); bar.appendChild(inner);
  if (cont.parentNode && cont.parentNode.insertBefore) cont.parentNode.insertBefore(bar, cont); else radice.appendChild(bar);
  let io = null, mo = null;
  const mostra = (v) => { bar.className = v ? "hig-bar on" : "hig-bar"; };
  const aggiorna = () => prova(() => {
    if (io) { io.disconnect(); io = null; }
    if (mo) { mo.disconnect(); mo = null; }
    mostra(false);
    // solo schermate radice: h1 grande dentro .head (non h1.sm dei dettagli)
    const h1 = cont.querySelector ? cont.querySelector(".head h1:not(.sm)") : null;
    if (!h1 || p._detailId) return;
    sp.textContent = h1.textContent || "";
    // se il titolo cambia da solo (es. il saluto segue l'ora) la barra compatta lo segue: stesso testo, sempre
    if (W.MutationObserver) { mo = new W.MutationObserver(() => prova(() => { sp.textContent = h1.textContent || ""; })); mo.observe(h1, { childList: true, characterData: true, subtree: true }); }
    if (W.IntersectionObserver) {
      io = new W.IntersectionObserver((es) => prova(() => {
        const e = es[es.length - 1]; if (!e) return;
        const r = e.boundingClientRect, rr = e.rootBounds;
        mostra(!e.isIntersecting && (!rr || r.bottom <= rr.top + 1));
      }), { root: null, threshold: 0 });
      io.observe(h1);
    } else {
      const f = () => prova(() => mostra(h1.getBoundingClientRect().bottom < 44));
      cont.addEventListener("scroll", f, { passive: true }); f();
    }
  });
  if (W.MutationObserver) new W.MutationObserver(aggiorna).observe(cont, { childList: true });
  aggiorna();
  return { aggiorna, bar };
}

/* Menu a pressione lunga */
function pressioneLunga(p, W, GESTI) {
  const doc = W.document || globalThis.document;
  const cont = p._content;
  if (!doc || !cont || !GESTI) return null;
  let timer = null, g = null, menu = null, blocca = false, haptic = null;
  import("./lio_extra_dinamiche.js").then((m) => { haptic = m.haptic; }).catch(() => {});
  const chiudi = () => { if (menu) { prova(() => menu.remove()); menu = null; } };
  const annulla = () => { if (timer) clearTimeout(timer); timer = null; g = null; };
  const esegui = (az, id) => {
    if (!id) return;
    if (az === "dopo") p._rimanda((p._tab === "posta" ? "m:" : "p:") + id, () => p._go(p._tab));
    else if (p._coda) p._coda.esegui(az, { id: isNaN(Number(id)) ? id : Number(id) }).then(() => p._go(p._tab), () => {});
  };
  const apri = (x, y, id) => prova(() => {
    const tab = p._tab; const lista = (GESTI.AZIONI[tab] || []).filter((a) => a[0] !== "nessuna" && a[0] !== "archivia");
    if (!lista.length) return;
    chiudi();
    menu = doc.createElement("div"); menu.className = "hig-menu"; menu.setAttribute("role", "menu");
    for (const [az, nome] of lista) {
      const b = doc.createElement("button"); b.setAttribute("role", "menuitem"); b.setAttribute("type", "button");
      b.className = DISTRUTTIVE.has(az) ? "danger" : ""; b.textContent = nome;
      b.addEventListener("click", (e) => { prova(() => e.stopPropagation()); chiudi(); prova(() => esegui(az, id)); });
      menu.appendChild(b);
    }
    const vw = W.innerWidth || 390, vh = W.innerHeight || 800;
    menu.style.left = Math.max(8, Math.min(x - 20, vw - 268)) + "px";
    menu.style.top = Math.max(8, Math.min(y + 8, vh - 8 - lista.length * 45 - 8)) + "px";
    (p.shadowRoot || p._app).appendChild(menu);
    if (haptic) prova(() => haptic("ok", W));
    blocca = true;
  });
  cont.addEventListener("pointerdown", (e) => {
    annulla();
    if (p._tab !== "posta" && p._tab !== "wallet") return;
    const r = e.target && e.target.closest ? e.target.closest(".row") : null;
    if (!r) return;
    g = { x: e.clientX, y: e.clientY, id: e.pointerId };
    const id = r.getAttribute ? r.getAttribute("data-id") : null;
    if (!id) { g = null; return; }
    timer = setTimeout(() => { timer = null; if (g) { const s = g; g = null; apri(s.x, s.y, id); } }, MS);
  });
  cont.addEventListener("pointermove", (e) => {
    if (g && Math.hypot(e.clientX - g.x, e.clientY - g.y) > TOLLERANZA) annulla();
  });
  const fine = () => { annulla(); if (blocca) setTimeout(() => { blocca = false; }, 0); };
  cont.addEventListener("pointerup", fine);
  cont.addEventListener("pointercancel", fine);
  cont.addEventListener("contextmenu", (e) => { if (timer || menu) prova(() => e.preventDefault()); });
  cont.addEventListener("click", (e) => { if (blocca) { prova(() => { e.stopPropagation(); e.preventDefault(); }); blocca = false; } }, true);
  // chiusura con tocco fuori
  doc.addEventListener("pointerdown", (e) => { if (menu && !(e.target && e.target.closest && e.target.closest(".hig-menu"))) chiudi(); }, true);
  return { chiudi, apri, esegui, menuEl: () => menu };
}

export function installa(p, W) {
  W = W || globalThis;
  const out = {};
  prova(() => { out.titoli = titoli(p, W); });
  // il pannello ha gia' un solo menu a pressione lunga (suo): qui lo si accende solo se il pannello non lo dichiara
  if (!p._menuUnico) prova(() => {
    import("./lio_extra_gesti.js").then((G) => prova(() => { out.menu = pressioneLunga(p, W, G); })).catch(() => {});
  });
  return out;
}
