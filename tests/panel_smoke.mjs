// Smoke test del pannello con un DOM finto minimale. Uso: node tests/panel_smoke.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";

class Node_ {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.listeners = {}; this.parentNode = null; this._text = ""; this.style = {}; this.hidden = false; this.value = ""; this.disabled = false; this.scrollTop = 0; this.scrollHeight = 0; }
  get firstChild() { return this.children[0] || null; }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  removeChild(c) { this.children = this.children.filter((x) => x !== c); c.parentNode = null; return c; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  click() { (this.listeners.click || []).forEach((f) => f({ target: this, currentTarget: this })); }
  focus() {}
  get classList() { const s = this; return { toggle(c, on) { const l = (s.className || "").split(" ").filter(Boolean).filter((x) => x !== c); if (on) l.push(c); s.className = l.join(" "); } }; }
  set textContent(v) { this.children = []; this._text = String(v); }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); }
}
class Text_ extends Node_ { constructor(t) { super("#text"); this._text = t; } }
class HTMLElement_ extends Node_ { attachShadow() { this.shadowRoot = new Node_("#shadow"); return this.shadowRoot; } }
const registry = {};
globalThis.HTMLElement = HTMLElement_;
globalThis.customElements = { get: (n) => registry[n], define: (n, c) => { registry[n] = c; } };
globalThis.document = {
  createElement: (t) => new Node_(t), createElementNS: (_n, t) => new Node_(t), createTextNode: (t) => new Text_(t),
};

function all(n, f, out = []) { if (f(n)) out.push(n); n.children.forEach((c) => all(c, f, out)); return out; }
const byText = (root, t) => all(root, (n) => n.tag === "button" && n.textContent.includes(t));
const tick = (ms = 5) => new Promise((r) => setTimeout(r, ms));

await import(pathToFileURL(path.resolve("homeassistant/www/assistente/panel_main.js")).href);
const El = registry["assistente-panel"];
assert.ok(El, "custom element registrato");

function nuovo({ rispondi = true, timeout } = {}) {
  const sent = []; const listeners = [];
  const hass = {
    connection: { subscribeEvents: async (cb, ev) => { assert.equal(ev, "assistente_reply"); listeners.push(cb); return () => {}; } },
    callWS: async (m) => {
      if (m.type === "fire_event") {
        assert.equal(m.event_type, "assistente_cmd");
        const { req_id, cmd, args } = m.event_data; sent.push({ cmd, args });
        if (rispondi) setTimeout(() => listeners.forEach((l) => l({ data: { req_id: "altro", ok: true, data: "NO" } })) || listeners.forEach((l) => l({ data: { req_id, ok: true, data: risp(cmd, args) } })), 1);
        return {};
      }
      return { response: {} };
    },
  };
  const el = new El(); el.hass = hass;
  return { el, sent, hass };
}
const card = { id: 1, titolo: "Bolletta", mittente: "Ente", ricevuta: "2026-11-10", scadenza: "2026-12-07", priorita: "alta" };
const REGOLA = { id: 3, testo: "le fatture di Dolomiti vanno in Bollette", descrizione: "Quando il mittente contiene Dolomiti: la sposterei in Bollette.", attiva: true, auto: false, puo_spostare: true,
  struttura: { condizioni: { mittente_contiene: "Dolomiti" }, azione: { sposta_in: "Bollette" } } };
function risp(cmd, args) {
  if (cmd === "settings_get") return { auto_move: false, bozze: true };
  if (cmd === "regole") return [REGOLA];
  if (cmd === "regola_proponi") return { testo: args.testo, struttura: REGOLA.struttura, descrizione: REGOLA.descrizione, corrispondenti: 4, esempi: ["Fattura 1"], puo_spostare: true };
  if (cmd === "regola_salva") return { id: 4, regole: [REGOLA, Object.assign({}, REGOLA, { id: 4 })] };
  if (cmd === "regola_attiva") return { regole: [Object.assign({}, REGOLA, { auto: args.auto === true, attiva: args.attiva !== false })] };
  if (cmd === "regola_elimina") return { regole: [] };
  if (cmd === "home") return { today: { data: "2026-11-18", urgenti: [card], scadenze: [], briefing: null }, status: { outlook_collegato: true } };
  if (cmd === "pratiche") return [card];
  if (cmd === "wallet_scheda") return { mese: "2026-10", spese: { dal: "2026-10-27", al: "2026-11-26", totale: 120, n: 3, categorie: [{ nome: "Groceries", importo: 120 }] },
    precedente: { totale: 100, alla_stessa_data: true }, condominio: null, splitwise: null, errori: [] };
  if (cmd === "bollette") return { riepilogo: { da_pagare: 87.4, n_da_pagare: 1, scadute: 0, per_tipo: [] }, scansione: { stato: "finito" },
    bollette: [{ id: 7, tipo: "luce", fornitore: "Enel", importo: 87.4, scadenza: "2026-12-12", giorni: 22, stato: "da_pagare", oggetto: "Bolletta luce", msg_key: null }] };
  if (cmd === "wallet_verifica") return [{ id: "U1", data: "2026-11-19", importo: -5.6, desc: "Foorban", cat_nome: "Ristoranti" }];
  if (cmd === "pratica") return { card, messaggio: { da: "Ente", corpo: "<b>x</b>" }, bozze: [], cartella_proposta: "Bollette" };
  return {};
}

// 1. correlazione richiesta/risposta e rendering sicuro
{
  const { el, sent } = nuovo();
  await tick(30);
  assert.equal(sent[0].cmd, "home");
  assert.ok(el.shadowRoot.textContent.includes("Bolletta"), "mostra la pratica");
}

// 2. timeout
{
  const { el } = nuovo({ rispondi: false });
  const t0 = Date.now();
  // riduce il timeout solo per il test: sovrascrive il setTimeout
  const orig = globalThis.setTimeout;
  globalThis.setTimeout = (f, ms, ...a) => orig(f, ms === 25000 ? 20 : ms, ...a);
  const err = await el.call("status").then(() => null, (e) => e);
  globalThis.setTimeout = orig;
  assert.ok(err && /non risponde/.test(err.message), "timeout gestito");
  assert.ok(Date.now() - t0 < 2000);
}

// 3. cestina/sposta non partono senza conferma
{
  const { el, sent } = nuovo();
  await tick(30);
  const riga = all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] && n.attrs["aria-label"].startsWith("Apri la pratica"))[0];
  riga.click(); await tick(30);
  assert.ok(sent.some((s) => s.cmd === "pratica"));
  byText(el.shadowRoot, "Sposta nel cestino")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "cestina"), "nessun cestina prima della conferma");
  byText(el.shadowRoot, "Annulla")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "cestina"), "annullato: nessun cestina");
  byText(el.shadowRoot, "Sposta in Bollette")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "sposta"), "nessuno sposta prima della conferma");
  byText(el.shadowRoot, "Annulla")[0].click(); await tick(10);
  byText(el.shadowRoot, "Sposta nel cestino")[0].click(); await tick(10);
  const conf = all(el.shadowRoot, (n) => n.tag === "button" && n.textContent === "Sposta nel cestino");
  conf[conf.length - 1].click(); await tick(30);
  const c = sent.find((s) => s.cmd === "cestina");
  assert.ok(c && c.args.conferma === true, "cestina con conferma:true dopo il tocco");
}
// 4. Wallet: approvazione solo dopo la conferma
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Wallet")[0].click(); await tick(40);
  assert.ok(sent.some((s) => s.cmd === "wallet_scheda") && sent.some((s) => s.cmd === "wallet_verifica"));
  assert.ok(el.shadowRoot.textContent.includes("Foorban"), "mostra la spesa da verificare");
  byText(el.shadowRoot, "Approva tutte (1)")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "wallet_approva"), "nessuna approvazione prima della conferma");
  const conf = all(el.shadowRoot, (n) => n.tag === "button" && n.textContent === "Approva");
  conf[conf.length - 1].click(); await tick(30);
  const a = sent.find((s) => s.cmd === "wallet_approva");
  assert.ok(a && a.args.conferma === true && a.args.items[0].id === "U1");
}
// 5. Bollette: "pagata" parte solo dopo il tocco sulla bolletta, l'archivio solo dopo la conferma
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Wallet")[0].click(); await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Apri le bollette")[0].click(); await tick(40);
  assert.ok(sent.some((s) => s.cmd === "bollette"));
  assert.ok(el.shadowRoot.textContent.includes("Enel"), "mostra la bolletta");
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Apri la bolletta Enel")[0].click(); await tick(10);
  byText(el.shadowRoot, "Salva gli allegati")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "bolletta_archivia"), "nessun salvataggio prima della conferma");
  const conf = all(el.shadowRoot, (n) => n.tag === "button" && n.textContent === "Salva");
  conf[conf.length - 1].click(); await tick(30);
  const a = sent.find((s) => s.cmd === "bolletta_archivia");
  assert.ok(a && a.args.conferma === true && a.args.id === 7);
}
// 6. Regole: anteprima senza salvare; salva/attiva/automatica/elimina solo dopo la conferma
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Impostazioni")[0].click(); await tick(40);
  assert.ok(sent.some((s) => s.cmd === "regole"));
  assert.ok(el.shadowRoot.textContent.includes("Le mie regole"));
  assert.ok(el.shadowRoot.textContent.includes("le fatture di Dolomiti vanno in Bollette"), "elenca la regola");
  const campo = all(el.shadowRoot, (n) => n.attrs["aria-label"] === "Scrivi una regola")[0];
  campo.value = "le fatture di Dolomiti Energia vanno nella cartella Bollette";
  byText(el.shadowRoot, "Vedi anteprima")[0].click(); await tick(30);
  const pr = sent.find((s) => s.cmd === "regola_proponi");
  assert.ok(pr && pr.args.testo.includes("Dolomiti"));
  assert.ok(el.shadowRoot.textContent.includes("Si applicherebbe a 4 mail già lette"));
  assert.ok(!sent.some((s) => s.cmd === "regola_salva"), "anteprima non salva");
  const ultimo = (t) => { const l = all(el.shadowRoot, (n) => n.tag === "button" && n.textContent === t); return l[l.length - 1]; };
  byText(el.shadowRoot, "Salva la regola")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "regola_salva"), "nessun salvataggio prima della conferma");
  ultimo("Annulla").click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "regola_salva"));
  byText(el.shadowRoot, "Salva la regola")[0].click(); await tick(10);
  ultimo("Salva").click(); await tick(30);
  const sv = sent.find((s) => s.cmd === "regola_salva");
  assert.ok(sv && sv.args.conferma === true && sv.args.struttura.azione.sposta_in === "Bollette");
  // automatica: nessuna chiamata finche' non confermi
  const sw = all(el.shadowRoot, (n) => n.tag === "button" && (n.attrs["aria-label"] || "").startsWith("Automatica"))[0];
  sw.click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "regola_attiva"), "automatica: nessuna chiamata prima della conferma");
  ultimo("Annulla").click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "regola_attiva"));
  all(el.shadowRoot, (n) => n.tag === "button" && (n.attrs["aria-label"] || "").startsWith("Automatica"))[0].click(); await tick(10);
  ultimo("Attiva").click(); await tick(30);
  const at = sent.find((s) => s.cmd === "regola_attiva");
  assert.ok(at && at.args.auto === true && at.args.conferma === true && at.args.id === 3);
  // elimina
  byText(el.shadowRoot, "Elimina")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "regola_elimina"), "nessuna eliminazione prima della conferma");
  ultimo("Elimina").click(); await tick(30);
  const el_ = sent.find((s) => s.cmd === "regola_elimina");
  assert.ok(el_ && el_.args.conferma === true && el_.args.id === 3);
}
console.log("panel_smoke: ok");
