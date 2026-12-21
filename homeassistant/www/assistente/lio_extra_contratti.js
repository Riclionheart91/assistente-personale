/* Contratti di Lio: «Analizza contratto» (documento archiviato, file dell'archivio in rete o testo incollato).
   Lio legge in locale e mette in evidenza i punti critici, ordinati per rischio, ognuno con la clausola e la pagina da cui viene.
   Non è un parere legale. Qui non c'è nessun pulsante che firma, disdice, paga o scrive a qualcuno: la disdetta la mandi tu.
   Ogni azione che cambia qualcosa (promemoria, pratica, Libreria) parte dopo una conferma. Tutto è scritto con textContent. */

export const CSS = `
.ct-sec{display:flex;flex-direction:column;gap:8px;margin:0 0 20px}
.ct-card{display:flex;flex-direction:column;gap:8px;padding:var(--sp-4);border-radius:var(--r-card);background:var(--card)}
.ct-pt{display:flex;flex-direction:column;gap:6px;padding:10px 0;border-top:1px solid var(--sep)}
.ct-pt:first-child{border-top:none}
.ct-r{flex:none;font-size:12px;font-weight:700;border-radius:var(--r-pill);padding:2px 8px;background:var(--chip);color:var(--chip-fg)}
.ct-r.alto{background:var(--danger-bg);color:var(--danger-fg)}.ct-r.medio{background:var(--warn-bg);color:var(--warn-fg)}.ct-r.basso{background:var(--ok-bg);color:var(--ok-fg)}
.ct-riga{display:flex;align-items:center;gap:8px}.ct-riga>.m{flex:1;min-width:0;font-weight:650;overflow-wrap:anywhere}
.ct-n{font-size:calc(13px * var(--ts,1));color:var(--sub);overflow-wrap:anywhere}
.ct-cit{font-size:calc(13px * var(--ts,1));border-radius:var(--r-ctl);padding:8px 10px;background:var(--field);overflow-wrap:anywhere;white-space:pre-wrap}
.ct-avv{border-radius:var(--r-ctl);padding:8px 10px;background:var(--warn-bg);color:var(--warn-fg);font-size:calc(13px * var(--ts,1))}
.ct-btns{display:flex;flex-wrap:wrap;gap:8px}.ct-btns .btn{min-height:44px;flex:1 1 130px}
.ct-campo{width:100%;min-height:44px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:8px 12px}
textarea.ct-campo{min-height:110px;resize:vertical}
`;

export const AVVISO = "Lettura automatica per aiutarti a capire il contratto: non è un parere legale. Controlla sempre il testo originale.";
export const ETICHETTE = { alto: "Rischio alto", medio: "Rischio medio", basso: "Rischio basso" };
export const CONF = { alta: "confidenza alta", media: "confidenza media", bassa: "confidenza bassa" };
const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

/* «Art. 4, pagina 2» (la pagina solo se la conosco) */
export function sede(c) {
  if (!c) return "";
  return String(c.clausola || "Paragrafo") + (c.pagina ? ", pagina " + c.pagina : "");
}

/* punti raggruppati per rischio (alto, medio, basso), nell'ordine in cui arrivano */
export function perRischio(punti) {
  const g = { alto: [], medio: [], basso: [] };
  (Array.isArray(punti) ? punti : []).forEach((x) => { if (x && g[x.rischio]) g[x.rischio].push(x); });
  return g;
}

/* argomenti dell'analisi dal modulo: UNA sola fonte (documento > percorso > testo); nessun dato di pagamento */
export function argsAnalisi(v) {
  const a = {};
  if (v.documento) a.documento = Number(v.documento);
  else if (String(v.percorso || "").trim()) a.percorso = String(v.percorso).trim();
  else if (String(v.testo || "").trim()) a.testo = String(v.testo);
  if (v.nome && String(v.nome).trim()) a.nome = String(v.nome).trim().slice(0, 120);
  if (v.ai === true) a.ai = true;
  return a;
}
export const haFonte = (a) => !!(a.documento || a.percorso || a.testo);

export function montaContratti(p, h, box, opz) {
  const dire = (opz && opz.dire) || ((t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } });
  const radice = h("div", { class: "ct-sec" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Contratti" }));
  const f = {};
  const selDoc = h("select", { class: "ct-campo", "aria-label": "Documento già archiviato" }, h("option", { value: "" }, "Scegli un documento archiviato"));
  const percorso = h("input", { class: "ct-campo", type: "text", "aria-label": "Percorso nell'archivio in rete", placeholder: "…oppure un file dell'archivio in rete (percorso)", autocomplete: "off" });
  const testo = h("textarea", { class: "ct-campo", "aria-label": "Testo del contratto", placeholder: "…oppure incolla qui il testo del contratto" });
  const ai = h("input", { type: "checkbox", id: "ct-ai" });
  const etAi = h("label", { for: "ct-ai", class: "ct-n" }, " Aiutami anche con un'AI (solo testo anonimizzato e solo se hai dato il consenso)");
  Object.assign(f, { selDoc, percorso, testo, ai });
  const vai = h("button", { class: "btn" }, "Analizza contratto");
  const esito = h("div", { class: "ct-sec" });
  const passate = h("div", { class: "ct-sec" });
  radice.appendChild(h("div", { class: "ct-card" }, selDoc, percorso, testo, h("div", { class: "ct-riga" }, ai, etAi), vai,
    h("div", { class: "ct-n", text: AVVISO + " Documenti d'identità o sanitari restano sempre solo sul Raspberry." })));
  radice.appendChild(esito); radice.appendChild(passate);
  box.appendChild(radice);

  async function caricaDocumenti() {
    try {
      const r = await p.call("documenti_elenco", { limite: 40 });
      ((r && r.documenti) || []).forEach((d) => selDoc.appendChild(h("option", { value: String(d.id) }, String(d.titolo || d.nome || "Documento " + d.id).slice(0, 70))));
    } catch (e) { /* senza documenti resta il resto */ }
  }
  async function caricaPassate() {
    vuota(passate);
    let a = [];
    try { a = ((await p.call("contratto_elenco")) || {}).analisi || []; } catch (e) { a = []; }
    if (!a.length) return;
    passate.appendChild(h("div", { class: "ct-n", text: "Analisi già fatte" }));
    a.slice(0, 8).forEach((x) => {
      const b = h("button", { class: "btn plain" }, x.nome + " · " + (x.riepilogo || ""));
      b.addEventListener("click", async () => { try { mostra(await p.call("contratto_risultato", { id: x.id })); } catch (e) { dire(e.message); } });
      passate.appendChild(b);
    });
    if (a.length >= 2) {
      const sv = h("select", { class: "ct-campo", "aria-label": "Contratto vecchio" }), sn = h("select", { class: "ct-campo", "aria-label": "Contratto nuovo" });
      a.forEach((x) => { sv.appendChild(h("option", { value: x.id }, "Vecchio: " + x.nome)); sn.appendChild(h("option", { value: x.id }, "Nuovo: " + x.nome)); });
      if (sn.options.length > 1) sn.selectedIndex = 0; if (sv.options.length > 1) sv.selectedIndex = 1;
      const cf = h("button", { class: "btn plain" }, "Confronta vecchio e nuovo");
      cf.addEventListener("click", async () => {
        if (sv.value === sn.value) { dire("Scegli due contratti diversi."); return; }
        try { mostraConfronto(await p.call("contratto_confronta", { vecchio: sv.value, nuovo: sn.value })); } catch (e) { dire(e.message); }
      });
      passate.appendChild(h("div", { class: "ct-card" }, sv, sn, cf));
    }
  }

  function mostraConfronto(c) {
    vuota(esito);
    const card = h("div", { class: "ct-card" }, h("div", { class: "ct-riga" }, h("div", { class: "m", text: "Vecchio contro nuovo" })), h("div", { class: "ct-n", text: c.sintesi || "" }));
    (c.righe || []).forEach((r) => {
      const q = { peggiora: "alto", solo_vecchio: "medio", solo_nuovo: "medio", diverso: "medio", migliora: "basso", uguale: "basso" }[r.esito] || "basso";
      const t = { peggiora: "Peggiora", migliora: "Migliora", solo_vecchio: "Solo nel vecchio", solo_nuovo: "Solo nel nuovo", diverso: "Cambia", uguale: "Uguale" }[r.esito] || r.esito;
      card.appendChild(h("div", { class: "ct-pt" }, h("div", { class: "ct-riga" }, h("div", { class: "m", text: r.titolo }), h("span", { class: "ct-r " + q, text: t })),
        h("div", { class: "ct-n", text: r.nota || "" })));
    });
    card.appendChild(h("div", { class: "ct-avv", text: c.avviso || AVVISO }));
    esito.appendChild(card);
  }

  function punto(x) {
    const c = x.citazione || {};
    const cit = h("div", { class: "ct-cit", text: "«" + String(c.estratto || "") + "»" });
    cit.hidden = true;
    const vaiA = h("button", { class: "btn plain", "aria-expanded": "false" }, "Vai alla clausola · " + sede(c));
    vaiA.addEventListener("click", () => { cit.hidden = !cit.hidden; vaiA.setAttribute("aria-expanded", cit.hidden ? "false" : "true"); });
    return h("div", { class: "ct-pt" },
      h("div", { class: "ct-riga" }, h("div", { class: "m", text: x.titolo }), h("span", { class: "ct-r " + x.rischio, text: ETICHETTE[x.rischio] || x.rischio })),
      h("div", { class: "ct-n", text: (x.nota || "") + "  (" + (CONF[x.confidenza] || "") + (x.fonte === "ai" ? ", letto con AI" : "") + ")" }), vaiA, cit);
  }

  async function azione(nome, ris, titolo, testoConf, extra) {
    const si = await p._conferma({ titolo, conferma: "Conferma", testo: testoConf });
    if (!si) return;
    try { const r = await p.call(nome, Object.assign({ id: ris.id, conferma: true }, extra || {})); dire(nome === "contratto_promemoria" ? "Promemoria segnati" : "Fatto"); return r; } catch (e) { dire(e.message); }
  }

  function mostra(ris) {
    vuota(esito);
    const card = h("div", { class: "ct-card" });
    card.appendChild(h("div", { class: "ct-riga" }, h("div", { class: "m", text: ris.nome + " · " + (ris.tipo_nome || "Contratto") })));
    card.appendChild(h("div", { class: "ct-n", text: ris.riepilogo || "" }));
    (ris.avvisi || []).forEach((t) => card.appendChild(h("div", { class: "ct-avv", text: t })));
    const g = perRischio(ris.punti);
    ["alto", "medio", "basso"].forEach((k) => {
      if (!g[k].length) return;
      card.appendChild(h("div", { class: "eyebrow", text: ETICHETTE[k] + " (" + g[k].length + ")" }));
      g[k].forEach((x) => card.appendChild(punto(x)));
    });
    if ((ris.non_trovato || []).length) {
      card.appendChild(h("div", { class: "eyebrow", text: "Non trovato nel testo letto" }));
      ris.non_trovato.forEach((n) => card.appendChild(h("div", { class: "ct-n", text: "• " + n.titolo + ": non l'ho trovato. Può mancare davvero o la lettura è incompleta." })));
    }
    const s = ris.scadenze || {};
    if (s.scadenza || s.preavviso_giorni) {
      const it = (d) => String(d).split("-").reverse().join("/");
      card.appendChild(h("div", { class: "eyebrow", text: "Date" }));
      if (s.scadenza) card.appendChild(h("div", { class: "ct-n", text: "Scadenza: " + it(s.scadenza) }));
      if (s.preavviso_giorni) card.appendChild(h("div", { class: "ct-n", text: "Preavviso: " + s.preavviso_giorni + " giorni" }));
      if (s.ultimo_giorno_disdetta) card.appendChild(h("div", { class: "ct-n", text: "Ultimo giorno per disdire: " + it(s.ultimo_giorno_disdetta) }));
    }
    (s.note || []).forEach((t) => card.appendChild(h("div", { class: "ct-avv", text: t })));
    if ((ris.checklist || []).length) {
      card.appendChild(h("div", { class: "eyebrow", text: "Domande da fare al fornitore" }));
      ris.checklist.forEach((q) => card.appendChild(h("div", { class: "ct-n", text: "• " + q })));
    }
    const b1 = h("button", { class: "btn" }, "Ricordami disdetta e scadenza");
    b1.addEventListener("click", () => azione("contratto_promemoria", ris, "Creare i promemoria?", "Segno la scadenza e l'ultimo giorno per disdire con qualche giorno di anticipo. Non invio niente a nessuno.", { anticipo_giorni: 14 }));
    const b2 = h("button", { class: "btn plain" }, "Apri una pratica");
    b2.addEventListener("click", () => azione("contratto_pratica", ris, "Aprire la pratica?", "La pratica resta aperta finché la chiudi tu."));
    const b3 = h("button", { class: "btn plain" }, "Salva in Libreria");
    b3.addEventListener("click", () => azione("contratto_libreria", ris, "Salvare il riepilogo?", "Scrivo un file di testo nella Libreria di Lio, non nel tuo archivio."));
    card.appendChild(h("div", { class: "ct-btns" }, b1, b2, b3));
    card.appendChild(h("div", { class: "ct-avv", text: ris.avviso || AVVISO }));
    esito.appendChild(card);
  }

  vai.addEventListener("click", async () => {
    const a = argsAnalisi({ documento: selDoc.value, percorso: percorso.value, testo: testo.value, ai: ai.checked });
    if (!haFonte(a)) { dire("Scegli un documento, un file o incolla il testo."); return; }
    vai.disabled = true; vai.textContent = "Leggo il contratto…";
    try { const r = await p.call("contratto_analizza", a); testo.value = ""; mostra(r); caricaPassate(); }
    catch (e) { dire(e.message || "Non sono riuscita ad analizzarlo."); }
    vai.disabled = false; vai.textContent = "Analizza contratto";
  });
  caricaDocumenti(); caricaPassate();
  return radice;
}
