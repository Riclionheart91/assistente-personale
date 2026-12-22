// Parti pure e scheda «Richiami» + badge in Chat. Uso: node tests/richiami_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const dir = path.resolve("homeassistant/www/assistente");
const R = await import(pathToFileURL(path.join(dir, "lio_extra_richiami.js")).href);
const A = await import(pathToFileURL(path.join(dir, "lio_extra_agente.js")).href);

// utilita'
assert.equal(R.frequenza(30), "ogni 30 min"); assert.equal(R.frequenza(360), "ogni 6 ore"); assert.equal(R.frequenza(4320), "ogni 3 giorni");
assert.equal(R.quando(null), "mai");
assert.equal(R.quando("2026-12-20T15:30:00", "2026-12-20T10:00:00"), "oggi alle 15:30");
assert.equal(R.quando("2026-12-19T08:05:00", "2026-12-20T10:00:00"), "ieri alle 08:05");
assert.equal(R.valoreTesto({ fonte: "web", ultimo_valore: 38.9 }), "38,90 €");
assert.equal(R.valoreTesto({ fonte: "inventario", ultimo_valore: 1 }), "1");
assert.equal(R.valoreTesto({ fonte: "tracking", ultimo_valore: null }), "");
assert.equal(R.ultimaLettura({}), "Non ancora controllato");
assert.ok(/Ultima lettura oggi alle 09:00 · 38,90 € · scattato/.test(R.ultimaLettura({ fonte: "web", ultimo_controllo: "2026-12-20T09:00:00", ultimo_valore: 38.9, ultimo_esito: "scattato" }, "2026-12-20T10:00:00")));
assert.equal(R.testoBadge(1), "1 richiamo scattato"); assert.equal(R.testoBadge(3), "3 richiami scattati");
// frasi: niente carte/IBAN/password
assert.equal(R.fraseValida("avvisami se il prezzo di cuffie scende sotto 40 €"), true);
assert.equal(R.fraseValida("avvisami se il prezzo scende con la carta 4111 1111 1111 1111"), false);
assert.equal(R.fraseValida("la mia password è abc"), false);
assert.equal(R.fraseValida("boh"), false);
assert.deepEqual(R.argsFrase("  dimmi quando arriva il pacco "), { frase: "dimmi quando arriva il pacco" });
assert.equal(R.sembraRichiamo("avvisami se il prezzo di X scende sotto 40 €"), true);
assert.equal(R.sembraRichiamo("dimmi quando arriva il pacco"), true);
assert.equal(R.sembraRichiamo("che tempo fa domani"), false);
assert.ok(/non compra, non paga/.test(R.NOTA));
assert.equal(A.TIPI.richiami, "Richiami", "scheda tra quelle dell'Assistente");

// schermata con un h finto
const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {}, firstChild: null }; const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : { tag: "#t", at: { text: String(f) }, fig: [] })); fig.forEach(agg); n.appendChild = (c) => { n.fig.push(c); n.firstChild = n.fig[0]; }; n.removeChild = () => { n.fig.shift(); n.firstChild = n.fig[0] || null; }; n.addEventListener = (e, f) => { n.ev[e] = f; }; n.disabled = false; n.value = ""; n.firstChild = n.fig[0] || null; return n; };
const tutti = (n, o = []) => { o.push(n); (n.fig || []).forEach((x) => tutti(x, o)); return o; };
const testi = (box) => tutti(box).filter((n) => n.at && n.at.text).map((n) => n.at.text).join(" | ");
const tick = () => new Promise((r) => setTimeout(r, 10));
const bottone = (box, re) => tutti(box).filter((n) => n.tag === "button").find((b) => re.test(JSON.stringify(b.fig)));

const chiam = [];
let elenco = { ora: "2026-12-20T10:00", da_vedere: 1, richiami: [
  { id: "r1", titolo: "Prezzo di cuffie", fonte: "web", fonte_nome: "Pagina web", stato: "scattato", ogni_min: 360, descrizione: "Guardo pagina web ogni 6 ore.", ultimo_controllo: "2026-12-20T09:00:00", ultimo_valore: 38.9, ultimo_esito: "scattato" },
  { id: "r2", titolo: "Pacco", fonte: "tracking", fonte_nome: "Spedizioni", stato: "attivo", ogni_min: 360, descrizione: "x", ultimo_controllo: null },
  { id: "r3", titolo: "Vecchio", fonte: "web", fonte_nome: "Pagina web", stato: "scaduto", ogni_min: 360, descrizione: "y", ultimo_controllo: "2026-11-01T09:00:00" } ] };
let fallisci = false;
const p = { call: async (c, a) => { chiam.push([c, a]); if (c === "osservatori_elenca") { if (fallisci) throw new Error("rete"); return elenco; } if (c === "osservatori_crea") return a.anteprima ? { frase: "Guardo la bolletta.", avvisi: [] } : { frase: "Fatto." }; return {}; },
  _toast() {}, _conferma: async () => true };
const box = h("div");
R.moduloRichiami(p, h, box, { dire() {} });
await tick();
let t = testi(box);
assert.ok(/Prezzo di cuffie/.test(t) && /Scattato/.test(t) && /Attivo/.test(t) && /Scaduto/.test(t), "elenco con stati");
assert.ok(/38,90 €/.test(t) && /Non ancora controllato/.test(t), "ultima lettura");
assert.ok(chiam.some((c) => c[0] === "osservatori_visti"), "aperta la scheda: richiami visti");
assert.equal(tutti(box).filter((n) => n.tag === "input" && /carta|iban|cvv|password/i.test(JSON.stringify(n.at))).length, 0, "nessun campo di pagamento");
assert.ok(!/compra ora|paga ora/i.test(t));
// scaduto: niente Controlla ora / Pausa, solo Elimina
const card3 = tutti(box).filter((n) => n.at && n.at.class === "ri-card")[2];
assert.equal(tutti(card3).filter((n) => n.tag === "button").length, 1);
// pausa dell'attivo
const card2 = tutti(box).filter((n) => n.at && n.at.class === "ri-card")[1];
await bottone(card2, /Pausa/).ev.click(); await tick();
assert.deepEqual(chiam.find((c) => c[0] === "osservatori_pausa"), ["osservatori_pausa", { id: "r2" }]);
// riprendi di quello scattato
await bottone(tutti(box).filter((n) => n.at && n.at.class === "ri-card")[0], /Riprendi/).ev.click(); await tick();
assert.deepEqual(chiam.find((c) => c[0] === "osservatori_riprendi"), ["osservatori_riprendi", { id: "r1" }]);
// elimina: conferma e flag
await bottone(box, /Elimina/).ev.click(); await tick();
assert.deepEqual(chiam.find((c) => c[0] === "osservatori_elimina"), ["osservatori_elimina", { id: "r1", conferma: true }]);
// controlla ora
await bottone(box, /Controlla ora/).ev.click(); await tick();
assert.equal(chiam.find((c) => c[0] === "osservatori_esegui_ora")[1].id, "r1");
// crea da frase: anteprima, conferma, poi crea con conferma:true
const campo = tutti(box).find((n) => n.tag === "input");
campo.value = "avvisami se la bolletta della luce non è pagata entro il 10";
await bottone(box, /Crea da frase/).ev.click(); await tick();
const cc = chiam.filter((c) => c[0] === "osservatori_crea");
assert.equal(cc.length, 2); assert.equal(cc[0][1].anteprima, true); assert.equal(cc[1][1].conferma, true);
assert.equal(cc[1][1].frase, "avvisami se la bolletta della luce non è pagata entro il 10");
// frase con carta: nessuna chiamata
const prima = chiam.length;
campo.value = "avvisami se scende, carta 4111 1111 1111 1111";
await bottone(box, /Crea da frase/).ev.click(); await tick();
assert.equal(chiam.length, prima, "mai con dati di carta");
// conferma negata: non crea
p._conferma = async () => false; campo.value = "dimmi quando arriva il pacco";
const n0 = chiam.filter((c) => c[0] === "osservatori_crea").length;
await bottone(box, /Crea da frase/).ev.click(); await tick();
assert.equal(chiam.filter((c) => c[0] === "osservatori_crea").length, n0 + 1, "solo l'anteprima");

// stato vuoto
elenco = { ora: "2026-12-20T10:00", da_vedere: 0, richiami: [] };
const box2 = h("div"); R.moduloRichiami(p, h, box2, {}); await tick();
assert.ok(/Nessun richiamo/.test(testi(box2)), "stato vuoto");
// errore con Riprova
fallisci = true;
const box3 = h("div"); R.moduloRichiami(p, h, box3, {}); await tick();
assert.ok(/Non riesco a leggere i richiami/.test(testi(box3)) && bottone(box3, /Riprova/), "errore con Riprova");

// carta in chat
const slot = h("div");
assert.equal(R.proponiRichiamo(p, h, slot, "che tempo fa", null), false);
assert.equal(R.proponiRichiamo(p, h, slot, "avvisami se il prezzo di cuffie scende sotto 40 €", () => {}), true);
assert.equal(R.proponiRichiamo(p, h, h("div"), "avvisami se il prezzo scende sotto 40 € carta 4111 1111 1111 1111", null), false);

// badge in Chat
const els = []; const doc = { visibilityState: "visible", createElement: () => { const e = { hidden: true, ev: {}, setAttribute() {}, addEventListener(k, f) { e.ev[k] = f; }, textContent: "" }; els.push(e); return e; } };
const timers = []; const W = { document: doc, setInterval: (f) => timers.push(f) };
elenco = { da_vedere: 2, richiami: [] }; fallisci = false;
let aperto = 0;
const pan = { _app: { appendChild() {} }, _tab: "chat", _showSettings: false, call: p.call, _go(t) { this._tab = t; }, _apriAssistente() { aperto++; } };
const setT = globalThis.setTimeout; globalThis.setTimeout = (f) => { timers.push(f); return 0; };
R.installa(pan, W);
globalThis.setTimeout = setT;
await timers[0](); await tick();
assert.equal(els[0].hidden, false); assert.ok(/2 richiami scattati/.test(els[0].textContent));
pan._go("posta"); assert.equal(els[0].hidden, true, "il badge sta solo in Chat");
pan._go("chat"); assert.equal(els[0].hidden, false);
els[0].ev.click(); assert.equal(aperto, 1); assert.equal(pan._agTipo, "richiami");
console.log("richiami_ui ok");
