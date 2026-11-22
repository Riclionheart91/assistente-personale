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
function risp(cmd) {
  if (cmd === "home") return { today: { data: "2026-11-18", urgenti: [card], scadenze: [], briefing: null }, status: { outlook_collegato: true } };
  if (cmd === "pratiche") return [card];
  if (cmd === "wallet_scheda") return { mese: "2026-10", spese: { dal: "2026-10-27", al: "2026-11-26", totale: 120, n: 3, categorie: [{ nome: "Groceries", importo: 120 }] },
    precedente: { totale: 100, alla_stessa_data: true }, condominio: null, splitwise: null, errori: [] };
  if (cmd === "bollette") return { riepilogo: { da_pagare: 87.4, n_da_pagare: 1, scadute: 0, per_tipo: [] }, scansione: { stato: "finito" },
    bollette: [{ id: 7, tipo: "luce", fornitore: "Enel", importo: 87.4, scadenza: "2026-12-12", giorni: 22, stato: "da_pagare", oggetto: "Bolletta luce", msg_key: null }] };
  if (cmd === "wallet_verifica") return [{ id: "U1", data: "2026-11-19", importo: -5.6, desc: "Foorban", cat_nome: "Ristoranti" }];
  if (cmd === "mail") return { mail: [{ key: "outlook:9", pratica_id: null, titolo: "Preventivo cucina", mittente: "Microsoft Outlook", ricevuta: "2026-11-18T09:00:00",
    semaforo: "rimbalzo", emoji: "", etichetta: "Non consegnata", rimbalzo: { destinatario: "mario@esempio.it", codice: "550 5.7.501", motivo: "Microsoft ha bloccato il tuo account in uscita." } }],
    conteggi: { rimbalzo: 1 }, totale: 1 };
  if (cmd === "settings_get") return { auto_move: false, bozze: true, briefing: true, promemoria: true, usa_ia: true, impara_inviata: true, giorni_sollecito: 4 };
  if (cmd === "settings_set") return { giorni_sollecito: 6 };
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
// 6. Posta: la mail non consegnata ha il bollino rosso e il motivo
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Posta")[0].click(); await tick(40);
  assert.ok(sent.some((s) => s.cmd === "mail"));
  const bollino = all(el.shadowRoot, (n) => n.className === "badge danger" && n.textContent === "Non consegnata");
  assert.ok(bollino.length >= 1, "bollino rosso Non consegnata");
  assert.ok(el.shadowRoot.textContent.includes("mario@esempio.it") && el.shadowRoot.textContent.includes("Microsoft ha bloccato"), "mostra destinatario e motivo");
}
// 7. Impostazioni: giorni del sollecito, solo numeri validi
{
  const { el, sent } = nuovo();
  await tick(30);
  el._showSettings = true; el._go(el._tab); await tick(60);
  const campo = all(el.shadowRoot, (n) => n.attrs["aria-label"] === "Giorni prima del sollecito")[0];
  assert.ok(campo, "campo giorni sollecito");
  campo.value = "99"; (campo.listeners.change || []).forEach((f) => f()); await tick(20);
  assert.ok(!sent.some((s) => s.cmd === "settings_set"), "99 non viene inviato");
  campo.value = "6"; (campo.listeners.change || []).forEach((f) => f()); await tick(30);
  const w = sent.find((s) => s.cmd === "settings_set");
  assert.ok(w && w.args.key === "giorni_sollecito" && w.args.value === 6);
}
console.log("panel_smoke: ok");
