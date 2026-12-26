// Parti pure di «Cosa so di te» e un giro della vista con un DOM minimo. Uso: node tests/memoria_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const F = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_memoria.js")).href);

assert.equal(F.riassunto({ totale: 0 }).startsWith("Ancora non so"), true);
assert.equal(F.riassunto({ totale: 1 }), "So 1 cosa di te.");
assert.equal(F.riassunto({ totale: 5 }), "So 5 cose di te.");
const cats = [{ cat: "persone", nome: "Persone", voci: [{ testo: "Luca è mio fratello" }, { testo: "Anna è la vicina" }] }, { cat: "luoghi", nome: "Luoghi", voci: [{ testo: "Lavoro a Milano" }] }];
assert.deepEqual(F.filtra(cats, "luca").map((c) => [c.cat, c.voci.length]), [["persone", 1]]);
assert.equal(F.filtra(cats, "").length, 2);
assert.equal(F.filtra(cats, "zzz").length, 0);
assert.ok(F.testoAnteprima({ esito: "segreto", messaggio: "Password no" }).includes("Password"));
assert.ok(F.testoAnteprima({ esito: "ok", personale: true }).includes("dati personali"));
assert.equal(F.testoAnteprima({ esito: "ok" }), "");
assert.ok(F.CSS.includes(".mm"));

// DOM minimo: la vista non si rompe e ogni scrittura porta conferma:true
class N { constructor(t) { this.tag = t; this.children = []; this.attrs = {}; this.ev = {}; this.value = ""; }
  appendChild(c) { this.children.push(c); return c; } removeChild(c) { this.children.splice(this.children.indexOf(c), 1); }
  get firstChild() { return this.children[0] || null; }
  addEventListener(e, f) { this.ev[e] = f; } setAttribute(k, v) { this.attrs[k] = v; }
  querySelector() { return null; } }
const h = (tag, a, ...kids) => { const n = new N(tag); Object.assign(n.attrs, a || {}); if (a && a.onclick) n.ev.click = a.onclick; if (a && a.text) n.text = a.text;
  kids.flat().forEach((k) => { if (k == null) return; n.children.push(typeof k === "string" ? { text: k, children: [] } : k); }); return n; };
const chiamate = [];
const dati = { totale: 1, categorie: [{ cat: "persone", nome: "Persone", voci: [{ id: "a1", testo: "Luca è mio fratello", fonte: "tu" }] }], tutte_le_categorie: [{ cat: "persone", nome: "Persone" }], esclusi: [], proposte: [{ id: "p1", testo: "Fai la spesa il sabato", motivo: "visto 4 volte" }] };
const p = { call: async (c, a) => { chiamate.push([c, a]); return c === "memoria_elenco" ? dati : {}; }, _conferma: async () => true, _toast() {} };
const box = new N("div");
F.monta(p, h, box, {});
await new Promise((r) => setTimeout(r, 10));
assert.equal(chiamate[0][0], "memoria_elenco");
const trova = (n, pred) => { if (pred(n)) return n; for (const c of n.children || []) { const r = trova(c, pred); if (r) return r; } return null; };
const accetta = trova(box, (n) => n.ev && n.ev.click && n.children[0] && n.children[0].text === "Sì, ricordalo");
assert.ok(accetta, "pulsante di accettazione della proposta");
await accetta.ev.click();
const scrittura = chiamate.find((c) => c[0] === "memoria_proposta_accetta");
assert.deepEqual(scrittura[1], { id: "p1", conferma: true });
const dimentica = trova(box, (n) => n.attrs && String(n.attrs["aria-label"] || "").startsWith("Dimentica:"));
assert.equal(dimentica, null, "le categorie sono chiuse finché non si aprono");
console.log("memoria_ui ok");

// «Memoria che cresce»: la proposta sotto la risposta si salva solo col tocco, «perché» solo se si può chiedere
chiamate.length = 0;
const bolla = new N("div"), msg = { proposta: { id: "p9", testo: "Preferisco il treno" }, perche: true };
let chiesto = "";
F.cartaRisposta(p, h, bolla, msg, (t) => { chiesto = t; });
assert.equal(chiamate.length, 0);
const perTesto = (t) => trova(bolla, (n) => n.ev && n.ev.click && n.children[0] && n.children[0].text === t);
await perTesto("Sì, ricordalo").ev.click();
assert.deepEqual(chiamate[0], ["memoria_proposta_accetta", { id: "p9", conferma: true }]);
assert.equal(msg.proposta, null);
await perTesto("Perché me lo dici?").ev.click();
assert.equal(chiesto, "Perché me lo dici?");
const senza = new N("div");
F.cartaRisposta(p, h, senza, { perche: true }, null);
assert.equal(senza.children.length, 0);
console.log("memoria che cresce: ok");
