/* Collega i moduli extra al pannello. Ogni pezzo e' isolato: se uno fallisce, il resto di Lio funziona lo stesso. */
const sfx = new URL(import.meta.url).search;
const carica = (n) => import("./" + n + sfx).catch(() => null);
const [AGG, CODA, GESTI, AZ, DIN] = await Promise.all([carica("lio_extra_aggiorna.js"), carica("lio_extra_coda.js"), carica("lio_extra_gesti.js"), carica("lio_extra_azioni.js"), carica("lio_extra_dinamiche.js")]);
/* versione con cui e' stato caricato il codice (?v=<12 esadecimali> messo da lio_main.js): serve a segnalare il nuovo quando il codice arriva dalla cache. */
const versioneCaricata = () => { const m = /[?&]v=([0-9a-f]{12})(?![0-9a-f])/.exec(sfx); return m ? m[1] : null; };
const prova = (f) => { try { return f(); } catch (e) { return undefined; } };

export const CSS_INTEGRA = (AZ ? AZ.CSS_EXTRA : "") + `
.banner-aggiorna{position:absolute;left:14px;right:14px;top:calc(env(safe-area-inset-top,0px) + 8px);z-index:9;display:flex;align-items:center;gap:10px;background:var(--accent);color:var(--on-accent,#fff);border-radius:16px;padding:10px 14px;box-shadow:0 6px 20px rgba(0,0,0,.35)}
.banner-aggiorna .t{flex:1;font-weight:650}.banner-aggiorna button{border:none;border-radius:12px;min-height:36px;padding:0 12px;font-weight:700;background:rgba(255,255,255,.22);color:inherit}
.dim-testo{display:flex;flex-direction:column;gap:10px}.dim-testo .lbl{display:none}
.dim-testo [role=group]{display:flex;flex-wrap:wrap;gap:8px}
.chip{border:none;border-radius:20px;min-height:40px;padding:0 14px;background:var(--chip);color:var(--chip-fg);font-weight:600;font-size:calc(14px * var(--ts,1))}
.chip[aria-pressed="true"]{background:var(--accent);color:var(--on-accent,#fff)}
.list label.row input[type=checkbox]{width:24px;height:24px;flex:none;accent-color:var(--accent)}
.list select{background:var(--field);color:var(--text);border:none;border-radius:12px;padding:10px}
.coda-badge{position:absolute;right:14px;top:calc(env(safe-area-inset-top,0px) + 8px);z-index:8}
`;

/* Casa (modulo pesante, solo quando si apre la schermata): carica a richiesta, inserisce il suo CSS una volta sola e disegna.
   Ritorna una promessa: true se disegnata, false se il modulo non c'e'. `p` (facoltativo) e' il pannello, per il CSS nello shadow root. */
let _casaP = null;
export function apriCasa(h, contenitore, call, opz, p) {
  if (!_casaP) _casaP = carica("lio_extra_casa.js");
  return _casaP.then((CASA) => {
    if (!CASA) return false;
    if (p && p.shadowRoot && !p._cssCasa) { p._cssCasa = true; const st = document.createElement("style"); st.textContent = CASA.CSS_CASA; p.shadowRoot.appendChild(st); }
    while (contenitore.firstChild) contenitore.removeChild(contenitore.firstChild);
    CASA.disegnaCasa(h, contenitore, call, opz);
    return true;
  });
}

/* all'avvio del pannello (dopo il disegno delle schede) */
export function integra(p, W) {
  if (!W.location) return;   // senza browser vero (test) non parte nulla
  if (DIN) prova(() => DIN.installa(p, W));
  /* Rifiniture stile iOS: ogni modulo porta il suo CSS (in un <style> dedicato) e, se serve, un installa(). */
  const carica = (n) => import("./" + n + sfx).then((m) => {
    if (m.CSS) { const st = document.createElement("style"); st.textContent = m.CSS; p.shadowRoot.appendChild(st); }
    if (m.installa) prova(() => m.installa(p, W));
  }).catch(() => {});
  /* il layout condiviso va per ultimo: si carica quando gli altri hanno messo il loro stile */
  Promise.all(["lio_extra_hig_soldi_oggi.js", "lio_extra_hig_impostazioni.js", "lio_extra_hig_titoli.js", "lio_extra_stato.js", "lio_extra_controllore.js", "lio_extra_richiami.js", "lio_extra_connettori.js", "lio_extra_emoji.js"].map(carica)).then(() => carica("lio_extra_layout.js"))
    /* grafica "Muse": va dopo il layout; stile inserito una volta sola (il pannello lo riusa), se manca o fallisce Lio funziona lo stesso */
    .then(() => import("./lio_extra_muse.js" + sfx)).then((m) => { if (m && m.CSS && !p._cssMuse) { p._cssMuse = true; const st = document.createElement("style"); st.textContent = m.CSS; p.shadowRoot.appendChild(st); } }).catch(() => {});
  if (AGG) prova(() => {
    AGG.applicaDimensioneTesto(p, AGG.leggiDimensioneTesto(W.localStorage), () => p._scalaTesto());
    p._agg = AGG.creaAggiornatore({ doc: document, host: p.shadowRoot, url: new URL("versione.json", import.meta.url).href, versioneCorrente: versioneCaricata(),
      inSospeso: () => !!(p._coda && p._coda.inAttesa()), online: () => W.navigator.onLine !== false });
    p._agg.avvia();
  });
  if (CODA) prova(() => {
    p._coda = CODA.creaCoda({ storage: W.localStorage, call: (c, a) => p.call(c, a) });
    CODA.collegaRete(W, p._coda);
    p._app.appendChild(CODA.creaBadge(document, p._coda));
  });
  if (GESTI) prova(() => {
    installaGesti(p, W);
  });
}
function installaGesti(p, W) {
  GESTI.installaBarra(p._tabbar, { voci: () => (p._idBarra ? p._idBarra() : ["chat", "feed", "idee", "obiettivi", "libreria"]), nav: W.navigator,
    attivo: () => GESTI.leggiGesti(W.localStorage).scorrevole,
    anteprima: (id) => { p._prevTab = p._prevTab || p._tab; p._showSettings = false; p._detailId = null; if (id === "posta") p._postaElenco = false; p._go(id); },
    conferma: () => { p._prevTab = null; },
    annulla: () => { const t = p._prevTab; p._prevTab = null; if (t) p._go(t); } });
  GESTI.installaSwipe(p._content, { tab: () => p._tab, prefs: () => GESTI.leggiGesti(W.localStorage), nav: W.navigator,
    azione: (az, r, id) => { if (!id) return;
      if (az === "archivia") { const k = r && r.getAttribute ? r.getAttribute("data-mkey") : null; if (k) p._archivia(document.createElement("button"), [k], () => p._go(p._tab)); return; }
      if (az === "chiudi" && p._conferma && p._coda) {
        p._conferma({ titolo: "Chiudere la pratica?", conferma: "Chiudi", testo: "La segno come risolta. La mail non si sposta." }).then((si) => {
          if (si) p._coda.esegui("chiudi", { id: isNaN(Number(id)) ? id : Number(id), conferma: true }).then(() => p._go(p._tab), () => {});
        });
        return;
      }
      if (az === "dopo") p._rimanda((p._tab === "posta" ? "m:" : "p:") + id, () => p._go(p._tab));
      else if (p._coda) p._coda.esegui(az, { id: isNaN(Number(id)) ? id : Number(id) }).then(() => p._go(p._tab), () => {}); } });
}

/* Cloud (modulo facoltativo scritto a parte): null se il file non c'e'. */
export function caricaCloud() { return carica("lio_extra_cloud.js"); }
export function caricaSmb() { return carica("lio_extra_smb.js"); }
export function caricaPagine() { return carica("lio_extra_pagine.js"); }
export function caricaMcp() { return carica("lio_extra_mcp.js"); }
export function caricaAgente() { return carica("lio_extra_agente.js"); }
export function caricaControllore() { return carica("lio_extra_controllore.js"); }
export function caricaIdee() { return carica("lio_extra_idee.js"); }
export function caricaPersonalita() { return carica("lio_extra_personalita.js"); }
export function caricaSalute() { return carica("lio_extra_salute.js"); }
export function caricaFeed() { return carica("lio_extra_feed.js"); }
export function caricaMemoria() { return carica("lio_extra_memoria.js"); }
export function caricaThread() { return carica("lio_extra_thread.js"); }
export function caricaMuse() { return carica("lio_extra_muse.js"); }
export function caricaChat() { return carica("lio_extra_chat.js"); }
export function caricaVoce() { return carica("lio_extra_voce.js"); }
export function caricaChiamata() { return carica("lio_extra_chiamata.js"); }
export function caricaAvatar() { return carica("lio_extra_avatar.js"); }   // window.LioAvatar (docs/avatar.md)
export function caricaObiettivi() { return carica("lio_extra_obiettivi.js"); }
export function caricaRegole() { return carica("lio_extra_regole.js"); }
export function caricaAutomazioni() { return carica("lio_extra_automazioni.js"); }
export function caricaPersone() { return carica("lio_extra_persone.js"); }

/* righe in Impostazioni */
export function impostazioniExtra(p, W, b, h) {
  if (AGG) prova(() => b.appendChild(h("div", { class: "card" }, h("div", { class: "lbl", text: "Testo" }), AGG.creaSelettoreDimensioneTesto(document, { host: p, autoFn: () => p._scalaTesto() }))));
  if (GESTI) prova(() => b.appendChild(GESTI.sezioneGesti(h, W.localStorage)));
  if (DIN) prova(() => b.appendChild(DIN.sezioneVibrazione(h)));
  prova(() => import("./lio_extra_push.js" + sfx).then((m) => m.montaPush(b, (c, a) => p.call(c, a))).catch(() => {}));
  /* Iniziativa e routine (interruttore spento di default) */
  prova(() => import("./lio_extra_programmati.js" + sfx).then((m) => { const box = h("div", { class: "card" }, h("div", { class: "lbl", text: "Iniziativa e routine" })); b.appendChild(box); if (m.CSS && !p._cssProg) { p._cssProg = true; const st = document.createElement("style"); st.textContent = m.CSS; p.shadowRoot.appendChild(st); } m.monta(p, h, box); }).catch(() => {}));
  /* Personalità di Lio (nome, tono, proattività) */
  prova(() => import("./lio_extra_personalita.js" + sfx).then((m) => { const box = h("div", { class: "card" }, h("div", { class: "lbl", text: "Personalità di Lio" })); b.appendChild(box); if (m.CSS && !p._cssPers) { p._cssPers = true; const st = document.createElement("style"); st.textContent = m.CSS; p.shadowRoot.appendChild(st); } m.monta(p, h, box); }).catch(() => {}));
}
