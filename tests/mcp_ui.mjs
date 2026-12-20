// Interfaccia degli strumenti esterni (MCP). Uso: node tests/mcp_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const dir = path.resolve("homeassistant/www/assistente");
const M = await import(pathToFileURL(path.join(dir, "lio_extra_mcp.js")).href);

// funzioni pure
assert.equal(M.rischioAlto("critico"), true);
assert.equal(M.rischioAlto("azione_esterna"), true);
assert.equal(M.rischioAlto("lettura"), false);
assert.equal(M.rischioAlto("scrittura"), false);
assert.equal(M.data("2026-12-20T09:05:33"), "20/12 09:05");
assert.equal(M.data(null), "mai");
assert.ok(/non lo esegue come comando/.test(M.NOTA) && /non partono mai da soli/.test(M.NOTA));
assert.ok(M.argsAggiungi({ nome: "x" }).errore);
assert.ok(M.argsAggiungi({ nome: "Note", url: "http://sito.it/mcp" }).errore, "su Internet solo https");
assert.ok(M.argsAggiungi({ nome: "Note", url: "https://sito.it/mcp", rete: "privata" }).errore, "privata: serve la dichiarazione");
assert.deepEqual(M.argsAggiungi({ nome: "Note", url: "https://sito.it/mcp", token: " t0ken1234 ", evil: "x" }).args,
  { nome: "Note", trasporto: "http", rete: "pubblica", conferma: true, url: "https://sito.it/mcp", token: "t0ken1234" });
assert.equal(M.argsAggiungi({ nome: "Nas", url: "http://nas.casa/mcp", rete: "privata", mio: true }).args.conferma_rete_privata, true);
assert.equal(M.argsAggiungi({ nome: "Loc", trasporto: "stdio", programma: "esempio" }).args.programma, "esempio");
assert.ok(M.argsAggiungi({ nome: "Loc", trasporto: "stdio" }).errore);
assert.match(M.riepilogoServer({ nome: "A", stato: "sospeso", rete: "privata", strumenti: [{ abilitato: true }, { abilitato: false }], ultimo_uso: null }).titolo, /sospeso/);
assert.match(M.riepilogoServer({ nome: "A", stato: "attivo", rete: "pubblica", strumenti: [{ abilitato: true }, { abilitato: false }] }).sotto, /1 di 2 strumenti accesi/);

// finto DOM minimo
const nodo = (tag, at, fig) => {
  const n = { tag, at: at || {}, fig: fig || [], ev: {}, disabled: false, checked: false, value: "" };
  Object.defineProperty(n, "firstChild", { get() { return n.fig[0] || null; } });
  n.removeChild = (c) => { n.fig.splice(n.fig.indexOf(c), 1); };
  n.appendChild = (c) => { n.fig.push(c); return c; };
  n.addEventListener = (e, f) => { n.ev[e] = f; };
  n.getAttribute = (k) => n.at[k];
  n.setAttribute = (k, v) => { n.at[k] = v; };
  return n;
};
const h = (tag, at, ...fig) => { const n = nodo(tag, at); const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : nodo("#t", { text: String(f) }))); fig.forEach(agg); return n; };
const tutti = (r) => { const o = []; const g = (n) => { o.push(n); (n.fig || []).forEach(g); }; g(r); return o; };
const testo = (r) => tutti(r).filter((n) => n.at && n.at.text).map((n) => n.at.text).join(" | ");
const con = (r, re) => tutti(r).filter((n) => n.tag === "button" && re.test(JSON.stringify(n.at) + JSON.stringify(n.fig)));

const TOKEN = "tok-segretissimo-12345";
let stato = { permesso: "lettura_proposta", programmi: [], server: [{ id: "prova", nome: "Prova", rete: "pubblica", stato: "attivo", livello: "lettura", ultimo_uso: null, usi: 0,
  strumenti: [{ nome: "eco", descrizione: "Ripete", rischio: "lettura", abilitato: true }, { nome: "pagamento_effettua", descrizione: "", rischio: "critico", abilitato: false }] }] };
const chiam = [];
const p = { _toast() {}, call: async (c, a) => { chiam.push([c, a]); if (c === "mcp_server_elenco") return stato; if (c === "mcp_server_aggiungi") return { server: { id: "nuovo" } }; if (c === "mcp_registro") return { voci: [{ quando: "2026-12-20T10:00:00", dettaglio: "Prova/eco [lettura] lio" }] }; return {}; } };
const box = h("div");
M.montaMcp(p, h, box);
await new Promise((r) => setTimeout(r, 5));
let t = testo(box);
assert.ok(/Prova/.test(t) && /Legge/.test(t) && /Critico/.test(t) && /1 di 2 strumenti accesi/.test(t));
assert.ok(!tutti(box).some((n) => n.tag === "input"), "il token non e' mai mostrato in elenco");

// strumento critico: un tocco non basta, serve «Ho capito»
const sw = tutti(box).filter((n) => n.tag === "button" && n.at.role === "switch");
assert.equal(sw.length, 2);
await sw[1].ev.click();
await new Promise((r) => setTimeout(r, 5));
assert.ok(!chiam.some((c) => c[0] === "mcp_strumento_imposta"), "nessuna chiamata prima della conferma del rischio");
assert.ok(/mai da solo|non lo userà mai da solo/.test(testo(box)));
await con(box, /Ho capito/)[0].ev.click();
await new Promise((r) => setTimeout(r, 5));
const imp = chiam.find((c) => c[0] === "mcp_strumento_imposta");
assert.deepEqual(imp[1], { server: "prova", strumento: "pagamento_effettua", abilitato: true, conferma: true, accetto_rischio: true });

// la lettura si accende/spegne con un tocco, senza accetto_rischio
chiam.length = 0;
await tutti(box).filter((n) => n.at.role === "switch")[0].ev.click();
await new Promise((r) => setTimeout(r, 5));
assert.deepEqual(chiam[0], ["mcp_strumento_imposta", { server: "prova", strumento: "eco", abilitato: false, conferma: true }]);

// revoca in due tocchi
chiam.length = 0;
const rev = con(box, /Scollega/)[0];
await rev.ev.click();
assert.ok(!chiam.some((c) => c[0] === "mcp_server_togli"));
await rev.ev.click();
await new Promise((r) => setTimeout(r, 5));
assert.deepEqual(chiam.find((c) => c[0] === "mcp_server_togli")[1], { server: "prova", conferma: true });

// livello del server
chiam.length = 0;
const liv = tutti(box).find((n) => n.tag === "select");
liv.value = "lettura_proposta";
await liv.ev.change();
assert.deepEqual(chiam[0], ["mcp_server_imposta", { server: "prova", livello: "lettura_proposta", conferma: true }]);

// modulo di aggiunta: il token parte una volta e il campo si svuota
chiam.length = 0;
await con(box, /Collega un server/)[0].ev.click();
const campi = tutti(box).filter((n) => n.tag === "input" && n.at.type !== "checkbox");
const [nome, url, tok] = campi;
assert.equal(tok.at.type, "password");
nome.value = "Note"; await nome.ev.input();
url.value = "https://mcp.esempio.it/mcp"; await url.ev.input();
tok.value = TOKEN; await tok.ev.input();
await con(box, /^.*Collega"/)[0].ev.click();
await new Promise((r) => setTimeout(r, 10));
const agg = chiam.find((c) => c[0] === "mcp_server_aggiungi");
assert.equal(agg[1].token, TOKEN);
assert.equal(agg[1].conferma, true);
assert.ok(chiam.some((c) => c[0] === "mcp_server_scopri" && c[1].server === "nuovo"));
assert.equal(tok.value, "", "campo token svuotato");
assert.ok(!JSON.stringify(testo(box)).includes(TOKEN));

// registro: solo cio' che e' passato
await con(box, /Cosa è stato usato/)[0].ev.click();
await new Promise((r) => setTimeout(r, 5));
assert.ok(/Prova\/eco \[lettura\] lio/.test(testo(box)));

// permesso «nessuno»
stato = { permesso: "nessuno", programmi: [], server: [] };
const box2 = h("div"); M.montaMcp(p, h, box2);
await new Promise((r) => setTimeout(r, 5));
assert.ok(/bloccati nei Permessi/.test(testo(box2)));
console.log("mcp_ui: ok");
