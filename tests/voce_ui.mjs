import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
globalThis.localStorage = (() => { const m = {}; return { getItem: (k) => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = String(v); } }; })();
const V = await import("../homeassistant/www/assistente/lio_extra_voce.js");
// stati
assert.equal(V.testoStato("attesa"), "Ti ascolto");
assert.equal(V.testoStato("pensa", { lavori: 1 }), "Sto cercando\u2026");
assert.equal(V.testoStato("pensa", { lavori: 0 }), "Sto pensando\u2026");
assert.equal(V.testoStato("risponde"), "Ti rispondo");
assert.equal(V.testoStato("attesa", { muto: true }), "Microfono spento");
assert.equal(V.testoStato("boh"), V.STATI.fermo);
// maschera
assert.ok(!/\d{6,}/.test(V.mascheraParlato("Il numero 1234567890123 va bene")));
assert.ok(!/IT60/.test(V.mascheraParlato("IBAN IT60 X054 2811 1010 0000 0123 456")));
assert.ok(!/RSSMRA/i.test(V.mascheraParlato("CF RSSMRA80A01H501U")));
assert.equal(V.mascheraParlato("Hai 3 mail da leggere"), "Hai 3 mail da leggere");
assert.equal(V.mascheraParlato(null), "");
// si/no
assert.equal(V.rilevaSiNo("S\u00EC, vai"), "si");
assert.equal(V.rilevaSiNo("no grazie"), "no");
assert.equal(V.rilevaSiNo("annulla"), "no");
assert.equal(V.rilevaSiNo("forse domani ti dico di s\u00EC o di no ma intanto vediamo"), null);
assert.equal(V.rilevaSiNo(""), null);
// azioni sensibili: serve sempre il tocco
assert.equal(V.serveConfermaASchermo({ tocco: { etichetta: "Invia" } }), true);
assert.equal(V.serveConfermaASchermo({}), false);
assert.equal(V.chiedeSiNo("Vuoi che lo prepari?"), true);
assert.equal(V.chiedeSiNo("Ecco tutto."), false);
// impostazioni
const i = V.pulisciImpostazioni({ vel: 9, voce: 5, suoni: 0 });
assert.equal(i.vel, 1.5); assert.equal(i.voce, ""); assert.equal(i.suoni, false);
assert.equal(V.pulisciImpostazioni({ vel: "x" }).vel, V.IMPOSTAZIONI_DEFAULT.vel);
V.salvaImpostazioni({ vel: 0.1 });
assert.equal(V.leggiImpostazioni().vel, 0.7);
assert.equal(V.nomeAssistente(null), "Lio");
assert.equal(V.nomeAssistente({ _personalizzazione: { nome: " Rino<> " } }), "Rino");
// il modulo non tocca mai gli altoparlanti di casa ne' registra audio
const src = readFileSync(new URL("../homeassistant/www/assistente/lio_extra_voce.js", import.meta.url), "utf8");
assert.ok(!/voce_casa|notifica_vocale|MediaRecorder|Blob\(/.test(src));
console.log("voce_ui ok");
