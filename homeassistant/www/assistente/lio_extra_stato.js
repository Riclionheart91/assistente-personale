/* Stato a livelli dei lavori di Lio: riga compatta + card in Chat (tocca = livelli 2 e 3, tieni premuto = pausa/annulla),
   «In attesa di te» con pulsanti chiari, e l'API globale window.LioStato per avatar e voce. Vedi docs/stato.md.
   Se questo modulo manca o fallisce, la pillola della chat funziona lo stesso. */
import * as C from "./lio_extra_stato_core.js";

export const CSS = `
.ls-riga{display:flex;flex-direction:column;align-self:center;width:calc(100% - 28px);max-width:560px;margin:6px 14px 2px;border-radius:var(--r-card,24px);background:var(--card);border:1px solid var(--tabsep);color:var(--text);overflow:hidden}
.ls-riga[hidden]{display:none}
.ls-riga[data-stato="attesa"]{border-color:var(--accent)}
.ls-riga[data-stato="errore"]{border-color:var(--bad,#e5484d)}
.ls-capo{display:flex;align-items:center;gap:10px;min-height:44px;width:100%;padding:6px 14px;border:none;background:transparent;color:inherit;font:inherit;font-weight:650;font-size:calc(14px * var(--ts,1));text-align:left;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none}
.ls-capo .ls-l1{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ls-capo .ls-sh{flex:none;color:var(--sub);transition:transform .2s}
.ls-capo[aria-expanded="true"] .ls-sh{transform:rotate(180deg)}
.ls-pt{flex:none;width:8px;height:8px;border-radius:50%;background:var(--accent)}
.ls-riga[data-stato="lavoro"] .ls-pt{animation:lsP 1.4s ease-in-out infinite}
.ls-riga[data-stato="pausa"] .ls-pt,.ls-riga[data-stato="coda"] .ls-pt{background:var(--sub)}
.ls-riga[data-stato="finito"] .ls-pt{background:var(--ok-fg,var(--accent))}
.ls-riga[data-stato="errore"] .ls-pt{background:var(--bad,#e5484d)}
@keyframes lsP{50%{opacity:.25}}
.ls-barra{height:3px;background:var(--chip)}.ls-barra i{display:block;height:100%;background:var(--accent);width:0;transition:width .3s}
.ls-corpo{padding:4px 14px 12px;display:flex;flex-direction:column;gap:8px}
.ls-corpo[hidden]{display:none}
.ls-l2{margin:0;font-size:calc(14px * var(--ts,1));line-height:20px}
.ls-l3{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:4px;font-size:calc(13px * var(--ts,1));color:var(--sub)}
.ls-l3 li{display:flex;gap:8px;align-items:baseline}
.ls-l3 li::before{content:"✓";flex:none;width:14px;text-align:center}
.ls-l3 li.corso{color:var(--text)}.ls-l3 li.corso::before{content:"•"}
.ls-l3 li.attesa::before{content:"…"}.ls-l3 li.errore::before{content:"!"}
.ls-azioni{display:flex;flex-wrap:wrap;gap:8px}
.ls-azioni button{min-height:44px;padding:0 var(--sp-4,16px);border:none;border-radius:var(--r-pill,999px);background:var(--chip);color:var(--chip-fg,var(--text));font:inherit;font-weight:650;font-size:calc(14px * var(--ts,1))}
.ls-azioni button.primo{background:var(--accent);color:var(--on-accent,#fff)}
.ls-suggerimento{font-size:calc(12px * var(--ts,1));color:var(--sub);margin:0}
.ls-live{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.chat.ls-on .ch-pill{display:none}
@media (prefers-reduced-motion: reduce){.ls-riga[data-stato="lavoro"] .ls-pt{animation:none}.ls-capo .ls-sh,.ls-barra i{transition:none}}
`;

const EV = "lio:stato";
const PRESSIONE_MS = 550;

/* stato condiviso (uno per finestra): chi ascolta l'evento `lio:stato` non deve conoscere la UI */
export function creaStato(W) {
  const ascoltatori = new Set();
  let corrente = null, vistaUltima = null;
  const emetti = (v) => {
    vistaUltima = v;
    const dett = v ? { id: v.id, tipo: v.tipo, stato: v.stato, l1: v.l1, l2: v.l2, l3: v.l3, progresso: v.progresso, azioni: v.azioni.map((a) => a.id), ts: Date.now() }
      : { id: null, tipo: null, stato: null, l1: "", l2: "", l3: [], progresso: 0, azioni: [], ts: Date.now() };
    for (const f of Array.from(ascoltatori)) { try { f(v, dett); } catch (e) { /* un ascoltatore rotto non ferma gli altri */ } }
    try { if (W && W.dispatchEvent && typeof W.CustomEvent === "function") W.dispatchEvent(new W.CustomEvent(EV, { detail: dett })); } catch (e) { /* ok */ }
  };
  const lim = C.creaLimitatore(emetti, { ora: () => Date.now() });
  let statoPrec = null, idPrec = null;
  return {
    /* set(job): job grezzo di agente_lavori (o con stato_lavoro) oppure null per «nessun lavoro». Ritorna i livelli calcolati. */
    set(job) {
      corrente = job || null;
      const v = job ? C.livelli(job) : null;
      if (v) { v.id = job.id || ""; v.tipo = job.tipo || ""; }
      const urgente = !v || v.stato !== statoPrec || (v.id || "") !== idPrec || v.stato === "attesa";
      statoPrec = v ? v.stato : null; idPrec = v ? v.id : null;
      lim.invia(v, urgente);
      return v;
    },
    get: () => vistaUltima, lavoro: () => corrente,
    ascolta(f) { ascoltatori.add(f); return () => ascoltatori.delete(f); },
    vuoto() { return this.set(null); },
    EVENTO: EV,
  };
}

/* installa(p, W): chiamato da lio_extra_integra.js; espone window.LioStato (una volta sola) */
export function installa(p, W) {
  if (!W || W.LioStato) return;
  W.LioStato = creaStato(W);
}

const prova = (f) => { try { return f(); } catch (e) { return undefined; } };

/* montaChat(p, h, o): disegna la riga/card dentro la chat. o: { chat, log, doc, azione(id, job), stato } — ritorna { aggiorna(job), ferma() } */
export function montaChat(p, h, o) {
  const doc = o.doc || document;
  const W = doc.defaultView || window;
  const S = o.stato || W.LioStato || (W.LioStato = creaStato(W));
  const capo = h("button", { class: "ls-capo", type: "button", "aria-expanded": "false" }, h("span", { class: "ls-pt", "aria-hidden": "true" }), h("span", { class: "ls-l1" }), h("span", { class: "ls-sh", "aria-hidden": "true", text: "▾" }));
  const barra = h("div", { class: "ls-barra", "aria-hidden": "true" }, h("i"));
  const l2 = h("p", { class: "ls-l2" });
  const l3 = h("ul", { class: "ls-l3", "aria-label": "Passi eseguiti" });
  const az = h("div", { class: "ls-azioni" });
  const sugg = h("p", { class: "ls-suggerimento", text: "Tieni premuto per mettere in pausa o annullare." });
  const corpo = h("div", { class: "ls-corpo", hidden: "" }, l2, l3, az, sugg);
  const live = h("div", { class: "ls-live", role: "status", "aria-live": "polite" });
  const riga = h("div", { class: "ls-riga", hidden: "" }, capo, barra, corpo, live);
  capo.setAttribute("aria-controls", "ls-corpo-" + Math.floor(Math.random() * 1e6)); corpo.id = capo.getAttribute("aria-controls");
  const ref = o.log || o.chat.firstChild;
  o.chat.insertBefore(riga, ref && ref.parentNode === o.chat ? ref : o.chat.firstChild);

  let aperta = false, scelta = false, chiusoId = "", ultimoTesto = "";
  const apri = (si, manuale) => { aperta = si; if (manuale) scelta = true; capo.setAttribute("aria-expanded", si ? "true" : "false"); if (si) corpo.removeAttribute("hidden"); else corpo.setAttribute("hidden", ""); };
  const svuota = (n) => { while (n.firstChild) n.removeChild(n.firstChild); };

  const disegna = (v) => {
    if (!v || chiusoId === v.id + ":" + v.stato) { riga.setAttribute("hidden", ""); o.chat.classList.remove("ls-on"); ultimoTesto = ""; scelta = false; return; }
    o.chat.classList.add("ls-on");
    riga.removeAttribute("hidden");
    riga.setAttribute("data-stato", v.stato);
    capo.querySelector(".ls-l1").textContent = v.l1;
    capo.setAttribute("aria-label", v.l1 + ". " + (aperta ? "Nascondi" : "Mostra") + " i dettagli");
    barra.hidden = !(v.stato === "lavoro" && v.progresso > 0);
    barra.firstChild.style.width = v.progresso + "%";
    l2.textContent = v.l2;
    svuota(l3);
    for (const x of v.l3) l3.appendChild(h("li", { class: x.s, text: x.t }));
    l3.hidden = !v.l3.length;
    svuota(az);
    const lista = v.azioni.slice();
    if (v.stato === "finito" || v.stato === "errore") lista.push({ id: "chiudi", testo: "Ok" });
    lista.forEach((a, i) => {
      const b = h("button", { type: "button", class: i === 0 && v.stato === "attesa" ? "primo" : "", text: a.testo });
      b.addEventListener("click", () => {
        if (a.id === "chiudi") { chiusoId = v.id + ":" + v.stato; disegna(null); return; }
        prova(() => o.azione && o.azione(a.id, S.lavoro()));
      });
      az.appendChild(b);
    });
    sugg.hidden = !v.azioni.some((a) => a.id === "annulla" || a.id === "pausa") || v.stato === "attesa";
    /* in attesa di te: si apre da solo (i pulsanti d'azione devono essere subito visibili), poi segue la tua scelta */
    if (v.stato === "attesa" && !scelta) apri(true);
    else if (v.stato !== "attesa" && !scelta && aperta) apri(false);
    /* aria-live educato: annuncia solo cambi di stato o frasi nuove, mai ogni tick */
    if (v.l2 !== ultimoTesto) { ultimoTesto = v.l2; live.textContent = v.l1 + ". " + v.l2; }
  };

  capo.addEventListener("click", () => { if (premuto) { premuto = false; return; } apri(!aperta, true); const v = S.get(); if (v) capo.setAttribute("aria-label", v.l1 + ". " + (aperta ? "Nascondi" : "Mostra") + " i dettagli"); });
  /* tieni premuto: apre i dettagli con le azioni (pausa/annulla); da tastiera le stesse azioni stanno nei dettagli */
  let tmr = null, premuto = false;
  const inizia = () => { premuto = false; clearTimeout(tmr); tmr = setTimeout(() => { premuto = true; apri(true, true); prova(() => azioni_focus()); }, PRESSIONE_MS); };
  const fine = () => clearTimeout(tmr);
  const azioni_focus = () => { const b = az.querySelector("button"); if (b && b.focus) b.focus(); };
  capo.addEventListener("pointerdown", inizia); capo.addEventListener("pointerup", fine); capo.addEventListener("pointerleave", fine); capo.addEventListener("pointercancel", fine);
  capo.addEventListener("contextmenu", (e) => e.preventDefault());

  const off = S.ascolta((v) => disegna(v));
  if (S.get()) disegna(S.get());
  return { aggiorna: (job) => S.set(job), ferma() { clearTimeout(tmr); off(); if (riga.parentNode) riga.parentNode.removeChild(riga); o.chat.classList.remove("ls-on"); } };
}
