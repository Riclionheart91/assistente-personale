// Prova delle parti pure di lio_extra_muse.js (menu, ordine, integrazioni). Uso: node tests/muse_ui.mjs
import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL } from "node:url";
const M = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_muse.js")).href);

// ordine e visibilita': dati sporchi non rompono nulla, la chat non si nasconde
const TUTTE = ["chat", "feed", "wallet", "obiettivi", "libreria", "idee", "posta", "casa", "integrazioni"];
assert.deepEqual(M.sezioniOrdinate(null).map((s) => s.id), TUTTE);
let e = M.sezioniOrdinate({ v: 2, ordine: ["idee", "x", "idee", "chat"], nascoste: ["chat", "feed", "zzz"] });
assert.deepEqual(e.map((s) => s.id), ["idee", "chat", "feed", "wallet", "obiettivi", "libreria", "posta", "casa", "integrazioni"]);
assert.equal(e.find((s) => s.id === "chat").nascosta, false);
assert.equal(e.find((s) => s.id === "feed").nascosta, true);
assert.deepEqual(M.sposta(e, "chat", -1).map((s) => s.id).slice(0, 2), ["chat", "idee"]);
assert.deepEqual(M.sposta(e, "idee", -1).map((s) => s.id), e.map((s) => s.id));   // gia' in cima

// localStorage rotto: nessuna eccezione
const rotto = { getItem() { throw new Error("no"); }, setItem() { throw new Error("no"); } };
assert.equal(M.leggiMenu(rotto).length, 9);
assert.equal(M.salvaMenu(e, rotto), false);
const mem = {}; const ok = { getItem: (k) => mem[k] || null, setItem: (k, v) => { mem[k] = v; } };
assert.equal(M.salvaMenu(e, ok), true);
assert.deepEqual(M.leggiMenu(ok).map((s) => s.id), e.map((s) => s.id));
assert.equal(M.leggiMenu({ getItem: () => "{rotto", setItem() {} }).length, 9);

// stati
assert.equal(M.statoNorm("ok"), "collegato");
assert.equal(M.statoNorm("collegato"), "collegato");
assert.equal(M.statoNorm("da_ricollegare"), "ricollegare");
assert.equal(M.statoNorm("accesso scaduto"), "ricollegare");
assert.equal(M.statoNorm("non_collegato"), "configurare");
assert.equal(M.statoNorm("da configurare"), "configurare");
assert.equal(M.statoNorm(undefined), "configurare");

// voci: solo nomi e stati; nessun segreto passa anche se il server lo mettesse nei dati
const v = M.costruisciVoci({
  servizi: [{ nome: "Outlook", stato: "ok" }, { nome: "iCloud calendario", stato: "da_collegare" }, { nome: "Wallet", stato: "ok" }, { nome: "Inventario", stato: "da configurare" }],
  cloud: [{ id: "google", nome: "Google Drive", stato: "collegato", token: "SEGRETO-1" }, { id: "mega", nome: "MEGA", stato: "non_collegato", password: "SEGRETO-2" }, { id: "icloud", nome: "iCloud Drive", stato: "da_configurare" }],
  mcp: [{ nome: "Meteo", stato: "attivo" }], browser: { configurato: true, acceso: true }, casa: { vuota: false }, smb: null,
});
assert.ok(!JSON.stringify(v).includes("SEGRETO"));
const cat = (c) => v.filter((x) => x.cat === c).map((x) => x.nome);
assert.deepEqual(cat("cloud"), ["Google Drive", "MEGA", "iCloud Drive"]);
assert.deepEqual(cat("soldi"), ["Wallet", "Inventario"]);
assert.equal(v.find((x) => x.id === "casa").stato, "collegato");
assert.equal(v.find((x) => x.id === "icloud_cal").stato, "configurare");
// Wallet/Inventario non presenti: niente tessere
assert.deepEqual(M.costruisciVoci({ servizi: [] }).filter((x) => x.cat === "soldi"), []);
// ricerca e filtro
assert.deepEqual(M.filtra(v, { q: "mega" }).map((x) => x.id), ["cloud_mega"]);
assert.ok(M.filtra(v, { stato: "collegato" }).every((x) => x.stato === "collegato"));
assert.equal(M.filtra(v, { q: "zzzz" }).length, 0);
assert.ok(M.ariaTessera(v[0]).includes("Collegato"));
// ogni sezione ha un'icona nostra
for (const s of M.SEZIONI) assert.ok(M.ICONE[s.ico], s.id);
console.log("muse_ui ok");

// "Oggi" non e' piu' una sezione: un vecchio ordine salvato con "oggi" non la fa ricomparire, e il vecchio id porta alla Chat
assert.ok(!M.sezioniOrdinate({ ordine: ["oggi", "chat"], nascoste: ["oggi"] }).some((s) => s.id === "oggi"));
assert.ok(!M.vociBarra(M.sezioniOrdinate({ ordine: ["oggi", "posta"] })).some((v) => v[0] === "oggi"));
assert.equal(M.tabDa("oggi"), "chat");
assert.equal(M.tabDa("feed"), "feed");
console.log("muse_ui ok (oggi)");

// giri automatici: spento = la voce sparisce, acceso o sconosciuto = resta
{
  const p = { _giri: { posta: false, spesa: true } };
  assert.equal(M.giroSpento(p, "posta"), true);
  assert.equal(M.giroSpento(p, "spesa"), false);
  assert.equal(M.giroSpento(p, "podcast"), false);
  assert.equal(M.giroSpento({}, "posta"), false);
  const g = await M.leggiGiri({ call: async () => ({ giri: [{ id: "posta", attivo: false }, { id: "spesa", attivo: true }] }) });
  assert.deepEqual(g, { posta: false, spesa: true });
  const rotto = await M.leggiGiri({ call: async () => { throw new Error("x"); } });
  assert.deepEqual(rotto, {});
  console.log("muse_ui ok (giri)");
}
