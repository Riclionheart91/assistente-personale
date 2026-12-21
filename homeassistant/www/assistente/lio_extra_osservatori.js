/* Osservatori di Lio («avvisami se...»), Piano delle azioni («Cosa farò nelle prossime ore») e Registro delle attività.
   Un osservatore LEGGE soltanto (pagine pubbliche, ricerche, stati di casa) e ti avvisa: non compra, non scrive, non accede con login.
   Nessun campo per carte o password. Se questo modulo manca, l'Assistente funziona lo stesso. */

export const CSS = `
.os-seg{display:flex;gap:4px;padding:3px;border-radius:var(--r-pill);background:var(--field);margin:0 0 10px}
.os-seg button{flex:1;border:none;border-radius:var(--r-pill);min-height:34px;background:transparent;color:var(--sub);font-weight:650}
.os-seg button[aria-selected="true"]{background:var(--card);color:var(--text);box-shadow:0 1px 4px rgba(0,0,0,.25)}
.os-riga{display:flex;gap:8px;align-items:center}.os-riga input,.os-riga select{flex:1;min-width:0}
.os-stato{display:inline-block;font-size:12px;font-weight:700;border-radius:var(--r-pill);padding:2px 8px;background:var(--chip);color:var(--chip-fg)}
.os-stato.on{background:var(--ok-bg);color:var(--ok-fg)}.os-stato.off{background:var(--warn-bg);color:var(--warn-fg)}
.os-nota{font-size:calc(12px * var(--ts,1));color:var(--sub)}
`;

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

export const TIPI_OSS = { pagina: "Pagina che cambia", parola: "Parola su una pagina", ricerca: "Ricerca sul web", casa: "Valore di casa" };
export const NOTA_LETTURA = "Gli osservatori leggono soltanto: pagine pubbliche, ricerche e (se vuoi) sensori di casa. Non fanno acquisti, non accedono con password e non scrivono niente.";
const CARTA = /\d[\d\s-]{11,}\d/;
const URL = /https?:\/\/[^\s<>"«»]+/i;

export const apribile = (u) => /^https?:\/\/[^\s@]+$/i.test(String(u || "")) && !/^https?:\/\/[^/]*@/i.test(String(u || ""));

export function frequenza(min) {
  const m = Number(min) || 0;
  if (m < 120) return "ogni " + m + " min";
  if (m < 2880) return "ogni " + Math.round(m / 60) + " ore";
  return "ogni " + Math.round(m / 1440) + " giorni";
}

export function quando(iso, ora) {
  if (!iso) return "—";
  const d = new Date(iso), n = ora ? new Date(ora) : new Date();
  if (isNaN(d)) return "—";
  const hh = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  const g = (x) => x.getFullYear() * 400 + x.getMonth() * 32 + x.getDate();
  if (g(d) === g(n)) return d <= n ? "adesso" : "alle " + hh;
  if (g(d) === g(n) + 1) return "domani alle " + hh;
  return d.getDate() + "/" + (d.getMonth() + 1) + " " + hh;
}

/* «avvisami se/quando ...» scritto in chat: ritorna gli argomenti (da mostrare in anteprima) o null. Mai con numeri lunghi (carte). */
export function rilevaOsserva(testo) {
  const t = String(testo || "").trim();
  if (t.length < 12 || t.length > 220 || CARTA.test(t)) return null;
  if (!/\b(?:avvisami|dimmi|fammi sapere|tienimi aggiornato|controlla)\b/i.test(t)) return null;
  const u = URL.exec(t);
  const url = u ? u[0].replace(/[?!.,;:)]+$/g, "") : "";
  const quote = /[«"“]([^»"”]{2,40})[»"”]/.exec(t);
  const nome = (s) => String(s || "").replace(/\s+/g, " ").trim().slice(0, 60);
  if (url && /\b(?:cambia|cambiat\w*|aggiorn\w*|novit\w*|modific\w*)\b/i.test(t) && !quote) {
    return { tipo: "pagina", url, nome: "Pagina " + url.replace(/^https?:\/\/(?:www\.)?/i, "").split(/[/?#]/)[0] };
  }
  const m = /\b(?:quando|se)\s+(?:compare|appare|esce|c'è|ci sono|arriva|torna|diventa)\s+(.{2,60}?)(?:\s+(?:su|sul|nel|nella|in)\s+https?:|\s*$|[?.!])/i.exec(t);
  const parola = quote ? quote[1] : (m ? nome(m[1]).split(" ").filter((w) => w.length > 3).slice(-1)[0] || nome(m[1]) : "");
  if (!parola) return null;
  if (url) return { tipo: "parola", url, parola: nome(parola), nome: nome(parola) + " su " + url.replace(/^https?:\/\/(?:www\.)?/i, "").split(/[/?#]/)[0] };
  const q = m ? nome(m[1]) : nome(parola);
  return { tipo: "ricerca", query: q, parola: nome(parola), nome: q };
}

export function argsCrea(v) {
  const o = { tipo: v.tipo, nome: String(v.nome || "").trim() };
  ["url", "parola", "query", "entita", "operatore", "quando"].forEach((k) => { const x = String(v[k] || "").trim(); if (x) o[k] = x; });
  if (v.soglia !== undefined && String(v.soglia).trim() !== "") o.soglia = String(v.soglia).trim();
  const og = parseInt(v.ogni_min, 10); if (og > 0) o.ogni_min = og;
  const sc = parseInt(v.scade_giorni, 10); if (sc > 0) o.scade_giorni = sc;
  return o;
}

/* anteprima + conferma, poi crea. Usata dal modulo e dalla chat. */
export async function creaConAnteprima(p, args, dire) {
  const a = await p.call("osserva_crea", { ...args, anteprima: true });
  const si = await p._conferma({ titolo: "Tenere d'occhio?", conferma: "Sì, avvisami", testo: (a && a.frase) || "Controllo e ti avviso." });
  if (!si) return null;
  const r = await p.call("osserva_crea", args);
  if (dire) dire("Fatto. " + ((r && r.frase) || ""));
  return r;
}

/* carta nella chat quando scrivi «avvisami se...» */
export function proponiOsserva(p, h, slot, testo, dire, dopo) {
  vuota(slot);
  const d = rilevaOsserva(testo);
  if (!d) return false;
  const ck = h("span", { class: "ck", "aria-hidden": "true", text: "✓" });
  const c = h("button", { class: "ch-card", "aria-pressed": "false", "aria-label": "Tieni d'occhio: " + d.nome }, ck,
    h("span", { class: "m" }, h("span", { class: "tt", text: "👁 Tieni d'occhio «" + d.nome.slice(0, 50) + "»" }),
      h("span", { class: "ss", text: "Ti mostro cosa controllerei, poi confermi tu. Leggo soltanto." })));
  c.addEventListener("click", async () => {
    if (c.getAttribute("aria-pressed") === "true") return;
    c.setAttribute("aria-pressed", "true");
    try { const r = await creaConAnteprima(p, argsCrea(d), dire); if (r && dopo) dopo(); } catch (e) { if (dire) dire(e.message || "Non riesco."); }
    c.setAttribute("aria-pressed", "false");
  });
  slot.appendChild(c);
  return true;
}

export function moduloOsservatori(p, h, box, opz) {
  opz = opz || {};
  const dire = opz.dire || (() => {});
  const radice = h("div", { class: "aq-sec" });
  const seg = h("div", { class: "os-seg", role: "tablist" });
  const corpo = h("div", { class: "ag-lista" });
  radice.appendChild(seg); radice.appendChild(corpo);
  radice.appendChild(h("div", { class: "os-nota", text: NOTA_LETTURA }));
  box.appendChild(radice);
  const SEZ = { osservatori: "Osservatori", piano: "Piano", registro: "Registro" };
  let sez = opz.sezione || "osservatori";

  const schede = () => {
    vuota(seg);
    Object.keys(SEZ).forEach((k) => {
      const b = h("button", { role: "tab", "aria-selected": k === sez ? "true" : "false" }, SEZ[k]);
      b.addEventListener("click", () => { sez = k; disegna(); });
      seg.appendChild(b);
    });
  };

  async function disegna() {
    schede(); vuota(corpo);
    try {
      if (sez === "osservatori") await vistaOsservatori();
      else if (sez === "piano") await vistaPiano();
      else await vistaRegistro();
    } catch (e) { corpo.appendChild(h("div", { class: "ag-vuoto", text: e.message || "Non riesco a leggere." })); }
  }

  async function vistaOsservatori() {
    const d = await p.call("osserva_elenco");
    corpo.appendChild(formNuovo(d));
    (d.osservatori || []).forEach((v) => {
      const stato = v.scaduto ? ["Scaduto", "off"] : v.attivo ? ["Attivo", "on"] : ["In pausa", "off"];
      const pausa = h("button", { class: "btn plain" }, v.attivo ? "Pausa" : "Riprendi");
      pausa.addEventListener("click", async () => { try { await p.call("osserva_imposta", { id: v.id, attivo: !v.attivo }); disegna(); } catch (e) { dire(e.message); } });
      const ora = h("button", { class: "btn plain" }, "Controlla ora");
      ora.addEventListener("click", async () => { ora.disabled = true; try { const r = await p.call("osserva_ora", { id: v.id }); dire(r.esito || "Fatto."); disegna(); } catch (e) { dire(e.message); ora.disabled = false; } });
      const t = h("button", { class: "btn plain" }, "Togli");
      t.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: "Togliere l'osservatore?", conferma: "Togli", pericolo: true, testo: v.nome });
        if (si) try { await p.call("osserva_togli", { id: v.id, conferma: true }); disegna(); } catch (e) { dire(e.message); }
      });
      corpo.appendChild(h("div", { class: "ag-card" },
        h("div", { class: "ag-t", text: v.nome }),
        h("div", { class: "ag-s" }, h("span", { class: "os-stato " + stato[1], text: stato[0] }), " " + (TIPI_OSS[v.tipo] || v.tipo) + " · " + frequenza(v.ogni_min)),
        h("div", { class: "ag-s", text: (v.ultimo_esito || "Non ancora controllato") + (v.avvisi ? " · " + v.avvisi + " avvisi" : "") }),
        h("div", { class: "ag-btns" }, v.scaduto ? [t] : [ora, pausa, t])));
    });
    if (!(d.osservatori || []).length) corpo.appendChild(h("div", { class: "ag-vuoto", text: "Nessun osservatore. Aggiungine uno qui sopra, o scrivi in chat «avvisami quando…»." }));
    const c = d.config || {};
    corpo.appendChild(h("div", { class: "os-nota", text: "Massimo " + (c.controlli_giorno || 0) + " controlli al giorno in tutto, mai più spesso di ogni " + ((d.limiti || {}).intervallo_min || 30) + " minuti." + (c.attivo === false ? " Al momento sono fermi." : "") }));
    const sw = h("button", { class: "btn plain" }, c.attivo === false ? "Riaccendi gli osservatori" : "Ferma tutti gli osservatori");
    sw.addEventListener("click", async () => {
      const si = await p._conferma({ titolo: c.attivo === false ? "Riaccendere?" : "Fermare tutti?", conferma: "Sì", testo: "Puoi cambiarlo quando vuoi." });
      if (si) try { await p.call("osserva_config", { attivo: c.attivo === false, conferma: true }); disegna(); } catch (e) { dire(e.message); }
    });
    corpo.appendChild(h("div", { class: "ag-btns" }, sw));
  }

  function formNuovo(d) {
    const tipi = (d.tipi || ["pagina", "parola", "ricerca"]);
    let tipo = tipi[0];
    const campi = {};
    const inp = (k, ph, label) => { const i = h("input", { class: "ag-campo", type: "text", "aria-label": label || ph, placeholder: ph, autocomplete: "off" }); campi[k] = i; return i; };
    const sel = h("select", { class: "ag-campo", "aria-label": "Cosa vuoi tenere d'occhio" }, tipi.map((k) => h("option", { value: k }, TIPI_OSS[k] || k)));
    const zona = h("div", { class: "ag-card" });
    const ridisegna = () => {
      vuota(zona);
      zona.appendChild(sel);
      zona.appendChild(inp("nome", "Come lo chiami (facoltativo)", "Nome"));
      if (tipo === "pagina" || tipo === "parola") zona.appendChild(inp("url", "https://… (pagina pubblica, senza login)", "Indirizzo della pagina"));
      if (tipo === "ricerca") zona.appendChild(inp("query", "Cosa cerco sul web", "Cosa cercare"));
      if (tipo === "parola" || tipo === "ricerca") zona.appendChild(inp("parola", "Parola da aspettare", "Parola"));
      if (tipo === "casa") {
        zona.appendChild(inp("entita", "Sensore, es. sensor.salotto_temperatura", "Sensore"));
        zona.appendChild(h("div", { class: "os-riga" }, inp("operatore", "> < >= <= ==", "Confronto"), inp("soglia", "Soglia", "Soglia")));
      }
      const ok = h("button", { class: "btn" }, "Tieni d'occhio");
      ok.addEventListener("click", async () => {
        const v = { tipo }; Object.keys(campi).forEach((k) => { v[k] = campi[k].value; });
        if (!v.nome) v.nome = v.parola || v.query || v.entita || (v.url || "").replace(/^https?:\/\/(?:www\.)?/i, "").split(/[/?#]/)[0];
        try { const r = await creaConAnteprima(p, argsCrea(v), dire); if (r) disegna(); } catch (e) { dire(e.message); }
      });
      zona.appendChild(h("div", { class: "ag-btns" }, ok));
      sel.value = tipo;
    };
    sel.addEventListener("change", () => { tipo = sel.value; ridisegna(); });
    ridisegna();
    return zona;
  }

  async function vistaPiano() {
    const d = await p.call("piano_azioni", { ore: 12 });
    corpo.appendChild(h("div", { class: "ag-t", text: "Cosa farò nelle prossime ore" }));
    if (d.nota) corpo.appendChild(h("div", { class: "os-nota", text: d.nota }));
    if (!(d.voci || []).length) corpo.appendChild(h("div", { class: "ag-vuoto", text: "Niente in programma: non ho controlli né cose che aspettano te." }));
    (d.voci || []).forEach((v) => {
      const bt = [];
      if ((v.azioni || []).includes("rimanda")) {
        const r = h("button", { class: "btn plain" }, "Rimanda di 4 ore");
        r.addEventListener("click", async () => { try { await p.call("piano_voce", { id: v.id, azione: "rimanda", minuti: 240 }); disegna(); } catch (e) { dire(e.message); } });
        bt.push(r);
      }
      if ((v.azioni || []).includes("ferma")) {
        const f = h("button", { class: "btn plain" }, "Ferma");
        f.addEventListener("click", async () => { try { await p.call("piano_voce", { id: v.id, azione: "ferma" }); disegna(); } catch (e) { dire(e.message); } });
        bt.push(f);
      }
      corpo.appendChild(h("div", { class: "ag-card" }, h("div", { class: "ag-t", text: v.titolo }),
        h("div", { class: "ag-s", text: (v.tipo === "attesa" ? "Aspetta te" : quando(v.quando, d.ora)) + (v.nota ? " · " + v.nota : "") }),
        bt.length ? h("div", { class: "ag-btns" }, bt) : null));
    });
  }

  async function vistaRegistro() {
    const filtri = { conn: "", esito: "", q: "" };
    const barra = h("div", { class: "ag-card" });
    const lista = h("div");
    const q = h("input", { class: "ag-campo", type: "search", "aria-label": "Cerca nel registro", placeholder: "Cerca nel registro" });
    const conn = h("select", { class: "ag-campo", "aria-label": "Connessione" }, [h("option", { value: "" }, "Tutte le connessioni")]);
    const esito = h("select", { class: "ag-campo", "aria-label": "Esito" }, [["", "Tutti gli esiti"], ["ok", "Consentite"], ["negato", "Negate"]].map((x) => h("option", { value: x[0] }, x[1])));
    barra.appendChild(q); barra.appendChild(h("div", { class: "os-riga" }, conn, esito));
    corpo.appendChild(barra); corpo.appendChild(lista);
    let noto = false;
    const carica = async () => {
      const d = await p.call("registro_attivita", { conn: filtri.conn || undefined, esito: filtri.esito || undefined, q: filtri.q || undefined, giorni: 30, limite: 80 });
      if (!noto) { (d.connessioni || []).forEach((c) => conn.appendChild(h("option", { value: c }, c))); noto = true; }
      vuota(lista);
      if (!(d.righe || []).length) lista.appendChild(h("div", { class: "ag-vuoto", text: "Niente nel registro con questi filtri." }));
      (d.righe || []).forEach((r) => lista.appendChild(h("div", { class: "ag-card" },
        h("div", { class: "ag-t", text: (r.esito === "ok" ? "✓ " : "✕ ") + r.comando }),
        h("div", { class: "ag-s", text: String(r.quando || "").replace("T", " ").slice(0, 16) + " · " + (r.conn || "—") + (r.nota ? " · " + r.nota : "") }))));
    };
    q.addEventListener("input", () => { filtri.q = q.value; carica().catch(() => {}); });
    conn.addEventListener("change", () => { filtri.conn = conn.value; carica().catch(() => {}); });
    esito.addEventListener("change", () => { filtri.esito = esito.value; carica().catch(() => {}); });
    await carica();
  }

  disegna();
  return disegna;
}
