/* Chat di Lio: stato del lavoro in corso (pillola), carte da scegliere con la spunta, Invia che diventa Ferma, chiamata a voce, e proposta di
   confrontare i prezzi quando scrivi che vuoi comprare qualcosa. Stile Lio (verde acqua su scuro), nessun elemento copiato da altre app.
   Se questo modulo manca o fallisce, la chat funziona lo stesso. */

const OSV = await import("./lio_extra_osservatori.js" + (new URL(import.meta.url).search || "")).catch(() => null);
const RIC = await import("./lio_extra_richiami.js" + (new URL(import.meta.url).search || "")).catch(() => null);
const SPE = await import("./lio_extra_spesa.js" + (new URL(import.meta.url).search || "")).catch(() => null);
const STA = await import("./lio_extra_stato.js" + (new URL(import.meta.url).search || "")).catch(() => null);
const STC = await import("./lio_extra_stato_core.js" + (new URL(import.meta.url).search || "")).catch(() => null);

export const CSS = `
.ch-pill{display:flex;align-items:center;gap:8px;align-self:center;max-width:calc(100% - 28px);margin:6px 14px 2px;padding:6px 8px 6px 12px;border-radius:20px;background:var(--card);border:1px solid var(--accent);color:var(--text);box-shadow:0 4px 14px rgba(0,0,0,.28);font-size:calc(13px * var(--ts,1));font-weight:600}
.ch-pill[hidden]{display:none}
.ch-pill .t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ch-pill button{border:none;border-radius:14px;min-height:30px;padding:0 10px;background:var(--chip);color:var(--chip-fg);font-weight:700}
.ch-pill .pt{width:8px;height:8px;border-radius:50%;background:var(--accent);animation:chp 1.4s ease-in-out infinite}
@keyframes chp{50%{opacity:.25}}
@media (prefers-reduced-motion: reduce){.ch-pill .pt{animation:none}}
.ch-card{display:flex;align-items:center;gap:12px;width:calc(100% - 28px);margin:6px 14px;padding:10px 12px;border-radius:16px;border:1.5px solid var(--tabsep);background:var(--card);color:var(--text);text-align:left}
.ch-card[aria-pressed="true"]{border-color:var(--accent)}
.ch-card .ck{flex:none;width:24px;height:24px;border-radius:50%;border:2px solid var(--tabsep);display:flex;align-items:center;justify-content:center;font-size:14px;line-height:1;color:transparent}
.ch-card[aria-pressed="true"] .ck{background:var(--accent);border-color:var(--accent);color:var(--on-accent,#fff)}
.ch-card .m{flex:1;min-width:0}.ch-card .tt{display:block;font-weight:650}.ch-card .ss{display:block;font-size:calc(12px * var(--ts,1));color:var(--sub)}
.pillfield .send.stop{background:var(--accent);color:var(--on-accent,#fff)}
.pillfield .send.stop::before{content:"";width:10px;height:10px;border-radius:2px;background:currentColor;display:block}
.pillfield .send.stop svg{display:none}
.sheet.chatsheet .bubbles .chips .pill{display:inline-flex;align-items:center;gap:8px}
.sheet.chatsheet .bubbles .chips .pill::before{content:"";width:16px;height:16px;border-radius:50%;border:2px solid var(--tabsep);flex:none}
`+(SPE ? SPE.CSS : "")+(STA ? STA.CSS : "");

export const ICONE = { ricerca: "🔎", analisi: "📊", compito: "🧩", acquisto: "🛒" };
export const ETICHETTE = { ricerca: "Sto cercando", analisi: "Sto analizzando", compito: "Sto lavorando al compito", acquisto: "Confronto i prezzi" };
const ATTIVI = ["in_corso", "in_coda", "serve_te"];

/* il lavoro da mostrare: prima quello in corso, poi quello che aspetta il tuo ok, poi in coda */
const prova = (f) => { try { return f(); } catch (e) { return undefined; } };
const sceglilavoro = (l) => (STC ? STC.sceglilavoro(l) : null);

export function lavoroAttivo(lavori) {
  const l = (lavori || []).filter((x) => ATTIVI.includes(x.stato));
  return l.find((x) => x.stato === "in_corso") || l.find((x) => x.stato === "serve_te") || l[0] || null;
}

export function testoPill(j) {
  if (!j) return "";
  const ic = ICONE[j.tipo] || "✨";
  if (j.stato === "serve_te") return ic + " Aspetto il tuo ok per continuare";
  if (j.stato === "in_coda") return ic + " In coda: " + (j.titolo || "").slice(0, 40);
  const passo = String(j.passo_corrente || "").trim();
  return ic + " " + (passo || ETICHETTE[j.tipo] || "Ci sto lavorando").slice(0, 60) + (j.progresso ? " · " + j.progresso + "%" : "");
}

/* «Ferma» solo se c'e' un lavoro attivo e non stai scrivendo (altrimenti il pulsante manda il messaggio) */
export function modoInvio(attivo, vuoto) { return attivo && vuoto ? "stop" : "invia"; }

/* Frasi che dicono «voglio comprare qualcosa»: ritorna il prodotto o null. Mai se nel testo c'e' un numero lungo (carta, IBAN). */
/* «seguiamo la ristrutturazione del bagno»: true se e' la richiesta di seguire un obiettivo (anteprima e creazione le fa Lio, con conferma) */
export function rilevaObiettivo(testo) {
  const t = String(testo || "").trim();
  if (t.length < 8 || t.length > 160 || /\d[\d\s-]{11,}\d/.test(t)) return false;
  return /^\s*(?:lio[,:]?\s*)?(?:(?:ok|senti)[,:]?\s*)?(?:seguiamo|seguire|seguimi|tieni traccia di|tieni d.occhio|nuovo obiettivo[:\s]|obiettivo[:\s])\s*\S+/i.test(t);
}

export function rilevaAcquisto(testo) {
  const t = String(testo || "").trim();
  if (t.length < 8 || t.length > 160 || /\d[\d\s-]{11,}\d/.test(t)) return null;
  const regole = [
    /\b(?:vorrei|voglio|devo|dovrei|sto pensando di|mi conviene|conviene)\s+(?:comprar\w*|acquistar\w*|prender\w*)\s+(.{3,80})/i,
    /\b(?:mi serve|ho bisogno di|cerco|sto cercando)\s+((?:un|una|uno|dei|delle|degli|il|la)\s+.{3,70})/i,
    /\b(?:miglior\w*\s+prezzo|quanto costa|dove compro|dove acquisto|confronta\w*\s+(?:i\s+)?prezzi)\s*(?:di|del|dei|della|delle|per)?\s*(.{3,80})/i,
  ];
  for (const r of regole) {
    const m = r.exec(t);
    if (m) {
      const p = m[1].replace(/[?!.,;:]+$/g, "").replace(/\s+/g, " ").trim();
      if (p.length >= 3 && !/^(?:cosa|come|quando|perch)/i.test(p)) return p.slice(0, 80);
    }
  }
  return null;
}

function svgTelefono(doc) {
  const ns = "http://www.w3.org/2000/svg";
  const s = doc.createElementNS(ns, "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("width", "20"); s.setAttribute("height", "20"); s.setAttribute("fill", "none");
  s.setAttribute("stroke", "currentColor"); s.setAttribute("stroke-width", "2"); s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round");
  const pa = doc.createElementNS(ns, "path");
  pa.setAttribute("d", "M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z");
  s.appendChild(pa);
  return s;
}

/* o: { foglio, campo, invia, mic, chiudi, apriAssistente, doc, intervallo } — tutti elementi gia' creati dal pannello. Ritorna { ferma() }. */
export function installa(p, h, o) {
  const doc = o.doc || document;
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const chat = o.foglio.querySelector(".chat");
  if (!chat) return { ferma() {} };
  let vivo = true, attivo = null, orig = null, proposto = "", tPausa = null, spesaInCorso = false;

  /* pillola di stato */
  const testo = h("span", { class: "t" });
  const ferma = h("button", { "aria-label": "Ferma il lavoro in corso" }, "Ferma");
  const pill = h("div", { class: "ch-pill", role: "status", "aria-live": "polite", hidden: "" }, h("span", { class: "pt", "aria-hidden": "true" }), testo, ferma);
  testo.addEventListener("click", () => { if (o.apriAssistente) o.apriAssistente(); });
  const log = chat.querySelector(".log");
  chat.insertBefore(pill, log || chat.firstChild);

  const annulla = async () => {
    if (!attivo) return;
    try { await p.call(attivo.tipo + "_annulla", { id: attivo.id }); dire("Lavoro fermato."); } catch (e) { dire(e.message || "Non riesco a fermarlo."); }
    await giro();
  };
  ferma.addEventListener("click", annulla);

  /* stato a livelli (lio_extra_stato.js): la card al posto della pillola; se manca resta la pillola */
  const scheda = STA && STC ? prova(() => STA.montaChat(p, h, { chat, log, doc, azione: async (id, j) => {
    try {
      if (!j) return;
      if (id === "apri") { if (j.tipo === "spesa") { while (slot.firstChild) slot.removeChild(slot.firstChild); SPE.montaSpesa(p, h, slot, { dire }); } else if (o.apriAssistente) o.apriAssistente(); return; }
      if (id === "annulla") { if (j.tipo === "spesa") { await p.call("acquisti_spesa_chiudi", { conferma: true }); } else await annulla(); }
      else if (id === "pausa") await p.call("compito_pausa", { id: j.id });
      else if (id === "riprendi") await p.call("compito_riprendi", { id: j.id });
      await giro();
    } catch (e) { dire((e && e.message) || "Non riesco a farlo adesso."); }
  } })) : null;

  /* Invia -> Ferma */
  const aggiornaInvio = () => {
    const stop = modoInvio(!!attivo, !String(o.campo.value || "").trim()) === "stop";
    o.invia.classList.toggle("stop", stop);
    /* tocca solo cio' che cambia: ogni setAttribute (anche uguale) sveglia l'osservatore qui sotto e si andrebbe in giro all'infinito */
    if (stop) { if (o.invia.disabled) o.invia.disabled = false; if (o.invia.getAttribute("aria-label") !== "Ferma il lavoro in corso") o.invia.setAttribute("aria-label", "Ferma il lavoro in corso"); }
  };
  o.invia.addEventListener("click", (ev) => {
    if (!o.invia.classList.contains("stop")) return;
    ev.stopImmediatePropagation(); ev.preventDefault();
    annulla();
  }, true);
  o.campo.addEventListener("input", () => { aggiornaInvio(); proponi(); });
  let guardia = false;
  const oss = typeof MutationObserver === "function" ? new MutationObserver(() => { if (guardia) return; guardia = true; try { aggiornaInvio(); } finally { guardia = false; } }) : null;
  if (oss) oss.observe(o.invia, { attributes: true, attributeFilter: ["disabled", "aria-label"] });

  /* chiamata a voce: usa la conversazione che c'e' gia' (microfono) */
  const intest = o.foglio.querySelector(".ch-h > div");
  if (intest && o.mic) {
    const tel = h("button", { class: "icon-btn", "aria-label": "Parla con Lio a voce" });
    tel.appendChild(svgTelefono(doc));
    tel.addEventListener("click", () => (o.apriVoce ? o.apriVoce() : o.mic.click()));
    intest.appendChild(tel);
  }

  /* chiamata a voce continua: pulsante vicino al campo messaggio (riconoscimento del browser, a turni) */
  const compositore = o.foglio.querySelector(".composer");
  if (compositore && o.apriChiamata) {
    const chi = h("button", { class: "icon-btn", "aria-label": "Chiamata a voce continua con Lio" });
    chi.appendChild(svgTelefono(doc));
    chi.addEventListener("click", () => o.apriChiamata());
    compositore.insertBefore(chi, o.mic && o.mic.parentNode === compositore ? o.mic.nextSibling : compositore.firstChild);
  }

  /* carta «Confronta i prezzi di ...» quando scrivi che vuoi comprare qualcosa: parte solo se la tocchi */
  const slot = h("div", { class: "ch-slot" });
  chat.insertBefore(slot, o.foglio.querySelector(".sugg") || null);
  function proponi() {
    clearTimeout(tPausa);
    tPausa = setTimeout(() => {
      const frase = String(o.campo.value || "").trim();
      const prodotto = rilevaAcquisto(o.campo.value);
      while (slot.firstChild) slot.removeChild(slot.firstChild);
      if (SPE && SPE.rilevaSpesa(frase)) { schedaSpesa(); return; }
      if (SPE && spesaInCorso && SPE.rilevaCorrezione(frase)) { schedaCorrezione(frase); return; }
      if (!prodotto && RIC && RIC.proponiRichiamo(p, h, slot, o.campo.value, dire)) return;   // «avvisami se il prezzo... / dimmi quando arriva il pacco»
      if (!prodotto && OSV) { OSV.proponiOsserva(p, h, slot, o.campo.value, dire); return; }   // «avvisami quando...»: anteprima e conferma
      if (rilevaObiettivo(frase)) { schedaObiettivo(frase); return; }
      if (!prodotto || prodotto === proposto) return;
      const ck = h("span", { class: "ck", "aria-hidden": "true", text: "✓" });
      const c = h("button", { class: "ch-card", "aria-pressed": "false", "aria-label": "Confronta i prezzi di " + prodotto }, ck,
        h("span", { class: "m" }, h("span", { class: "tt", text: "🛒 Confronta i prezzi di «" + prodotto + "»" }),
          h("span", { class: "ss", text: "Cerco sul web e confronto i venditori. Il pagamento lo fai tu." })));
      c.addEventListener("click", async () => {
        if (c.getAttribute("aria-pressed") === "true") return;
        c.setAttribute("aria-pressed", "true");
        try {
          await p.call("acquisto_avvia", { prodotto });
          proposto = prodotto;
          dire("Cerco e confronto. Ti avviso quando ho finito.");
          await giro();
          setTimeout(() => { while (slot.firstChild) slot.removeChild(slot.firstChild); }, 1500);
        } catch (e) { c.setAttribute("aria-pressed", "false"); dire(e.message || "Non riesco ad avviare."); }
      });
      slot.appendChild(c);
    }, 450);
  }

  /* carta «Spesa da inventario»: parte solo se la tocchi; poi lista a spunte, opzioni e carrello (Lio non paga mai) */
  function schedaSpesa() {
    const c = h("button", { class: "ch-card", "aria-pressed": "false", "aria-label": "Spesa assistita da inventario" },
      h("span", { class: "ck", "aria-hidden": "true", text: "✓" }),
      h("span", { class: "m" }, h("span", { class: "tt", text: "🛒 Spesa da Esselunga" }), h("span", { class: "ss", text: "Parto dall'inventario. Il pagamento lo fai tu." })));
    c.addEventListener("click", () => {
      if (c.getAttribute("aria-pressed") === "true") return;
      c.setAttribute("aria-pressed", "true");
      while (slot.firstChild) slot.removeChild(slot.firstChild);
      SPE.montaSpesa(p, h, slot, { dire });
    });
    slot.appendChild(c);
  }

  /* carta «Applico: togli X»: la correzione parte solo se la tocchi */
  function schedaCorrezione(frase) {
    const c = h("button", { class: "ch-card", "aria-pressed": "false", "aria-label": "Applica alla spesa: " + frase },
      h("span", { class: "ck", "aria-hidden": "true", text: "✓" }),
      h("span", { class: "m" }, h("span", { class: "tt", text: "🛒 Applico alla spesa" }), h("span", { class: "ss", text: frase.slice(0, 80) })));
    c.addEventListener("click", async () => {
      if (c.getAttribute("aria-pressed") === "true") return;
      c.setAttribute("aria-pressed", "true");
      try {
        const r = await p.call("acquisti_spesa_frase", { frase });
        dire((r && r.messaggio) || (r && r.spesa && r.spesa.carrello ? r.spesa.carrello.testo : "Fatto."));
        o.campo.value = "";
        await giro();
        while (slot.firstChild) slot.removeChild(slot.firstChild);
        if (r && r.spesa) SPE.montaSpesa(p, h, slot, { dire });
      } catch (e) { c.setAttribute("aria-pressed", "false"); dire((e && e.message) || "Non riesco ad applicarlo."); }
    });
    slot.appendChild(c);
  }

  /* carta «Segui questo obiettivo»: anteprima fatta da Lio, creazione solo dopo la tua conferma */
  function schedaObiettivo(frase) {
    const c = h("button", { class: "ch-card", "aria-pressed": "false", "aria-label": "Crea un obiettivo da: " + frase },
      h("span", { class: "ck", "aria-hidden": "true", text: "✓" }),
      h("span", { class: "m" }, h("span", { class: "tt", text: "🎯 Segui questo obiettivo" }), h("span", { class: "ss", text: "Ti mostro l'anteprima: lo creo solo se confermi." })));
    c.addEventListener("click", async () => {
      if (c.getAttribute("aria-pressed") === "true") return;
      c.setAttribute("aria-pressed", "true");
      try {
        const r = ((await p.call("obiettivo_anteprima", { testo: frase })) || {}).anteprima;
        if (!r) { dire("Non ho capito quale obiettivo seguire."); c.setAttribute("aria-pressed", "false"); return; }
        const si = p._conferma ? await p._conferma({ titolo: "Creare l'obiettivo?", conferma: "Crea", testo: r.testo }) : false;
        if (!si) { c.setAttribute("aria-pressed", "false"); return; }
        await p.call("obiettivo_crea", { titolo: r.titolo, modello: r.modello || "", scadenza: r.scadenza || "", conferma: true });
        dire("Obiettivo creato: lo trovi in Oggi › Obiettivi.");
        while (slot.firstChild) slot.removeChild(slot.firstChild);
      } catch (e) { c.setAttribute("aria-pressed", "false"); dire(e.message || "Non riesco a crearlo."); }
    });
    slot.appendChild(c);
  }

  /* stato dei lavori */
  async function giro() {
    if (!vivo) return;
    if (!o.foglio.isConnected) { vivo = false; return; }
    let l = [];
    try { l = ((await p.call("agente_lavori")) || {}).lavori || []; } catch (e) { l = []; }
    attivo = lavoroAttivo(l);
    let spesa = "", sv = null;
    if (!attivo && SPE) { try { sv = await p.call("acquisti_spesa_stato"); spesa = SPE.testoPillSpesa(sv); } catch (e) { spesa = ""; } }
    if (scheda) prova(() => scheda.aggiorna(sceglilavoro(l) || (sv ? STC.daSpesa(sv) : null)));
    spesaInCorso = !!spesa;
    ferma.hidden = !!spesa;
    if (attivo) { testo.textContent = testoPill(attivo); pill.removeAttribute("hidden"); }
    else if (spesa) { testo.textContent = spesa; pill.removeAttribute("hidden"); }
    else { pill.setAttribute("hidden", ""); testo.textContent = ""; }
    aggiornaInvio();
  }
  giro();
  const ogni = o.intervallo === undefined ? 2500 : o.intervallo;
  const t = ogni > 0 ? setInterval(() => { if (!vivo) clearInterval(t); else giro(); }, ogni) : null;
  return { ferma() { vivo = false; if (t) clearInterval(t); clearTimeout(tPausa); if (oss) oss.disconnect(); if (scheda) scheda.ferma(); }, giro, annulla };
}
