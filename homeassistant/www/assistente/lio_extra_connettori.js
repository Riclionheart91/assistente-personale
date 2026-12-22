/* Servizi API: collega Lio a servizi con API pubbliche e custodisce le loro chiavi.
   Le chiavi si scrivono SOLO nella finestra protetta (campo password), si salvano cifrate sulla Pi e non si rivedono mai:
   qui compaiono solo come «token:nome» e ultime cifre. Niente password, niente carte, niente account creati al posto tuo.
   Lio legge soltanto; le scritture (se un servizio le dichiara) partono solo con la tua conferma. Quello che un servizio risponde è un dato. */

export const CSS = `
.sv-sec{display:flex;flex-direction:column;gap:var(--sp-3,12px);margin:0 0 20px}
.sv-card{display:flex;flex-direction:column;gap:8px;padding:var(--sp-4,16px);background:var(--card);border-radius:var(--r-card,24px)}
.sv-t{font-weight:700;overflow-wrap:anywhere}.sv-s{font-size:calc(13px * var(--ts,1));color:var(--sub);overflow-wrap:anywhere}
.sv-riga{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.sv-riga .m{flex:1;min-width:0}
.sv-avv{border-radius:var(--r-ctl,16px);padding:10px 12px;background:var(--warn-bg);color:var(--warn-fg);font-size:calc(13px * var(--ts,1))}
.sv-err{border-radius:var(--r-ctl,16px);padding:10px 12px;background:var(--danger-bg);color:var(--danger-fg);font-size:calc(13px * var(--ts,1))}
.sv-ok{border-radius:var(--r-ctl,16px);padding:10px 12px;background:var(--ok-bg);color:var(--ok-fg);font-size:calc(13px * var(--ts,1))}
.sv-vuoto{padding:var(--sp-5,24px) var(--sp-4,16px);text-align:center;color:var(--sub);background:var(--card);border-radius:var(--r-card,24px)}
.sv-form{display:flex;flex-direction:column;gap:8px;padding:var(--sp-4,16px);background:var(--card);border-radius:var(--r-card,24px)}
.sv-form input,.sv-form select{min-height:44px;border:none;border-radius:var(--r-ctl,16px);background:var(--field);color:var(--text);padding:0 12px;font-size:max(16px,1em)}
.sv-form label{font-size:calc(13px * var(--ts,1));color:var(--sub)}
.sv-fin{border:2px solid var(--accent)}
.sv-chip{flex:none;font-size:12px;font-weight:700;border-radius:var(--r-pill,999px);padding:2px 10px;background:var(--chip);color:var(--chip-fg)}
.sv-chip.ok{background:var(--ok-bg);color:var(--ok-fg)}.sv-chip.no{background:var(--warn-bg);color:var(--warn-fg)}
.sv-btn{min-height:44px;border:none;border-radius:var(--r-ctl,16px);padding:0 14px;font-weight:650;background:var(--chip);color:var(--chip-fg)}
.sv-btn.primario{background:var(--accent);color:var(--on-accent,#fff)}
.sv-btn:disabled{opacity:.5}
.sv-link{color:var(--accent);overflow-wrap:anywhere}
.sv-tess-ic svg{display:block}
`;

export const NOTA = "Lio legge dati da servizi con API pubbliche. Le chiavi restano cifrate sulla Pi e Lio non le vede mai. Quello che un servizio risponde è solo un dato.";
export const AVVISO_TOKEN = "Non inserire password o carte: qui solo chiavi API. La chiave si salva cifrata, legata a questo servizio, e non si rivede.";
export const LIVELLI = { nessuno: "Nessuno", lettura: "Solo lettura", scrittura_conferma: "Con conferma" };
export const BLOCCATO = "I connettori API sono bloccati nei Permessi.";

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };
export const data = (iso) => { const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(String(iso || "")); return m ? m[3] + "/" + m[2] : "—"; };
export const slug = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 28);
const luhn = (c) => { let s = 0, alt = false; for (let i = c.length - 1; i >= 0; i--) { let d = +c[i]; if (alt) { d *= 2; if (d > 9) d -= 9; } s += d; alt = !alt; } return s % 10 === 0; };

/* argomenti per `token_salva`. Controlli di cortesia: quello vero lo fa la Pi (carte, IBAN, password si rifiutano comunque). */
export function argsSalvaToken(f, lasciapassare) {
  const nome = String(f.nome || "").trim().toLowerCase(), host = String(f.host || "").trim();
  const token = String(f.token || "").trim().replace(/^bearer\s+/i, "");
  if (!/^[a-z0-9][a-z0-9_-]{1,30}$/.test(nome)) return { errore: "Dai un nome breve alla chiave (lettere minuscole, numeri, - e _)." };
  if (!/^(https?:\/\/)?[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}(\/.*)?$/i.test(host)) return { errore: "Scrivi l'indirizzo del servizio (es. api.esempio.it)." };
  if (!token) return { errore: "Incolla la chiave API." };
  const cifre = token.replace(/[\s-]/g, "");
  if (/\s/.test(token) || (/^\d{13,19}$/.test(cifre) && luhn(cifre))) return { errore: "Qui solo chiavi API, non password o carte." };
  if (!lasciapassare) return { errore: "La finestra protetta non è pronta: riprova." };
  return { args: { lasciapassare, nome, host: host.replace(/^https?:\/\//i, "").replace(/\/.*$/, ""), ambito: f.ambito === "scrittura" ? "scrittura" : "lettura", token, conferma: true } };
}

/* definizione scritta a mano: una operazione di sola lettura */
export function definizioneManuale(f) {
  const nome = String(f.nome || "").trim(), url = String(f.url || "").trim(), perc = String(f.percorso || "").trim();
  const id = slug(nome);
  if (nome.length < 2 || id.length < 2) return { errore: "Dai un nome al servizio." };
  if (!/^https:\/\/[^\s?#@]+$/i.test(url)) return { errore: "L'indirizzo base deve essere https (es. https://api.esempio.it/v1)." };
  if (!/^\/[A-Za-z0-9._~\-\/]*$/.test(perc) || perc.includes("..") || perc.includes("//")) return { errore: "Il percorso parte con / (es. /risorse), senza parametri." };
  const par = String(f.parametri || "").split(",").map((x) => x.trim()).filter(Boolean);
  if (par.some((x) => !/^[A-Za-z][A-Za-z0-9_.-]{0,40}$/.test(x)) || par.length > 8) return { errore: "I parametri sono nomi semplici separati da virgola." };
  const tipo = f.auth === "header" ? "header" : f.auth === "bearer" ? "bearer" : "nessuna";
  const auth = { tipo };
  if (tipo === "header") { const n = String(f.header || "").trim(); if (!/^[A-Za-z][A-Za-z0-9-]{0,40}$/.test(n)) return { errore: "Scrivi il nome dell'intestazione (es. X-Api-Key)." }; auth.nome = n; }
  return { def: { id, nome, url_base: url.replace(/\/+$/, ""), auth, operazioni: [{ id: "leggi", metodo: "GET", percorso: perc, descrizione: "Lettura",
    parametri: par.map((n) => ({ nome: n, tipo: "testo", max_len: 200 })) }] }, serveToken: tipo !== "nessuna" };
}

export function riepilogoServizio(c) {
  const letture = (c.operazioni || []).filter((o) => !o.scrittura).length, scritture = (c.operazioni || []).filter((o) => o.scrittura).length;
  return { titolo: c.nome, host: c.host, sotto: c.host + " · " + letture + (letture === 1 ? " lettura" : " letture") + (scritture ? " · " + scritture + (scritture === 1 ? " scrittura (con conferma)" : " scritture (con conferma)") : "") };
}

/* stato della tessera nell'hub: puro */
export function tessera(st) {
  if (!st) return { stato: "configurare", info: "Chiavi e servizi con API pubbliche" };
  const n = (st.connettori || []).length, t = (st.token || []).length;
  if (st.permesso === "nessuno") return { stato: "configurare", info: "Bloccati nei Permessi" };
  return { stato: n || t ? "collegato" : "configurare", info: n + (n === 1 ? " servizio" : " servizi") + " · " + t + (t === 1 ? " chiave" : " chiavi") };
}

/* ---- schermata ---------------------------------------------------------- */
export function montaServizi(p, h, box, opz) {
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const radice = h("div", { class: "sv-sec" });
  const corpo = h("div", { class: "sv-sec" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Servizi API" }));
  radice.appendChild(corpo);
  radice.appendChild(h("div", { class: "sv-s", text: NOTA }));
  box.appendChild(radice);
  let st = null, errore = "", finestra = null, aggiungi = false, manuale = false, cerca = "", lavoro = "", conferma = null;

  const carica = async () => {
    try { st = await p.call("servizi_api_stato"); errore = ""; } catch (e) { st = null; errore = (e && e.message) || "Non riesco a leggere i servizi."; }
    disegna();
  };
  const esegui = async (cmd, a, ok) => {
    try { const r = await p.call(cmd, a); if (ok) dire(ok); return r; } catch (e) { errore = e.message || "Non è andata."; dire(errore); return null; } finally { await carica(); }
  };
  const bottone = (testo, fn, cls) => { const b = h("button", { class: "sv-btn " + (cls || ""), type: "button", text: testo }); b.addEventListener("click", fn); return b; };
  const due = (id, testo, fn) => bottone(conferma === id ? "Tocca ancora per confermare" : testo, () => { if (conferma !== id) { conferma = id; disegna(); return; } conferma = null; fn(); });

  /* finestra protetta: il lasciapassare nasce qui e vale una volta; il campo si svuota sempre */
  async function apriFinestra(o) {
    try { const r = await p.call("token_finestra_apri"); finestra = Object.assign({ lasciapassare: r && r.lasciapassare }, o); } catch (e) { dire(e.message || "Non riesco ad aprire la finestra protetta."); finestra = null; }
    disegna();
  }
  function finestraProtetta() {
    const f = { nome: finestra.nome || "", host: finestra.host || "", ambito: "lettura", token: "" };
    const campo = (k, et, tipo, extra) => { const i = h("input", Object.assign({ type: tipo || "text", "aria-label": et, placeholder: et, autocomplete: "off", autocapitalize: "off", spellcheck: "false", value: f[k] }, extra || {})); i.value = f[k]; i.addEventListener("input", () => { f[k] = i.value; }); return i; };
    const nome = campo("nome", "Nome della chiave (es. todoist)"), host = campo("host", "Servizio (es. api.esempio.it)");
    const tok = campo("token", "Chiave API", "password", { "data-lpignore": "true", name: "chiave-api-lio" });
    const amb = h("select", { "aria-label": "Cosa può fare questa chiave" });
    [["lettura", "Solo lettura"], ["scrittura", "Anche scrittura"]].forEach(([v, t]) => amb.appendChild(h("option", { value: v, text: t })));
    amb.addEventListener("change", () => { f.ambito = amb.value; });
    const msg = h("div", { class: "sv-err", role: "alert", hidden: "" });
    const vai = bottone("Salva la chiave", async () => {
      const r = argsSalvaToken(f, finestra.lasciapassare);
      if (r.errore) { msg.textContent = r.errore; msg.removeAttribute("hidden"); return; }
      vai.disabled = true;
      let esito = null;
      try { esito = await p.call("token_salva", r.args); }
      catch (e) { msg.textContent = e.message || "Non l'ho salvata."; msg.removeAttribute("hidden"); }
      finally { tok.value = ""; f.token = ""; r.args.token = ""; vai.disabled = false; }
      if (!esito) {      /* il lasciapassare si consuma sempre: ne serve uno nuovo, senza perdere il messaggio */
        try { const r2 = await p.call("token_finestra_apri"); finestra.lasciapassare = r2 && r2.lasciapassare; } catch (e) { /* ok */ }
        return;
      }
      const dopo = finestra.dopo, rif = esito.token && esito.token.rif;
      finestra = null; dire("Chiave salvata (cifrata).");
      if (dopo) await dopo(rif);
      await carica();
    }, "primario");
    return h("div", { class: "sv-form sv-fin", role: "dialog", "aria-modal": "true", "aria-label": "Finestra protetta per la chiave" },
      h("div", { class: "sv-t", text: "Finestra protetta" }), h("div", { class: "sv-avv", role: "note", text: AVVISO_TOKEN }),
      nome, host, amb, tok, msg, h("div", { class: "sv-riga" }, vai, bottone("Annulla", () => { tok.value = ""; finestra = null; disegna(); })));
  }

  function permesso() {
    const sel = h("select", { "aria-label": "Cosa può fare Lio con i servizi API" });
    Object.keys(LIVELLI).forEach((k) => { const o = h("option", { value: k, text: LIVELLI[k] }); if (k === (st.permesso === "lettura_proposta" ? "lettura" : st.permesso)) o.selected = true; sel.appendChild(o); });
    sel.addEventListener("change", () => esegui("permessi_imposta", { connessione: "connettori", livello: sel.value, conferma: true }, "Fatto."));
    return h("div", { class: "sv-card" }, h("div", { class: "sv-t", text: "Cosa può fare Lio" }), sel,
      h("div", { class: "sv-s", text: "Nessuno: non chiama nessun servizio. Solo lettura: legge dati. Con conferma: può anche scrivere, ma solo se lo confermi tu." }));
  }

  function servizio(c) {
    const r = riepilogoServizio(c);
    const card = h("div", { class: "sv-card" }, h("div", { class: "sv-riga" }, h("div", { class: "m" }, h("div", { class: "sv-t", text: r.titolo }), h("div", { class: "sv-s", text: r.sotto })),
      h("span", { class: "sv-chip " + (c.auth === "nessuna" ? "ok" : (c.token ? "ok" : "no")), text: c.auth === "nessuna" ? "Senza chiave" : (c.token ? "Chiave collegata" : "Manca la chiave") })));
    if (c.descrizione) card.appendChild(h("div", { class: "sv-s", text: c.descrizione }));
    const az = h("div", { class: "sv-riga" });
    if (c.token) az.appendChild(bottone("Prova", async () => { const n = c.token.replace(/^token:/, ""); lavoro = n; disegna(); const r2 = await esegui("token_prova", { nome: n }); lavoro = ""; if (r2) dire(r2.messaggio || "Funziona."); disegna(); }));
    if (c.propri) az.appendChild(due("togli-" + c.id, "Togli", () => esegui("servizio_api_togli", { id: c.id, conferma: true }, "Servizio tolto.")));
    if (az.firstChild) card.appendChild(az);
    return card;
  }

  function chiave(t) {
    return h("div", { class: "sv-card" }, h("div", { class: "sv-t", text: t.rif }),
      h("div", { class: "sv-s", text: t.host + " · " + (t.ambito === "scrittura" ? "anche scrittura" : "solo lettura") + " · " + t.mascherato + " · salvata il " + data(t.creato) }),
      h("div", { class: "sv-riga" }, due("elimina-" + t.nome, "Elimina", () => esegui("token_elimina", { nome: t.nome, conferma: true }, "Chiave eliminata."))));
  }

  function aggiungiDopoToken(extra, rif) { return esegui("servizio_api_aggiungi", Object.assign({ conferma: true, token_rif: rif }, extra), "Servizio aggiunto."); }

  function proposta(pr) {
    const b = pr.bozza;
    const card = h("div", { class: "sv-card" }, h("div", { class: "sv-t", text: "Proposta: " + pr.servizio }));
    if (b) {
      card.appendChild(h("div", { class: "sv-s", text: "Indirizzo: " + b.host + ". Verifica che sia quello del servizio." }));
      (b.operazioni || []).forEach((o) => card.appendChild(h("div", { class: "sv-s", text: "Legge: " + (o.descrizione || o.id) })));
      card.appendChild(h("div", { class: "sv-s", text: pr.token_serve ? "Serve una chiave. " + (pr.token_dove || "Si crea nel pannello del servizio: la crei tu.") : "Non serve nessuna chiave." }));
    }
    card.appendChild(h("div", { class: pr.bozza ? "sv-s" : "sv-avv", text: pr.nota || "" }));
    (pr.fonti || []).slice(0, 3).forEach((f) => card.appendChild(h("div", { class: "sv-s" }, h("a", { class: "sv-link", href: f.url, target: "_blank", rel: "noopener noreferrer", text: f.titolo || f.url }))));
    const az = h("div", { class: "sv-riga" });
    if (b) az.appendChild(bottone(pr.token_serve ? "Aggiungi e inserisci la chiave" : "Aggiungi", async () => {
      if (!pr.token_serve) { await esegui("servizio_api_aggiungi", { proposta: pr.id, conferma: true }, "Servizio aggiunto."); return; }
      await apriFinestra({ nome: b.id, host: b.host, dopo: (rif) => aggiungiDopoToken({ proposta: pr.id }, rif) });
    }, "primario"));
    else az.appendChild(bottone("Aggiungi a mano", () => { manuale = true; aggiungi = true; disegna(); }));
    az.appendChild(bottone("Scarta", () => esegui("proposta_servizio_scarta", { id: pr.id })));
    card.appendChild(az);
    return card;
  }

  function moduloAggiungi() {
    const cerc = h("input", { type: "text", "aria-label": "Nome del servizio", placeholder: "A quale servizio vuoi collegarti? (es. Todoist)", autocomplete: "off", value: cerca });
    cerc.addEventListener("input", () => { cerca = cerc.value; });
    const vai = bottone("Cerca la documentazione", async () => {
      if (cerca.trim().length < 2) { dire("Scrivi il nome del servizio."); return; }
      vai.disabled = true; lavoro = "cerca"; disegna();
      const r = await esegui("connettore_proponi", { servizio: cerca.trim() });
      lavoro = "";
      if (r && r.serve_consenso) dire("Aspetto il tuo ok nel Controllo di uscita.");
      else if (r) { cerca = ""; aggiungi = false; }
      disegna();
    }, "primario");
    const f = h("div", { class: "sv-form" }, h("div", { class: "sv-t", text: "Aggiungi un servizio" }),
      h("div", { class: "sv-s", text: "Cerco la documentazione pubblica e ti preparo una proposta. Non creo account, non accetto termini e non inserisco chiavi al posto tuo." }),
      cerc, vai, bottone("Preferisco scriverlo a mano", () => { manuale = true; disegna(); }));
    return f;
  }

  function moduloManuale() {
    const f = { auth: "bearer" };
    const c = (k, ph, extra) => { const i = h("input", Object.assign({ type: "text", "aria-label": ph, placeholder: ph, autocomplete: "off", autocapitalize: "off" }, extra || {})); i.addEventListener("input", () => { f[k] = i.value; }); return i; };
    const sel = h("select", { "aria-label": "Come si autentica" });
    [["bearer", "Chiave come «Bearer»"], ["header", "Chiave in un'intestazione"], ["nessuna", "Nessuna chiave"]].forEach(([v, t]) => sel.appendChild(h("option", { value: v, text: t })));
    sel.addEventListener("change", () => { f.auth = sel.value; });
    const msg = h("div", { class: "sv-err", role: "alert", hidden: "" });
    const vai = bottone("Continua", async () => {
      const r = definizioneManuale(f);
      if (r.errore) { msg.textContent = r.errore; msg.removeAttribute("hidden"); return; }
      manuale = false; aggiungi = false;
      if (!r.serveToken) { await esegui("servizio_api_aggiungi", { definizione: r.def, conferma: true }, "Servizio aggiunto."); return; }
      const host = r.def.url_base.replace(/^https:\/\//, "").replace(/\/.*$/, "");
      await apriFinestra({ nome: r.def.id, host, dopo: (rif) => aggiungiDopoToken({ definizione: r.def }, rif) });
    }, "primario");
    return h("div", { class: "sv-form" }, h("div", { class: "sv-t", text: "Servizio scritto a mano" }), h("div", { class: "sv-s", text: "Una operazione di sola lettura, dalla documentazione ufficiale del servizio." }),
      c("nome", "Nome (es. Todoist)"), c("url", "Indirizzo base https://…", { type: "url", inputmode: "url" }), c("percorso", "Percorso da leggere (es. /tasks)"), c("parametri", "Parametri facoltativi, separati da virgola"),
      sel, c("header", "Nome dell'intestazione (solo se serve, es. X-Api-Key)"), msg, h("div", { class: "sv-riga" }, vai, bottone("Annulla", () => { manuale = false; aggiungi = false; disegna(); })));
  }

  function disegna() {
    vuota(corpo);
    if (errore) corpo.appendChild(h("div", { class: "sv-err", role: "alert", text: errore }));
    if (!st) { if (!errore) corpo.appendChild(h("div", { class: "sv-vuoto", role: "status", text: "Un attimo…" })); else corpo.appendChild(bottone("Riprova", carica)); return; }
    if (lavoro) corpo.appendChild(h("div", { class: "sv-s", role: "status", "aria-live": "polite", text: lavoro === "cerca" ? "Cerco la documentazione…" : "Provo la chiave…" }));
    corpo.appendChild(permesso());
    if (st.permesso === "nessuno") corpo.appendChild(h("div", { class: "sv-avv", role: "note", text: BLOCCATO + " Scegli «Solo lettura» per usare i servizi." }));
    if (st.archivio && !st.archivio.disponibile) corpo.appendChild(h("div", { class: "sv-avv", role: "note", text: "Le chiavi non si possono salvare: " + (st.archivio.motivo || "archivio non disponibile") }));
    corpo.appendChild(h("div", { class: "eyebrow", text: "Servizi" }));
    if (!(st.connettori || []).length) corpo.appendChild(h("div", { class: "sv-vuoto", role: "status", text: "Nessun servizio ancora." }));
    (st.connettori || []).forEach((c) => corpo.appendChild(servizio(c)));
    (st.proposte || []).forEach((pr) => corpo.appendChild(proposta(pr)));
    if (finestra) corpo.appendChild(finestraProtetta());
    else if (manuale) corpo.appendChild(moduloManuale());
    else if (aggiungi) corpo.appendChild(moduloAggiungi());
    else corpo.appendChild(bottone("Aggiungi servizio", () => { aggiungi = true; disegna(); }, "primario"));
    corpo.appendChild(h("div", { class: "eyebrow", text: "Chiavi" }));
    if (!(st.token || []).length) corpo.appendChild(h("div", { class: "sv-vuoto", role: "status", text: "Nessuna chiave salvata." }));
    (st.token || []).forEach((t) => corpo.appendChild(chiave(t)));
    if (!finestra && st.archivio && st.archivio.disponibile) corpo.appendChild(bottone("Aggiungi una chiave", () => apriFinestra({})));
    const reg = st.registro || [];
    if (reg.length) {
      corpo.appendChild(h("div", { class: "eyebrow", text: "Ultime attività" }));
      reg.slice(0, 5).forEach((v) => corpo.appendChild(h("div", { class: "sv-s", text: data(v.quando) + " · " + v.dettaglio })));
    }
  }
  carica();
  return { ricarica: carica };
}

/* ---- tessera nell'hub Integrazioni, senza toccare lio_extra_muse.js ------------ */
const NS = "http://www.w3.org/2000/svg";
function icona() {
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("width", "24"); s.setAttribute("height", "24"); s.setAttribute("fill", "none");
  s.setAttribute("stroke", "currentColor"); s.setAttribute("stroke-width", "1.8"); s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round"); s.setAttribute("aria-hidden", "true");
  ["M8 9l-4 3 4 3", "M16 9l4 3-4 3", "M13.5 6l-3 12"].forEach((d) => { const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); s.appendChild(p); });
  return s;
}
const hh = (tag, at, ...fig) => {
  const e = document.createElement(tag);
  for (const k of Object.keys(at || {})) { const v = at[k]; if (v === null || v === undefined || v === false) continue; if (k === "class") e.className = v; else if (k === "text") e.textContent = String(v); else if (k.slice(0, 2) === "on" && typeof v === "function") e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? "" : String(v)); }
  fig.forEach((f) => { if (f) e.appendChild(typeof f === "string" ? document.createTextNode(f) : f); });
  return e;
};
const STATI = { collegato: "Collegato", configurare: "Da configurare" };

/* Aggiunge la sezione «Servizi API» sotto la griglia dell'hub (una volta sola). `hub` e' il contenitore .mu-hub esterno. */
export function agganciaHub(p, hub, mk) {
  mk = mk || hh;
  if (!hub || (hub.getAttribute && hub.getAttribute("data-servizi-api"))) return false;
  const nota = hub.querySelector ? hub.querySelector(".mu-nota") : null;
  if (!nota) return false;
  hub.setAttribute("data-servizi-api", "1");
  const sub = mk("span", { class: "mu-i", text: "Chiavi e servizi con API pubbliche" });
  const stato = mk("span", { class: "mu-stato-b configurare", text: STATI.configurare });
  const ic = mk("span", { class: "mu-ic sv-tess-ic", "aria-hidden": "true" });
  try { ic.appendChild(icona()); } catch (e) { /* senza DOM vero (test) */ }
  const tess = mk("button", { class: "mu-tessera", type: "button", role: "listitem", "aria-label": "Servizi API. Tocca per aprire.",
    onclick: () => apri(p, mk) }, ic, mk("span", { class: "mu-n", text: "Servizi API" }), stato, sub);
  const sez = mk("section", { class: "mu-cat", "aria-label": "Servizi API" }, mk("div", { class: "mu-tit", text: "Servizi API" }), mk("div", { class: "mu-griglia", role: "list" }, tess));
  hub.insertBefore(sez, nota);
  Promise.resolve().then(() => p.call("servizi_api_stato")).then((st) => {
    const t = tessera(st);
    stato.className = "mu-stato-b " + t.stato; stato.textContent = STATI[t.stato]; sub.textContent = t.info;
    tess.setAttribute("aria-label", "Servizi API, " + STATI[t.stato] + ". Tocca per aprire.");
  }).catch(() => {});
  return true;
}
function apri(p, mk) {
  if (!p._foglio) return;
  p._foglio("Servizi API", (cp) => montaServizi(p, mk, cp));
}

export function installa(p, W) {
  const radice = p && p.shadowRoot;
  if (!radice || typeof MutationObserver !== "function") return;
  const scansiona = () => { try { radice.querySelectorAll(".mu-hub").forEach((hub) => { if (hub.querySelector(".mu-nota") && hub.querySelector(".mu-cerca")) agganciaHub(p, hub); }); } catch (e) { /* il resto di Lio funziona lo stesso */ } };
  new MutationObserver(scansiona).observe(radice, { childList: true, subtree: true });
  scansiona();
}
