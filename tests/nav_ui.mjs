// Navigazione: barra a 5 voci, prima schermata = chat, ordine/visibilita' dal menu, Oggi/Posta/Soldi/Casa raggiungibili (menu, notifiche, collegamenti).
// DOM finto minimale come panel_smoke. Uso: node tests/nav_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";

class Node_ {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.listeners = {}; this.parentNode = null; this._text = ""; this.style = {}; this.hidden = false; this.value = ""; this.disabled = false; this.scrollTop = 0; this.scrollHeight = 0; this.className = ""; }
  get firstChild() { return this.children[0] || null; }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; return c; }
  insertBefore(c, r) { c.parentNode = this; const i = r ? this.children.indexOf(r) : -1; if (i < 0) this.children.push(c); else this.children.splice(i, 0, c); return c; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  hasAttribute(k) { return k in this.attrs; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  click() { (this.listeners.click || []).forEach((f) => f({ target: this, currentTarget: this })); }
  focus() {}
  querySelectorAll(sel) { const out = []; const m = /^\.([\w-]+)$/.exec(sel); const f = m ? (n) => (n.className || "").split(" ").includes(m[1]) : (n) => n.tag === sel; const w = (n) => n.children.forEach((c) => { if (f(c)) out.push(c); w(c); }); w(this); return out; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  get classList() { const s = this; return { toggle(c, on) { const l = (s.className || "").split(" ").filter(Boolean).filter((x) => x !== c); if (on) l.push(c); s.className = l.join(" "); } }; }
  set textContent(v) { this.children = []; this._text = String(v); }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
}
class Text_ extends Node_ { constructor(t) { super("#text"); this._text = t; } }
class HTMLElement_ extends Node_ { attachShadow() { this.shadowRoot = new Node_("#shadow"); return this.shadowRoot; } }
const registry = {};
globalThis.HTMLElement = HTMLElement_;
globalThis.customElements = { get: (n) => registry[n], define: (n, c) => { registry[n] = c; } };
globalThis.document = { createElement: (t) => new Node_(t), createElementNS: (_n, t) => new Node_(t), createTextNode: (t) => new Text_(t) };
const mem = {};
globalThis.localStorage = { getItem: (k) => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); }, removeItem: (k) => { delete mem[k]; } };

const all = (n, f, out = []) => { if (f(n)) out.push(n); n.children.forEach((c) => all(c, f, out)); return out; };
const tick = (ms = 5) => new Promise((r) => setTimeout(r, ms));
const dir = path.resolve("homeassistant/www/assistente");
await import(pathToFileURL(path.join(dir, "panel_main.js")).href);
const El = registry["assistente-panel"];
assert.ok(El);
const PUSH = await import(pathToFileURL(path.join(dir, "lio_extra_push.js")).href);
const MUSE = await import(pathToFileURL(path.join(dir, "lio_extra_muse.js")).href);
const PARTNER = await import(pathToFileURL(path.join(dir, "lio_partner.js")).href);

function risp(cmd) {
  if (cmd === "home") return { today: { nome: "Riccardo", data: "2026-12-21", scadenze: [{ titolo: "Bolletta", scadenza: "2026-12-23" }, { titolo: "Assicurazione", scadenza: "2026-12-30" }], urgenti: [] }, status: {} };
  if (cmd === "idee_elenco") return { idee: [{ id: "i1", tipo: "t", titolo: "Prepara il 730", motivo: "Si avvicina la scadenza", modo: "chat", args: {} }] };
  if (cmd === "obiettivi_piano") return { voci: [{ id: "o1", titolo: "Bagno nuovo", rischio: "ok", giorni: 20, pct_passi: 40, prossima_azione: "Chiamare" }] };
  if (cmd === "obiettivi_elenco") return { obiettivi: [] };
  if (cmd === "mail") return { mail: [] };
  return {};
}
function nuovo(pre) {
  const sent = []; const listeners = [];
  const hass = {
    connection: { subscribeEvents: async (cb) => { listeners.push(cb); return () => {}; } },
    callWS: async (m) => {
      if (m.type === "fire_event") {
        const { req_id, cmd, args } = m.event_data; sent.push({ cmd, args });
        setTimeout(() => listeners.forEach((l) => l({ data: { req_id, ok: true, data: risp(cmd, args) } })), 1);
        return {};
      }
      return { response: {} };
    },
  };
  const el = new El();
  if (pre) pre(el);
  el.hass = hass;
  return { el, sent };
}
const barra = (el) => all(el._tabbar, (n) => n.tag === "button").map((b) => b.attrs["data-tab"] || b.attrs["aria-label"]);
const testo = (x) => (x.shadowRoot || x).textContent;

// 1. prima schermata = chat a tutto schermo, barra a 5 voci nell'ordine dell'anteprima
{
  const { el, sent } = nuovo();
  await tick(60);
  assert.equal(el._tab, "chat");
  assert.deepEqual(barra(el), ["chat", "feed", "wallet", "obiettivi", "libreria"], "barra: Chat, Feed, Soldi, Obiettivi, Libreria");
  assert.ok(sent.some((s) => s.cmd === "home"));
  assert.ok(all(el._content, (n) => /chatpage/.test(n.className || "")).length === 1, "la chat sta nella pagina, non in un foglio");
  assert.equal(el._overlay.children.length, 0, "nessun foglio aperto");
  assert.ok(/chatmode/.test(el._content.className));
  const t = testo(el);
  assert.ok(t.includes("Oggi hai 2 scadenze"), "saluto con i dati di Oggi");
  assert.ok(t.includes("Prepara il 730"), "scheda Idee");
  assert.ok(t.includes("Bagno nuovo") && t.includes("40%"), "scheda Obiettivi con avanzamento");
  for (const c of ["In sospeso", "Spese", "Bollette"]) assert.ok(t.includes(c), c);   // una sola riga di 3 suggerimenti
  assert.equal(all(el._content, (n) => n.tag === "button" && (n.className === "pill" || n.attrs.class === "pill")).length, 3, "massimo 3 suggerimenti");
  // le due schede aprono la sezione
  const sc = all(el._content, (n) => n.tag === "button" && (n.attrs["data-sez"] === "idee" || n.attrs["data-sez"] === "obiettivi"));
  assert.equal(sc.length, 2);
  sc[0].click(); await tick(30);
  assert.equal(el._tab, "idee");
  assert.ok(!/chatmode/.test(el._content.className), "fuori dalla chat la pagina torna normale");
}

// 2. ogni voce della barra apre la sua schermata
{
  const { el } = nuovo();
  await tick(40);
  for (const id of ["feed", "wallet", "obiettivi", "libreria", "chat"]) {
    const b = all(el._tabbar, (n) => n.tag === "button" && n.attrs["data-tab"] === id)[0];
    assert.ok(b, id); assert.ok(b.attrs["aria-label"].startsWith(MUSE.SEZIONI.find((s) => s.id === id).nome));
    b.click(); await tick(30);
    assert.equal(el._tab, id);
    assert.equal(all(el._tabbar, (n) => n.attrs["aria-current"] === "page").length, 1, "una sola voce attiva");
  }
  assert.ok(testo(el).includes("Chat con Lio") || all(el._content, (n) => /chatpage/.test(n.className || "")).length === 1);
}

// 3. ordine e visibilita' dal menu valgono anche per la barra
{
  mem[MUSE.CHIAVE_MENU] = JSON.stringify({ v: 2, ordine: ["wallet", "chat", "obiettivi", "feed"], nascoste: ["feed", "chat"] });
  const { el } = nuovo();
  await tick(40);
  assert.deepEqual(barra(el), ["wallet", "chat", "obiettivi", "libreria"], "feed nascosto, chat sempre presente");
  delete mem[MUSE.CHIAVE_MENU];
  // modificabile: cambio dal menu e la barra si ridisegna
  const box = new Node_("div");
  MUSE.montaOrdine(el, (tag, a, ...k) => { const n = document.createElement(tag); for (const [x, v] of Object.entries(a || {})) { if (x === "class") n.className = v; else if (x === "text") n.textContent = v; else if (x.startsWith("on")) n.addEventListener(x.slice(2).toLowerCase(), v); else if (v !== null && v !== undefined) n.setAttribute(x, v); } for (const c of k.flat()) if (c) n.appendChild(typeof c === "string" ? new Text_(c) : c); return n; }, box, { storage: globalThis.localStorage });
  const gi = all(box, (n) => n.attrs["aria-label"] === "Sposta Chat giù")[0];
  gi.click(); await tick(5);
  assert.deepEqual(barra(el).slice(0, 2), ["feed", "chat"]);
}

// 4. Posta, Soldi, Casa, Agenda non si perdono; "Oggi" non e' piu' una schermata: apre la Chat: menu, _vaiSezione, notifiche e collegamenti
{
  const { el, sent } = nuovo();
  await tick(40);
  el._apriMenu(); await tick(60);
  const menu = testo(el._overlay);
  assert.ok(!/\bOggi\b/.test(menu), "menu: niente Oggi");
  for (const n of ["Posta", "Soldi", "Casa", "Integrazioni", "Chat", "Feed", "Idee", "Obiettivi", "Libreria"]) assert.ok(menu.includes(n), "menu: " + n);
  for (const [id, cmd] of [["posta", "mail"], ["idee", null], ["wallet", null], ["casa", null], ["agenda", null]]) {
    sent.length = 0;
    el._vaiSezione(id); await tick(40);
    assert.equal(el._tab, id, "_vaiSezione " + id);
    if (cmd) assert.ok(sent.some((s) => s.cmd === cmd), id + " chiama " + cmd);
    assert.ok(!/chatmode/.test(el._content.className));
    assert.equal(all(el._tabbar, (n) => n.attrs["aria-current"] === "page").length, id === "wallet" ? 1 : 0, id + (id === "wallet" ? " e' in barra: voce attiva" : " non e' in barra: nessuna voce attiva"));
    // notifiche (?vai= e service worker)
    el._go("chat"); await tick(20);
    assert.equal(PUSH.vaiA(el, id), true); await tick(40);
    assert.equal(el._tab, id, "notifica " + id);
  }
  // Integrazioni dal menu
  el._vaiSezione("integrazioni"); await tick(40);
  assert.equal(el._showSettings, true);
  assert.equal(el._impSez, "integrazioni");
  // le notifiche nuove e vecchie
  el._showSettings = false;
  for (const id of ["chat", "feed", "idee", "obiettivi", "libreria"]) { assert.equal(PUSH.vaiA(el, id), true); await tick(30); assert.equal(el._tab, id); }
  assert.equal(PUSH.vaiA(el, "boh"), false);
  // "oggi" (vecchie notifiche, link, _go diretto) apre la Chat senza errori; barra e menu non la mostrano
  for (const via of [() => PUSH.vaiA(el, "oggi"), () => { el._go("oggi"); return true; }, () => { el._vaiSezione("oggi"); return true; }, () => { el._tornaHome(); return true; }]) {
    el._go("feed"); await tick(30);
    assert.equal(via(), true); await tick(40);
    assert.equal(el._tab, "chat", "oggi -> chat");
    assert.ok(/chatmode/.test(el._content.className));
  }
  assert.ok(!all(el._tabbar, (n) => n.attrs["data-tab"] === "oggi").length, "niente Oggi in barra");
  // il tab di un link "posta" riparte dalla lista, non dall'ultimo elenco
  el._postaElenco = true; PUSH.vaiA(el, "posta"); assert.equal(el._postaElenco, false);
}

// 5. impostazioni dalla chat e ritorno
{
  const { el } = nuovo();
  await tick(40);
  el._apriImpostazioni(); await tick(30);
  assert.equal(el._showSettings, true);
  assert.ok(!/chatmode/.test(el._content.className));
  el._showSettings = false; el._go(el._tab); await tick(40);
  assert.ok(/chatmode/.test(el._content.className), "si torna alla chat");
}

// 6. persona con codice (partner): vede solo quello che vedeva
{
  const { el } = nuovo((e) => PARTNER.applicaRuoloPartner(e, () => {}));
  await tick(40);
  assert.equal(el._tab, "casa");
  assert.deepEqual(barra(el), ["casa", "Impostazioni"]);
  el._go("chat"); await tick(20);
  assert.equal(el._tab, "casa", "il partner resta su Casa");
  el._vaiSezione("posta"); await tick(20);
  assert.equal(el._tab, "casa");
}

// 7. parti pure
assert.deepEqual(MUSE.vociBarra().map((v) => v[0]), ["chat", "feed", "wallet", "obiettivi", "libreria"]);
// un ordine salvato con la barra vecchia (versione 1, Idee in barra) non la fa tornare
assert.deepEqual(MUSE.vociBarra(MUSE.sezioniOrdinate({ ordine: ["idee", "chat", "feed", "obiettivi", "libreria", "wallet"] })).map((v) => v[0]), ["chat", "feed", "wallet", "obiettivi", "libreria"]);
assert.ok(!MUSE.vociBarra().some((v) => v[0] === "idee") && MUSE.SEZIONI.some((s) => s.id === "idee"), "Idee resta nel menu");
assert.deepEqual(MUSE.vociBarra(MUSE.sezioniOrdinate({ nascoste: ["chat", "wallet", "idee", "feed", "obiettivi", "libreria"] })).map((v) => v[0]), ["chat"]);
assert.equal(MUSE.vociBarra(MUSE.sezioniOrdinate({ ordine: ["oggi", "posta"] })).length, 5);
assert.ok(!MUSE.SEZIONI.some((s) => s.id === "oggi") && !MUSE.TAB_VALIDI.includes("oggi"));
for (const id of ["posta", "wallet", "casa"]) assert.ok(MUSE.TAB_VALIDI.includes(id) && MUSE.SEZIONI.find((s) => s.id === id), id);
assert.ok(MUSE.fraseSaluto("Buongiorno, Riccardo", { scadenze: [1, 2, 3] }).includes("3 scadenze"));
assert.ok(MUSE.fraseSaluto("Buonasera", { scadenze: [1] }).includes("una scadenza"));
assert.ok(MUSE.fraseSaluto("Buonasera", { scadenze: [] }).includes("non hai scadenze"));
assert.equal(MUSE.fraseSaluto("Ciao", undefined), "Ciao. Come posso aiutarti?");
assert.deepEqual(MUSE.rigaObiettivo({ voci: [{ titolo: "X", pct_passi: 33.4 }] }), { testo: "X", pct: 33 });
assert.equal(MUSE.rigaIdea({ idee: [] }), "");
console.log("nav_ui ok");
process.exit(0);   // il pannello tiene timer vivi (saluto di Oggi)
