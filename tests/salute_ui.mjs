// Parti pure dell'interfaccia Benessere. Uso: node tests/salute_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const B = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_salute.js")).href);
assert.match(B.AVVISO, /non è un consiglio medico/);
assert.equal(B.durataTesto(30), "30 giorni");
assert.equal(B.durataTesto(365), "1 anno");
assert.deepEqual(B.barre([{ passi: 50 }, { passi: 100 }, {}], "passi"), [50, 100, 0]);
assert.equal(B.consensiTutti({ consensi: { sonno: false, attivita: false, cuore: false } }), false);
assert.equal(B.consensiTutti({ consensi: { sonno: true } }), true);
const i = B.istruzioniComando("https://x.ts.net:8443/salute", null);
assert.match(i, /crea prima il codice/);
assert.ok(!/[A-Za-z0-9_-]{30,}/.test(i), "nessun token in chiaro");

// mount: spento di default = niente categorie né codici; nessun testo di salute fuori dall'interfaccia
const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {}, firstChild: null }; const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : { tag: "#t", at: { text: String(f) }, fig: [] })); fig.forEach(agg); n.appendChild = (c) => { n.fig.push(c); n.firstChild = n.fig[0]; return c; }; n.addEventListener = (e, f) => { n.ev[e] = f; }; return n; };
const chiam = [];
const p = { call: async (c, a) => { chiam.push(c); return c === "salute_stato" ? { attivo: false, consensi: {}, dispositivi: [], ritenzione: 90, giorni: 0 } : {}; }, _toast() {}, _conferma: async () => true };
const box = h("div");
B.montaBenessere(p, h, box);
await new Promise((r) => setTimeout(r, 20));
assert.deepEqual(chiam, ["salute_stato"], "spento: nessuna lettura di dati");
const testo = JSON.stringify(box);
assert.ok(testo.includes("Spento"));
assert.ok(!testo.includes("Cancella tutti"), "i comandi di gestione compaiono solo da acceso");
console.log("salute_ui ok");
