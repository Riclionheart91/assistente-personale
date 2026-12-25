/* Assistente di Lio: ricerca approfondita, analista dati e compiti a passi + impostazioni (provider AI, web, budget, privacy, registro uscite).
   Due ingressi: montaAssistente(p, h, contenitore)  = schermata di lavoro (Ricerca / Analisi / Compito, avanzamento, cronologia)
                 montaImpostazioni(p, h, contenitore) = Impostazioni › Assistente.
   Le chiavi dei servizi si incollano qui e vanno solo al Raspberry: non tornano mai indietro (si vede solo «collegato / non collegato»).
   Tutto ciò che cambia qualcosa parte dopo una conferma esplicita (conferma:true). p = pannello: call, _conferma, _foglio, _toast. */

/* Acquisti: modulo a parte (se manca, l'Assistente funziona lo stesso) */
const ACQ = await import("./lio_extra_acquisti.js" + (new URL(import.meta.url).search || "")).catch(() => null);
const OSV = await import("./lio_extra_osservatori.js" + (new URL(import.meta.url).search || "")).catch(() => null);
const RIC = await import("./lio_extra_richiami.js" + (new URL(import.meta.url).search || "")).catch(() => null);
/* Esporta e Podcast: modulo a parte */
const ESP = await import("./lio_extra_esporta.js" + (new URL(import.meta.url).search || "")).catch(() => null);
/* Browser integrato: modulo a parte (se manca, il resto funziona lo stesso) */
const BRW = await import("./lio_extra_browser.js" + (new URL(import.meta.url).search || "")).catch(() => null);

/* Contratti: modulo a parte, con il pulsante «Analizza contratto» sotto la Libreria */
const CTR = await import("./lio_extra_contratti.js" + (new URL(import.meta.url).search || "")).catch(() => null);

export const CSS = (ACQ ? ACQ.CSS : "") + (OSV ? OSV.CSS : "") + (RIC ? RIC.CSS : "") + (ESP ? ESP.CSS : "") + (BRW ? BRW.CSS : "") + (CTR ? CTR.CSS : "") + `
.ag-sec{display:flex;flex-direction:column;gap:8px;margin:0 0 20px}
.ag-lista{border-radius:var(--r-card);background:var(--card);overflow:hidden;overflow:clip;isolation:isolate}
.ag-card{display:flex;flex-direction:column;gap:8px;padding:12px 16px;background:var(--card);border-bottom:1px solid var(--sep)}
.ag-card:last-child{border-bottom:none}
.ag-t{font-size:max(15px,calc(16px * var(--ts,1)));line-height:21px;font-weight:600;color:var(--text);overflow-wrap:anywhere}
.ag-s{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub);overflow-wrap:anywhere}
.ag-riga{display:flex;align-items:center;gap:12px;min-height:30px}
.ag-riga>.m{flex:1;min-width:0}
.ag-btns{display:flex;flex-wrap:wrap;gap:8px}
.ag-btns .btn{min-height:44px;flex:1 1 110px}
.ag-tabs{display:flex;flex-wrap:wrap;gap:var(--sp-2,8px);padding:0;border-radius:0;background:none}
.ag-tabs button{flex:0 0 auto;white-space:nowrap;min-height:44px;padding:0 var(--sp-4,16px);border:none;border-radius:var(--r-pill,999px);background:var(--chip);color:var(--chip-fg,var(--text));font:inherit;font-size:calc(14px * var(--ts,1));font-weight:500;cursor:pointer}
.ag-tabs button[aria-selected="true"]{background:var(--accent);color:var(--on-accent,#fff);font-weight:600}
.ag-campo{width:100%;min-height:44px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:10px 12px;font-family:inherit}
.ag-barra{height:6px;border-radius:3px;background:var(--field);overflow:hidden}
.ag-barra>i{display:block;height:100%;border-radius:3px;background:var(--accent)}
.ag-testo{white-space:pre-wrap;overflow-wrap:anywhere;font-size:calc(14px * var(--ts,1));line-height:20px;color:var(--text)}
.ag-grafico{color:var(--text);background:var(--field);border-radius:var(--r-ctl);padding:8px}
.ag-grafico svg{width:100%;height:auto;display:block}
.ag-tab{width:100%;border-collapse:collapse;font-size:calc(13px * var(--ts,1))}
.ag-tab td{padding:4px 0;border-bottom:1px solid var(--sep);overflow-wrap:anywhere}
.ag-tab td:last-child{text-align:right;white-space:nowrap}
.ag-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;font-size:calc(14px * var(--ts,1));color:var(--sub);background:var(--card);border-radius:var(--r-card)}
.ag-piede{padding:0 16px;font-size:calc(12px * var(--ts,1));line-height:16px;color:var(--sub)}
.ag-chip{display:inline-flex;align-items:center;min-height:36px;padding:0 12px;border-radius:var(--r-pill);background:var(--field);color:var(--text);border:none;font:inherit;cursor:pointer}
.ag-chip[aria-pressed="true"]{background:var(--accent);color:var(--on-accent)}
.ag-voce{display:flex;align-items:center;gap:10px;width:100%;min-height:44px;text-align:left;background:none;border:none;font:inherit;color:var(--text);padding:6px 0;cursor:pointer;border-bottom:1px solid var(--sep)}
.ag-voce .m{flex:1;min-width:0;overflow-wrap:anywhere}
.ag-sw{position:relative}
.ag-sw::before{content:"";position:absolute;inset:-7px -5px}
`;

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };
export const STATI = { in_coda: "In coda", in_corso: "In corso", in_pausa: "In pausa", serve_te: "Serve il tuo ok", finito: "Finito", errore: "Non riuscito", annullato: "Annullato" };
export const TIPI = { ricerca: "Ricerca", analisi: "Analisi", compito: "Compito", acquisto: "Acquisto", osserva: "Osservatori", naviga: "Pagina web" };
if (!OSV) delete TIPI.osserva;
if (RIC) TIPI.richiami = "Richiami";
export const FONTI = { posta: "Posta", pratiche: "Pratiche", documenti: "Documenti", archivio: "Archivio in rete", cloud: "Cloud", soldi: "Soldi", casa: "Casa", agenda: "Agenda", inventario: "Inventario", web: "Web" };
export const DATASET = { soldi: "Soldi (Wallet)", casa: "Un sensore di Casa", csv: "Un file CSV dell'archivio" };
export const CATEGORIE = { posta: "Posta", pratiche: "Pratiche", documenti: "Documenti", archivio: "Archivio", cloud: "Cloud", soldi: "Soldi", casa: "Casa", agenda: "Agenda", inventario: "Inventario", web: "Ricerca web" };

export function formatoToken(n) {
  const v = Number(n) || 0;
  if (v >= 1e6) return (v / 1e6).toFixed(1).replace(".", ",") + " M";
  if (v >= 1e3) return Math.round(v / 1e3) + " mila";
  return String(v);
}

export function statoTesto(j) {
  j = j || {};
  if (j.stato === "in_corso") return (j.passo_corrente ? j.passo_corrente + " · " : "") + (Number(j.progresso) || 0) + "%";
  if (j.stato === "errore") return j.errore || "Non riuscito";
  return STATI[j.stato] || "";
}

/* Spiega in parole cosa manca perché l'Assistente lavori bene. */
export function suggerimenti(st) {
  const out = [];
  const p = (st && st.provider) || [];
  if (!p.some((x) => x.attivo)) out.push("Nessun servizio di intelligenza artificiale collegato: funziono con il calcolo interno (meno brillante). Collegalo in Impostazioni › Assistente.");
  if (st && st.config && !st.config.web) out.push("La ricerca sul web è spenta: cerco solo nelle tue fonti.");
  return out;
}

/* Anteprima di ciò che uscirebbe (già anonimizzato) con le risposte: una volta / sempre / mai / no. */
export function consensoCard(p, h, u, dopo) {
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const cat = (u.categorie || []).map((c) => CATEGORIE[c] || c).join(", ");
  const box = h("div", { class: "ag-card", "data-uscita": u.id },
    h("div", { class: "ag-t", text: "Vuoi che usi " + (u.nome || u.servizio) + "?" }),
    h("div", { class: "ag-s", text: (u.motivo ? u.motivo + ". " : "") + (cat ? "Dati: " + cat + "." : "") }),
    h("div", { class: "ag-s", text: "Uscirebbe solo questo (già anonimizzato):" }),
    h("div", { class: "ag-testo", text: u.anteprima || "" }));
  const b = (t, modo, cls) => {
    const x = h("button", { class: "btn " + (cls || "plain") }, t);
    x.addEventListener("click", async () => {
      x.disabled = true;
      try { await p.call("uscita_rispondi", { id: u.id, modo }); if (dopo) await dopo(); } catch (e) { dire(e.message); x.disabled = false; }
    });
    return x;
  };
  box.appendChild(h("div", { class: "ag-btns" }, [b("Sì, una volta", "una_volta", "primary"), b("Sì, sempre qui", "sempre"), b("No", "no_una_volta"), b("Mai", "mai")]));
  return box;
}

export function montaAssistente(p, h, box, opz) {
  const o = opz || {};
  const attesa = o.attesa || ((ms) => new Promise((r) => setTimeout(r, ms)));
  const intervallo = o.intervallo === undefined ? 1500 : o.intervallo;
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const radice = h("div", { class: "ag-sec" });
  const schede = h("div", { class: "ag-tabs", role: "tablist" });
  const modulo = h("div", { class: "ag-lista" });
  const storia = h("div", { class: "ag-sec" });
  radice.appendChild(schede); radice.appendChild(modulo);
  radice.appendChild(h("div", { class: "ag-piede", text: "Faccio il lavoro in sottofondo e ti avviso quando ho finito. I numeri li calcolo io col codice, non l'intelligenza artificiale. Quello che esce verso servizi esterni è sempre anonimizzato; le azioni verso l'esterno diventano proposte che confermi tu." }));
  radice.appendChild(h("div", { class: "eyebrow", text: "Cronologia" }));
  radice.appendChild(storia);
  radice.appendChild(h("div", { class: "eyebrow", text: "Libreria" }));
  const ricercaLib = h("input", { class: "ag-campo", type: "search", "aria-label": "Cerca nella libreria", placeholder: "Cerca tra i file di Lio" });
  const libreria = h("div", { class: "ag-sec" });
  radice.appendChild(ricercaLib); radice.appendChild(libreria);
  if (ESP) ESP.montaPodcast(p, h, radice);
  if (CTR) { try { CTR.montaContratti(p, h, radice, { dire }); } catch (e) { /* senza contratti il resto funziona */ } }
  box.appendChild(radice);
  let tipo = (RIC && p._agTipo === "richiami") ? "richiami" : "ricerca", stato = null, lavori = [], fonti = new Set(), dataset = "soldi", vivo = true;
  p._agTipo = null;   // l'apertura diretta sui Richiami (dal badge in Chat) vale una volta sola

  const carica = async () => {
    try { stato = await p.call("agente_stato"); } catch (e) { stato = null; }
    try { lavori = ((await p.call("agente_lavori")) || {}).lavori || []; } catch (e) { lavori = []; }
    if (stato && !fonti.size) (stato.fonti || []).filter((f) => f !== "web").forEach((f) => fonti.add(f));
    disegna();
  };

  function disegnaSchede() {
    vuota(schede);
    Object.keys(TIPI).forEach((k) => {
      const b = h("button", { role: "tab", "aria-selected": k === tipo ? "true" : "false" }, TIPI[k]);
      b.addEventListener("click", () => { tipo = k; disegna(); });
      schede.appendChild(b);
    });
  }

  function disegnaModulo() {
    vuota(modulo);
    if (!stato) { modulo.appendChild(h("div", { class: "ag-vuoto", text: "L'Assistente non è ancora disponibile sul tuo Lio." })); return; }
    if (tipo === "osserva" && OSV) { OSV.moduloOsservatori(p, h, modulo, { dire }); return; }
    if (tipo === "richiami" && RIC) { RIC.moduloRichiami(p, h, modulo, { dire }); return; }
    if (tipo === "acquisto" && ACQ) {
      ACQ.moduloAcquisto(p, h, modulo, { dire, avvia: async (a) => {
        const j = await p.call("acquisto_avvia", a);
        dire("Cerco e confronto. Ti avviso quando ho finito.");
        await carica();
        if (j && j.id) segui(j.id);
        return j;
      } });
      return;
    }
    if (tipo === "naviga" && BRW) { BRW.moduloBrowser(p, h, modulo, { dire, segui }); return; }
    const sug = suggerimenti(stato);
    const campo = h("textarea", { class: "ag-campo", rows: "3", "aria-label": tipo === "compito" ? "Cosa devo fare" : "Cosa vuoi sapere",
      placeholder: tipo === "ricerca" ? "Es. trova tutto sul contratto della luce" : tipo === "analisi" ? "Es. quanto ho speso per categoria negli ultimi 60 giorni" : "Es. prepara un riepilogo delle bollette in scadenza" });
    const card = h("div", { class: "ag-card" }, campo);
    let sceltaDati = null, csv = null;
    if (tipo === "ricerca") {
      const chips = h("div", { class: "ag-btns" });
      (stato.fonti || []).forEach((f) => {
        const c = h("button", { class: "ag-chip", "aria-pressed": fonti.has(f) ? "true" : "false" }, FONTI[f] || f);
        c.addEventListener("click", () => { if (fonti.has(f)) fonti.delete(f); else fonti.add(f); c.setAttribute("aria-pressed", fonti.has(f) ? "true" : "false"); });
        chips.appendChild(c);
      });
      card.appendChild(h("div", { class: "ag-s", text: "Dove cerco" })); card.appendChild(chips);
    }
    if (tipo === "analisi") {
      sceltaDati = h("select", { class: "ag-campo", "aria-label": "Quali dati" });
      (stato.dataset || []).forEach((d) => sceltaDati.appendChild(h("option", { value: d, selected: d === dataset }, DATASET[d] || d)));
      sceltaDati.addEventListener("change", () => { dataset = sceltaDati.value; disegna(); });
      card.appendChild(h("div", { class: "ag-s", text: "Su quali dati" })); card.appendChild(sceltaDati);
      if (dataset === "csv") { csv = h("input", { class: "ag-campo", type: "text", placeholder: "Percorso del file, es. Conti/2026.csv", "aria-label": "File CSV" }); card.appendChild(csv); }
    }
    const via = h("button", { class: "btn primary" }, tipo === "ricerca" ? "Cerca" : tipo === "analisi" ? "Analizza" : "Avvia il compito");
    via.addEventListener("click", async () => {
      const testo = String(campo.value || "").trim();
      if (testo.length < 3) { dire("Scrivi cosa vuoi."); return; }
      const args = tipo === "compito" ? { obiettivo: testo } : { domanda: testo };
      if (tipo === "ricerca") args.fonti = [...fonti];
      if (tipo === "analisi") { args.dataset = dataset; if (dataset === "csv") args.percorso = String(csv.value || "").trim(); }
      via.disabled = true;
      try {
        const j = await p.call(tipo + "_avvia", args);
        dire("Avviato. Ti avviso quando ho finito.");
        campo.value = "";
        await carica();
        if (j && j.id) segui(j.id);
      } catch (e) { dire(e.message); }
      via.disabled = false;
    });
    card.appendChild(h("div", { class: "ag-btns" }, via));
    modulo.appendChild(card);
    sug.forEach((t) => modulo.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-s", text: t }))));
  }

  /* Segue un lavoro finché finisce, aggiornando la cronologia. */
  async function segui(id) {
    for (let i = 0; i < 400 && vivo; i++) {
      await attesa(intervallo);
      let j = null;
      try { j = await p.call(tipo_di(id) + "_stato", { id }); } catch (e) { return; }
      lavori = lavori.map((x) => (x.id === id ? Object.assign({}, x, j) : x));
      disegnaStoria();
      if (!j || ["finito", "errore", "annullato", "in_pausa"].includes(j.stato)) return;
    }
  }
  const tipo_di = (id) => ((lavori.find((x) => x.id === id) || {}).tipo) || "ricerca";

  function foglioRisultato(id) {
    p.call(tipo_di(id) + "_risultato", { id }).then((j) => {
      const r = (j && j.risultato) || {};
      p._foglio(j.titolo || "Risultato", (c) => {
        if (r.tipo === "acquisto" && ACQ) {
          ACQ.schedaAcquisto(p, h, c, j, dire);
          if (r.fonti && r.fonti.length) { c.appendChild(h("div", { class: "eyebrow", text: "Fonti" })); r.fonti.forEach((f) => c.appendChild(h("div", { class: "ag-s", text: "[" + f.n + "] " + f.titolo + (/^https?:\/\//.test(f.rif || "") ? " " + f.rif : "") }))); }
          const salvaA = h("button", { class: "btn plain" }, j.salvato ? "Salvato in Libreria" : "Salva in Libreria");
          salvaA.disabled = !!j.salvato;
          salvaA.addEventListener("click", async () => { try { const x = await p.call("agente_salva", { id }); dire("Salvato come " + x.file); salvaA.disabled = true; salvaA.textContent = "Salvato in Libreria"; } catch (e) { dire(e.message); } });
          c.appendChild(h("div", { class: "ag-btns" }, salvaA));
          return;
        }
        c.appendChild(h("div", { class: "ag-testo", text: r.testo || j.errore || "Nessun risultato." }));
        (r.avvisi || []).forEach((a) => c.appendChild(h("div", { class: "ag-s", text: a })));
        if (r.grafico) { const g = h("div", { class: "ag-grafico" }); g.innerHTML = r.grafico; c.appendChild(g); }
        if (r.tabella && r.tabella.length) {
          const t = h("table", { class: "ag-tab" });
          r.tabella.forEach((x) => t.appendChild(h("tr", null, h("td", { text: String(x.voce) }), h("td", { text: String(x.valore).replace(".", ",") }))));
          c.appendChild(t);
        }
        if (r.metodo && r.tipo === "analisi") c.appendChild(h("div", { class: "ag-s", text: r.metodo }));
        if (r.passi && r.passi.length) r.passi.forEach((s) => c.appendChild(h("div", { class: "ag-s", text: (s.stato === "fatto" ? "✓ " : s.stato === "rifiutato" ? "✗ " : "! ") + s.titolo + (s.esito ? " — " + s.esito : "") })));
        if (r.fonti && r.fonti.length) {
          c.appendChild(h("div", { class: "eyebrow", text: "Fonti" }));
          r.fonti.forEach((f) => c.appendChild(h("div", { class: "ag-s", text: "[" + f.n + "] " + f.titolo + " (" + (FONTI[f.fonte] || f.fonte) + ")" + (/^https?:\/\//.test(f.rif || "") ? " " + f.rif : "") })));
        }
        const salva = h("button", { class: "btn plain" }, j.salvato ? "Salvato" : "Salva");
        salva.disabled = !!j.salvato;
        salva.addEventListener("click", async () => { try { const x = await p.call("agente_salva", { id }); dire("Salvato come " + x.file); salva.disabled = true; salva.textContent = "Salvato"; } catch (e) { dire(e.message); } });
        c.appendChild(h("div", { class: "ag-btns" }, salva));
      });
    }, (e) => dire(e.message));
  }

  function disegnaStoria() {
    vuota(storia);
    if (!lavori.length) { storia.appendChild(h("div", { class: "ag-vuoto", text: "Ancora niente: i tuoi lavori compariranno qui." })); return; }
    const lista = h("div", { class: "ag-lista" });
    lavori.slice(0, 20).forEach((j) => {
      const card = h("div", { class: "ag-card" },
        h("div", { class: "ag-t", text: (TIPI[j.tipo] || "") + ": " + j.titolo }),
        h("div", { class: "ag-s", text: statoTesto(j) }),
        j.stato === "in_corso" ? h("div", { class: "ag-barra", role: "img", "aria-label": "Avanzamento " + (j.progresso || 0) + "%" }, h("i", { style: "width:" + (j.progresso || 0) + "%" })) : null,
        j.stato === "finito" && j.anteprima ? h("div", { class: "ag-s", text: j.anteprima }) : null);
      if (j.stato === "serve_te" && j.uscita) card.appendChild(consensoCard(p, h, j.uscita, carica));
      const bt = [];
      if (j.stato === "finito") { const b = h("button", { class: "btn plain" }, "Apri"); b.addEventListener("click", () => foglioRisultato(j.id)); bt.push(b); }
      if (j.stato === "in_corso" || j.stato === "in_coda") {
        if (j.tipo === "compito") { const b = h("button", { class: "btn plain" }, "Pausa"); b.addEventListener("click", async () => { try { await p.call("compito_pausa", { id: j.id }); await carica(); } catch (e) { dire(e.message); } }); bt.push(b); }
        const a = h("button", { class: "btn plain" }, "Annulla"); a.addEventListener("click", async () => { try { await p.call(j.tipo + "_annulla", { id: j.id }); await carica(); } catch (e) { dire(e.message); } }); bt.push(a);
      }
      if (j.stato === "in_pausa") { const b = h("button", { class: "btn plain" }, "Riprendi"); b.addEventListener("click", async () => { try { await p.call("compito_riprendi", { id: j.id }); await carica(); segui(j.id); } catch (e) { dire(e.message); } }); bt.push(b); }
      if (["finito", "errore", "annullato", "in_pausa"].includes(j.stato)) {
        const e = h("button", { class: "btn plain" }, "Elimina");
        e.addEventListener("click", async () => {
          const si = await p._conferma({ titolo: "Eliminare dalla cronologia?", conferma: "Elimina", pericolo: true, testo: "Il lavoro sparisce dall'elenco." });
          if (!si) return;
          try { await p.call("agente_elimina", { id: j.id, conferma: true }); await carica(); } catch (x) { dire(x.message); }
        });
        bt.push(e);
      }
      if (bt.length) card.appendChild(h("div", { class: "ag-btns" }, bt));
      lista.appendChild(card);
    });
    storia.appendChild(lista);
  }

  const TIPI_LIB = { report: "Report", analisi: "Analisi", bozza: "Bozza", nota: "Nota", esportazione: "File", podcast: "Podcast" };
  async function caricaLibreria() {
    let voci = [];
    try { voci = ((await p.call("libreria_elenco", { q: String(ricercaLib.value || "").trim() })) || {}).voci || []; } catch (e) { voci = []; }
    vuota(libreria);
    if (!voci.length) { libreria.appendChild(h("div", { class: "ag-vuoto", text: ricercaLib.value ? "Nessun file trovato." : "Qui compaiono i report, le analisi e le bozze che preparo." })); return; }
    const lista = h("div", { class: "ag-lista" });
    voci.slice(0, 50).forEach((v) => {
      const b = h("button", { class: "ag-voce", "aria-label": "Apri " + v.titolo },
        h("div", { class: "m" }, h("div", { class: "ag-t", text: v.titolo }),
          h("div", { class: "ag-s", text: (TIPI_LIB[v.tipo] || "File") + " · " + String(v.creata || "").slice(0, 10).split("-").reverse().join("/") + " · da " + (TIPI[v.origine] || v.origine || "Lio") })));
      b.addEventListener("click", () => apriFile(v));
      lista.appendChild(b);
    });
    libreria.appendChild(lista);
  }
  function apriFile(v) {
    p.call("libreria_anteprima", { id: v.id }).then((r) => {
      p._foglio(v.titolo, (c, chiudi) => {
        c.appendChild(h("div", { class: "ag-testo", text: (r && r.testo) || "Nessuna anteprima." }));
        const cond = h("button", { class: "btn plain" }, "Condividi");
        cond.addEventListener("click", async () => {
          try {
            const f = await p.call("libreria_scarica", { id: v.id });
            const file = f.b64 && ESP ? new File([ESP.blobDa(f)], f.nome, { type: f.mime }) : new File([f.testo], f.nome, { type: "text/plain" });
            if (navigator.canShare && navigator.canShare({ files: [file] })) await navigator.share({ files: [file], title: f.titolo });
            else if (navigator.share && !f.b64) await navigator.share({ title: f.titolo, text: f.testo });
            else dire("Condividere non è disponibile qui: usa Scarica.");
          } catch (e) { if (e && e.name !== "AbortError") dire(e.message || "Non riesco a condividere."); }
        });
        const sc = h("button", { class: "btn plain" }, "Scarica");
        sc.addEventListener("click", async () => {
          try {
            const f = await p.call("libreria_scarica", { id: v.id });
            const url = URL.createObjectURL(f.b64 && ESP ? ESP.blobDa(f) : new Blob([f.testo], { type: "text/plain" }));
            const a = h("a", { href: url, download: f.nome }); document.body.appendChild(a); a.click(); a.remove();
            setTimeout(() => URL.revokeObjectURL(url), 2000);
          } catch (e) { dire(e.message); }
        });
        const pag = h("button", { class: "btn plain" }, "Pagina con link");
        pag.addEventListener("click", async () => {
          try {
            const M = await import("./lio_extra_pagine.js" + (new URL(import.meta.url).search || ""));
            if (M.CSS && !p._cssPagine) { p._cssPagine = true; const st = document.createElement("style"); st.textContent = M.CSS; p.shadowRoot.appendChild(st); }
            chiudi(); M.creaDa(p, h, { fonte: "libreria", ref: v.id });
          } catch (e) { dire("Le pagine condivise non sono disponibili."); }
        });
        const el = h("button", { class: "btn plain" }, "Elimina");
        el.addEventListener("click", async () => {
          const si = await p._conferma({ titolo: "Eliminare questo file?", conferma: "Elimina", pericolo: true, testo: "Cancello il file che ho creato io. I tuoi file non vengono toccati." });
          if (!si) return;
          try { await p.call("libreria_elimina", { id: v.id, conferma: true }); chiudi(); await caricaLibreria(); } catch (e) { dire(e.message); }
        });
        c.appendChild(h("div", { class: "ag-btns" }, [cond, sc, pag, el]));
        if (ESP && v.tipo !== "esportazione" && v.tipo !== "podcast") c.appendChild(ESP.bottoniEsporta(p, h, v, dire, caricaLibreria));
      });
    }, (e) => dire(e.message));
  }
  let tempoRic = null;
  ricercaLib.addEventListener("input", () => { clearTimeout(tempoRic); tempoRic = setTimeout(caricaLibreria, 300); });

  function disegna() { disegnaSchede(); disegnaModulo(); disegnaStoria(); caricaLibreria(); }
  carica().then(() => { lavori.filter((j) => j.stato === "in_corso" || j.stato === "in_coda").forEach((j) => segui(j.id)); });
  return { ferma: () => { vivo = false; }, ricarica: carica };
}

export function montaImpostazioni(p, h, box) {
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const radice = h("div", { class: "ag-sec" });
  const corpo = h("div", { class: "ag-lista" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Assistente" }));
  radice.appendChild(corpo);
  radice.appendChild(h("div", { class: "ag-piede", text: "Le chiavi restano sul Raspberry e non vengono mai mostrate. Prima di uscire, ogni testo viene anonimizzato (nomi, IBAN, carte, codici fiscali, contatti, indirizzi, importi): se non ci riesco, non invio niente. Salute, documenti d'identità (e, in modo Rigoroso, la banca) non escono mai: li elabora solo un modello locale." }));
  const permessi = h("div", { class: "ag-sec" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Permessi" }));
  radice.appendChild(permessi);
  let filtroReg = "";
  const regole = h("div", { class: "ag-sec" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Controllo di uscita" }));
  radice.appendChild(regole);
  const uscite = h("div", { class: "ag-sec" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Cosa è uscito" }));
  radice.appendChild(uscite);
  box.appendChild(radice);
  import("./lio_extra_controllore.js" + (new URL(import.meta.url).search || "")).then((M) => M.montaControllore(p, h, box, { dire })).catch(() => { /* senza il controllore il resto funziona */ });
  let st = null;

  const interruttore = (nome, acceso, onCambia) => {
    const sw = h("button", { class: "sw ag-sw", role: "switch", "aria-label": nome, "aria-checked": acceso ? "true" : "false" });
    sw.addEventListener("click", async () => {
      const nuovo = sw.getAttribute("aria-checked") !== "true";
      sw.disabled = true;
      try { if (await onCambia(nuovo)) sw.setAttribute("aria-checked", nuovo ? "true" : "false"); } catch (e) { dire(e.message); }
      sw.disabled = false;
    });
    return sw;
  };
  const riga = (titolo, sotto, ctrl) => h("div", { class: "ag-card" }, h("div", { class: "ag-riga" }, h("div", { class: "m" }, h("div", { class: "ag-t", text: titolo }), sotto ? h("div", { class: "ag-s", text: sotto }) : null), ctrl));
  const config = async (c) => { await p.call("agente_config", Object.assign({ conferma: true }, c)); await carica(); return true; };

  const carica = async () => {
    try { st = await p.call("agente_stato"); } catch (e) { st = null; }
    disegna();
    try { disegnaPermessi(await p.call("permessi_stato"), ((await p.call("permessi_registro", { connessione: filtroReg || undefined })) || {}).voci || []); } catch (e) { disegnaPermessi(null, []); }
    try { disegnaRegole(await p.call("uscita_stato")); } catch (e) { disegnaRegole(null); }
    try { const u = (await p.call("agente_uscite")) || {}; disegnaUscite(u.uscite || []); } catch (e) { disegnaUscite([]); }
  };

  function disegnaPermessi(r, voci) {
    vuota(permessi);
    if (!r) { permessi.appendChild(h("div", { class: "ag-vuoto", text: "Centro permessi non disponibile." })); return; }
    const lista = h("div", { class: "ag-lista" });
    lista.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-s", text: "Decidi cosa può fare Lio su ogni collegamento. Le scritture restano sempre con la tua conferma." })));
    r.connessioni.forEach((c) => {
      const sel = h("select", { class: "ag-campo", "aria-label": c.nome });
      r.livelli.forEach((l) => sel.appendChild(h("option", { value: l.id, selected: l.id === c.livello }, l.nome)));
      sel.value = c.livello;
      sel.addEventListener("change", async () => {
        if (sel.value === "scrittura_conferma") { const si = await p._conferma({ titolo: "Permettere le scritture?", conferma: "Permetti", testo: "Lio potrà preparare modifiche su «" + c.nome + "»: ognuna ti verrà chiesta prima." }); if (!si) { sel.value = c.livello; return; } }
        try { await p.call("permessi_imposta", { connessione: c.id, livello: sel.value, conferma: true }); await carica(); } catch (e) { dire(e.message); sel.value = c.livello; }
      });
      lista.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: c.nome }), sel));
    });
    permessi.appendChild(lista);
    const filtro = h("select", { class: "ag-campo", "aria-label": "Filtra il registro" }, h("option", { value: "" }, "Registro: tutti i collegamenti"));
    r.connessioni.forEach((c) => filtro.appendChild(h("option", { value: c.id }, c.nome)));
    filtro.value = filtroReg;
    filtro.addEventListener("change", () => { filtroReg = filtro.value; carica(); });
    const reg = h("div", { class: "ag-lista" });
    if (!voci.length) reg.appendChild(h("div", { class: "ag-vuoto", text: "Nessuna attività registrata." }));
    voci.slice(0, 40).forEach((v) => reg.appendChild(h("div", { class: "ag-card" },
      h("div", { class: "ag-t", text: (v.esito === "negato" ? "Negato · " : "") + v.comando }),
      h("div", { class: "ag-s", text: String(v.quando || "").replace("T", " ") + " · " + (v.attore === "lio" ? "Lio" : "Tu") + (v.nota ? " · " + v.nota : "") }))));
    permessi.appendChild(filtro); permessi.appendChild(reg);
  }

  function disegnaRegole(r) {
    vuota(regole);
    if (!r) { regole.appendChild(h("div", { class: "ag-vuoto", text: "Controllo di uscita non disponibile." })); return; }
    const lista = h("div", { class: "ag-lista" });
    lista.appendChild(riga("Chiedi prima di uscire", "Prima di usare internet o un'AI esterna ti mostro cosa uscirebbe.",
      interruttore("Chiedi prima di uscire", !!r.attiva, async (a) => {
        if (!a) { const si = await p._conferma({ titolo: "Spegnere il controllo?", conferma: "Spegni", pericolo: true, testo: "Userò i servizi esterni senza chiederti il permesso." }); if (!si) return false; }
        await p.call("uscita_config", { attiva: a, conferma: true }); await carica(); return true;
      })));
    (r.richieste || []).filter((x) => x.stato === "attesa").forEach((x) => lista.appendChild(consensoCard(p, h, x, carica)));
    (r.regole || []).forEach((x) => {
      const c = riga(x.nome + " · " + (x.categoria === "*" ? "tutto" : (CATEGORIE[x.categoria] || x.categoria)), x.modo === "sempre" ? "Sempre permesso" : "Mai permesso", null);
      const t = h("button", { class: "btn plain" }, "Togli regola");
      t.addEventListener("click", async () => { try { await p.call("uscita_regola_togli", { id: x.id, conferma: true }); await carica(); } catch (e) { dire(e.message); } });
      c.appendChild(h("div", { class: "ag-btns" }, t)); lista.appendChild(c);
    });
    if (!(r.regole || []).length) lista.appendChild(h("div", { class: "ag-vuoto", text: "Nessuna regola salvata: ti chiedo ogni volta." }));
    regole.appendChild(lista);
  }

  function foglioChiave(titolo, comando, extra, nome) {
    p._foglio(titolo, (c, chiudi) => {
      const campo = h("input", { class: "ag-campo", type: "password", autocomplete: "off", "aria-label": "Chiave", placeholder: "Incolla qui la chiave" });
      c.appendChild(h("div", { class: "ag-s", text: "La chiave va solo al Raspberry, che la tiene in un file riservato. Non la rivedrai: potrai solo scollegare." }));
      c.appendChild(campo);
      const ok = h("button", { class: "btn primary" }, "Collega");
      ok.addEventListener("click", async () => {
        const k = String(campo.value || "").trim();
        if (k.length < 8) { dire("La chiave sembra troppo corta."); return; }
        ok.disabled = true;
        try { await p.call(comando, Object.assign({ chiave: k, conferma: true }, extra)); campo.value = ""; dire(nome + " collegato."); chiudi(); await carica(); } catch (e) { dire(e.message); }
        campo.value = ""; ok.disabled = false;
      });
      c.appendChild(h("div", { class: "ag-btns" }, ok));
    });
  }

  function foglioIndirizzo(attuale) {
    p._foglio("Indirizzo di SearXNG", (c, chiudi) => {
      const campo = h("input", { class: "ag-campo", type: "url", autocomplete: "off", "aria-label": "Indirizzo di SearXNG", placeholder: "http://..." });
      campo.value = attuale || "http://7e9c44b6-searxng:8080";
      c.appendChild(h("div", { class: "ag-s", text: "Se usi l'app SearXNG sul Raspberry lascia l'indirizzo proposto." }));
      c.appendChild(campo);
      const ok = h("button", { class: "btn primary" }, "Salva e usa");
      ok.addEventListener("click", async () => {
        ok.disabled = true;
        try { await p.call("agente_web_collega", { servizio: "searxng", indirizzo: String(campo.value || "").trim(), conferma: true }); chiudi(); await carica(); } catch (e) { dire(e.message); }
        ok.disabled = false;
      });
      c.appendChild(h("div", { class: "ag-btns" }, ok));
    });
  }

  function disegna() {
    vuota(corpo);
    if (!st) { corpo.appendChild(h("div", { class: "ag-vuoto", text: "L'Assistente non è ancora disponibile sul tuo Lio." })); return; }
    const c = st.config || {};
    corpo.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: "Servizi di intelligenza artificiale" }),
      h("div", { class: "ag-s", text: "Scelgo io il migliore per ogni compito (ricerca, sintesi, analisi) e, se uno non risponde, passo al successivo." })));
    (st.provider || []).forEach((x) => {
      const sw = interruttore(x.nome, !!x.attivo, async (acceso) => { if (acceso && !x.collegato) { dire("Collega prima la chiave."); return false; } return config({ attivi: { [x.id]: acceso } }); });
      sw.disabled = !x.collegato;
      const sotto = (x.collegato ? "Collegato" : "Non collegato") + " · " + (x.modello || "") + " · " + formatoToken(x.token_mese) + " token questo mese" + (x.locale ? " · locale" : "");
      const carta = riga(x.nome, sotto, sw);
      const bt = h("div", { class: "ag-btns" });
      const col = h("button", { class: "btn plain" }, x.collegato ? "Cambia chiave" : (x.locale ? "Usa" : "Collega"));
      col.addEventListener("click", async () => { if (x.locale) { try { await p.call("agente_provider_collega", { nome: x.id, conferma: true }); await carica(); } catch (e) { dire(e.message); } } else foglioChiave("Collega " + x.nome, "agente_provider_collega", { nome: x.id }, x.nome); });
      bt.appendChild(col);
      if (x.collegato) {
        const pr = h("button", { class: "btn plain" }, "Prova");
        pr.addEventListener("click", async () => { pr.disabled = true; try { const r = await p.call("agente_provider_prova", { nome: x.id }); dire(r.messaggio); } catch (e) { dire(e.message); } pr.disabled = false; });
        const sc = h("button", { class: "btn plain" }, "Scollega");
        sc.addEventListener("click", async () => {
          const si = await p._conferma({ titolo: "Scollegare " + x.nome + "?", conferma: "Scollega", pericolo: true, testo: "Cancello la chiave dal Raspberry." });
          if (!si) return;
          try { await p.call("agente_provider_scollega", { nome: x.id, conferma: true }); await carica(); } catch (e) { dire(e.message); }
        });
        bt.appendChild(pr); bt.appendChild(sc);
      }
      carta.appendChild(bt);
      corpo.appendChild(carta);
    });
    // web
    corpo.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: "Internet" }),
      h("div", { class: "ag-s", text: "Cerco con domande anonime e leggo solo pagine pubbliche (mai reti private, mai cookie o credenziali, rispetto robots.txt)." })));
    corpo.appendChild(riga("Ricerca web", c.web ? "Accesa" : "Spenta", interruttore("Ricerca web", !!c.web, async (a) => {
      if (a && !c.web_provider) { dire("Scegli prima un servizio di ricerca."); return false; }
      return config({ web: a });
    })));
    corpo.appendChild(riga("Leggi anche le pagine", "Apre i primi risultati per un estratto breve.", interruttore("Leggi anche le pagine", !!c.web_fetch, (a) => config({ web_fetch: a }))));
    (st.web || []).forEach((w) => {
      const carta = riga(w.nome, (w.collegato ? "Disponibile" : w.id === "searxng" ? "Serve l'indirizzo" : "Serve la chiave") + (w.scelto ? " · in uso" : "") + " · " + w.costo, null);
      const bt = h("div", { class: "ag-btns" });
      const us = h("button", { class: "btn plain" }, w.scelto ? "In uso" : "Usa");
      us.disabled = !!w.scelto;
      us.addEventListener("click", async () => {
        if (w.id === "searxng" && !w.collegato) foglioIndirizzo(w.indirizzo);
        else if (w.id === "duckduckgo" || w.id === "searxng") { try { await p.call("agente_web_collega", { servizio: w.id, conferma: true }); await carica(); } catch (e) { dire(e.message); } }
        else foglioChiave("Chiave " + w.nome, "agente_web_collega", { servizio: w.id }, w.nome);
      });
      bt.appendChild(us);
      if (w.scelto) { const pr = h("button", { class: "btn plain" }, "Prova"); pr.addEventListener("click", async () => { pr.disabled = true; try { const r = await p.call("agente_web_prova"); dire(r.messaggio); } catch (e) { dire(e.message); } pr.disabled = false; }); bt.appendChild(pr); }
      if (w.id === "searxng") { const ind = h("button", { class: "btn plain" }, "Indirizzo"); ind.addEventListener("click", () => foglioIndirizzo(w.indirizzo)); bt.appendChild(ind); }
      carta.appendChild(bt);
      corpo.appendChild(carta);
    });
    // privacy
    corpo.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: "Privacy" }),
      h("div", { class: "ag-s", text: c.privacy === "equilibrato" ? "Equilibrato: gli importi possono uscire; salute e documenti d'identità mai." : "Rigoroso: niente importi, niente banca, niente salute o documenti d'identità verso l'esterno." }),
      h("div", { class: "ag-btns" }, ["rigoroso", "equilibrato"].map((m) => {
        const b = h("button", { class: "ag-chip", "aria-pressed": c.privacy === m ? "true" : "false" }, m === "rigoroso" ? "Rigoroso" : "Equilibrato");
        b.addEventListener("click", async () => { if (c.privacy !== m) { try { await config({ privacy: m }); } catch (e) { dire(e.message); } } });
        return b;
      }))));
    const cat = h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: "Quali dati possono uscire (anonimi)" }));
    const chips = h("div", { class: "ag-btns" });
    (st.categorie_dato || []).forEach((k) => {
      const b = h("button", { class: "ag-chip", "aria-pressed": (c.categorie || {})[k] !== false ? "true" : "false" }, CATEGORIE[k] || k);
      b.addEventListener("click", async () => { try { await config({ categorie: { [k]: (c.categorie || {})[k] === false } }); } catch (e) { dire(e.message); } });
      chips.appendChild(b);
    });
    cat.appendChild(chips);
    corpo.appendChild(cat);
    // budget
    const perc = c.budget_mese ? Math.min(100, Math.round(100 * (st.token_mese || 0) / c.budget_mese)) : 0;
    const campoM = h("input", { class: "ag-campo", type: "text", inputmode: "numeric", value: String(c.budget_mese || 0), "aria-label": "Token al mese" });
    const campoJ = h("input", { class: "ag-campo", type: "text", inputmode: "numeric", value: String(c.budget_job || 0), "aria-label": "Token per lavoro" });
    const salvaB = h("button", { class: "btn plain" }, "Salva tetti");
    salvaB.addEventListener("click", async () => {
      const m = parseInt(campoM.value, 10), j = parseInt(campoJ.value, 10);
      if (!(m >= 0) || !(j >= 0)) { dire("Scrivi due numeri."); return; }
      try { await config({ budget_mese: m, budget_job: j }); dire("Tetti salvati."); } catch (e) { dire(e.message); }
    });
    corpo.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: "Consumi e tetti" }),
      h("div", { class: "ag-s", text: formatoToken(st.token_mese) + " token usati su " + formatoToken(c.budget_mese) + " questo mese" }),
      h("div", { class: "ag-barra", role: "img", "aria-label": "Uso mensile " + perc + "%" }, h("i", { style: "width:" + perc + "%" })),
      h("div", { class: "ag-s", text: "Tetto al mese" }), campoM, h("div", { class: "ag-s", text: "Tetto per ogni lavoro" }), campoJ, h("div", { class: "ag-btns" }, salvaB)));
    if (st.profilo === "personale") corpo.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-s", text: "Questi servizi, le chiavi e i tetti sono solo tuoi: non si mescolano con quelli di nessun altro." })));
  }

  function disegnaUscite(lista) {
    vuota(uscite);
    if (!lista.length) { uscite.appendChild(h("div", { class: "ag-vuoto", text: "Finora non è uscito niente verso servizi esterni." })); return; }
    const l = h("div", { class: "ag-lista" });
    lista.slice(0, 15).forEach((u) => {
      const cat = Object.keys(u.categorie || {}).map((k) => u.categorie[k] + "× " + k.toLowerCase()).join(", ");
      const esito = u.esito === "bloccato" ? "Bloccato (non inviato)" : u.esito === "locale" ? "Solo modello locale" : u.esito === "categoria_spenta" ? "Categoria spenta (non inviato)" : "Inviato anonimo";
      l.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: esito + " · " + (u.provider || "—") }),
        h("div", { class: "ag-s", text: String(u.quando || "").replace("T", " ").slice(0, 16) + " · " + (u.compito || "") + (cat ? " · mascherati: " + cat : "") })));
    });
    uscite.appendChild(l);
  }

  carica();
  return { ricarica: carica };
}
