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
  querySelector() { return null; }
  get classList() { const s = this; return { contains: (c) => (s.className || "").split(" ").includes(c), toggle(c, on) { const l = (s.className || "").split(" ").filter(Boolean).filter((x) => x !== c); if (on) l.push(c); s.className = l.join(" "); } }; }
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
  const el = new El(); el._tab = "chat"; el.hass = hass;   // la prima schermata e' la chat (con Adesso, proposte e avvisi, ex Oggi)
  return { el, sent, hass };
}
const card = { id: 1, titolo: "Bolletta", mittente: "Ente", ricevuta: "2026-11-10", scadenza: "2026-12-07", priorita: "alta" };
const REGOLA = { id: 3, testo: "le fatture di Dolomiti vanno in Bollette", descrizione: "Quando il mittente contiene Dolomiti: la sposterei in Bollette.", attiva: true, auto: false, puo_spostare: true,
  struttura: { condizioni: { mittente_contiene: "Dolomiti" }, azione: { sposta_in: "Bollette" } } };
function risp(cmd, args) {
  if (cmd === "decisioni") return { bozze: [{ id: 5, pratica_id: 1, titolo: "Preventivo cucina", to: "rossi@esempio.it", anteprima: "Buongiorno, confermo il preventivo.", tipo: "conferma" }],
    spese: { n: 2, prime: [{ desc: "Foorban", importo: -5.6, cat_nome: "Ristoranti" }] }, bollette: [], rimbalzi: [], totale: 2 };
  if (cmd === "chat") return { testo: "Ok." };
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
    bollette: [{ id: 7, tipo: "luce", fornitore: "Enel", importo: 87.4, scadenza: "2026-12-12", giorni: 22, stato: "da_pagare", oggetto: "Bolletta luce", msg_key: null,
      anomalie: [{ codice: "importo_alto", gravita: "alta", titolo: "Più alta del solito", testo: "Questa bolletta luce e' di 87,40 euro." }], reclamo: null }],
    offerte: [], soglia_risparmio: 30, avvisi_risparmio: [{ nome: "Offerta X", esito: { risparmio_annuo: 55 } }] };
  if (cmd === "bolletta_reclamo") return { testo: "Gentile fornitore, vorrei chiarimenti. Riccardo", ia: true, anomalie: [] };
  if (cmd === "wallet_verifica") return [{ id: "U1", data: "2026-11-19", importo: -5.6, desc: "Foorban", cat_nome: "Ristoranti" }];
  if (cmd === "stile_stato") return { stato: "nessuno" };
  if (cmd === "storico_stato") return { stato: "nessuno" };
  if (cmd === "memorie") return [{ id: "m1", ambito: "globale", chiave: "", regola: "Dai sempre del tu" }, { id: "m2", ambito: "mittente", chiave: "mario@esempio.it", regola: "Firma solo con il nome" }];
  if (cmd === "pratica") return { card, messaggio: { da: "Ente", corpo: "<b>x</b>" }, bozze: [{ id: 5, testo: "Ciao, confermo.", stato: "pronta", tipo: "conferma" }], cartella_proposta: "Bollette" };
  if (cmd === "registro") return { righe: [{ id: 2, quando: "2026-11-22T10:30:00", tipo: "mail_cestinata", dettaglio: "Newsletter (#4)", esito: "ok" },
    { id: 1, quando: "2026-11-21T09:05:00", tipo: "risposta_inviata", dettaglio: "Re: Fattura (bozza #3)", esito: "ok" }],
    totale: 2, tipi: ["mail_cestinata", "risposta_inviata"], offset: 0, limit: 100, altre: false };
  if (cmd === "mail") return { mail: [{ key: "outlook:9", pratica_id: null, titolo: "Preventivo cucina", mittente: "Microsoft Outlook", ricevuta: "2026-11-18T09:00:00",
    semaforo: "rimbalzo", emoji: "", etichetta: "Non consegnata", rimbalzo: { destinatario: "mario@esempio.it", codice: "550 5.7.501", motivo: "Microsoft ha bloccato il tuo account in uscita." } }],
    conteggi: { rimbalzo: 1 }, totale: 1 };
  if (cmd === "settings_get") return { auto_move: false, bozze: true, briefing: true, promemoria: true, usa_ia: true, impara_inviata: true, giorni_sollecito: 4 };
  if (cmd === "settings_set") return { giorni_sollecito: 6 };
  return {};
}

// 1. correlazione richiesta/risposta e rendering sicuro
{
  const { el, sent } = nuovo();
  await tick(30);
  assert.ok(sent.some((s) => s.cmd === "home"), "la chat chiede home (saluto e Adesso)");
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
  el._apriDettaglio(1); await tick(30);   // la riga della pratica non e' piu' in "Oggi": si apre il dettaglio direttamente
  assert.ok(sent.some((s) => s.cmd === "pratica"));
  // il cestino sta in "Altro" (ultima voce), lo spostamento nella barra del dettaglio
  const ultimo = (testo) => { const l = byText(el.shadowRoot, testo); assert.ok(l.length, "manca il pulsante " + testo); return l[l.length - 1]; };
  const cestina = async () => { ultimo("Altro").click(); await tick(10); ultimo("Cestina").click(); await tick(10); };
  await cestina();
  assert.ok(!sent.some((s) => s.cmd === "cestina"), "nessun cestina prima della conferma");
  ultimo("Annulla").click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "cestina"), "annullato: nessun cestina");
  ultimo("Sposta").click(); await tick(30);
  assert.ok(!sent.some((s) => s.cmd === "sposta"), "nessuno sposta prima della conferma");
  ultimo("Annulla").click(); await tick(10);
  await cestina();
  ultimo("Sposta nel cestino").click(); await tick(30);
  const c = sent.find((s) => s.cmd === "cestina");
  assert.ok(c && c.args.conferma === true, "cestina con conferma:true dopo il tocco");
}
// 4. Wallet: approvazione solo dopo la conferma
{
  const { el, sent } = nuovo();
  await tick(30);
  el._go("wallet"); await tick(40);   // Soldi non e' piu' nella barra: si apre da Menu, Chat e notifiche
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
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Soldi")[0].click(); await tick(30);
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
// 6. etichetta del tipo di risposta sulla card bozza
{
  const { el } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] && n.attrs["aria-label"].startsWith("Apri la pratica"))[0].click(); await tick(30);
  assert.ok(all(el.shadowRoot, (n) => n.tag === "span" && n.textContent === "Conferma").length, "etichetta del tipo sulla bozza");
}
// 7. Impostazioni: regole imparate, "Dimentica" parte solo dopo la conferma
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Impostazioni")[0].click(); await tick(40);
  el._impVai("impara"); await tick(40);
  assert.ok(sent.some((s) => s.cmd === "memorie"));
  assert.ok(el.shadowRoot.textContent.includes("Cosa ho imparato dalle tue correzioni"));
  assert.ok(el.shadowRoot.textContent.includes("Dai sempre del tu"), "mostra la regola");
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Dimentica la regola: Firma solo con il nome")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "memoria_elimina"), "nessuna cancellazione prima della conferma");
  byText(el.shadowRoot, "Annulla")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "memoria_elimina"), "annullato: nessuna cancellazione");
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Dimentica la regola: Firma solo con il nome")[0].click(); await tick(10);
  const conf = all(el.shadowRoot, (n) => n.tag === "button" && n.textContent === "Dimentica");
  conf[conf.length - 1].click(); await tick(30);
  const d = sent.find((s) => s.cmd === "memoria_elimina");
  assert.ok(d && d.args.conferma === true && d.args.id === "m2");
}
// 8. Registro: raggiungibile da Impostazioni, sola lettura, con filtro per tipo
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Impostazioni")[0].click(); await tick(40);
  all(el.shadowRoot, (n) => n.tag === "button" && n.className === "imp-row" && n.textContent.startsWith("Registro delle azioni"))[0].click(); await tick(40);
  const r = sent.find((x) => x.cmd === "registro");
  assert.ok(r && r.args.limit === 100 && r.args.conferma === undefined, "registro in sola lettura");
  const t = el.shadowRoot.textContent;
  assert.ok(t.includes("Newsletter (#4)") && t.includes("22/11/2026 10:30") && t.includes("Mail nel cestino"), "mostra data, tipo e dettaglio");
  byText(el.shadowRoot, "Risposta inviata")[0].click(); await tick(30);
  assert.equal(sent.filter((x) => x.cmd === "registro").pop().args.tipo, "risposta_inviata", "filtro per tipo");
}
// 9. Bollette: badge anomalia, avviso risparmio, reclamo solo su richiesta e mai inviato
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Soldi")[0].click(); await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Apri le bollette")[0].click(); await tick(40);
  assert.ok(el.shadowRoot.textContent.includes("Più alta del solito"), "badge anomalia nella lista");
  assert.ok(el.shadowRoot.textContent.includes("Offerta X"), "avviso di risparmio");
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Apri la bolletta Enel")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "bolletta_reclamo"), "nessuna bozza finche' non la chiedi");
  byText(el.shadowRoot, "Prepara una bozza di reclamo")[0].click(); await tick(30);
  assert.ok(sent.some((s) => s.cmd === "bolletta_reclamo" && s.args.id === 7));
  assert.ok(byText(el.shadowRoot, "Copia").length > 0, "pulsante Copia");
  assert.ok(el.shadowRoot.textContent.includes("Non l'ho inviata"));
  assert.ok(!sent.some((s) => /invia|send/i.test(s.cmd)), "nessun invio");
}
// 10. Regole: anteprima senza salvare; salva/attiva/automatica/elimina solo dopo la conferma
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Impostazioni")[0].click(); await tick(40);
  el._impVai("posta"); await tick(40);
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
// 11. Posta: la mail non consegnata ha il bollino rosso e il motivo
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
  el._showSettings = true; el._impSez = "posta"; el._go(el._tab); await tick(60);
  const campo = all(el.shadowRoot, (n) => n.attrs["aria-label"] === "Giorni prima del sollecito")[0];
  assert.ok(campo, "campo giorni sollecito");
  campo.value = "99"; (campo.listeners.change || []).forEach((f) => f()); await tick(20);
  assert.ok(!sent.some((s) => s.cmd === "settings_set"), "99 non viene inviato");
  campo.value = "6"; (campo.listeners.change || []).forEach((f) => f()); await tick(30);
  const w = sent.find((s) => s.cmd === "settings_set");
  assert.ok(w && w.args.key === "giorni_sollecito" && w.args.value === 6);
}
// 12. Contratto: il salvataggio parte solo dopo la conferma
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Soldi")[0].click(); await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Apri le bollette")[0].click(); await tick(40);
  assert.ok(el.shadowRoot.textContent.includes("Il mio contratto"), "scheda del contratto");
  byText(el.shadowRoot, "Salva il contratto")[0].click(); await tick(10);
  assert.ok(!sent.some((s) => s.cmd === "contratto_salva"), "nessun salvataggio prima della conferma");
  const conf = all(el.shadowRoot, (n) => n.tag === "button" && n.textContent === "Salva");
  conf[conf.length - 1].click(); await tick(30);
  const c = sent.find((s) => s.cmd === "contratto_salva");
  assert.ok(c && c.args.conferma === true);
}
// 13. Nuovo layout: 4 schede, barra Chiedi sempre visibile, coda "Da decidere" in Oggi
{
  const { el, sent } = nuovo();
  await tick(40);
  const nomi = all(el.shadowRoot, (n) => n.tag === "button").map((n) => n.attrs["aria-label"]);
  for (const t of ["Oggi", "Posta", "Soldi", "Agenda"]) assert.ok(nomi.includes(t), "scheda " + t);
  assert.ok(!nomi.includes("Chat") && !nomi.includes("Wallet"), "niente piu' scheda Chat ne' Wallet");
  assert.ok(sent.some((x) => x.cmd === "decisioni"), "Oggi chiede le decisioni");
  assert.ok(el.shadowRoot.textContent.includes("Da decidere"), "coda di decisioni");
  assert.ok(el.shadowRoot.textContent.includes("Preventivo cucina"), "bozza nella coda");
  const inviaBozza = byText(el.shadowRoot, "Invia")[0];
  inviaBozza.click(); await tick(10);
  assert.ok(!sent.some((x) => x.cmd === "bozza"), "nessun invio prima della conferma");
  byText(el.shadowRoot, "Annulla")[0].click(); await tick(10);
  assert.ok(!sent.some((x) => x.cmd === "bozza"), "annullato: nessun invio");
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Chiedi all'assistente")[0].click(); await tick(10);
  assert.ok(all(el.shadowRoot, (n) => n.attrs && n.attrs.role === "dialog" && n.attrs["aria-label"] === "Chiedi all'assistente").length, "si apre il pannello Chiedi");
  byText(el.shadowRoot, "Spese del mese")[0].click(); await tick(30);
  const ch = sent.find((x) => x.cmd === "chat");
  assert.ok(ch && ch.args.text === "Spese del mese", "il suggerimento parte come messaggio");
}
// 14. Impostazioni stile iPhone: elenco di voci, ogni voce apre la sua pagina, "Impostazioni" torna indietro
{
  const { el, sent } = nuovo();
  await tick(30);
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Impostazioni")[0].click(); await tick(40);
  const t0 = el.shadowRoot.textContent;
  for (const v of ["Collegamenti", "Notifiche", "Privacy e IA", "Soldi", "Cosa ho imparato", "Copie e MEGA", "Registro delle azioni"]) assert.ok(t0.includes(v), "voce " + v);
  assert.ok(!t0.includes("Briefing del mattino"), "i dettagli stanno nelle sotto-pagine");
  all(el.shadowRoot, (n) => n.tag === "button" && n.className === "imp-row" && n.textContent.startsWith("Notifiche"))[0].click(); await tick(30);
  assert.ok(el.shadowRoot.textContent.includes("Briefing del mattino"), "pagina Notifiche");
  all(el.shadowRoot, (n) => n.tag === "button" && n.attrs["aria-label"] === "Torna alle impostazioni")[0].click(); await tick(30);
  assert.ok(el.shadowRoot.textContent.includes("Privacy e IA") && !el.shadowRoot.textContent.includes("Briefing del mattino"), "si torna all'elenco");
}
console.log("panel_smoke: ok");
