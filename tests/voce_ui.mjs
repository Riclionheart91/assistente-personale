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

// ---- Chiamata a voce continua (lio_extra_chiamata.js): schermata con DOM finto
{
  class N {
    constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.listeners = {}; this.parentNode = null; this._t = ""; this.className = ""; this.hidden = false; this.value = ""; }
    get firstChild() { return this.children[0] || null; }
    get lastChild() { return this.children[this.children.length - 1] || null; }
    appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
    removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; return c; }
    remove() { if (this.parentNode) this.parentNode.removeChild(this); }
    setAttribute(k, v) { this.attrs[k] = String(v); if (k === "hidden") this.hidden = true; }
    removeAttribute(k) { delete this.attrs[k]; if (k === "hidden") this.hidden = false; }
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
    addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
    click() { (this.listeners.click || []).forEach((f) => f({})); }
    all(f, o = []) { this.children.forEach((c) => { if (f(c)) o.push(c); c.all(f, o); }); return o; }
    querySelector(sel) { const m = /^\.([\w-]+)$/.exec(sel); return this.all((n) => m && n.className.split(" ").includes(m[1]))[0] || null; }
    set textContent(v) { this.children = []; this._t = String(v); }
    get textContent() { return this._t + this.children.map((c) => c.textContent).join(""); }
  }
  const doc = { hidden: false, body: new N("body"), createElement: (t) => new N(t), addEventListener() {}, removeEventListener() {} };
  globalThis.document = doc;
  const h = (tag, attrs, ...kids) => {
    const e = new N(tag);
    for (const k of Object.keys(attrs || {})) { const v = attrs[k]; if (v == null || v === false) continue; if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else if (k.startsWith("on") && typeof v === "function") e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? "" : v); }
    const ap = (x) => { if (Array.isArray(x)) x.forEach(ap); else if (x != null && x !== false) e.appendChild(typeof x === "object" ? x : Object.assign(new N("#t"), { _t: String(x) })); };
    kids.forEach(ap);
    return e;
  };
  const CH = await import("../homeassistant/www/assistente/lio_extra_chiamata.js");
  const istanze = [];
  class SRf { constructor() { istanze.push(this); } start() { this.on = true; } abort() { this.on = false; } }
  const dette = [];
  const W = { document: doc, webkitSpeechRecognition: SRf, SpeechSynthesisUtterance: class { constructor(t) { this.text = t; } },
    speechSynthesis: { speak(u) { dette.push(u.text); this.u = u; }, cancel() { const u = this.u; this.u = null; if (u && u.onend) u.onend(); }, getVoices: () => [] }, navigator: {} };
  const inviati = [];
  const bus = { fn: null, api: { manda: async (t) => { inviati.push(t); } } };
  const p = {};
  const toast = [];
  const ch = CH.apri(p, h, { bus, call: async () => ({ lavori: [] }), toast: (t) => toast.push(t), W });
  assert.ok(ch && p._chiamata, "la chiamata si apre");
  assert.equal(istanze.length, 1, "il microfono parte dopo il tocco che apre la chiamata");
  const testi = () => ch.root.textContent;
  assert.ok(testi().includes("Ascolto")); assert.ok(testi().includes("Microfono acceso"));
  const bt = (nome) => ch.root.all((n) => n.tag === "button" && n.getAttribute("aria-label") && n.getAttribute("aria-label").startsWith(nome))[0];
  assert.ok(bt("Termina") && bt("Muto") && bt("Riduci"));
  // una seconda apertura riusa la stessa chiamata
  assert.equal(CH.apri(p, h, { bus, call: async () => ({}), toast() {}, W }), p._chiamata);
  // risposta di Lio -> voce
  bus.fn({ t: "lio", testo: "Ho trovato tre opzioni.", scelte: [{ testo: "A" }] });
  assert.ok(testi().includes("Parlo")); assert.ok(dette.some((x) => x.includes("tre opzioni")));
  // tocco sulla scena = barge-in
  const scena = ch.root.children[0]; scena.click(); assert.equal(W.speechSynthesis.u, null); assert.ok(testi().includes("Ascolto"));
  // riduci: la schermata sparisce, resta la pillola e il microfono acceso
  bt("Riduci").click(); assert.equal(ch.root.hidden, true); assert.equal(ch.mini.hidden, false); assert.equal(istanze[0].on, true);
  ch.mini.click(); assert.equal(ch.root.hidden, false);
  // muto
  bt("Muto").click(); assert.ok(testi().includes("Microfono spento")); assert.equal(istanze[0].on, false);
  bt("Muto").click(); assert.ok(testi().includes("Microfono acceso"));
  // impostazioni: velocita' e nota di privacy
  bt("Impostazioni della voce").click();
  assert.ok(testi().includes("mai l'audio")); assert.ok(ch.root.querySelector(".imp"));
  // termina: tutto spento e bus ripulito
  const bus0 = bus.fn; bt("Termina").click();
  assert.equal(p._chiamata, null); assert.equal(bus.fn, null); assert.equal(ch.root.parentNode, null);
  assert.ok(!istanze[istanze.length - 1].on, "microfono spento a Termina");
  // senza chat aperta (nessun bus.api) non parte niente
  assert.equal(CH.apri({}, h, { bus: { fn: null }, toast: (t) => toast.push(t), W }), null);
  // senza SpeechRecognition: messaggio chiaro, nessun microfono
  const p2 = {};
  const W2 = Object.assign({}, W, { webkitSpeechRecognition: undefined });
  const ch2 = CH.apri(p2, h, { bus: { fn: null, api: { manda: async () => {} } }, call: async () => ({}), toast() {}, W: W2 });
  assert.ok(ch2.root.textContent.includes("tastiera")); ch2.chiudi();
  // nota di privacy dichiarata
  assert.ok(CH.NOTA_PRIVACY.includes("mai l'audio"));
  // il modulo non registra audio ne' parla con server
  const src2 = readFileSync(new URL("../homeassistant/www/assistente/lio_extra_chiamata.js", import.meta.url), "utf8");
  assert.ok(!/MediaRecorder|getUserMedia|fetch\(|voce_casa|notifica_vocale/.test(src2));
  console.log("chiamata_ui ok");
}
