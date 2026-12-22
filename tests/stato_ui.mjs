// Prova del core e della UI dello stato a livelli (lio_extra_stato_core.js, lio_extra_stato.js). Uso: node tests/stato_ui.mjs
import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL } from "node:url";
const dir = path.resolve("homeassistant/www/assistente");
const C = await import(pathToFileURL(path.join(dir, "lio_extra_stato_core.js")).href);
const U = await import(pathToFileURL(path.join(dir, "lio_extra_stato.js")).href);

const job = (k) => Object.assign({ id: "j1", tipo: "ricerca", titolo: "Prezzi lavatrici", stato: "in_corso", passo_corrente: "Cerco le offerte migliori oggi", progresso: 40 }, k || {});

// livelli
let v = C.livelli(job());
assert.equal(v.stato, "lavoro");
assert.ok(v.l1.startsWith("🔎 ") && v.l1.split(" ").length <= 5);
assert.ok(v.l2.includes("40%"));
assert.equal(v.l3[v.l3.length - 1].s, "corso");
const mappa = { in_coda: "coda", in_corso: "lavoro", serve_te: "attesa", in_pausa: "pausa", finito: "finito", errore: "errore", annullato: "finito" };
for (const [raw, st] of Object.entries(mappa)) { const x = C.livelli(job({ stato: raw, errore: "boh" })); assert.equal(x.stato, st); assert.ok(x.l1 && x.l2 && x.l3.length, raw); }
assert.equal(C.livelli(null), null);
assert.equal(C.livelli(job({ stato: "boh" })), null);
assert.deepEqual(C.livelli(job({ stato: "serve_te" })).azioni.map((a) => a.id), ["apri", "annulla"]);
assert.deepEqual(C.livelli(job({ tipo: "compito" })).azioni.map((a) => a.id), ["pausa", "annulla"]);
assert.deepEqual(C.livelli(job({ tipo: "compito", stato: "in_pausa" })).azioni.map((a) => a.id), ["riprendi", "annulla"]);

// speculare al server: i livelli gia' calcolati dal server vengono ri-mascherati e ripuliti
const srv = C.livelli(job({ stato_lavoro: { stato: "lavoro", l1: "🔎 Leggo", l2: "mail a x@y.it", progresso: 5, l3: [{ t: "https://a.it/p?k=SEGRETO", s: "boh" }], azioni: [{ id: "hack", testo: "x" }, { id: "annulla", testo: "Annulla" }] } }));
assert.ok(!JSON.stringify(srv).includes("x@y.it") && !JSON.stringify(srv).includes("SEGRETO"));
assert.deepEqual(srv.azioni.map((a) => a.id), ["annulla"]);
assert.equal(srv.l3[0].s, "fatto");

// mascheramento
assert.equal(C.maschera("Apro https://www.Esselunga.it/a/b?sid=1 ora"), "Apro www.esselunga.it/… ora");
for (const [s, no] of [["mail mario@rossi.it", "mario"], ["IBAN IT60X0542811101000000123456", "IT60"], ["carta 4111 1111 1111 1111", "4111"], ["password: Segreta1!", "Segreta"], ["a1b2c3d4e5f6a1b2c3d4e5f6a1b2", "a1b2c3d4e5"]]) assert.ok(!C.maschera(s).includes(no), s);
assert.equal(C.maschera("Confronto 12 prodotti a 4,50 €"), "Confronto 12 prodotti a 4,50 €");
assert.ok(C.maschera("parola ".repeat(50), 40).length <= 40);

// narrazione
for (const ev of ["inizio", "avanzamento", "scelta", "pausa", "fine", "errore"]) { const f = C.narra(job({ titolo: "x ".repeat(80) }), ev, { motivo: "rete assente", passo: "Leggo" }); assert.ok(f && f.length <= 80, ev); }
assert.equal(C.narra(job(), "avanzamento", { passo: "Leggo", pct: 50 }), "Leggo · 50%");
assert.equal(C.narra({ tipo: "naviga" }, "inizio"), "Apro la pagina e la leggo");

// spesa: l'esempio del brief
const vs = { stato: "lavoro", fase_n: 3, fasi_tot: 5, riga_stato: "Confronto i prezzi · 3/5", errore: "",
  voci: Array.from({ length: 12 }, (_, i) => ({ id: "v" + i, stato: i >= 4 ? "da_cercare" : "da_scegliere" })), carrello: { pezzi: 2, totale: 62.4, totale_txt: "62,40 €" } };
const sp = C.livelli(C.daSpesa(vs));
assert.equal(sp.l2, "Controllo 4 prodotti su 12 · totale parziale 62,40 €");
assert.equal(sp.l3[0].t, "Leggo l'inventario");
assert.equal(C.livelli(C.daSpesa({ ...vs, stato: "scelta" })).stato, "attesa");
assert.ok(C.livelli(C.daSpesa({ ...vs, stato: "riepilogo" })).l2.includes("lo paghi tu"));
assert.equal(C.livelli(C.daSpesa({ ...vs, errore: "no" })).stato, "errore");
assert.equal(C.daSpesa({ stato: null }), null);

// scelta del lavoro da mostrare
const ora = Date.parse("2026-12-22T10:00:00");
assert.equal(C.sceglilavoro([job({ stato: "in_coda", id: "a" }), job({ stato: "serve_te", id: "b" })], ora).id, "b");
assert.equal(C.sceglilavoro([job({ stato: "finito", aggiornato: "2026-12-22T09:59:00" })], ora).stato, "finito");
assert.equal(C.sceglilavoro([job({ stato: "finito", aggiornato: "2026-12-22T09:00:00" })], ora), null);
assert.equal(C.sceglilavoro(null, ora), null);

// limitatore: 1 aggiornamento ogni 2 s, accorpa, i cambi di stato passano subito
{
  let t = 0; const timers = []; const visti = [];
  const L = C.creaLimitatore((x) => visti.push(x), { ora: () => t, setT: (f, d) => { timers.push({ f, d }); return timers.length; }, clearT: () => {} });
  assert.equal(L.invia("a"), true);
  t = 500; assert.equal(L.invia("b"), false);
  t = 900; assert.equal(L.invia("c"), false);
  assert.equal(timers.length, 1);
  assert.deepEqual(visti, ["a"]);
  t = 2000; timers[0].f();
  assert.deepEqual(visti, ["a", "c"]);                    // b accorpato
  t = 2100; assert.equal(L.invia("d", true), true);       // urgente
  assert.deepEqual(visti, ["a", "c", "d"]);
}

// API globale + evento
{
  const eventi = [];
  class CE { constructor(n, o) { this.type = n; this.detail = o && o.detail; } }
  const W = { CustomEvent: CE, dispatchEvent: (e) => { eventi.push(e); return true; } };
  U.installa({}, W);
  assert.ok(W.LioStato && typeof W.LioStato.set === "function");
  const prima = W.LioStato; U.installa({}, W); assert.equal(W.LioStato, prima);   // una volta sola
  const r = W.LioStato.set(job({ id: "z", passo_corrente: "Leggo https://a.it/x?k=SEGRETO" }));
  assert.equal(r.stato, "lavoro");
  assert.equal(eventi.length, 1);
  assert.equal(eventi[0].type, "lio:stato");
  assert.equal(eventi[0].detail.stato, "lavoro");
  assert.ok(!JSON.stringify(eventi[0].detail).includes("SEGRETO"));
  W.LioStato.set(job({ id: "z", stato: "serve_te" }));      // cambio di stato: subito, nessuna attesa
  assert.equal(eventi.length, 2);
  assert.deepEqual(eventi[1].detail.azioni, ["apri", "annulla"]);
  W.LioStato.set(null);
  assert.equal(eventi[2].detail.stato, null);               // stato vuoto
  W.LioStato.ascolta(() => { throw new Error("rotto"); });  // un ascoltatore rotto non blocca
  W.LioStato.set(job({ id: "q", stato: "errore", errore: "no" }));
  assert.equal(eventi.length, 4);
}

// UI con un DOM minimo
class El {
  constructor(t) { this.tag = t; this.children = []; this.attrs = {}; this.L = {}; this.parentNode = null; this.style = {}; this.id = ""; this._t = ""; this.hidden = false;
    const s = this; this.classList = { add: (c) => { const a = new Set(s.cls()); a.add(c); s.className = [...a].join(" "); }, remove: (c) => { s.className = s.cls().filter((x) => x !== c).join(" "); }, contains: (c) => s.cls().includes(c) }; this.className = ""; }
  cls() { return String(this.className || "").split(/\s+/).filter(Boolean); }
  get firstChild() { return this.children[0] || null; }
  set textContent(x) { this.children = []; this._t = String(x); } get textContent() { return this._t + this.children.map((c) => c.textContent).join(""); }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; return c; }
  insertBefore(c, r) { c.parentNode = this; const i = r ? this.children.indexOf(r) : -1; if (i < 0) this.children.push(c); else this.children.splice(i, 0, c); return c; }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === "hidden") this.hidden = true; if (k === "class") this.className = v; }
  removeAttribute(k) { delete this.attrs[k]; if (k === "hidden") this.hidden = false; }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  hasAttribute(k) { return k in this.attrs; }
  addEventListener(n, f) { (this.L[n] = this.L[n] || []).push(f); }
  click() { (this.L.click || []).forEach((f) => f({})); }
  all(f, out = []) { for (const c of this.children) { if (f(c)) out.push(c); c.all(f, out); } return out; }
  querySelector(sel) { const c = sel.replace(".", ""); return this.all((e) => e.cls().includes(c))[0] || null; }
}
const h = (tag, a, ...kids) => { const e = new El(tag); for (const [k, v] of Object.entries(a || {})) { if (k === "text") e.textContent = v; else if (k === "hidden") { e.setAttribute("hidden", ""); } else e.setAttribute(k, v); } for (const k of kids) if (k) e.appendChild(k); return e; };
{
  const chat = new El("div"); chat.className = "chat"; const log = new El("div"); log.className = "log"; chat.appendChild(log);
  const azioni = [];
  const S = U.creaStato({});
  const m = U.montaChat({}, h, { chat, log, doc: { defaultView: {} }, stato: S, azione: (id, j) => azioni.push([id, j && j.id]) });
  const riga = chat.querySelector(".ls-riga");
  assert.ok(riga && chat.children[0] === riga && riga.hidden, "stato vuoto: riga nascosta, prima del log");
  m.aggiorna(job());
  assert.ok(!riga.hidden && chat.classList.contains("ls-on"));
  assert.ok(riga.querySelector(".ls-l1").textContent.startsWith("🔎"));
  assert.equal(riga.getAttribute("data-stato"), "lavoro");
  const capo = riga.querySelector(".ls-capo"), corpo = riga.querySelector(".ls-corpo");
  assert.equal(capo.getAttribute("aria-expanded"), "false"); assert.ok(corpo.hidden);
  capo.click();
  assert.equal(capo.getAttribute("aria-expanded"), "true"); assert.ok(!corpo.hidden);
  assert.ok(riga.querySelector(".ls-l2").textContent.includes("40%"));
  // «in attesa di te»: si apre da solo con pulsanti chiari
  const chat2 = new El("div"); chat2.className = "chat";
  const S2 = U.creaStato({}); const m2 = U.montaChat({}, h, { chat: chat2, doc: { defaultView: {} }, stato: S2, azione: (id, j) => azioni.push([id, j && j.id]) });
  m2.aggiorna(job({ stato: "serve_te", id: "k" }));
  const r2 = chat2.querySelector(".ls-riga");
  assert.ok(!r2.querySelector(".ls-corpo").hidden, "attesa: dettagli aperti");
  const etich = r2.querySelector(".ls-azioni").children.map((b) => b.textContent);
  assert.deepEqual(etich, ["Apri e scegli", "Annulla"]);
  r2.querySelector(".ls-azioni").children[0].click();
  assert.deepEqual(azioni[0], ["apri", "k"]);
  assert.equal(r2.querySelector(".ls-live").getAttribute("aria-live"), "polite");
  // finito: Ok chiude la card
  m2.aggiorna(job({ stato: "finito", id: "k" }));
  const ok = r2.querySelector(".ls-azioni").children.find((b) => b.textContent === "Ok");
  assert.ok(ok); ok.click();
  assert.ok(r2.hidden);
  // errore: messaggio, nessun crash; poi nessun lavoro: sparisce
  m2.aggiorna(job({ stato: "errore", id: "n", errore: "rete assente" }));
  assert.ok(!r2.hidden && r2.querySelector(".ls-l2").textContent.includes("rete assente"));
  m2.aggiorna(null); assert.ok(r2.hidden);
  m2.ferma(); assert.equal(chat2.children.length, 0);
}
// reduced motion presente nel CSS
assert.ok(U.CSS.includes("prefers-reduced-motion") && U.CSS.includes("--r-card"));
console.log("stato_ui: ok");
