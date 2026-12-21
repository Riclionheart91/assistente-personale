/* Lio - gesti (modulo ES, nessuna dipendenza). Spenti di base, per dispositivo (localStorage).
   (a) barra tab scorrevole con anteprima; (b) swipe a sinistra sulle righe Posta/Soldi. */

export const CHIAVE_GESTI = "lio_gesti_v1";
export const AZIONI = {
  posta: [["nessuna", "Nessuna"], ["archivia", "Archivia"], ["chiudi", "Chiudi pratica"], ["dopo", "Dopo"]],
  wallet: [["nessuna", "Nessuna"], ["dopo", "Dopo"]],
};
const PRED = { scorrevole: true, swipe: true, posta: "archivia", wallet: "nessuna" };

export function leggiGesti(st) {
  try {
    const o = JSON.parse(st.getItem(CHIAVE_GESTI) || "{}");
    const g = Object.assign({}, PRED, o && typeof o === "object" ? o : {});
    if (g.posta === "non_attinente") g.posta = "nessuna";   // "Non attinente" non si fa piu' da gesto
    return g;
  }
  catch (e) { return Object.assign({}, PRED); }
}
export function scriviGesti(st, patch) {
  const nuovo = Object.assign(leggiGesti(st), patch);
  try { st.setItem(CHIAVE_GESTI, JSON.stringify(nuovo)); } catch (e) { /* ignora */ }
  return nuovo;
}
const vibra = (nav, ms) => { try { if (nav && typeof nav.vibrate === "function") nav.vibrate(ms); } catch (e) { /* non supportato */ } };

/* (a) Barra scorrevole. opz: { voci:["oggi","posta","wallet"], anteprima(id), conferma(id), annulla(), attivo()->bool, nav }
   Il dito sotto la voce X => anteprima(X) subito; rilascio dentro la barra => conferma(X); fuori/annullato => annulla().
   Un tocco semplice (senza trascinare) non e' toccato: resta il click normale del bottone. */
export function installaBarra(barra, opz) {
  const SOGLIA = 8;
  let giu = null, trascina = false, corrente = null, blocca = false;
  const voceDa = (x) => {
    const voci = typeof opz.voci === "function" ? opz.voci() : opz.voci;   // la barra puo' cambiare (ordine scelto nel menu)
    const r = barra.getBoundingClientRect(), n = voci.length;
    const i = Math.max(0, Math.min(n - 1, Math.floor(((x - r.left) / Math.max(1, r.width)) * n)));
    return voci[i];
  };
  barra.addEventListener("pointerdown", (e) => {
    if (opz.attivo && !opz.attivo()) return;
    giu = { id: e.pointerId, x: e.clientX }; trascina = false; corrente = null;
  });
  barra.addEventListener("pointermove", (e) => {
    if (!giu || e.pointerId !== giu.id) return;
    if (!trascina) {
      if (Math.abs(e.clientX - giu.x) < SOGLIA) return;
      trascina = true;
      try { barra.setPointerCapture(e.pointerId); } catch (x) { /* ignora */ }
    }
    const v = voceDa(e.clientX);
    if (v !== corrente) { corrente = v; vibra(opz.nav, 8); opz.anteprima(v); }
    if (e.cancelable) e.preventDefault();
  });
  const fine = (e, annullato) => {
    if (!giu || e.pointerId !== giu.id) return;
    const era = trascina; giu = null; trascina = false;
    if (!era) return;
    blocca = true; setTimeout(() => { blocca = false; }, 0);
    const dentro = (() => { const r = barra.getBoundingClientRect(); return e.clientY === undefined || (e.clientY >= r.top - 40 && e.clientY <= r.bottom + 40); })();
    if (annullato || !dentro) { opz.annulla(); }
    else { vibra(opz.nav, 14); opz.conferma(corrente); }
    corrente = null;
  };
  barra.addEventListener("pointerup", (e) => fine(e, false));
  barra.addEventListener("pointercancel", (e) => fine(e, true));
  barra.addEventListener("click", (e) => { if (blocca) { e.stopPropagation(); e.preventDefault(); } }, true);
}

/* (b) Swipe a sinistra sulle righe. opz: { tab()->"oggi"|"posta"|"wallet", prefs()->leggiGesti, azione(tipo, riga, id), nav }
   Agisce solo se il gesto e' acceso e per la scheda corrente e' scelta un'azione diversa da "nessuna". */
export function installaSwipe(contenitore, opz) {
  const SOGLIA = 80;
  let g = null, blocca = false;
  const riga = (t) => (t && t.closest ? t.closest(".row") : null);
  contenitore.addEventListener("pointerdown", (e) => {
    const p = opz.prefs();
    const tab = opz.tab();
    if (!p.swipe || (tab !== "posta" && tab !== "wallet")) { g = null; return; }
    const az = p[tab];
    const r = riga(e.target);
    g = r && az && az !== "nessuna" ? { id: e.pointerId, x: e.clientX, y: e.clientY, r, az, fatto: false } : null;
  });
  contenitore.addEventListener("pointermove", (e) => {
    if (!g || e.pointerId !== g.id) return;
    const dx = e.clientX - g.x, dy = e.clientY - g.y;
    if (Math.abs(dy) > Math.abs(dx) && Math.abs(dy) > 12) { if (g.r.style) g.r.style.transform = ""; g = null; return; } // scorrimento verticale: azzera lo spostamento già applicato
    if (Math.abs(dx) < 12 || Math.abs(dy) > Math.abs(dx)) return; // finché il gesto non è chiaramente orizzontale la riga non si muove
    if (dx < 0 && g.r.style) g.r.style.transform = "translateX(" + Math.max(dx, -120) + "px)";
    g.fatto = dx <= -SOGLIA;
  });
  const fine = (e, annullato) => {
    if (!g || e.pointerId !== g.id) return;
    const s = g; g = null;
    if (s.r.style) s.r.style.transform = "";
    if (!s.fatto || annullato) return;
    blocca = true; setTimeout(() => { blocca = false; }, 0);
    vibra(opz.nav, 15);
    const id = s.r.getAttribute ? s.r.getAttribute("data-id") : null;
    opz.azione(s.az, s.r, id);
  };
  contenitore.addEventListener("pointerup", (e) => fine(e, false));
  contenitore.addEventListener("pointercancel", (e) => fine(e, true));
  contenitore.addEventListener("click", (e) => { if (blocca) { e.stopPropagation(); e.preventDefault(); } }, true);
}

/* Sezione "Gesti" per Impostazioni. h = helper h(tag, attrs, ...figli) di panel_main; ridisegna: () => void opzionale. */
export function sezioneGesti(h, st) {
  const p = leggiGesti(st);
  const casella = (testo, chiave) => h("label", { class: "row" }, h("input", { type: "checkbox", checked: !!p[chiave], onchange: (e) => scriviGesti(st, { [chiave]: !!e.target.checked }) }), h("span", { text: testo }));
  const scelta = (testo, tab) => h("label", { class: "row" }, h("span", { text: testo }),
    h("select", { onchange: (e) => scriviGesti(st, { [tab]: e.target.value }) },
      AZIONI[tab].map(([v, n]) => h("option", { value: v, selected: p[tab] === v ? "" : null, text: n }))));
  return h("div", { class: "list" },
    casella("Barra scorrevole: trascina il dito tra le voci della barra in basso", "scorrevole"),
    casella("Swipe a sinistra sulle righe", "swipe"),
    scelta("Swipe in Posta", "posta"), scelta("Swipe in Soldi", "wallet"));
}
