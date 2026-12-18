/* Lio - dinamiche come in Inventario Casa: vibrazione leggera (anche su iPhone) e fogli dal basso che si chiudono trascinando.
   Tutto facoltativo: se qualcosa non e' supportato non succede niente. */
const CHIAVE = "lio_hap";
let acceso = true;
try { acceso = (globalThis.localStorage && globalThis.localStorage.getItem(CHIAVE)) !== "0"; } catch (e) { /* ok */ }
let sw = null, ultimo = 0;

function creaSwitch(doc) {
  if (sw) return sw;
  const l = doc.createElement("label"); l.setAttribute("aria-hidden", "true");
  l.style.cssText = "position:fixed;left:-200px;top:-200px;width:1px;height:1px;opacity:0;pointer-events:none";
  const i = doc.createElement("input"); i.type = "checkbox"; i.setAttribute("switch", ""); i.tabIndex = -1; l.appendChild(i);
  doc.body.appendChild(l); sw = l; return l;
}
/* Android: navigator.vibrate. iPhone (iOS 17.4+): l'interruttore nativo toccato da un gesto fa il "tic" di sistema. */
export function haptic(tipo, W) {
  W = W || globalThis;
  if (!acceso) return;
  const t = Date.now(); if (t - ultimo < 35) return; ultimo = t;
  try {
    if (W.navigator && W.navigator.vibrate) { W.navigator.vibrate(tipo === "errore" ? [18, 40, 18] : tipo === "ok" ? 14 : 8); return; }
    creaSwitch(W.document).click();
    if (tipo === "errore") setTimeout(() => { try { sw.click(); } catch (e) { /* ok */ } }, 90);
  } catch (e) { /* niente vibrazione */ }
}
export function vibrazioneAttiva(v) {
  if (v !== undefined) { acceso = !!v; try { globalThis.localStorage.setItem(CHIAVE, v ? "1" : "0"); } catch (e) { /* ok */ } }
  return acceso;
}

const SOGLIA = 110, VELOCE = 0.55, ZONA = 56;
const NO_TRASC = "input,textarea,select,[contenteditable],.no-trascina";

function scorribile(n, W) { const o = W.getComputedStyle(n).overflowY; return (o === "auto" || o === "scroll") && n.scrollHeight > n.clientHeight + 1; }

/* Trascinando un foglio verso il basso lo si chiude (clic sullo sfondo = stessa chiusura del pulsante). */
function trascinaFogli(radice, W) {
  let g = null;
  const sheetDi = (t) => (t && t.closest ? t.closest(".sheet") : null);
  radice.addEventListener("touchstart", (e) => {
    const s = sheetDi(e.target); if (!s || e.touches.length !== 1) { g = null; return; }
    const r = s.getBoundingClientRect(), y0 = e.touches[0].clientY;
    let ok = y0 - r.top <= ZONA;
    if (!ok && !(e.target.closest && e.target.closest(NO_TRASC))) {
      ok = true;
      for (let n = e.target; n && n !== s.parentNode; n = n.parentNode) {
        if (n.nodeType === 1 && scorribile(n, W) && n.scrollTop > 0) { ok = false; break; }
        if (n === s) break;
      }
    }
    g = ok ? { s, y0, t0: Date.now(), dy: 0, v: 0, on: false } : null;
  }, { passive: true });
  radice.addEventListener("touchmove", (e) => {
    if (!g) return;
    const dy = e.touches[0].clientY - g.y0;
    if (!g.on) { if (dy > 8) g.on = true; else if (dy < -8) { g = null; return; } else return; }
    g.dy = Math.max(0, dy); g.v = g.dy / Math.max(1, Date.now() - g.t0);
    g.s.style.transition = "none"; g.s.style.transform = "translate3d(0," + g.dy + "px,0)";
    if (e.cancelable) e.preventDefault();
  }, { passive: false });
  const fine = (annulla) => {
    if (!g) return; const x = g; g = null; if (!x.on) return;
    const chiudere = !annulla && (x.dy > SOGLIA || (x.dy > 40 && x.v > VELOCE));
    if (chiudere) {
      haptic("tic", W);
      const modal = x.s.closest(".modal") || x.s.parentNode;
      if (modal && modal.click) modal.click();
      x.s.style.transition = ""; x.s.style.transform = "";
    } else {
      x.s.style.transition = "transform .22s cubic-bezier(.2,.8,.2,1)"; x.s.style.transform = "translate3d(0,0,0)";
      setTimeout(() => { x.s.style.transition = ""; x.s.style.transform = ""; }, 240);
    }
  };
  radice.addEventListener("touchend", () => fine(false), { passive: true });
  radice.addEventListener("touchcancel", () => fine(true), { passive: true });
}

export function installa(p, W) {
  if (!W || !W.document || !p.shadowRoot) return;
  const sr = p.shadowRoot;
  sr.addEventListener("click", (e) => {
    if (!e.isTrusted || !e.target || !e.target.closest) return;
    if (e.target.closest(".pill,.seg button,.tab,.btn,.fab,.lio-fab,.chip-b,.back,input[type=checkbox]")) haptic("tic", W);
  }, true);
  /* un foglio che si apre = un "tic" */
  try {
    const ov = p._overlay;
    if (ov && W.MutationObserver) new W.MutationObserver((ml) => { for (const m of ml) for (const n of m.addedNodes) if (n.classList && n.classList.contains("modal")) haptic("tic", W); }).observe(ov, { childList: true });
  } catch (e) { /* ok */ }
  trascinaFogli(sr, W);
}

export function sezioneVibrazione(h) {
  return h("div", { class: "list" }, h("label", { class: "row" },
    h("input", { type: "checkbox", checked: vibrazioneAttiva(), onchange: (e) => { vibrazioneAttiva(!!e.target.checked); haptic("ok"); } }),
    h("span", { text: "Vibrazione leggera sui tocchi e sui fogli" })));
}
