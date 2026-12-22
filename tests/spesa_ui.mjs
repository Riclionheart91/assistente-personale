// Parti pure e carte della Spesa assistita. Uso: node tests/spesa_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const dir = path.resolve("homeassistant/www/assistente");
const S = await import(pathToFileURL(path.join(dir, "lio_extra_spesa.js")).href);
const C = await import(pathToFileURL(path.join(dir, "lio_extra_chat.js")).href);

// importi e riga di stato
assert.equal(S.eur(820), "8,20 €");
assert.equal(S.eur(5), "0,05 €");
assert.equal(S.eur(null), "0,00 €");
assert.equal(S.testoPillSpesa({ riga_stato: "Cerco le offerte · 2/5" }), "🛒 Cerco le offerte · 2/5");
assert.equal(S.testoPillSpesa({ riga_stato: "" }), "");
assert.equal(S.testoPillSpesa(null), "");
assert.ok(C.CSS.includes(".sp-opz"), "il CSS della spesa e' nella chat");

// riconoscimento frasi
assert.equal(S.rilevaSpesa("facciamo la spesa"), true);
assert.equal(S.rilevaSpesa("spesa assistita"), true);
assert.equal(S.rilevaSpesa("fai la spesa con la carta 4111 1111 1111 1111"), false);
assert.equal(S.rilevaSpesa("cosa ho in sospeso oggi"), false);
for (const f of ["togli le vitasnelle", "sostituisci yogurt con skyr", "dammi le opzioni per le vitasnelle, anche altri gusti", "aggiungi detergente intimo", "fatto", "solo offerte", "preferisco Barilla"]) assert.equal(S.rilevaCorrezione(f), true, f);
assert.equal(S.rilevaCorrezione("che ore sono"), false);

// selezione
const voci = [{ id: "i1", nome: "Latte" }, { id: "i2", nome: "Pasta" }, { id: "i3", nome: "Caffè" }];
assert.deepEqual(S.nomiSelezionati(voci, new Set(["i1", "i3"]), " detergente intimo, latte ;"), ["Latte", "Caffè", "detergente intimo"]);
assert.deepEqual(S.nomiSelezionati(voci, new Set(), ""), []);

// DOM finto
const h = (tag, at, ...fig) => { const n = { tag, at: at || {}, fig: [], ev: {} }; const agg = (f) => (Array.isArray(f) ? f.forEach(agg) : f != null && n.fig.push(typeof f === "object" ? f : { tag: "#t", at: { text: String(f) }, fig: [] })); fig.forEach(agg); n.appendChild = (c) => n.fig.push(c); n.addEventListener = (e, f) => { n.ev[e] = f; }; n.setAttribute = (k, v) => { n.at[k] = v; }; n.disabled = false; n.value = ""; return n; };
const tutti = (r) => { const o = []; const g = (n) => { o.push(n); (n.fig || []).forEach(g); }; g(r); return o; };
const testi = (r) => tutti(r).filter((n) => n.at && n.at.text).map((n) => n.at.text).join(" | ");
const chiam = [];
const stato = { stato: "scelta", voci: [], carrello: { pezzi: 0, totale: 0, risparmio: 0, righe: [] } };
const p = { call: async (c, a) => { chiam.push([c, a]); return stato; }, _toast() {} };

// lista a spunte: preselezionati, spunta/de-spunta, Conferma
const box = h("div");
const d = { titolo: "Da inventario: cosa aggiungo?", voci: [{ id: "i1", nome: "Latte", motivo: "finito", selezionato: true }, { id: "i2", nome: "Pasta", motivo: "sotto scorta", selezionato: true }] };
let dopo = null;
const sc = S.schedaInventario(p, h, box, d, { dopo: (s) => { dopo = s; }, dire() {} });
assert.match(testi(box), /Da inventario: cosa aggiungo\?/);
assert.ok(sc.righe.every((r) => r.at["aria-pressed"] === "true"), "preselezionati");
sc.righe[1].ev.click();
assert.equal(sc.righe[1].at["aria-pressed"], "false");
await sc.conferma();
assert.deepEqual(chiam[0], ["acquisti_spesa_avvia", { nomi: ["Latte"] }]);
assert.equal(dopo, stato);
const campiVietati = tutti(box).filter((n) => n.tag === "input" && /carta|iban|cvv|password|codice|otp/i.test(JSON.stringify(n.at)));
assert.equal(campiVietati.length, 0, "nessun campo per carte, password o codici");

// scelta A/B/C
const box2 = h("div");
const v = { id: "v1", nome: "yogurt vitasnelle", stato: "da_scegliere", scelta: "", opzioni: [
  { id: "ev-1", lettera: "A", nome: "Yogurt Vitasnelle bianco", quantita_txt: "150 g", prezzo: 96, spiegazione: "€/kg 6,40 · -20% fino al 31/12" },
  { id: "ev-3", lettera: "B", nome: "Yogurt Vitasnelle frutti di bosco", quantita_txt: "150 g", prezzo: 130, spiegazione: "€/kg 8,67" }] };
S.schedaScelta(p, h, box2, v, { dopo() {}, dire() {} });
assert.match(testi(box2), /€\/kg 6,40 · -20% fino al 31\/12/);
const bA = tutti(box2).find((n) => n.tag === "button" && /Scegli A/.test(n.at["aria-label"] || ""));
await bA.ev.click();
assert.deepEqual(chiam[1], ["acquisti_spesa_scegli", { voce: "v1", opzione: "A" }]);
const bAltri = tutti(box2).find((n) => n.tag === "button" && /Altre opzioni/.test(JSON.stringify(n.fig)));
await bAltri.ev.click();
assert.deepEqual(chiam[2], ["acquisti_spesa_opzioni", { voce: "v1", altri: true }]);

// carrello: totale parziale, riepilogo e stop prima del checkout
const box3 = h("div");
S.schedaCarrello(p, h, box3, { stato: "scelta", carrello: { pezzi: 3, totale: 387, risparmio: 60, righe: [{ qta: 2, nome: "Latte", importo: 298 }] }, avvisi: [] }, { dopo() {}, dire() {} });
assert.match(testi(box3), /3,87 €/);
assert.match(testi(box3), /3 pezzi nel carrello · totale parziale · risparmio 0,60 €/);
const bRiep = tutti(box3).find((n) => n.tag === "button" && /riepilogo/.test(JSON.stringify(n.fig)));
await bRiep.ev.click();
assert.equal(chiam[3][0], "acquisti_spesa_riepilogo");
const box4 = h("div");
S.schedaCarrello(p, h, box4, { stato: "riepilogo", testo_finale: "Apri il carrello e paga tu.", carrello: { pezzi: 1, totale: 100, risparmio: 0, righe: [] } }, {});
assert.match(testi(box4), /Apri il carrello e paga tu\./);
assert.equal(tutti(box4).filter((n) => n.tag === "button").length, 0, "nel riepilogo non ci sono pulsanti che ordinano");

// nessun pulsante che paga, in nessuna schermata
const tutteLeSchede = [box, box2, box3, box4];
for (const b of tutteLeSchede) assert.ok(!/paga ora|compra|ordina|checkout|acquista ora|accedi/i.test(testi(b).replace("Apri il carrello e paga tu.", "").replace(/il login e il pagamento li fai tu/, "")), "nessun pulsante di pagamento");
console.log("spesa_ui ok");
