// Parti pure di Idee e Personalita'. Uso: node tests/idee_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const I = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_idee.js")).href);
const P = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_personalita.js")).href);

assert.deepEqual(I.azioneIdea({ modo: "chat", args: { precompila: "Ciao" } }), { tipo: "chat", precompila: "Ciao" });
assert.deepEqual(I.azioneIdea({ modo: "ricerca", args: { domanda: "x" } }), { tipo: "assistente", comando: "ricerca_avvia", args: { domanda: "x" } });
assert.equal(I.azioneIdea({ modo: "acquisto", args: { prodotto: "p" } }).comando, "acquisto_avvia");
assert.deepEqual(I.azioneIdea({ modo: "apri", args: { vista: "posta" } }), { tipo: "apri", vista: "posta" });
assert.equal(I.azioneIdea({ modo: "boh" }), null);
// nessuna idea porta mai `conferma`
for (const m of ["chat", "ricerca", "analisi", "compito", "acquisto", "apri"]) assert.ok(!("conferma" in (I.azioneIdea({ modo: m, args: {} }) || {})));
assert.ok(I.ariaIdea({ titolo: "A", motivo: "B" }).includes("B"));
assert.ok(I.CSS.includes("prefers-reduced-motion"));
assert.equal(P.saluto({ soprannome: "Ric" }, "Buongiorno", "Anna"), "Buongiorno, Ric");
assert.equal(P.saluto({ saluto: "Ciao" }, "Buongiorno", ""), "Ciao");
assert.equal(P.saluto(null, "Buonasera", "Anna"), "Buonasera, Anna");
// solo campi della personalita': niente chiavi di sicurezza
assert.deepEqual(P.campi({ nome: "Rino", conferme: false, conferma: true }), { nome: "Rino" });
console.log("idee_ui ok");
