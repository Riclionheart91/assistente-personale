// Scheda «Iniziativa e routine»: spenta di default, conferme. Uso: node tests/programmati_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const M = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_programmati.js")).href);

const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {}, value: "", disabled: false, firstChild: null };
  n.appendChild = (c) => { n.fig.push(c); n.firstChild = n.fig[0]; }; n.removeChild = () => { n.fig.shift(); n.firstChild = n.fig[0] || null; };
  n.addEventListener = (e, f) => { n.ev[e] = f; };
  fig.forEach((c) => n.appendChild(typeof c === "object" ? c : { tag: "#t", at: { text: String(c) }, fig: [] })); return n; };
const tutti = (n, o = []) => { o.push(n); (n.fig || []).forEach((x) => tutti(x, o)); return o; };
const testi = (b) => tutti(b).map((n) => n.at && n.at.text).filter(Boolean).join(" | ");
const bottone = (b, t) => tutti(b).find((n) => n.tag === "button" && n.fig[0] && n.fig[0].at.text === t);

let stato = { attiva: false, tetto: 5, oggi: 0, routine: [], riepilogo: [] };
const chiamate = [];
let si = false;
const p = { _toast() {}, _conferma: async () => si, call: async (c, a) => {
  chiamate.push([c, a]);
  if (c === "iniziativa_imposta") stato = { ...stato, attiva: a.attiva ?? stato.attiva };
  if (c === "iniziativa_stato") return stato;
  return {};
} };
const box = h("div");
await M.monta(p, h, box);
assert.match(testi(box), /Spenta/);
assert.match(testi(box), /non invia, non scrive e non paga/);
assert.equal(bottone(box, "Aggiungi routine"), undefined);
await bottone(box, "Accendi").ev.click();
assert.deepEqual(chiamate.find((x) => x[0] === "iniziativa_imposta")[1], { attiva: true, conferma: true });

stato = { ...stato, routine: [{ id: "r1", azione: "fammi il punto", quando: "ogni lunedì alle 08:00", stato: "attiva", effetto: "x" }] };
const box2 = h("div");
await M.monta(p, h, box2);
assert.match(testi(box2), /ogni lunedì alle 08:00/);
await bottone(box2, "Elimina").ev.click();
assert.equal(chiamate.some((x) => x[0] === "routine_elimina"), false, "senza conferma non elimina");
si = true;
await bottone(box2, "Elimina").ev.click();
assert.deepEqual(chiamate.find((x) => x[0] === "routine_elimina")[1], { id: "r1", conferma: true });
console.log("programmati ok");
