// Parti pure del feed della Posta. Uso: node tests/feed_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const F = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_feed.js")).href);

assert.equal(F.etichettaMinuti(3), "3 min");
assert.equal(F.etichettaMinuti(0), "");
assert.equal(F.etichettaGiorno("2026-12-20T08:00:00", "2026-12-20"), "Oggi");
assert.equal(F.etichettaGiorno("2026-12-19", "2026-12-20"), "Ieri");
assert.equal(F.etichettaGiorno("2026-12-17", "2026-12-20"), "giovedì");
assert.equal(F.etichettaGiorno("2026-11-02", "2026-12-20"), "02/11/2026");
assert.equal(F.etichettaGiorno(null, "2026-12-20"), "Senza data");
const g = F.raggruppaPerGiorno([{ key: "a", giorno: "2026-12-20" }, { key: "b", giorno: "2026-12-20" }, { key: "c", giorno: "2026-12-19" }], "2026-12-20");
assert.deepEqual(g.map((x) => [x.etichetta, x.schede.length]), [["Oggi", 2], ["Ieri", 1]]);
// l'ordine per urgenza non cambia
assert.deepEqual(g[0].schede.map((s) => s.key), ["a", "b"]);
// l'anteprima non porta mai `conferma`: solo il secondo passo lo fa
assert.deepEqual(F.richiestaAzione("k", "facciamolo", false), { key: "k", azione: "facciamolo" });
assert.deepEqual(F.richiestaAzione("k", "facciamolo", true), { key: "k", azione: "facciamolo", conferma: true });
assert.ok(F.ariaScheda({ stato: "Da fare", titolo: "Bolletta luce", riassunto: "87 €", azione: { etichetta: "Metti un promemoria" } }).includes("Metti un promemoria"));
assert.ok(F.CSS.includes("prefers-reduced-motion"));
assert.equal(F.rigaBreve({ campi: [{ k: "Importo", v: "87 €" }, { k: "Scadenza", v: "30/12" }, { k: "x", v: 1 }] }), "Importo: 87 € · Scadenza: 30/12");
assert.equal(F.rigaBreve({ riassunto: "Ciao" }), "Ciao");
console.log("feed_ui ok");
