// Parti pure dell'interfaccia Contratti. Uso: node tests/contratti_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
import fs from "node:fs";
const dir = path.resolve("homeassistant/www/assistente");
const C = await import(pathToFileURL(path.join(dir, "lio_extra_contratti.js")).href);

assert.equal(C.sede({ clausola: "Art. 4", pagina: 2 }), "Art. 4, pagina 2");
assert.equal(C.sede({ clausola: "Art. 4", pagina: null }), "Art. 4");
assert.equal(C.sede(null), "");
const g = C.perRischio([{ rischio: "basso", titolo: "c" }, { rischio: "alto", titolo: "a" }, { rischio: "boh" }, null, { rischio: "alto", titolo: "b" }]);
assert.deepEqual(g.alto.map((x) => x.titolo), ["a", "b"]);
assert.equal(g.medio.length, 0);
assert.deepEqual(C.perRischio("x"), { alto: [], medio: [], basso: [] });
// una sola fonte, nell'ordine documento > percorso > testo
assert.deepEqual(C.argsAnalisi({ documento: "12", percorso: "a/b.pdf", testo: "x" }), { documento: 12 });
assert.deepEqual(C.argsAnalisi({ documento: "", percorso: " Casa/affitto.pdf ", testo: "x" }), { percorso: "Casa/affitto.pdf" });
assert.deepEqual(C.argsAnalisi({ testo: "Art. 1", ai: true, nome: "Affitto" }), { testo: "Art. 1", nome: "Affitto", ai: true });
assert.equal(C.haFonte(C.argsAnalisi({})), false);
assert.equal(C.argsAnalisi({ testo: "x", ai: "true" }).ai, undefined, "l'AI solo se esplicitamente true");
// nessun pulsante che firma, disdice, paga o scrive; niente innerHTML
const src = fs.readFileSync(path.join(dir, "lio_extra_contratti.js"), "utf8");
assert.equal(/innerHTML|insertAdjacentHTML|eval\(/.test(src), false);
for (const vietato of ["Invia la disdetta", "Paga", "Firma", "Compra"]) assert.equal(src.includes('"' + vietato), false, vietato);
assert.match(C.AVVISO, /non è un parere legale/);
console.log("contratti_ui ok");
