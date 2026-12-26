// Test delle schede dei lavori in chat. Uso: node tests/lavori_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const L = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_lavori.js")).href);

const lista = [{ da: "io", testo: "fai una ricerca" }];
const c = { lavoro: "j1", testo: "Ho finito", richiesta: "fai una ricerca" };
assert.equal(L.unisciConsegne(lista, [c]), 1);
assert.equal(L.unisciConsegne(lista, [c]), 0);
assert.equal(lista.length, 2);
const vuota = [];
L.unisciConsegne(vuota, [c]);
assert.deepEqual(vuota.map((m) => m.da), ["io", "ai"]);

const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {} }; const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : { tag: "#t", at: { text: String(f) }, fig: [] })); fig.forEach(agg); n.appendChild = (x) => n.fig.push(x); n.insertBefore = (x) => n.fig.push(x); n.addEventListener = (e, f) => { n.ev[e] = f; }; n.value = ""; return n; };
const tutti = (n, f, out = []) => { if (f(n)) out.push(n); (n.fig || []).forEach((x) => tutti(x, f, out)); return out; };
const chiamate = [];
const p = { call: async (cmd, a) => { chiamate.push([cmd, a]); return cmd === "proposta_approva" ? { da_eseguire: { comando: "chiudi", args: { id: "p1" } } } : {}; }, _toast() {} };
const bottoni = (card) => tutti(card, (n) => n.tag === "button");
const nome = (b) => b.fig[0].at.text;

const lavoro = L.scheda(p, h, { id: "s1", tipo: "lavoro", cosa: "Avvio una ricerca", verso: "il web", contenuto: "offerte gas", testo: "offerte gas" }, async () => {});
assert.deepEqual(bottoni(lavoro).map(nome), ["Approva", "Modifica", "No"]);
await bottoni(lavoro)[0].ev.click();
assert.deepEqual(chiamate.shift(), ["lavori_chat_rispondi", { id: "s1", risposta: "approva", conferma: true }]);

const prop = L.scheda(p, h, { id: "a", tipo: "proposta", cosa: "Chiudi", verso: "Dentro Lio", contenuto: "id: p1", args: { id: "p1" } }, async () => {});
await bottoni(prop)[0].ev.click();
assert.deepEqual(chiamate, [["proposta_approva", { id: "a", conferma: true }], ["chiudi", { id: "p1", conferma: true }]]);

const casa = L.scheda(p, h, { id: "b", tipo: "proposta", cosa: "Apri", verso: "casa", contenuto: "x", args: {}, solo_no: true, nota: "Non si approva dalla chat." }, async () => {});
assert.deepEqual(bottoni(casa).map(nome), ["No"]);
console.log("lavori_ui ok");
