// Parti pure dell'interfaccia Acquisti e chat. Uso: node tests/acquisti_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const dir = path.resolve("homeassistant/www/assistente");
const C = await import(pathToFileURL(path.join(dir, "lio_extra_chat.js")).href);
const Q = await import(pathToFileURL(path.join(dir, "lio_extra_acquisti.js")).href);
const A = await import(pathToFileURL(path.join(dir, "lio_extra_agente.js")).href);

// pillola di stato
assert.equal(C.lavoroAttivo([{ stato: "finito" }, { stato: "in_coda", id: "b" }, { stato: "in_corso", id: "a" }]).id, "a");
assert.equal(C.lavoroAttivo([{ stato: "finito" }]), null);
assert.match(C.testoPill({ tipo: "acquisto", stato: "in_corso", passo_corrente: "Cerco «cuffie»", progresso: 30 }), /^🛒 Cerco «cuffie» · 30%/);
assert.match(C.testoPill({ tipo: "ricerca", stato: "serve_te" }), /Aspetto il tuo ok/);
assert.equal(C.ICONE.analisi, "📊");
// Invia/Ferma
assert.equal(C.modoInvio(true, true), "stop");
assert.equal(C.modoInvio(true, false), "invia");
assert.equal(C.modoInvio(false, true), "invia");
// intenzione di acquisto
assert.equal(C.rilevaAcquisto("vorrei comprare delle cuffie bluetooth?"), "delle cuffie bluetooth");
assert.equal(C.rilevaAcquisto("mi serve una lavatrice da 8 kg"), "una lavatrice da 8 kg");
assert.equal(C.rilevaAcquisto("quanto costa un aspirapolvere robot"), "un aspirapolvere robot");
assert.equal(C.rilevaAcquisto("cosa ho in sospeso oggi"), null);
assert.equal(C.rilevaAcquisto("vorrei comprare cuffie con la carta 4111 1111 1111 1111"), null, "mai con numeri lunghi");
// acquisti
assert.equal(Q.eur(59.9), "59,90 €");
assert.equal(Q.eur(null), "prezzo non chiaro");
assert.deepEqual(Q.argsAcquisto({ prodotto: " cuffie ", budget: "80,5", marca: "Sony", tempi: "", carta: "4111" }), { prodotto: "cuffie", criteri: { budget: 80.5, marca: "Sony" } });
assert.equal(Q.apribile("https://www.amazon.it/dp/1"), true);
assert.equal(Q.apribile("http://x.it"), false);
assert.equal(Q.apribile("javascript:alert(1)"), false);
assert.ok(/non inserisce dati di carta/.test(Q.NOTA_PAGAMENTO));
assert.equal(A.TIPI.acquisto, "Acquisto");

// scheda del risultato: nessun campo carta/password, nessun «compra», solo link https
const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {} }; const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : { tag: "#t", at: { text: String(f) }, fig: [] })); fig.forEach(agg); n.appendChild = (c) => n.fig.push(c); n.addEventListener = (e, f) => { n.ev[e] = f; }; n.disabled = false; return n; };
const chiam = [];
const p = { call: async (c, a) => { chiam.push([c, a]); return {}; }, _toast() {}, _foglio() {} };
const c = h("div");
const j = { id: "j1", titolo: "Cuffie", risultato: { tipo: "acquisto", prodotto: "cuffie", testo: "Ho confrontato 2 offerte.", criteri: { budget: 80 }, avvisi: ["x: sito strano"],
  migliore: { n: 1, venditore: "amazon.it", prezzo: 59.9, url: "https://www.amazon.it/a", livello: "ok", noto: true, avvisi: [] }, consigli: ["Sta nel budget del mese."],
  tabella: [{ n: 1, venditore: "amazon.it", prezzo: 59.9, url: "https://www.amazon.it/a", livello: "ok", avvisi: [] }, { n: 2, venditore: "truffa.top", prezzo: 5, url: "http://truffa.top/x", livello: "rischio", avvisi: ["Prezzo troppo basso"] }] } };
Q.schedaAcquisto(p, h, c, j, () => {});
const tutti = []; const giro = (n) => { tutti.push(n); (n.fig || []).forEach(giro); }; giro(c);
const testi = tutti.filter((n) => n.at && n.at.text).map((n) => n.at.text).join(" | ");
assert.ok(/59,90 €/.test(testi) && /Scelta migliore/.test(testi) && /Rischio/.test(testi) && /Ne vale la pena/.test(testi));
assert.ok(!/compra ora|acquista ora|paga ora/i.test(testi), "nessun pulsante di acquisto");
const campiRischiosi = tutti.filter((n) => n.tag === "input" && /carta|iban|cvv|password|card/i.test(JSON.stringify(n.at)));
assert.equal(campiRischiosi.length, 0, "nessun campo per carte o password");
const bottoni = tutti.filter((n) => n.tag === "button");
const apri = bottoni.filter((b) => /Apri sul sito/.test(JSON.stringify(b.fig)));
assert.equal(apri.length, 1, "il link non https non ha il pulsante");
const bLista = bottoni.find((b) => /Aggiungi alla lista/.test(JSON.stringify(b.fig)));
await bLista.ev.click();
assert.deepEqual(chiam[0], ["acquisti_aggiungi", { nome: "cuffie", criteri: { budget: 80 } }]);
const bAvv = bottoni.find((b) => /Avvisami se scende/.test(JSON.stringify(b.fig)));
await bAvv.ev.click();
assert.equal(chiam[1][0], "acquisti_monitor_crea");
assert.equal(chiam[1][1].soglia, 53);
console.log("acquisti_ui ok");
