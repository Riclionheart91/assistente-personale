// Test delle parti pure dell'interfaccia: chat a thread e consenso di uscita. Uso: node tests/thread_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const dir = path.resolve("homeassistant/www/assistente");
const T = await import(pathToFileURL(path.join(dir, "lio_extra_thread.js")).href);
const A = await import(pathToFileURL(path.join(dir, "lio_extra_agente.js")).href);

assert.deepEqual(T.messaggiDaServer([{ ruolo: "utente", testo: "ciao" }, { ruolo: "lio", testo: "eccomi" }]), [{ da: "io", testo: "ciao" }, { da: "ai", testo: "eccomi" }]);
assert.deepEqual(T.riassuntoLavori([{ stato: "in_corso" }, { stato: "serve_te" }, { stato: "finito" }, { stato: "in_corso" }]), { inCorso: 2, serveTe: 1 });
assert.equal(T.STATO_LAVORO.serve_te, "Serve te");
assert.equal(A.STATI.serve_te, "Serve il tuo ok");

// h minimale per la scheda di consenso
const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {} }; const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : { tag: "#t", at: { text: String(f) }, fig: [] })); fig.forEach(agg); n.appendChild = (c) => n.fig.push(c); n.addEventListener = (e, f) => { n.ev[e] = f; }; n.disabled = false; return n; };
const chiamate = [];
const p = { call: async (c, a) => { chiamate.push([c, a]); return {}; }, _toast() {} };
const card = A.consensoCard(p, h, { id: "u1", nome: "OpenAI", servizio: "openai", categorie: ["posta"], motivo: "sintesi", anteprima: "Testo [PERSONA_1]" }, async () => {});
const testi = []; const giro = (n) => { if (n.at && n.at.text) testi.push(n.at.text); (n.fig || []).forEach(giro); }; giro(card);
assert.ok(testi.some((t) => t.includes("[PERSONA_1]")), "mostra l'anteprima anonimizzata");
const bottoni = []; const cerca = (n) => { if (n.tag === "button") bottoni.push(n); (n.fig || []).forEach(cerca); }; cerca(card);
assert.equal(bottoni.length, 4);
await bottoni[3].ev.click();
assert.deepEqual(chiamate[0], ["uscita_rispondi", { id: "u1", modo: "mai" }]);
console.log("thread_ui ok");
