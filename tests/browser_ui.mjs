// Parti pure dell'interfaccia del browser integrato. Uso: node tests/browser_ui.mjs
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
const B = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_browser.js")).href);
assert.equal(B.indirizzo("www.sito.it/offerte"), "https://www.sito.it/offerte");
assert.equal(B.indirizzo("http://sito.it"), "http://sito.it/");
for (const x of ["", "javascript:alert(1)", "file:///etc/passwd", "https://u:p@sito.it", "localhost", "a b.it", "ftp://x.it"]) assert.equal(B.indirizzo(x), null, x);
assert.equal(B.etichettaStato(null), "Browser non disponibile");
assert.equal(B.etichettaStato({ configurato: false }), "Browser non collegato");
assert.equal(B.etichettaStato({ configurato: true, acceso: false }), "Browser spento");
assert.equal(B.etichettaStato({ configurato: true, acceso: true, attivo: true, dominio: "a.it" }), "Sto guardando a.it");
assert.equal(B.immagine("javascript:x"), "");
assert.match(B.immagine("QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo="), /^data:image\/jpeg;base64,/);
assert.match(B.NOTA, /non paga/);
console.log("browser_ui ok");
