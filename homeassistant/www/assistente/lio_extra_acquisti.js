/* Acquisti di Lio: confronto prezzi, lista, monitor. Lio cerca, confronta, avvisa e prepara: il pagamento lo fai SEMPRE tu sul sito del venditore.
   Qui non c'e' nessun campo per carte, IBAN o password, e nessun pulsante «compra». I link sono quelli originali dei risultati. */

export const CSS = `
.aq-sec{display:flex;flex-direction:column;gap:8px}
.aq-best{box-shadow:inset 0 0 0 1.5px var(--accent);border-radius:var(--r-card);padding:var(--sp-4);background:var(--card);display:flex;flex-direction:column;gap:4px}
.aq-best .t{font-weight:700}.aq-pre{font-size:calc(22px * var(--ts,1));font-weight:750}
.aq-riga{display:flex;align-items:center;gap:8px;padding:8px 0;border-top:1px solid var(--sep)}
.aq-riga .m{flex:1;min-width:0}.aq-riga .v{font-weight:650}.aq-riga .p{font-weight:700;white-space:nowrap}
.aq-liv{flex:none;font-size:12px;font-weight:700;border-radius:var(--r-pill);padding:2px 8px;background:var(--chip);color:var(--chip-fg)}
.aq-liv.attenzione{background:var(--warn-bg);color:var(--warn-fg)}.aq-liv.rischio{background:var(--danger-bg);color:var(--danger-fg)}.aq-liv.ok{background:var(--ok-bg);color:var(--ok-fg)}
.aq-avv{border-radius:var(--r-ctl);padding:8px 10px;background:var(--warn-bg);color:var(--warn-fg);font-size:calc(13px * var(--ts,1))}
.aq-nota{font-size:calc(12px * var(--ts,1));color:var(--sub)}
.aq-campo{display:flex;gap:8px;align-items:center}.aq-campo input{flex:1;min-width:0}
`;

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };
export const eur = (n) => (n === null || n === undefined || isNaN(Number(n)) ? "prezzo non chiaro" : Number(n).toFixed(2).replace(".", ",") + " €");
export const LIVELLI = { ok: "Ok", attenzione: "Attenzione", rischio: "Rischio" };
export const NOTA_PAGAMENTO = "Il pagamento lo fai tu sul sito del venditore: Lio non inserisce dati di carta, non paga e non crea account.";
export const apribile = (u) => /^https:\/\/[^\s]+$/i.test(String(u || ""));
const numero = (v) => { const n = parseFloat(String(v || "").replace(",", ".")); return isFinite(n) && n > 0 ? n : null; };

/* argomenti del confronto dal modulo: solo prodotto e criteri (mai dati personali o di pagamento) */
export function argsAcquisto(v) {
  const prodotto = String(v.prodotto || "").trim();
  const criteri = {};
  const b = numero(v.budget); if (b) criteri.budget = b;
  ["marca", "tempi", "garanzia"].forEach((k) => { const x = String(v[k] || "").trim(); if (x) criteri[k] = x; });
  return { prodotto, criteri };
}

/* Modulo «Acquisto» dell'Assistente: richiesta + lista e monitor. opz.avvia(args) parte il lavoro. */
export function moduloAcquisto(p, h, box, opz) {
  const dire = opz.dire || (() => {});
  const campi = {};
  const campo = (k, etichetta, ph, modo) => { const i = h("input", { class: "ag-campo", type: "text", inputmode: modo || "text", "aria-label": etichetta, placeholder: ph, autocomplete: "off" }); campi[k] = i; return i; };
  const card = h("div", { class: "ag-card" }, campo("prodotto", "Cosa vuoi comprare", "Es. cuffie Bluetooth con cancellazione del rumore"),
    h("div", { class: "aq-campo" }, campo("budget", "Budget massimo in euro", "Budget €", "decimal"), campo("marca", "Marca preferita", "Marca (facoltativa)")),
    campo("tempi", "Entro quando serve", "Entro quando serve (facoltativo)"),
    h("div", { class: "aq-nota", text: NOTA_PAGAMENTO }));
  const via = h("button", { class: "btn primary" }, "Confronta i prezzi");
  via.addEventListener("click", async () => {
    const a = argsAcquisto({ prodotto: campi.prodotto.value, budget: campi.budget.value, marca: campi.marca.value, tempi: campi.tempi.value });
    if (a.prodotto.length < 3) { dire("Scrivi cosa vuoi comprare."); return; }
    via.disabled = true;
    try { await opz.avvia(a); campi.prodotto.value = ""; } catch (e) { dire(e.message); }
    via.disabled = false;
  });
  card.appendChild(h("div", { class: "ag-btns" }, via));
  box.appendChild(card);
  const lista = h("div", { class: "aq-sec" });
  box.appendChild(lista);
  montaLista(p, h, lista, dire, opz.avvia);
  return card;
}

/* Lista della spesa e monitor dei prezzi (dati del profilo, mai condivisi) */
export function montaLista(p, h, box, dire, avvia) {
  const ridisegna = async () => {
    let d = null;
    try { const M = await import("./lio_extra_muse.js" + (new URL(import.meta.url).search || "")); await M.leggiGiri(p); if (M.giroSpento(p, "spesa")) { vuota(box); return; } } catch (e) { /* senza il modulo la lista resta com'era */ }
    try { d = await p.call("acquisti_lista"); } catch (e) { d = null; }
    vuota(box);
    if (!d) return;
    box.appendChild(h("div", { class: "eyebrow", text: "La tua lista" }));
    if (!(d.lista || []).length) box.appendChild(h("div", { class: "ag-vuoto", text: "Vuota: aggiungi un prodotto dal confronto o qui sopra." }));
    (d.lista || []).forEach((v) => {
      const fatto = v.stato === "comprato";
      const bt = [];
      if (!fatto && avvia) { const c = h("button", { class: "btn plain" }, "Confronta"); c.addEventListener("click", () => avvia({ lista_id: v.id })); bt.push(c); }
      const s = h("button", { class: "btn plain" }, fatto ? "Rimetti da comprare" : "Comprato");
      s.addEventListener("click", async () => { try { await p.call("acquisti_segna", { id: v.id, stato: fatto ? "da_comprare" : "comprato" }); ridisegna(); } catch (e) { dire(e.message); } });
      const t = h("button", { class: "btn plain" }, "Togli");
      t.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: "Togliere dalla lista?", conferma: "Togli", pericolo: true, testo: v.nome });
        if (si) try { await p.call("acquisti_togli", { id: v.id, conferma: true }); ridisegna(); } catch (e) { dire(e.message); }
      });
      bt.push(s, t);
      const crit = v.criteri || {};
      box.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: (fatto ? "✓ " : "") + v.nome }),
        crit.budget ? h("div", { class: "ag-s", text: "Budget " + eur(crit.budget) }) : null, h("div", { class: "ag-btns" }, bt)));
    });
    if ((d.monitor || []).length) box.appendChild(h("div", { class: "eyebrow", text: "Prezzi sotto controllo" }));
    (d.monitor || []).forEach((m) => {
      const t = h("button", { class: "btn plain" }, "Smetti di controllare");
      t.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: "Smettere di controllare?", conferma: "Smetti", pericolo: true, testo: m.nome });
        if (si) try { await p.call("acquisti_monitor_togli", { id: m.id, conferma: true }); ridisegna(); } catch (e) { dire(e.message); }
      });
      box.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: m.nome }),
        h("div", { class: "ag-s", text: "Ti avviso sotto " + eur(m.soglia) + (m.ultimo != null ? " · ultimo visto " + eur(m.ultimo) : " · ancora nessun controllo") + (m.minimo != null && m.n > 1 ? " · minimo " + eur(m.minimo) : "") }),
        h("div", { class: "ag-btns" }, t)));
    });
    box.appendChild(h("div", { class: "aq-nota", text: "Controllo i prezzi poche volte al giorno (oggi " + (d.controlli_oggi || 0) + " su " + ((d.config || {}).controlli_giorno || 0) + ") e solo se Internet è consentito." }));
  };
  ridisegna();
  return ridisegna;
}

/* Risultato del confronto dentro un foglio. j = lavoro finito (con risultato). */
export function schedaAcquisto(p, h, c, j, dire) {
  const r = (j && j.risultato) || {};
  const best = r.migliore;
  c.appendChild(h("div", { class: "ag-testo", text: r.testo || j.errore || "Nessun risultato." }));
  if (best) {
    c.appendChild(h("div", { class: "aq-best" }, h("div", { class: "ag-s", text: "Scelta migliore" }),
      h("div", { class: "aq-pre", text: eur(best.prezzo) }), h("div", { class: "t", text: best.venditore }),
      h("div", { class: "ag-s", text: "Il prezzo più basso tra i venditori senza segnali di rischio" + (r.criteri && r.criteri.budget ? ", dentro il tuo budget" : "") + (best.noto ? ", venditore noto." : ".") }),
      (best.avvisi || []).slice(0, 2).map((a) => h("div", { class: "aq-avv", text: a }))));
  }
  (r.avvisi || []).forEach((a) => c.appendChild(h("div", { class: "aq-avv", text: "⚠ " + a })));
  if ((r.consigli || []).length) {
    c.appendChild(h("div", { class: "eyebrow", text: "Ne vale la pena?" }));
    r.consigli.forEach((x) => c.appendChild(h("div", { class: "ag-s", text: "• " + x })));
  }
  if ((r.tabella || []).length) {
    c.appendChild(h("div", { class: "eyebrow", text: "Confronto" }));
    r.tabella.slice(0, 12).forEach((x) => {
      const apri = apribile(x.url) ? h("button", { class: "btn plain", "aria-label": "Apri sul sito di " + x.venditore }, "Apri sul sito") : null;
      if (apri) apri.addEventListener("click", () => { try { window.open(x.url, "_blank", "noopener,noreferrer"); } catch (e) { dire("Non riesco ad aprire il sito."); } });
      c.appendChild(h("div", { class: "aq-riga" },
        h("div", { class: "m" }, h("div", { class: "v", text: "[" + x.n + "] " + x.venditore }), (x.avvisi || []).slice(0, 1).map((a) => h("div", { class: "aq-nota", text: a }))),
        h("span", { class: "aq-liv " + x.livello, text: LIVELLI[x.livello] || x.livello }), h("div", { class: "p", text: eur(x.prezzo) }), apri));
    });
  }
  /* azioni: tutte propongono o salvano, nessuna paga */
  const base = (best && best.prezzo) || null;
  const nome = r.prodotto || j.titolo || "";
  const soglia = h("input", { class: "ag-campo", type: "text", inputmode: "decimal", "aria-label": "Avvisami sotto questo prezzo", placeholder: "Avvisami sotto € " + (base ? Math.floor(base * 0.9) : "") });
  const bAvv = h("button", { class: "btn plain" }, "Avvisami se scende");
  bAvv.addEventListener("click", async () => {
    const s = numero(soglia.value) || (base ? Math.floor(base * 0.9) : null);
    if (!s) { dire("Scrivi il prezzo sotto cui avvisarti."); return; }
    try { await p.call("acquisti_monitor_crea", { nome, soglia: s, query: nome, url: best && apribile(best.url) ? best.url : "" }); dire("Ti avviso sotto " + eur(s) + "."); bAvv.disabled = true; } catch (e) { dire(e.message); }
  });
  const bLista = h("button", { class: "btn plain" }, "Aggiungi alla lista");
  bLista.addEventListener("click", async () => { try { await p.call("acquisti_aggiungi", { nome, criteri: r.criteri || {} }); dire("Aggiunto alla lista."); bLista.disabled = true; } catch (e) { dire(e.message); } });
  const bOrd = best && best.livello !== "rischio" ? h("button", { class: "btn primary" }, "Prepara l'ordine") : null;
  if (bOrd) bOrd.addEventListener("click", async () => {
    try {
      const o = await p.call("acquisti_prepara", { id: j.id });
      p._foglio("Bozza d'ordine", (cc) => {
        cc.appendChild(h("div", { class: "ag-testo", text: o.testo }));
        if (apribile(o.url)) { const ap = h("button", { class: "btn primary" }, "Apri sul sito"); ap.addEventListener("click", () => { try { window.open(o.url, "_blank", "noopener,noreferrer"); } catch (e) { dire("Non riesco ad aprire il sito."); } }); cc.appendChild(h("div", { class: "ag-btns" }, ap)); }
      });
    } catch (e) { dire(e.message); }
  });
  const importo = h("input", { class: "ag-campo", type: "text", inputmode: "decimal", "aria-label": "Quanto hai pagato", placeholder: "Pagato € (dopo l'acquisto)" });
  const bSoldi = h("button", { class: "btn plain" }, "Registra in Soldi (proposta)");
  bSoldi.addEventListener("click", async () => {
    const i = numero(importo.value);
    if (!i) { dire("Scrivi quanto hai pagato."); return; }
    try { await p.call("acquisti_registra_soldi", { nome, importo: i }); dire("Ho preparato la proposta: la confermi tu in Proposte."); bSoldi.disabled = true; } catch (e) { dire(e.message); }
  });
  c.appendChild(h("div", { class: "eyebrow", text: "E adesso" }));
  c.appendChild(h("div", { class: "ag-btns" }, [bOrd, bLista].filter(Boolean)));
  c.appendChild(h("div", { class: "aq-campo" }, soglia, bAvv));
  c.appendChild(h("div", { class: "aq-campo" }, importo, bSoldi));
  c.appendChild(h("div", { class: "aq-nota", text: NOTA_PAGAMENTO }));
}
