// Prova delle parti pure di lio_extra_controllore.js e del montaggio con un DOM finto. Uso: node tests/controllore_ui.mjs
import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL } from "node:url";
const C = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_controllore.js")).href);

// etichette
assert.equal(C.etichettaVerdetto("consenti"), "Consentita");
assert.equal(C.etichettaVerdetto("chiedi"), "Chiede conferma");
assert.equal(C.etichettaVerdetto("blocca"), "Fermata");
assert.equal(C.etichettaVerdetto("boh"), "Da controllare");
assert.equal(C.etichettaRischio("alto"), "rischio alto");
assert.equal(C.etichettaRischio(undefined), "rischio medio");
assert.equal(C.nomeAzione("bozza_invia"), "bozza invia");

// voce del registro: dati sporchi non rompono nulla
const d = C.descriviVoce({ quando: "2026-12-22T10:05:33", comando: "bozza_invia", verdetto: "blocca", rischio: "alto", motivo: "Destinatario sospetto", dati: '{"a":"[EMAIL1]"}' });
assert.equal(d.verdetto, "blocca");
assert.equal(d.titolo, "bozza invia");
assert.ok(d.sotto.includes("2026-12-22 10:05") && d.sotto.includes("rischio alto") && d.sotto.includes("Destinatario sospetto"));
assert.equal(C.descriviVoce(null).verdetto, "chiedi");
assert.equal(C.descriviVoce({ verdetto: "xx" }).verdetto, "chiedi");
assert.ok(C.descriviVoce({ dati: "x".repeat(500) }).dati.length <= 160);

// risposta del server
assert.equal(C.datiControllo(new Error("x")), null);
assert.equal(C.datiControllo({ dati: { controllore: "consenti" } }), null);
assert.deepEqual(C.datiControllo({ dati: { controllore: "chiedi", motivo: "m", serve_conferma: true } }), { verdetto: "chiedi", motivo: "m", rischio: "medio", serveConferma: true });
assert.equal(C.datiControllo({ dati: { controllore: "blocca", serve_conferma: true } }).serveConferma, false);   // «fermata» non si aggira

// installa(): chiedi -> finestra -> riprova con la conferma; blocca -> errore; no -> errore
const chiama = [];
const mk = (risposte, si) => {
  const p = { call: async (c, a) => { chiama.push([c, a]); const r = risposte.shift(); if (r instanceof Error) throw r; return r; }, _conferma: async () => si };
  C.installa(p, {});
  return p;
};
const chiedi = Object.assign(new Error("Controllo di sicurezza: dubbio."), { dati: { controllore: "chiedi", motivo: "dubbio", serve_conferma: true } });
let p = mk([chiedi, { ok: 1 }], true);
assert.deepEqual(await p.call("bozza_invia", { id: 1 }), { ok: 1 });
assert.deepEqual(chiama[1][1], { id: 1, conferma_controllore: true });
assert.equal(chiama[0][1].conferma_controllore, undefined);
chiama.length = 0;
p = mk([chiedi], false);
await assert.rejects(() => p.call("bozza_invia", {}), /dubbio/);
assert.equal(chiama.length, 1);
chiama.length = 0;
const blocca = Object.assign(new Error("Fermata"), { dati: { controllore: "blocca", motivo: "no", serve_conferma: true } });
p = mk([blocca], true);
await assert.rejects(() => p.call("bozza_invia", {}), /Fermata/);
assert.equal(chiama.length, 1);
chiama.length = 0;
p = mk([new Error("altro")], true);
await assert.rejects(() => p.call("x", {}), /altro/);
// installa due volte: un solo giro
const ancora = p.call; C.installa(p, {}); assert.equal(p.call, ancora);

// montaggio con DOM finto: interruttore e registro, nessun segreto nei testi
class N { constructor(t, a, k) { this.tag = t; this.attr = a || {}; this.children = k.filter(Boolean); this.text = this.attr.text || ""; this.ev = {}; }
  get firstChild() { return this.children[0] || null; } removeChild(c) { this.children.splice(this.children.indexOf(c), 1); }
  appendChild(c) { this.children.push(c); return c; } getAttribute(k) { return this.attr[k]; } setAttribute(k, v) { this.attr[k] = v; }
  addEventListener(e, f) { this.ev[e] = f; } }
const h = (t, a, ...k) => new N(t, a, k.map((x) => (typeof x === "string" ? Object.assign(new N("#t", { text: x }, []), {}) : x)));
const tutto = (n, o = []) => { o.push(n); n.children.forEach((c) => tutto(c, o)); return o; };
const testi = (n) => tutto(n).map((x) => x.text).join("|");
const log = [];
let acceso = true;
const pp = { call: async (c, a) => { log.push([c, a]); if (c === "controllore_stato") return { acceso }; if (c === "controllore_registro") return { voci: [{ quando: "2026-12-22T09:00:00", comando: "invia_messaggio", verdetto: "chiedi", rischio: "medio", motivo: "Destinatario non detto", dati: '{"a":"[EMAIL1]"}' }] };
  if (c === "controllore_imposta") { acceso = a.acceso; return { acceso }; } return {}; }, _conferma: async () => true };
const box = new N("div", {}, []);
const m = C.montaControllore(pp, h, box, { dire: () => {} });
await new Promise((r) => setTimeout(r, 20));
let t = testi(box);
assert.ok(t.includes("Controllore acceso") && t.includes("Controlli recenti") && t.includes("Chiede conferma") && t.includes("[EMAIL1]"));
assert.ok(t.includes("non è infallibile"));
const sw = tutto(box).find((x) => x.attr.role === "switch");
assert.equal(sw.attr["aria-checked"], "true");
await sw.ev.click(); await new Promise((r) => setTimeout(r, 20));
assert.deepEqual(log.find((x) => x[0] === "controllore_imposta")[1], { acceso: false, conferma: true });
assert.ok(testi(box).includes("Controllore spento"));
console.log("controllore_ui: ok");
