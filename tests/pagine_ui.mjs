// Parti pure dell'interfaccia Pagine condivise + montaggio con un pannello finto. Uso: node tests/pagine_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const dir = path.resolve("homeassistant/www/assistente");
const P = await import(pathToFileURL(path.join(dir, "lio_extra_pagine.js")).href);

assert.match(P.etichettaStato({ stato: "attiva", scade: "2026-12-27T12:00:00", visite: 1 }), /Attiva fino al 27\/12\/2026 · 1 visita/);
assert.match(P.etichettaStato({ stato: "revocata", visite: 3 }), /Revocata · 3 visite/);
assert.match(P.etichettaStato({ stato: "attiva", scade: "2026-12-27", visite: 0, pubblica: true }), /pubblica/);
assert.match(P.riassuntoAnteprima({ audit: { IBAN: 1, NOME: 2 } }), /1 iban, 2 nome/);
assert.match(P.riassuntoAnteprima({ audit: {} }), /Non ho trovato/);
assert.deepEqual(Object.keys(P.RIVELABILI), ["NOME", "INDIRIZZO", "TEL", "IMPORTO"]);   // mai IBAN, carte, documenti, email

const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {}, firstChild: null }; const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(f)); fig.forEach(agg);
  n.appendChild = (x) => { n.fig.push(x); n.firstChild = n.fig[0]; return x; }; n.removeChild = (x) => { n.fig.splice(n.fig.indexOf(x), 1); n.firstChild = n.fig[0] || null; };
  n.addEventListener = (e, f) => { n.ev[e] = f; }; n.querySelector = () => ({ checked: false, addEventListener() {} }); n.setAttribute = () => {}; n.firstChild = n.fig[0] || null; return n; };
const testo = (n) => (typeof n === "string" ? n : (n.at && n.at.text || "") + (n.fig || []).map(testo).join(" "));
const chiam = [];
const p = { call: async (c, a) => { chiam.push(c); return c === "pagine_elenco" ? { pagine: [{ id: "a", titolo: "Viaggio", stato: "attiva", scade: "2026-12-27", visite: 2 }], base_url: "https://x.ts.net", pubbliche: false } : {}; }, _toast() {}, _foglio() {}, _conferma: async () => true };
const box = h("div");
P.monta(p, h, box);
await new Promise((r) => setTimeout(r, 10));
assert.ok(chiam.includes("pagine_elenco"));
const t = testo(box);
assert.match(t, /Pagine condivise/);
assert.match(t, /Viaggio/);
assert.match(t, /Revoca link/);
assert.doesNotMatch(t, /\/p\//, "nessun link nell'elenco");
console.log("pagine_ui OK");
