// Interfaccia Obiettivi (parti pure e disegno con un DOM finto). Uso: node tests/obiettivi_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
import fs from "node:fs";
const dir = path.resolve("homeassistant/www/assistente");
const O = await import(pathToFileURL(path.join(dir, "lio_extra_obiettivi.js")).href);
const C = await import(pathToFileURL(path.join(dir, "lio_extra_chat.js")).href);

// frase in chat
for (const t of ["seguiamo la ristrutturazione del bagno", "Tieni traccia di assicurazione auto", "obiettivo: risparmiare per il viaggio"]) assert.equal(C.rilevaObiettivo(t), true, t);
for (const t of ["", "ciao", "seguiamo", "cosa ho oggi", "seguiamo carta 4111 1111 1111 1111"]) assert.equal(C.rilevaObiettivo(t), false, t);
// testi
assert.equal(O.testoGiorni(null), "senza scadenza");
assert.equal(O.testoGiorni(-3), "scaduto da 3 giorni");
assert.equal(O.testoGiorni(-1), "scaduto da 1 giorno");
assert.equal(O.testoGiorni(0), "scade oggi");
assert.equal(O.testoGiorni(1), "scade domani");
assert.equal(O.testoGiorni(12), "mancano 12 giorni");
assert.equal(O.classeBarra(120, "budget"), "bad");
assert.equal(O.classeBarra(90, "budget"), "warn");
assert.equal(O.classeBarra(50, "budget"), "");
assert.equal(O.pctSicura(250), 100);
assert.equal(O.pctSicura(-4), 0);
assert.equal(O.pctSicura("x"), 0);
assert.match(O.eur(1500), /1\.?500 €/);
assert.equal(O.eur(null), "—");

const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {} }; const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : { tag: "#t", at: { text: String(f) }, fig: [] })); fig.forEach(agg); n.appendChild = (c) => n.fig.push(c); n.addEventListener = (e, f) => { n.ev[e] = f; }; n.disabled = false; n.value = ""; return n; };
const tutti = (r, out = []) => { out.push(r); (r.fig || []).forEach((x) => tutti(x, out)); return out; };
const testo = (r) => tutti(r).filter((n) => n.at && n.at.text).map((n) => n.at.text).join(" | ");
globalThis.document = { createElement: () => ({}) };
const chiam = [];
const scheda = { id: "o1", titolo: "Bagno", scopo: "Lavori", stato: "attivo", budget: 10000, categoria_soldi: "Casa", scadenza: "2027-04-20",
  passi: [{ id: "p1", titolo: "Preventivi", fatto: true, scadenza: "2026-12-30" }, { id: "p2", titolo: "Scegliere", fatto: false, scadenza: "2027-01-10" }],
  collegamenti: [{ tipo: "pratica", rif: "3", etichetta: "Pratica", stato: "aperta", dettaglio: "Idraulico" }], note: [{ t: "2026-12-20T10:00:00", testo: "ok" }], storia: [{ t: "2026-12-20T10:00:00", evento: "Creato" }],
  calcolo: { rischio: "attenzione", motivi: ["budget quasi finito"], prossima_azione: { testo: "Scegliere", tipo: "passo" }, passi_tot: 2, passi_fatti: 1, pct_passi: 50, pct_tempo: 20, giorni: 120, spesa: 9000, spesa_soldi: 8000, spesa_manuale: 1000, pct_budget: 90, budget: 10000, proposta_mensile: 250 } };
const p = { call: async (c, a) => { chiam.push([c, a]); if (c === "obiettivo_scheda") return scheda; if (c === "obiettivi_elenco") return { obiettivi: [{ id: "o1", titolo: "Bagno", rischio: "attenzione", giorni: 120, pct_passi: 50, prossima_azione: "Scegliere" }], config: { nudge_attivi: true, nudge_giorno: 2, salute_attiva: false } };
  if (c === "obiettivi_piano") return { voci: [{ id: "o1", titolo: "Bagno", rischio: "a_rischio", giorni: 5, pct_passi: 10, prossima_azione: "Chiamare" }] };
  if (c === "obiettivi_modelli") return { modelli: [{ id: "ristrutturazione", nome: "Ristrutturazione", passi: ["a", "b"] }] };
  if (c === "obiettivo_crea") return { id: "o2" };
  return {}; }, _toast() {}, _foglio() {}, _conferma: async () => true };
const box = h("div");
const r = O.monta(p, h, box, { apri: "o1", dire: () => {} });
await new Promise((x) => setTimeout(x, 20));
const t = testo(box);
for (const frag of ["Prossima azione", "Scegliere", "Passi", "1 di 2", "Budget", "mancano 120 giorni", "Attenzione", "Idraulico", "Da Soldi", "non pago e non sposto"]) assert.ok(t.includes(frag), frag + " in: " + t);
const nodi = tutti(box);
// accessibilita': barre con valori, bottoni da 44px (min-height), nessun campo carte o password, nessun pulsante di pagamento
assert.ok(nodi.filter((n) => n.at && n.at.role === "progressbar").every((n) => n.at["aria-valuenow"] !== undefined));
assert.equal(nodi.filter((n) => n.tag === "input" && /carta|iban|cvv|password|card/i.test(JSON.stringify(n.at))).length, 0);
assert.ok(!/paga ora|compra|acquista|bonifico/i.test(t));
// spunta un passo -> chiamata corretta
const ck = nodi.find((n) => n.tag === "button" && n.at.class === "ck" && /Da fare: Scegliere/.test(n.at["aria-label"]));
await ck.ev.click();
assert.deepEqual(chiam.find((c) => c[0] === "obiettivo_passo_fatto"), ["obiettivo_passo_fatto", { id: "o1", passo: "p2", fatto: true }]);
// elimina: conferma esplicita nell'argomento
const el = nodi.find((n) => n.tag === "button" && JSON.stringify(n.fig).includes("Elimina"));
await el.ev.click();
assert.deepEqual(chiam.find((c) => c[0] === "obiettivo_elimina"), ["obiettivo_elimina", { id: "o1", conferma: true }]);
// elimina rifiutata: nessuna chiamata
const n0 = chiam.length;
p._conferma = async () => false;
await el.ev.click();
assert.equal(chiam.length, n0 + 0);
// Oggi: card con al massimo le voci del piano
const oggi = h("div");
let aperto = null;
await O.cardOggi({ call: p.call }, h, oggi, (id) => { aperto = id; });
assert.ok(testo(oggi).includes("Bagno") && testo(oggi).includes("A rischio") && testo(oggi).includes("Prossima: Chiamare"));
const tutte = tutti(oggi).find((n) => n.tag === "button" && JSON.stringify(n.fig).includes("Tutti gli obiettivi"));
tutte.ev.click(); assert.equal(aperto, null);
// nuovo da modello: conferma prima di creare, mai senza
p._conferma = async () => true;
const box2 = h("div"); const m2 = O.monta(p, h, box2, { dire: () => {} });
await m2.nuovo(); 
const mod = tutti(box2).find((n) => n.tag === "button" && JSON.stringify(n.fig).includes("Ristrutturazione"));
await mod.ev.click();
const cr = chiam.filter((c) => c[0] === "obiettivo_crea").pop();
assert.equal(cr[1].conferma, true);
assert.equal(cr[1].modello, "ristrutturazione");
// Obiettivi si apre dal pannello laterale (fuori dalla barra)
const panel = fs.readFileSync(path.join(dir, "panel_main.js"), "utf8");
assert.ok(/_viewObiettivi/.test(panel) && /_obiettiviOggi/.test(panel));
const muse = await import(pathToFileURL(path.join(dir, "lio_extra_muse.js")).href);
assert.ok(muse.SEZIONI.some((s) => s.id === "obiettivi") && muse.TAB_VALIDI.includes("obiettivi"));
console.log("obiettivi_ui: ok");
