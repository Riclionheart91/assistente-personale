// Prova dell'avatar di Lio (core puro + disegno con DOM finto). Uso: node tests/avatar_ui.mjs
import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL } from "node:url";
const dir = path.resolve("homeassistant/www/assistente");
const C = await import(pathToFileURL(path.join(dir, "lio_extra_avatar_core.js")).href);
const A = await import(pathToFileURL(path.join(dir, "lio_extra_avatar.js")).href);

// ---- macchina a stati
assert.deepEqual(C.STATI, ["inattivo", "ascolto", "penso", "parlo", "lavoro", "errore", "contento"]);
let m = C.creaMotore({ rnd: () => 0.5 });
m.passo(0);
assert.equal(m.setStato("ascolto", 0), true);
assert.equal(m.setStato("ascolto", 0), false, "stesso stato");
assert.equal(m.setStato("volo", 0), false, "stato ignoto");
assert.equal(m.setStato("errore", 10), true);
assert.equal(m.setStato("contento", 20), false, "errore -> contento diretto non valido");
assert.equal(C.transizioneValida("inattivo", "parlo"), true);
for (const a of C.STATI) for (const b of C.STATI) if (a !== b && !(["errore", "contento"].includes(a) && ["errore", "contento"].includes(b))) assert.ok(C.transizioneValida(a, b), a + ">" + b);
// stati momentanei tornano da soli a riposo
m = C.creaMotore({ rnd: () => 0.5 }); const visti = []; m.onCambio = (s) => visti.push(s);
m.passo(0); m.setStato("contento", 0); for (let t = 16; t < 3000; t += 16) m.passo(t);
assert.equal(m.stato, "inattivo"); assert.deepEqual(visti, ["contento", "inattivo"]);

// ---- easing: nessuno scatto tra stati (passi piccoli, variazione per frame limitata)
m = C.creaMotore({ rnd: () => 0.5 }); let f = m.passo(0); for (let t = 16; t < 1000; t += 16) f = m.passo(t);
m.setStato("penso", 1000); let prec = f.sguY, maxSalto = 0;
for (let t = 1016; t < 2500; t += 16) { f = m.passo(t); maxSalto = Math.max(maxSalto, Math.abs(f.sguY - prec)); prec = f.sguY; }
assert.ok(maxSalto < 0.2, "salto sguardo " + maxSalto); assert.ok(f.sguY < -0.6, "guarda in alto mentre pensa");
m.setStato("ascolto", 2500); for (let t = 2516; t < 4000; t += 16) f = m.passo(t);
assert.ok(Math.abs(f.sguY) < 0.5 && f.sopY > 0.3, "ascolto: sguardo verso l'utente, sopracciglia alzate");

// ---- ampiezza -> bocca
assert.equal(C.aperturaBocca(0), 0); assert.equal(C.aperturaBocca(0.02), 0); assert.equal(C.aperturaBocca(1), 1);
assert.ok(C.aperturaBocca(0.3) > 0.3 && C.aperturaBocca(0.3) < C.aperturaBocca(0.6));
assert.equal(C.aperturaBocca(NaN), 0); assert.equal(C.aperturaBocca(5), 1);
assert.equal(C.ampiezzaDaCampioni(new Uint8Array(64).fill(128)), 0);
assert.ok(C.ampiezzaDaCampioni(Uint8Array.from({ length: 64 }, (_, i) => (i % 2 ? 250 : 6))) > 0.9);
const bocche = (stato, prep) => { const e = C.creaMotore({ rnd: () => 0.5 }); e.passo(0); e.setStato(stato, 0); prep(e); let r; for (let t = 16; t < 800; t += 16) { prep(e, t); r = e.passo(t); } return r; };
assert.ok(bocche("parlo", (e, t) => e.setAmpiezza(0.9, t || 0)).bocca > 0.7, "aperta con ampiezza alta");
assert.ok(bocche("parlo", (e, t) => e.setAmpiezza(0, t || 0)).bocca < 0.05, "chiusa con silenzio");
assert.equal(bocche("parlo", (e, t) => e.setAmpiezza(0.9, t || 0)).fonte, "esterna");
assert.ok(bocche("ascolto", (e, t) => e.setAmpiezza(0.9, t || 0)).bocca < 0.05, "fuori da 'parlo' la bocca resta chiusa");
assert.equal(bocche("parlo", (e) => e.setAnalyser(() => 0.5)).fonte, "analyser");
assert.equal(bocche("parlo", () => {}).fonte, "sintetico");
{ const e = C.creaMotore({ rnd: () => 0.5 }); e.passo(0); e.setStato("parlo", 0); e.impulso(100, 0.9); assert.equal(e.passo(120).fonte, "boundary"); }
assert.notEqual(C.percorsoBocca(0.8, 0.2), C.percorsoBocca(0, 0.2)); assert.match(C.percorsoBocca(0.8, 0.2), /Z$/);

// ---- reduced motion: nessun movimento continuo, solo cambi di stato
{ const e = C.creaMotore({ ridotto: true, rnd: () => 0.5 }); e.passo(0); const a = { ...e.passo(100) }, b = { ...e.passo(2000) };
  assert.deepEqual({ ...a, fase: 0 }, { ...b, fase: 0 }); assert.equal(a.scala, 1); assert.equal(a.testaX, 0); assert.equal(a.occhi, 1);
  assert.ok(e.inQuiete()); e.setStato("parlo", 2000); assert.equal(e.passo(2010).bocca, 0.35); assert.equal(e.passo(2020).fonte, "fissa");
  e.setStato("inattivo", 2100); e.setStato("contento", 2100); assert.ok(!e.inQuiete(), "transitorio: serve ancora il ciclo"); }

// ---- ammiccamento e respiro (movimento normale)
{ const e = C.creaMotore({ rnd: () => 0.5 }); let min = 1, sMin = 9, sMax = 0; for (let t = 0; t < 12000; t += 16) { const r = e.passo(t); min = Math.min(min, r.occhi); sMin = Math.min(sMin, r.scala); sMax = Math.max(sMax, r.scala); }
  assert.ok(min < 0.2, "batte le ciglia"); assert.ok(sMax - sMin > 0.01, "respira"); }

// ---- modo e localStorage
const mem = {}; const st = { getItem: (k) => mem[k] ?? null, setItem: (k, v) => { mem[k] = v; } };
assert.equal(C.leggiModo(st), "accanto"); assert.equal(C.salvaModo("schermo-intero", st), true); assert.equal(C.leggiModo(st), "schermo-intero");
assert.equal(C.salvaModo("boh", st), false); mem[C.CHIAVE_MODO] = "boh"; assert.equal(C.leggiModo(st), "accanto");
const rotto = { getItem() { throw new Error("x"); }, setItem() { throw new Error("x"); } };
assert.equal(C.leggiModo(rotto), "accanto"); assert.equal(C.salvaModo("accanto", rotto), false); assert.equal(C.leggiModo(null), "accanto");

// ---- disegno con DOM finto
function nodo(nome) {
  const n = { nome, att: {}, figli: [], padre: null, style: {}, textContent: "",
    setAttribute(k, v) { this.att[k] = String(v); }, getAttribute(k) { return this.att[k]; },
    appendChild(c) { c.padre = this; this.figli.push(c); return c; }, removeChild(c) { this.figli = this.figli.filter((x) => x !== c); c.padre = null; },
    get parentNode() { return this.padre; } };
  return n;
}
function amb({ ridotto = false, hasFocus = true } = {}) {
  const ev = [], raf = new Map(); let idr = 0, now = 0;
  const ascolt = (t) => ({ addEventListener: (e, f) => { ev.push([t, e, f]); }, removeEventListener: (e, f) => { const i = ev.findIndex((x) => x[0] === t && x[1] === e && x[2] === f); if (i >= 0) ev.splice(i, 1); } });
  const doc = { hidden: false, createElement: nodo, createElementNS: (ns, n) => nodo(n), hasFocus: () => hasFocus, ...ascolt("doc") };
  const mq = { matches: ridotto, ...ascolt("mq") };
  let ioCb = null, ioOff = 0;
  const win = { innerWidth: 400, innerHeight: 800, performance: { now: () => now }, matchMedia: () => mq,
    requestAnimationFrame: (f) => { raf.set(++idr, f); return idr; }, cancelAnimationFrame: (i) => raf.delete(i),
    IntersectionObserver: function (cb) { ioCb = cb; this.observe = () => { ev.push(["io", "obs", cb]); }; this.disconnect = () => { ioOff++; const i = ev.findIndex((x) => x[0] === "io"); if (i >= 0) ev.splice(i, 1); }; } };
  const host = nodo("div");
  return { doc, win, host, ev, raf, mq, tick: (dt) => { now += dt; const l = [...raf.entries()]; raf.clear(); l.forEach(([, f]) => f(now)); }, vis: (v) => ioCb([{ isIntersecting: v }]) };
}
{
  const a = amb(); const av = A.creaAvatar({ doc: a.doc, win: a.win, storage: null }, a.host, { dimensione: 80, modo: "accanto" });
  const r = av.elemento;
  assert.equal(r.getAttribute("role"), "img"); assert.equal(r.getAttribute("aria-label"), "Lio è a riposo");
  assert.equal(av.setStato("ascolto"), true); assert.equal(r.getAttribute("aria-label"), "Lio sta ascoltando");
  assert.equal(av.setStato("boh"), false);
  assert.equal(r.style.width, "80px");
  assert.equal(av.setModo("solo-voce"), true); assert.equal(av.modo, "solo-voce"); assert.equal(av.setModo("x"), false);
  av.setModo("schermo-intero"); assert.equal(r.style.width, "240px");
  for (let i = 0; i < 5; i++) a.tick(16);
  assert.equal(a.raf.size, 1, "un solo ciclo attivo");
  // pagina nascosta: nessun timer/raf attivo
  a.doc.hidden = true; a.ev.find((x) => x[0] === "doc" && x[1] === "visibilitychange")[2]();
  assert.equal(a.raf.size, 0, "nascosta: nessun rAF"); av.setStato("parlo"); av.setAmpiezza(0.5); av.setEmoji("✨"); assert.equal(a.raf.size, 0, "anche con eventi mentre nascosta");
  a.doc.hidden = false; a.ev.find((x) => x[0] === "doc" && x[1] === "visibilitychange")[2](); assert.equal(a.raf.size, 1);
  // elemento fuori vista
  a.vis(false); assert.equal(a.raf.size, 0, "fuori vista: fermo"); av.setStato("lavoro"); assert.equal(a.raf.size, 0);
  a.vis(true); assert.equal(a.raf.size, 1);
  // destroy libera tutto
  av.destroy(); assert.equal(a.raf.size, 0); assert.equal(a.ev.length, 0, "listener rimossi: " + a.ev.map((x) => x[0] + ":" + x[1]));
  assert.equal(a.host.figli.length, 0); assert.equal(av.setStato("ascolto"), false); av.setAmpiezza(1); assert.equal(a.raf.size, 0); av.destroy();
}
{ // reduced motion: dopo un disegno il ciclo si ferma; un cambio di stato lo riavvia una volta
  const a = amb({ ridotto: true }); const av = A.creaAvatar({ doc: a.doc, win: a.win, storage: null }, a.host, {});
  a.tick(16); a.tick(16); assert.equal(a.raf.size, 0, "ridotto: fermo"); av.setStato("ascolto"); assert.equal(a.raf.size, 1); a.tick(16); a.tick(16); assert.equal(a.raf.size, 0);
  av.setStato("contento"); for (let i = 0; i < 5; i++) a.tick(1000); assert.equal(a.raf.size, 0, "il transitorio finisce e il ciclo si ferma"); assert.equal(av.stato, "inattivo");
  av.destroy(); assert.equal(a.ev.length, 0);
}
{ // fuori dal primo piano: 30 fps
  const a = amb({ hasFocus: false }); const av = A.creaAvatar({ doc: a.doc, win: a.win, storage: null }, a.host, {});
  const conta = (r) => r.querySelector; void conta; let disegni = 0; const sv = a.host.figli[0].figli[0]; const orig = sv.figli[1].setAttribute; sv.figli[1].setAttribute = function (...x) { if (x[0] === "transform") disegni++; return orig.apply(this, x); };
  for (let i = 0; i < 60; i++) a.tick(16); assert.ok(disegni <= 33 && disegni >= 25, "30fps circa: " + disegni); av.destroy();
}
{ // sintesi vocale: boundary muove la bocca, scollegata alla fine
  const a = amb(); const av = A.creaAvatar({ doc: a.doc, win: a.win, storage: null }, a.host, {}); const utt = { ls: {}, addEventListener(e, f) { this.ls[e] = f; }, removeEventListener(e) { delete this.ls[e]; } };
  av.collegaSintesi(utt); assert.ok(utt.ls.boundary); av.collegaSintesi(null); assert.equal(utt.ls.boundary, undefined); av.collegaSintesi(utt); av.destroy(); assert.equal(utt.ls.boundary, undefined);
}
console.log("avatar_ui: ok");
