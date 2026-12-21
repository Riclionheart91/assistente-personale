/* Pagine condivise di Lio: schede HTML statiche con link a scadenza e revocabile.
   Prima di creare il link vedi ESATTAMENTE cosa uscirà (testo già mascherato) e puoi scegliere di mostrare nomi, indirizzi, telefoni
   e importi; mai IBAN, carte, documenti, codici fiscali, email. Il link si vede una volta sola. Nessuna pagina parte senza il tuo ok.
   Uso: import { monta, creaDa } from "./lio_extra_pagine.js"; monta(p, h, contenitore)  /  creaDa(p, h, { fonte, ref, titolo })
   (p = pannello: call, _conferma, _foglio, _toast) */

export const CSS = `
.pg-sec{display:flex;flex-direction:column;gap:8px;margin:0 0 20px}
.pg-lista{border-radius:var(--r-card);background:var(--card);overflow:hidden;overflow:clip;isolation:isolate}
.pg-card{display:flex;flex-direction:column;gap:8px;padding:12px 16px;background:var(--card);border-bottom:1px solid var(--sep)}
.pg-card:last-child{border-bottom:none}
.pg-t{font-size:max(15px,calc(16px * var(--ts,1)));line-height:21px;font-weight:600;color:var(--text);overflow-wrap:anywhere}
.pg-s{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub);overflow-wrap:anywhere}
.pg-btns{display:flex;flex-wrap:wrap;gap:8px}
.pg-btns .btn{min-height:44px;flex:1 1 110px}
.pg-campo{width:100%;min-height:44px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:10px 12px}
.pg-testo{white-space:pre-wrap;overflow-wrap:anywhere;font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--text);background:var(--field);border-radius:var(--r-ctl);padding:10px 12px;max-height:40vh;overflow:auto}
.pg-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;font-size:calc(14px * var(--ts,1));color:var(--sub);background:var(--card);border-radius:var(--r-card)}
.pg-piede{padding:0 16px;font-size:calc(12px * var(--ts,1));line-height:16px;color:var(--sub)}
.pg-riga{display:flex;align-items:center;gap:12px;min-height:44px}
.pg-riga input[type=checkbox]{width:24px;height:24px;flex:none;accent-color:var(--accent)}
.pg-link{font-size:calc(14px * var(--ts,1));word-break:break-all;background:var(--field);border-radius:var(--r-ctl);padding:10px 12px;user-select:all}
`;

export const FONTI = { libreria: "File di Lio", pratica: "Pratica", spese: "Spese del mese", acquisti: "Lista acquisti", casa: "Riepilogo casa", testo: "Testo libero" };
export const RIVELABILI = { NOME: "Nomi", INDIRIZZO: "Indirizzi", TEL: "Telefoni", IMPORTO: "Importi" };

export function etichettaStato(v) {
  if (!v) return "";
  const s = v.stato === "attiva" ? "Attiva fino al " + String(v.scade || "").slice(0, 10).split("-").reverse().join("/")
    : v.stato === "revocata" ? "Revocata" : "Scaduta";
  const n = Number(v.visite || 0);
  return s + " · " + (n === 1 ? "1 visita" : n + " visite") + (v.pubblica ? " · pubblica" : "");
}

export function riassuntoAnteprima(a) {
  const cat = Object.entries((a && a.audit) || {}).map(([k, n]) => n + " " + k.toLowerCase()).join(", ");
  return cat ? "Ho nascosto: " + cat + "." : "Non ho trovato dati sensibili da nascondere.";
}

const vuota = (n) => { while (n.firstChild) n.removeChild(n.firstChild); };

/* Crea una pagina: anteprima → scelte → conferma → link (una volta sola). */
export function creaDa(p, h, sorgente, dopo) {
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const s = Object.assign({}, sorgente || {});
  p._foglio("Condividi come pagina", (c, chiudi) => {
    const corpo = h("div", { class: "pg-sec" });
    c.appendChild(corpo);
    const rivela = new Set();
    let giorni = 7;
    async function anteprima() {
      vuota(corpo);
      corpo.appendChild(h("div", { class: "pg-s", text: "Preparo l'anteprima…" }));
      let a;
      try { a = await p.call("pagine_anteprima", Object.assign({}, s, { rivela: Array.from(rivela) })); } catch (e) { vuota(corpo); corpo.appendChild(h("div", { class: "pg-vuoto", text: e.message || "Non posso creare questa pagina." })); return; }
      vuota(corpo);
      corpo.appendChild(h("div", { class: "pg-t", text: a.titolo }));
      corpo.appendChild(h("div", { class: "pg-s", text: "Questo è tutto ciò che vedrà chi apre il link. " + riassuntoAnteprima(a) }));
      corpo.appendChild(h("div", { class: "pg-testo", text: a.testo }));
      (a.rivelabili || []).forEach((k) => {
        const cb = h("input", { type: "checkbox", "aria-label": "Mostra " + RIVELABILI[k] });
        cb.checked = rivela.has(k);
        cb.addEventListener("change", () => { if (cb.checked) rivela.add(k); else rivela.delete(k); anteprima(); });
        corpo.appendChild(h("label", { class: "pg-riga" }, cb, h("span", { text: "Mostra " + RIVELABILI[k].toLowerCase() + " (li togli dal nascondiglio)" })));
      });
      const sel = h("select", { class: "pg-campo", "aria-label": "Durata del link" });
      [[1, "1 giorno"], [3, "3 giorni"], [7, "7 giorni"], [30, "30 giorni"]].forEach(([n, t]) => { const o = h("option", { value: String(n), text: t }); if (n === giorni) o.selected = true; sel.appendChild(o); });
      sel.addEventListener("change", () => { giorni = Number(sel.value); });
      corpo.appendChild(sel);
      const crea = h("button", { class: "btn" }, "Crea il link");
      crea.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: "Creare il link?", conferma: "Crea link", testo: "Chiunque abbia il link, finché non scade o lo revochi, vedrà questa pagina. " + riassuntoAnteprima(a) });
        if (!si) return;
        try {
          const r = await p.call("pagine_crea", Object.assign({}, s, { rivela: Array.from(rivela), impronta: a.impronta, giorni, conferma: true }));
          vuota(corpo);
          corpo.appendChild(h("div", { class: "pg-t", text: "Link pronto" }));
          corpo.appendChild(h("div", { class: "pg-link", text: r.link }));
          corpo.appendChild(h("div", { class: "pg-s", text: "Scade il " + String(r.scade || "").slice(0, 10).split("-").reverse().join("/") + ". Lo vedi solo adesso: copialo o condividilo ora. Puoi revocarlo quando vuoi." }));
          const cp = h("button", { class: "btn" }, "Copia");
          cp.addEventListener("click", async () => { try { await navigator.clipboard.writeText(r.link); dire("Link copiato."); } catch (e) { dire("Seleziona il link e copialo."); } });
          const cd = h("button", { class: "btn plain" }, "Condividi");
          cd.addEventListener("click", async () => { try { if (navigator.share) await navigator.share({ title: a.titolo, url: r.link }); else dire("Condividere non è disponibile qui: usa Copia."); } catch (e) { /* annullato */ } });
          corpo.appendChild(h("div", { class: "pg-btns" }, [cp, cd]));
          if (typeof dopo === "function") dopo();
        } catch (e) { dire(e.message || "Non riesco a creare il link."); anteprima(); }
      });
      corpo.appendChild(h("div", { class: "pg-btns" }, [crea]));
    }
    anteprima();
  });
}

export function monta(p, h, box, opz) {
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const radice = h("div", { class: "pg-sec" });
  const corpo = h("div", { class: "pg-lista" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Pagine condivise" }));
  radice.appendChild(corpo);
  radice.appendChild(h("div", { class: "pg-piede", text: "Schede in sola lettura con un link a scadenza. Prima di creare il link vedi cosa uscirà, già mascherato. Il link si vede una volta sola e lo puoi revocare." }));
  box.appendChild(radice);
  let dati = null;

  async function carica() {
    try { dati = await p.call("pagine_elenco"); } catch (e) { dati = null; }
    disegna();
  }

  function nuova() {
    p._foglio("Cosa condividere?", (c, chiudi) => {
      const sel = h("select", { class: "pg-campo", "aria-label": "Fonte" });
      Object.entries(FONTI).forEach(([k, t]) => sel.appendChild(h("option", { value: k, text: t })));
      const dettaglio = h("div", { class: "pg-sec" });
      c.appendChild(sel); c.appendChild(dettaglio);
      let fonti = { libreria: [], pratiche: [] };
      p.call("pagine_fonti").then((f) => { fonti = f || fonti; disegnaDettaglio(); }, () => {});
      const campi = {};
      function disegnaDettaglio() {
        vuota(dettaglio);
        const k = sel.value;
        if (k === "libreria" || k === "pratica") {
          const lista = k === "libreria" ? fonti.libreria : fonti.pratiche;
          const s = h("select", { class: "pg-campo", "aria-label": "Scegli" });
          (lista || []).forEach((x) => s.appendChild(h("option", { value: String(x.id), text: x.titolo || String(x.id) })));
          campi.ref = s; dettaglio.appendChild(s);
          if (!(lista || []).length) dettaglio.appendChild(h("div", { class: "pg-s", text: "Non c'è ancora niente da scegliere qui." }));
        } else if (k === "spese") {
          const m = h("input", { class: "pg-campo", type: "month", "aria-label": "Mese" });
          m.value = new Date().toISOString().slice(0, 7); campi.ref = m; dettaglio.appendChild(m);
        } else if (k === "testo") {
          const t = h("input", { class: "pg-campo", type: "text", placeholder: "Titolo", "aria-label": "Titolo" });
          const x = h("textarea", { class: "pg-campo", rows: "6", placeholder: "Testo della pagina", "aria-label": "Testo" });
          campi.titolo = t; campi.testo = x; dettaglio.appendChild(t); dettaglio.appendChild(x);
        }
        const vai = h("button", { class: "btn" }, "Avanti: anteprima");
        vai.addEventListener("click", () => {
          const s = { fonte: k };
          if (campi.ref && (k === "libreria" || k === "pratica" || k === "spese")) s.ref = campi.ref.value;
          if (k === "testo") { s.titolo = campi.titolo.value; s.testo = campi.testo.value; }
          chiudi(); creaDa(p, h, s, carica);
        });
        dettaglio.appendChild(h("div", { class: "pg-btns" }, [vai]));
      }
      sel.addEventListener("change", disegnaDettaglio);
      disegnaDettaglio();
    });
  }

  function impostazioni() {
    p._foglio("Impostazioni delle pagine", (c, chiudi) => {
      const base = h("input", { class: "pg-campo", type: "url", placeholder: "https://…ts.net:8443", "aria-label": "Indirizzo di base dei link" });
      base.value = (dati && dati.base_url) || "";
      const sv = h("button", { class: "btn" }, "Salva indirizzo");
      sv.addEventListener("click", async () => {
        try { await p.call("pagine_config", { base_url: base.value.trim(), conferma: true }); dire("Salvato."); carica(); } catch (e) { dire(e.message); }
      });
      const pub = h("label", { class: "pg-riga" }, h("input", { type: "checkbox", "aria-label": "Pagine pubbliche" }), h("span", { text: "Consenti pagine pubbliche (Funnel)" }));
      const cb = pub.querySelector("input"); cb.checked = !!(dati && dati.pubbliche);
      cb.addEventListener("change", async () => {
        const acceso = cb.checked;
        if (acceso) {
          const si = await p._conferma({ titolo: "Consentire pagine pubbliche?", conferma: "Consenti", pericolo: true, testo: "Chi ha il link potrà leggere la pagina da Internet, senza essere nella tua rete. Serve anche che tu abbia acceso Funnel su Tailscale. Le pagine pubbliche durano al massimo 3 giorni e non possono mostrare nomi, indirizzi, telefoni o importi." });
          if (!si) { cb.checked = false; return; }
        }
        try { await p.call("pagine_config", { pubbliche: acceso, conferma: true, conferma_pubblica: acceso }); carica(); } catch (e) { dire(e.message); cb.checked = !acceso; }
      });
      const tutte = h("button", { class: "btn plain" }, "Revoca tutti i link");
      tutte.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: "Revocare tutti i link?", conferma: "Revoca", pericolo: true, testo: "Nessuno potrà più aprire le pagine già condivise." });
        if (!si) return;
        try { await p.call("pagine_revoca", { tutte: true, conferma: true }); chiudi(); carica(); } catch (e) { dire(e.message); }
      });
      [h("div", { class: "pg-s", text: "Indirizzo di base: di solito quello di Tailscale Serve (https)." }), base, h("div", { class: "pg-btns" }, [sv]), pub, h("div", { class: "pg-btns" }, [tutte])].forEach((n) => c.appendChild(n));
    });
  }

  function disegna() {
    vuota(corpo);
    if (!dati) { corpo.appendChild(h("div", { class: "pg-vuoto", text: "Questa parte non è ancora disponibile sul tuo Lio." })); return; }
    const el = dati.pagine || [];
    if (!el.length) corpo.appendChild(h("div", { class: "pg-vuoto", text: "Nessuna pagina condivisa." }));
    el.slice(0, 30).forEach((v) => {
      const riga = h("div", { class: "pg-card" }, h("div", { class: "pg-t", text: v.titolo }), h("div", { class: "pg-s", text: etichettaStato(v) }));
      if (v.stato === "attiva") {
        const rv = h("button", { class: "btn plain" }, "Revoca link");
        rv.addEventListener("click", async () => {
          const si = await p._conferma({ titolo: "Revocare questo link?", conferma: "Revoca", pericolo: true, testo: "Chi lo ha non potrà più aprirlo." });
          if (!si) return;
          try { await p.call("pagine_revoca", { id: v.id, conferma: true }); carica(); } catch (e) { dire(e.message); }
        });
        riga.appendChild(h("div", { class: "pg-btns" }, [rv]));
      }
      corpo.appendChild(riga);
    });
    const nu = h("button", { class: "btn" }, "Nuova pagina"), im = h("button", { class: "btn plain" }, "Impostazioni");
    nu.addEventListener("click", () => {
      if (!dati.base_url) { dire("Prima imposta l'indirizzo di base dei link."); impostazioni(); return; }
      nuova();
    });
    im.addEventListener("click", impostazioni);
    corpo.appendChild(h("div", { class: "pg-card" }, h("div", { class: "pg-btns" }, [nu, im])));
  }
  carica();
  return { ricarica: carica };
}
