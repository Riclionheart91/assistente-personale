// Parti pure e schermate di Osservatori / Piano / Registro. Uso: node tests/osservatori_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const dir = path.resolve("homeassistant/www/assistente");
const O = await import(pathToFileURL(path.join(dir, "lio_extra_osservatori.js")).href);
const A = await import(pathToFileURL(path.join(dir, "lio_extra_agente.js")).href);

// frasi in chat
assert.deepEqual(O.rilevaOsserva("avvisami se cambia https://www.comune.it/bandi"), { tipo: "pagina", url: "https://www.comune.it/bandi", nome: "Pagina comune.it" });
const r = O.rilevaOsserva("avvisami quando compare «posto libero» su https://corsi.it/nuoto");
assert.equal(r.tipo, "parola"); assert.equal(r.parola, "posto libero"); assert.equal(r.url, "https://corsi.it/nuoto");
const r2 = O.rilevaOsserva("avvisami quando esce il biglietto dei Coldplay");
assert.equal(r2.tipo, "ricerca"); assert.ok(r2.query.includes("Coldplay"));
assert.equal(O.rilevaOsserva("che tempo fa domani"), null);
assert.equal(O.rilevaOsserva("avvisami se cambia https://a.it con la carta 4111 1111 1111 1111"), null, "mai con numeri lunghi");
// argomenti: nessun campo di pagamento
const ar = O.argsCrea({ tipo: "pagina", nome: " Bando ", url: "https://a.it", carta: "4111", password: "x", ogni_min: "60", scade_giorni: "7" });
assert.deepEqual(ar, { tipo: "pagina", nome: "Bando", url: "https://a.it", ogni_min: 60, scade_giorni: 7 });
// utilita'
assert.equal(O.frequenza(30), "ogni 30 min"); assert.equal(O.frequenza(360), "ogni 6 ore"); assert.equal(O.frequenza(4320), "ogni 3 giorni");
assert.equal(O.apribile("https://a.it/x"), true); assert.equal(O.apribile("https://u:p@a.it"), false); assert.equal(O.apribile("javascript:1"), false);
assert.equal(O.quando("2026-12-20T15:30:00", "2026-12-20T10:00:00"), "alle 15:30");
assert.equal(O.quando("2026-12-21T08:05:00", "2026-12-20T10:00:00"), "domani alle 08:05");
assert.ok(/non accedono con password/.test(O.NOTA_LETTURA));
assert.equal(A.TIPI.osserva, "Osservatori");

// schermate con un h finto
const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {}, firstChild: null }; const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : { tag: "#t", at: { text: String(f) }, fig: [] })); fig.forEach(agg); n.appendChild = (c) => { n.fig.push(c); n.firstChild = n.fig[0]; }; n.removeChild = () => { n.fig.shift(); n.firstChild = n.fig[0] || null; }; n.addEventListener = (e, f) => { n.ev[e] = f; }; n.disabled = false; n.value = ""; n.firstChild = n.fig[0] || null; return n; };
const chiam = [];
const risposte = {
  osserva_elenco: { osservatori: [{ id: "o1", tipo: "pagina", nome: "Bando", attivo: true, ogni_min: 360, ultimo_esito: "nessun cambiamento", avvisi: 1 }], config: { controlli_giorno: 48, attivo: true }, limiti: { intervallo_min: 30 }, tipi: ["pagina", "parola", "ricerca"] },
  piano_azioni: { ora: "2026-12-20T10:00", voci: [{ id: "oss:o1", tipo: "osservatore", titolo: "Controllo «Bando»", quando: "2026-12-20T15:00", nota: "x", azioni: ["ferma", "rimanda"] }, { id: "bozza:1", tipo: "attesa", titolo: "Bozza pronta", quando: "2026-12-20T10:00", azioni: [] }] },
  registro_attivita: { righe: [{ quando: "2026-12-20T09:00:00", conn: "esterne", comando: "osserva_crea", esito: "ok", nota: "" }], connessioni: ["posta", "esterne"] },
};
const p = { call: async (c, a) => { chiam.push([c, a]); return risposte[c] || {}; }, _toast() {}, _conferma: async () => true };
const tutti = (n, o = []) => { o.push(n); (n.fig || []).forEach((x) => tutti(x, o)); return o; };
const box = h("div");
const redisegna = O.moduloOsservatori(p, h, box, { dire() {} });
await new Promise((r) => setTimeout(r, 10));
let nodi = tutti(box);
let testi = nodi.filter((n) => n.at && n.at.text).map((n) => n.at.text).join(" | ");
assert.ok(/Bando/.test(testi) && /ogni 6 ore/.test(JSON.stringify(nodi.map((n) => n.at))), "elenco");
assert.equal(nodi.filter((n) => n.tag === "input" && /carta|iban|cvv|password/i.test(JSON.stringify(n.at))).length, 0, "nessun campo di pagamento");
assert.ok(!/compra|paga ora/i.test(testi));
// Togli: conferma e poi chiamata col flag
const bTogli = nodi.filter((n) => n.tag === "button").find((b) => /Togli/.test(JSON.stringify(b.fig)));
await bTogli.ev.click(); await new Promise((r) => setTimeout(r, 5));
assert.deepEqual(chiam.find((c) => c[0] === "osserva_togli"), ["osserva_togli", { id: "o1", conferma: true }]);
// Piano
const sez = tutti(box).filter((n) => n.tag === "button" && n.at.role === "tab");
await sez[1].ev.click(); await new Promise((r) => setTimeout(r, 10));
nodi = tutti(box);
testi = nodi.filter((n) => n.at && n.at.text).map((n) => n.at.text).join(" | ");
assert.ok(/Cosa farò nelle prossime ore/.test(testi) && /Controllo «Bando»/.test(testi) && /Aspetta te/.test(testi));
const bFerma = nodi.filter((n) => n.tag === "button").find((b) => /Ferma/.test(JSON.stringify(b.fig)));
await bFerma.ev.click(); await new Promise((r) => setTimeout(r, 5));
assert.deepEqual(chiam.find((c) => c[0] === "piano_voce"), ["piano_voce", { id: "oss:o1", azione: "ferma" }]);
// Registro
await tutti(box).filter((n) => n.tag === "button" && n.at.role === "tab")[2].ev.click(); await new Promise((r) => setTimeout(r, 10));
testi = tutti(box).filter((n) => n.at && n.at.text).map((n) => n.at.text).join(" | ");
assert.ok(/osserva_crea/.test(testi));
assert.ok(chiam.some((c) => c[0] === "registro_attivita" && c[1].giorni === 30));
console.log("osservatori_ui ok");
