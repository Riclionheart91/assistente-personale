// Interfaccia dei Servizi API. Uso: node tests/connettori_ui.mjs   (valori FINTI: nessuna rete, nessun segreto vero)
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
import fs from "node:fs";
const dir = path.resolve("homeassistant/www/assistente");
const M = await import(pathToFileURL(path.join(dir, "lio_extra_connettori.js")).href);
const TOKEN = "TOKEN-DI-PROVA-0123456789abcdef";

// ---- funzioni pure
assert.match(M.AVVISO_TOKEN, /Non inserire password o carte/);
assert.equal(M.slug("Todoist — API v2"), "todoist-api-v2");
assert.ok(M.argsSalvaToken({ nome: "A", host: "api.esempio.it", token: TOKEN }, "lp").errore, "nome troppo corto");
assert.ok(M.argsSalvaToken({ nome: "prova", host: "localhost", token: TOKEN }, "lp").errore, "host non valido");
assert.ok(M.argsSalvaToken({ nome: "prova", host: "api.esempio.it", token: "" }, "lp").errore, "serve il token");
assert.ok(M.argsSalvaToken({ nome: "prova", host: "api.esempio.it", token: TOKEN }, "").errore, "serve il lasciapassare");
assert.match(M.argsSalvaToken({ nome: "prova", host: "api.esempio.it", token: "4111 1111 1111 1111" }, "lp").errore, /non password o carte/);
assert.match(M.argsSalvaToken({ nome: "prova", host: "api.esempio.it", token: "la mia password lunga" }, "lp").errore, /non password o carte/);
assert.deepEqual(M.argsSalvaToken({ nome: " Prova ", host: "https://api.esempio.it/v1", token: " Bearer " + TOKEN + " ", evil: "x", ambito: "scrittura" }, "lp").args,
  { lasciapassare: "lp", nome: "prova", host: "api.esempio.it", ambito: "scrittura", token: TOKEN, conferma: true });
assert.equal(M.argsSalvaToken({ nome: "prova", host: "api.esempio.it", token: TOKEN, ambito: "boh" }, "lp").args.ambito, "lettura");

assert.ok(M.definizioneManuale({ nome: "X", url: "https://api.esempio.it", percorso: "/a" }).errore);
assert.ok(M.definizioneManuale({ nome: "Esempio", url: "http://api.esempio.it", percorso: "/a" }).errore, "solo https");
assert.ok(M.definizioneManuale({ nome: "Esempio", url: "https://u:p@api.esempio.it", percorso: "/a" }).errore, "niente credenziali");
assert.ok(M.definizioneManuale({ nome: "Esempio", url: "https://api.esempio.it", percorso: "/a?k=1" }).errore, "niente query nel percorso");
assert.ok(M.definizioneManuale({ nome: "Esempio", url: "https://api.esempio.it", percorso: "/a/../b" }).errore);
assert.ok(M.definizioneManuale({ nome: "Esempio", url: "https://api.esempio.it", percorso: "/a", auth: "header", header: "Host x" }).errore);
const man = M.definizioneManuale({ nome: "Esempio", url: "https://api.esempio.it/v1/", percorso: "/risorse", parametri: "q, limite", auth: "bearer" });
assert.equal(man.serveToken, true);
assert.deepEqual(man.def.operazioni[0].parametri.map((x) => x.nome), ["q", "limite"]);
assert.equal(man.def.operazioni[0].metodo, "GET");
assert.equal(man.def.url_base, "https://api.esempio.it/v1");
assert.equal(M.definizioneManuale({ nome: "Esempio", url: "https://api.esempio.it", percorso: "/a", auth: "nessuna" }).serveToken, false);

assert.equal(M.tessera(null).stato, "configurare");
assert.equal(M.tessera({ permesso: "nessuno", connettori: [{}], token: [] }).stato, "configurare");
assert.match(M.tessera({ permesso: "nessuno", connettori: [{}], token: [] }).info, /Permessi/);
assert.equal(M.tessera({ permesso: "lettura", connettori: [{}, {}], token: [{}] }).stato, "collegato");
assert.equal(M.tessera({ permesso: "lettura", connettori: [{}, {}], token: [{}] }).info, "2 servizi · 1 chiave");
assert.match(M.riepilogoServizio({ nome: "A", host: "h.it", operazioni: [{ scrittura: false }, { scrittura: true }] }).sotto, /1 lettura · 1 scrittura \(con conferma\)/);

// ---- finto DOM
const nodo = (tag, at, fig) => {
  const n = { tag, at: at || {}, fig: fig || [], ev: {}, disabled: false, value: "" };
  Object.defineProperty(n, "firstChild", { get() { return n.fig[0] || null; } });
  Object.defineProperty(n, "textContent", { get() { return n.at.text; }, set(v) { n.at.text = v; } });
  Object.defineProperty(n, "className", { get() { return n.at.class; }, set(v) { n.at.class = v; } });
  n.removeChild = (c) => { n.fig.splice(n.fig.indexOf(c), 1); };
  n.appendChild = (c) => { n.fig.push(c); return c; };
  n.insertBefore = (c, r) => { const i = n.fig.indexOf(r); n.fig.splice(i < 0 ? n.fig.length : i, 0, c); return c; };
  n.addEventListener = (e, f) => { n.ev[e] = f; };
  n.getAttribute = (k) => (k in n.at ? n.at[k] : null);
  n.setAttribute = (k, v) => { n.at[k] = v; };
  n.removeAttribute = (k) => { delete n.at[k]; };
  n.querySelector = (sel) => { const c = sel.slice(1); let t = null; const g = (x) => { if (t) return; if (String(x.at && x.at.class || "").split(" ").includes(c)) { t = x; return; } (x.fig || []).forEach(g); }; (n.fig || []).forEach(g); return t; };
  return n;
};
const h = (tag, at, ...fig) => { const n = nodo(tag, at); const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : nodo("#t", { text: String(f) }))); fig.forEach(agg); return n; };
const tutti = (r) => { const o = []; const g = (n) => { o.push(n); (n.fig || []).forEach(g); }; g(r); return o; };
const testo = (r) => tutti(r).filter((n) => n.at && n.at.text).map((n) => n.at.text).join(" | ");
const con = (r, re) => tutti(r).filter((n) => n.tag === "button" && re.test(String(n.at.text || "")));
const pausa = () => new Promise((r) => setTimeout(r, 8));

const meteo = { id: "open-meteo", nome: "Meteo (Open-Meteo)", descrizione: "Previsioni", host: "api.open-meteo.com", auth: "nessuna", token: "", propri: false, operazioni: [{ id: "previsione", scrittura: false, metodo: "GET", parametri: [] }] };
const esempio = { id: "esempio", nome: "Esempio", descrizione: "", host: "api.esempio.it", auth: "bearer", token: "token:prova", propri: true, operazioni: [{ id: "elenco", scrittura: false }, { id: "crea", scrittura: true }] };
const senzaChiave = { id: "altro", nome: "Altro", descrizione: "", host: "api.altro.it", auth: "bearer", token: "", propri: true, operazioni: [{ id: "x", scrittura: false }] };
const base = () => ({ permesso: "lettura", archivio: { disponibile: true, motivo: "" }, connettori: [meteo, esempio, senzaChiave], modelli: [], proposte: [], registro: [],
  token: [{ nome: "prova", rif: "token:prova", host: "api.esempio.it", ambito: "lettura", creato: "2026-12-20T10:00:00", mascherato: "••••cdef" }] });
let stato = base();
const chiam = [];
let rifiuta = null;
const p = {
  _toast() {},
  call: async (c, a) => {
    chiam.push([c, JSON.parse(JSON.stringify(a || {}))]);
    if (c === "servizi_api_stato") return stato;
    if (c === "token_finestra_apri") return { lasciapassare: "lp" + chiam.length };
    if (c === "token_salva") { if (rifiuta) throw new Error(rifiuta); return { token: { rif: "token:" + a.nome, nome: a.nome } }; }
    if (c === "token_prova") return { funziona: true, messaggio: "Il servizio risponde: il token funziona." };
    if (c === "connettore_proponi") return { proposta: {} };
    return {};
  },
};
const ripulisci = () => { chiam.length = 0; };

// ---- elenco: servizi, chiavi mascherate, nessun valore
let box = h("div");
M.montaServizi(p, h, box);
await pausa();
let t = testo(box);
assert.ok(/Meteo \(Open-Meteo\)/.test(t) && /api\.open-meteo\.com/.test(t) && /Senza chiave/.test(t) && /Chiave collegata/.test(t) && /Manca la chiave/.test(t), t);
assert.ok(/1 lettura · 1 scrittura \(con conferma\)/.test(t));
assert.ok(/token:prova/.test(t) && /••••cdef/.test(t) && /solo lettura/.test(t));
assert.ok(!t.includes(TOKEN), "il valore del token non compare mai");
assert.ok(/Il tuo permesso|Cosa può fare Lio/.test(t));
assert.ok(!tutti(box).some((n) => n.tag === "input" && n.at.type === "password"), "nessun campo password fuori dalla finestra protetta");
assert.ok(!tutti(box).some((n) => n.tag === "input"), "in elenco nessun campo di inserimento");

// ---- permesso: Nessuno blocca e lo dice
stato = Object.assign(base(), { permesso: "nessuno" });
box = h("div"); M.montaServizi(p, h, box); await pausa();
assert.match(testo(box), /bloccati nei Permessi/);
const sel = tutti(box).find((n) => n.tag === "select");
ripulisci();
sel.value = "lettura"; await sel.ev.change(); await pausa();
assert.deepEqual(chiam.find((c) => c[0] === "permessi_imposta")[1], { connessione: "connettori", livello: "lettura", conferma: true });

// ---- stati vuoti e archivio non disponibile
stato = Object.assign(base(), { connettori: [], token: [], archivio: { disponibile: false, motivo: "Serve `istanza_segreto` (almeno 32 caratteri)." } });
box = h("div"); M.montaServizi(p, h, box); await pausa();
t = testo(box);
assert.ok(/Nessun servizio ancora/.test(t) && /Nessuna chiave salvata/.test(t) && /istanza_segreto/.test(t));
assert.equal(con(box, /Aggiungi una chiave/).length, 0, "senza archivio non si propone di inserire chiavi");

// ---- errore di caricamento
const pRotto = { _toast() {}, call: async () => { throw new Error("Assistente non disponibile."); } };
box = h("div"); M.montaServizi(pRotto, h, box); await pausa();
assert.ok(/Assistente non disponibile/.test(testo(box)) && con(box, /Riprova/).length === 1);

// ---- finestra protetta: lasciapassare, campo password, avviso, campo svuotato, valore mai mostrato
stato = base();
box = h("div"); M.montaServizi(p, h, box); await pausa();
ripulisci();
await con(box, /Aggiungi una chiave/)[0].ev.click(); await pausa();
assert.deepEqual(chiam.map((c) => c[0]).slice(0, 1), ["token_finestra_apri"]);
assert.ok(/Non inserire password o carte/.test(testo(box)));
assert.ok(tutti(box).some((n) => n.at.role === "dialog" && n.at["aria-modal"] === "true"));
const campi = tutti(box).filter((n) => n.tag === "input");
const [nome, host, tok] = campi;
assert.equal(tok.at.type, "password");
assert.equal(tok.at.autocomplete, "off");
nome.value = "nuova"; await nome.ev.input();
host.value = "api.nuovo.it"; await host.ev.input();
tok.value = TOKEN; await tok.ev.input();
// valore non valido: nessuna chiamata, messaggio
const tokBackup = tok.value; tok.value = "4111 1111 1111 1111"; await tok.ev.input();
ripulisci();
await con(box, /Salva la chiave/)[0].ev.click(); await pausa();
assert.ok(!chiam.some((c) => c[0] === "token_salva"));
assert.match(testo(box), /non password o carte/);
tok.value = tokBackup; await tok.ev.input();
await con(box, /Salva la chiave/)[0].ev.click(); await pausa();
const salva = chiam.find((c) => c[0] === "token_salva");
assert.equal(salva[1].token, TOKEN);
assert.match(salva[1].lasciapassare, /^lp/);
assert.equal(salva[1].conferma, true);
assert.equal(salva[1].host, "api.nuovo.it");
assert.equal(tok.value, "", "campo token svuotato");
assert.ok(!testo(box).includes(TOKEN));
assert.ok(!tutti(box).some((n) => n.tag === "input" && n.at.type === "password"), "la finestra si chiude dopo il salvataggio");

// ---- salvataggio rifiutato dalla Pi: errore visibile, campo svuotato, nuovo lasciapassare
rifiuta = "Qui solo chiavi API, non password o carte.";
ripulisci();
await con(box, /Aggiungi una chiave/)[0].ev.click(); await pausa();
let c2 = tutti(box).filter((n) => n.tag === "input");
c2[0].value = "x1y2"; await c2[0].ev.input(); c2[1].value = "api.nuovo.it"; await c2[1].ev.input(); c2[2].value = TOKEN; await c2[2].ev.input();
await con(box, /Salva la chiave/)[0].ev.click(); await pausa();
assert.match(testo(box), /Qui solo chiavi API/);
assert.equal(c2[2].value, "", "svuotato anche dopo l'errore");
assert.equal(chiam.filter((c) => c[0] === "token_finestra_apri").length, 2, "nuovo lasciapassare dopo il rifiuto");
assert.ok(!testo(box).includes(TOKEN));
rifiuta = null;
await con(box, /Annulla/)[0].ev.click();

// ---- elimina in due tocchi, prova
ripulisci();
let el = con(box, /Elimina/)[0];
await el.ev.click();
assert.ok(!chiam.some((c) => c[0] === "token_elimina"));
el = con(box, /Tocca ancora/)[0];
await el.ev.click(); await pausa();
assert.deepEqual(chiam.find((c) => c[0] === "token_elimina")[1], { nome: "prova", conferma: true });
ripulisci();
await con(box, /^Prova$/)[0].ev.click(); await pausa();
assert.deepEqual(chiam.find((c) => c[0] === "token_prova")[1], { nome: "prova" });

// ---- togli servizio: solo quelli propri, due tocchi
assert.equal(con(box, /Togli/).length, 2, "solo i servizi aggiunti da te (non quelli di serie)");

// ---- proposta con token: finestra protetta precompilata, poi servizio_api_aggiungi con token_rif
stato = Object.assign(base(), { proposte: [{ id: "c1", servizio: "Nuovo", fonti: [{ titolo: "Docs", url: "https://nuovo.it/docs" }], token_serve: true, token_dove: "Nelle impostazioni del servizio.",
  nota: "Controlla l'indirizzo (api.nuovo.it) e le operazioni: nulla si attiva finché non confermi.", bozza: { id: "nuovo", host: "api.nuovo.it", operazioni: [{ id: "elenco", descrizione: "Elenco" }] } }] });
box = h("div"); M.montaServizi(p, h, box); await pausa();
t = testo(box);
assert.ok(/Proposta: Nuovo/.test(t) && /api\.nuovo\.it/.test(t) && /Serve una chiave/.test(t) && /Docs/.test(t) && /nulla si attiva/.test(t));
const link = tutti(box).find((n) => n.tag === "a");
assert.equal(link.at.rel, "noopener noreferrer");
ripulisci();
await con(box, /Aggiungi e inserisci la chiave/)[0].ev.click(); await pausa();
const ci = tutti(box).filter((n) => n.tag === "input");
assert.equal(ci[0].value, "nuovo");
assert.equal(ci[1].value, "api.nuovo.it");
ci[2].value = TOKEN; await ci[2].ev.input();
await con(box, /Salva la chiave/)[0].ev.click(); await pausa();
const ag = chiam.find((c) => c[0] === "servizio_api_aggiungi");
assert.deepEqual(ag[1], { conferma: true, token_rif: "token:nuovo", proposta: "c1" });
assert.ok(!JSON.stringify(ag).includes(TOKEN));

// ---- proposta senza bozza: si aggiunge a mano
stato = Object.assign(base(), { proposte: [{ id: "c2", servizio: "Boh", fonti: [], token_serve: false, bozza: null, nota: "Non ho ricavato una bozza sicura: aggiungi il servizio a mano." }] });
box = h("div"); M.montaServizi(p, h, box); await pausa();
assert.ok(/aggiungi il servizio a mano/.test(testo(box)));
assert.equal(con(box, /^Aggiungi$/).length, 0, "senza bozza non c'è «Aggiungi» automatico");
await con(box, /Aggiungi a mano/)[0].ev.click(); await pausa();
assert.ok(/Servizio scritto a mano/.test(testo(box)));

// ---- aggiungi servizio: cerca la documentazione (nulla si attiva)
stato = base();
box = h("div"); M.montaServizi(p, h, box); await pausa();
await con(box, /^Aggiungi servizio$/)[0].ev.click(); await pausa();
assert.ok(/Non creo account, non accetto termini e non inserisco chiavi al posto tuo/.test(testo(box)));
const campoNome = tutti(box).find((n) => n.tag === "input");
ripulisci();
await con(box, /Cerca la documentazione/)[0].ev.click(); await pausa();
assert.ok(!chiam.some((c) => c[0] === "connettore_proponi"), "nome troppo corto: nessuna ricerca");
campoNome.value = "Todoist"; await campoNome.ev.input();
await con(box, /Cerca la documentazione/)[0].ev.click(); await pausa();
assert.deepEqual(chiam.find((c) => c[0] === "connettore_proponi")[1], { servizio: "Todoist" });
assert.ok(!chiam.some((c) => c[0] === "servizio_api_aggiungi"), "la proposta non aggiunge niente da sola");

// ---- form a mano: senza chiave si aggiunge subito; con chiave si apre la finestra protetta
box = h("div"); M.montaServizi(p, h, box); await pausa();
await con(box, /^Aggiungi servizio$/)[0].ev.click(); await pausa();
await con(box, /scriverlo a mano/)[0].ev.click(); await pausa();
const fi = tutti(box).filter((n) => n.tag === "input");
const [fnome, furl, fperc] = fi;
fnome.value = "Prova libera"; await fnome.ev.input(); furl.value = "https://api.libera.it/v1"; await furl.ev.input(); fperc.value = "/dati"; await fperc.ev.input();
const fsel = tutti(box).find((n) => n.tag === "select" && n.at["aria-label"] === "Come si autentica");
fsel.value = "nessuna"; await fsel.ev.change();
ripulisci();
await con(box, /^Continua$/)[0].ev.click(); await pausa();
const ag2 = chiam.find((c) => c[0] === "servizio_api_aggiungi");
assert.equal(ag2[1].conferma, true);
assert.equal(ag2[1].definizione.id, "prova-libera");
assert.equal(ag2[1].definizione.operazioni[0].metodo, "GET");

// ---- tessera nell'hub: una sola volta, prima della nota, senza toccare altro
stato = base();
const nota = h("p", { class: "mu-nota", text: "Qui vedi solo lo stato." });
const cerca = h("input", { class: "mu-cerca" });
const griglia = h("div", { class: "mu-hub" });
const hub = h("div", { class: "mu-hub" }, cerca, griglia, nota);
let aperto = null;
const pHub = { _foglio: (titolo, f) => { aperto = titolo; f(h("div")); }, call: p.call, _toast() {} };
assert.equal(M.agganciaHub(pHub, hub, h), true);
assert.equal(hub.fig[hub.fig.length - 1], nota);
const sez = hub.fig[hub.fig.length - 2];
assert.equal(sez.at["aria-label"], "Servizi API");
assert.equal(M.agganciaHub(pHub, hub, h), false, "una volta sola");
assert.equal(tutti(hub).filter((n) => n.at && n.at["aria-label"] === "Servizi API").length, 1);
await pausa();
assert.ok(/Collegato/.test(testo(sez)) && /3 servizi · 1 chiave/.test(testo(sez)), testo(sez));
const tess = tutti(sez).find((n) => n.tag === "button");
assert.match(tess.at["aria-label"], /Servizi API, Collegato/);
await tess.at.onclick(); await pausa();
assert.equal(aperto, "Servizi API");
assert.equal(M.agganciaHub(pHub, h("div"), h), false, "senza .mu-nota non fa niente");

// ---- integrazione: caricato da lio_extra_integra.js, e lio_extra_muse.js non e' stato toccato nella sua logica
const integra = fs.readFileSync(path.join(dir, "lio_extra_integra.js"), "utf8");
assert.ok(integra.includes("lio_extra_connettori.js"));
const muse = fs.readFileSync(path.join(dir, "lio_extra_muse.js"), "utf8");
assert.ok(!muse.includes("connettori"), "l'hub Muse non conosce i connettori: la tessera si aggancia da fuori");
// niente segreti nel codice dell'interfaccia
const sorgente = fs.readFileSync(path.join(dir, "lio_extra_connettori.js"), "utf8");
assert.ok(!/(sk_live|ghp_|AKIA|Bearer [A-Za-z0-9]{12,})/.test(sorgente));
assert.ok(!/localStorage|sessionStorage|console\./.test(sorgente), "il token non va in storage né in console");
console.log("connettori_ui: ok");
