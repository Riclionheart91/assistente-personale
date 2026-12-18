/* Lio, app a se': si apre direttamente sull'assistente (niente menu di Home Assistant) e ricorda l'accesso.
 * Funziona sia servita da Home Assistant (/local/assistente/lio.html) sia da un altro sito (es. GitHub Pages):
 * in quel caso la prima volta chiede l'indirizzo di Home Assistant e lo ricorda. */
/* iPhone (app dalla schermata Home): porta l'app fino al bordo fisico e tiene la barra a pillola dentro lo schermo.
 * Sta qui (file versionato) e non in lio.html, che il service worker serve dalla cache anche dopo un aggiornamento. */
(function altezzaApp() {
  /* Altezza = area visibile SENZA tastiera: quando la tastiera si apre l'area si accorcia, ma la barra a pillola
     deve restare dov'è (la tastiera la copre) invece di salire e sovrapporsi ai contenuti. */
  let base = 0, larg = 0;
  const f = () => {
    try {
      const vv = window.visualViewport;
      const h = Math.round((vv && vv.height) || innerHeight);
      const w = Math.round(innerWidth);
      if (w !== larg) { larg = w; base = h; }                      // rotazione / cambio schermo: riparte da zero
      else if (h > base) base = h;                                // l'area è cresciuta (tastiera chiusa)
      else if (base - h < 120) base = h;                          // piccoli aggiustamenti (barre di sistema), non la tastiera
      document.documentElement.style.setProperty("--app-h", base + "px");
    } catch (e) { /* ignora */ }
  };
  f(); addEventListener("resize", f); addEventListener("orientationchange", () => { larg = 0; setTimeout(f, 200); }); addEventListener("pageshow", f);
  if (window.visualViewport) window.visualViewport.addEventListener("resize", f);
})();
const v = new URL(import.meta.url).search;
const { creaAuth, creaHass } = await import("./lio_ha.js" + v);

const pagina = location.origin + location.pathname;
const daHA = location.pathname.startsWith("/local/");   // servita da Home Assistant: stesso sito
const CH_URL = "lio_ha_url";
const login = document.getElementById("login");
const err = document.getElementById("err");
const campoUrl = document.getElementById("url");

function origineSalvata() {
  if (daHA) return location.origin;
  try { return localStorage.getItem(CH_URL) || ""; } catch (e) { return ""; }
}
function normalizza(t) {
  let u = (t || "").trim().replace(/\/+$/, "");
  if (u && !/^https?:\/\//i.test(u)) u = "https://" + u;
  try { return new URL(u).origin; } catch (e) { return ""; }
}
const creaAutenticazione = (origine) => creaAuth({ origine, pagina, storage: localStorage,
  fetchFn: (u, o) => fetch(u, o), vai: (u) => location.assign(u) });

function mostraLogin(msg, origine) {
  err.textContent = msg || "";
  aggiungiIngressoCodice();
  if (campoUrl) { campoUrl.style.display = daHA ? "none" : "block"; if (origine && !campoUrl.value) campoUrl.value = origine; }
  login.style.display = "flex";
}

document.getElementById("entra").addEventListener("click", () => {
  let origine = origineSalvata();
  if (!daHA) {
    origine = normalizza(campoUrl && campoUrl.value);
    if (!origine) { err.textContent = "Scrivi l'indirizzo di Home Assistant, per esempio https://casa.example.net"; return; }
    try { localStorage.setItem(CH_URL, origine); } catch (e) { /* niente */ }
  }
  creaAutenticazione(origine).iniziaAccesso();
});

/* Avvio veloce: con una versione nota (versione.json, solo app pubblicata) il codice si carica con ?v=<versione>, cosi' il browser
 * e il service worker lo tengono in cache; la versione nuova si scopre in background (banner "Nuova versione"). Dove versione.json
 * non c'e' (Home Assistant) resta il vecchio comportamento: indirizzo diverso a ogni avvio. */
const CH_VER = "lio_versione_codice";
const VER_OK = /^[0-9a-f]{12}$/;
async function leggiVersioneRete(attesaMs) {
  try {
    const ac = typeof AbortController !== "undefined" ? new AbortController() : null;
    const t = ac ? setTimeout(() => ac.abort(), attesaMs) : null;
    const r = await fetch("versione.json?t=" + Date.now(), { cache: "no-store", signal: ac ? ac.signal : undefined });
    if (t) clearTimeout(t);
    if (!r.ok) return null;
    const d = await r.json();
    const v = String((d && (d.versione != null ? d.versione : d.version)) || "");
    return VER_OK.test(v) ? v : null;
  } catch (e) { return null; }
}
async function suffissoCodice() {
  let nota = null;
  try { nota = localStorage.getItem(CH_VER); } catch (e) { /* niente */ }
  if (nota && !VER_OK.test(nota)) nota = null;
  if (nota) {
    // parto subito con quella nota; se in rete ce n'e' una nuova la ricordo per il prossimo avvio (e il banner la segnala)
    leggiVersioneRete(8000).then((v) => { if (v && v !== nota) { try { localStorage.setItem(CH_VER, v); } catch (e) { /* niente */ } } });
    return "?v=" + nota;
  }
  const v = await leggiVersioneRete(3000);
  if (v) { try { localStorage.setItem(CH_VER, v); } catch (e) { /* niente */ } return "?v=" + v; }
  return "?v=" + Date.now();
}
function registraServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  const vai = () => navigator.serviceWorker.register("./sw.js").catch(() => {});
  if (document.readyState === "complete") setTimeout(vai, 1500); else window.addEventListener("load", () => setTimeout(vai, 1500), { once: true });
}

/* ---- persona con codice personale (partner): niente Home Assistant ---- */
const PART = await import("./lio_partner.js" + v);
const memoriaPart = PART.creaMemoria(localStorage);
function aggiungiIngressoCodice() {
  if (document.getElementById("entra-codice")) return;
  const box = login.firstElementChild;
  const btn = document.createElement("button");
  btn.id = "entra-codice"; btn.type = "button"; btn.textContent = "Ho un codice personale";
  btn.style.cssText = "background:transparent;border:1px solid rgba(127,127,127,.4);color:inherit";
  const form = document.createElement("div");
  form.style.cssText = "display:none;flex-direction:column;gap:12px";
  const stile = "min-height:48px;box-sizing:border-box;width:100%;padding:0 14px;border-radius:12px;border:1px solid rgba(127,127,127,.4);background:transparent;color:inherit;font-size:16px";
  const ind = document.createElement("input");
  ind.type = "url"; ind.placeholder = "Indirizzo di Lio (https://…)"; ind.setAttribute("aria-label", "Indirizzo di Lio");
  ind.autocapitalize = "none"; ind.autocorrect = "off"; ind.spellcheck = false; ind.style.cssText = stile;
  const cod = document.createElement("input");
  cod.type = "text"; cod.placeholder = "XXXX-XXXX-XXXX-XXXX-XXXX-XXXX"; cod.setAttribute("aria-label", "Codice personale");
  cod.autocapitalize = "characters"; cod.autocorrect = "off"; cod.spellcheck = false; cod.autocomplete = "off"; cod.style.cssText = stile + ";letter-spacing:1px";
  const vai = document.createElement("button");
  vai.type = "button"; vai.textContent = "Entra con il codice";
  vai.style.cssText = "min-height:48px;border:none;border-radius:12px;font-size:16px;font-weight:600;background:#0F6E64;color:#fff";
  form.append(ind, cod, vai);
  btn.addEventListener("click", () => { form.style.display = "flex"; btn.style.display = "none"; ind.focus(); });
  vai.addEventListener("click", async () => {
    const url = PART.normalizzaIndirizzo(ind.value), codice = PART.normalizzaCodice(cod.value);
    if (!url) { err.textContent = "Scrivi l'indirizzo di Lio, quello che ti ha dato Riccardo."; return; }
    if (!PART.codiceValido(codice)) { err.textContent = "Il codice ha 24 lettere e numeri: controlla di averlo scritto tutto."; return; }
    vai.disabled = true; err.textContent = "Controllo…";
    const r = await PART.provaAccesso({ url, codice, fetchFn: (u, o) => fetch(u, o) });
    vai.disabled = false;
    if (!r.ok) { err.textContent = r.errore; return; }
    memoriaPart.salva(url, codice, r.ruolo);
    location.reload();
  });
  box.insertBefore(btn, document.getElementById("entra").nextSibling);
  box.insertBefore(form, btn.nextSibling);
}
async function partiPartner(dati) {
  let ruolo = dati.ruolo === "membro" ? "membro" : "partner";
  try {   // il ruolo lo decide il server: se e' cambiato (partner -> membro) si aggiorna e si ricorda
    const r = await PART.provaAccesso({ url: dati.url, codice: dati.codice, fetchFn: (u, o) => fetch(u, o) });
    if (r.ok && r.ruolo && r.ruolo !== ruolo) { ruolo = r.ruolo; memoriaPart.salva(dati.url, dati.codice, ruolo); }
  } catch (e) { /* senza rete vale il ruolo ricordato */ }
  const hass = PART.creaHassPartner({ url: dati.url, codice: dati.codice, ruolo, fetchFn: (u, o) => fetch(u, o), perso: () => { /* il codice resta: il messaggio dice di chiederne uno nuovo */ } });
  await import("./panel_main.js" + (await suffissoCodice()));
  const el = document.createElement("assistente-panel");
  document.body.appendChild(el);
  el.narrow = window.innerWidth < 870;
  window.addEventListener("resize", () => { el.narrow = window.innerWidth < 870; });
  (ruolo === "membro" ? PART.applicaRuoloMembro : PART.applicaRuoloPartner)(el, () => { memoriaPart.esci(); location.reload(); });
  el.hass = hass;
  registraServiceWorker();
}

async function parti() {
  const dati = memoriaPart.leggi();
  if (dati) { await partiPartner(dati); return; }
  const origine = origineSalvata();
  if (!origine) { mostraLogin("", ""); return; }
  const auth = creaAutenticazione(origine);
  try {
    if (await auth.completaAccesso(location.search)) history.replaceState(null, "", pagina);
  } catch (e) { history.replaceState(null, "", pagina); mostraLogin(e.message || "Accesso non riuscito.", origine); return; }
  if (!auth.haToken()) { mostraLogin("", origine); return; }
  try { await auth.ottieniToken(); } catch (e) {
    if (!auth.haToken()) { mostraLogin("L'accesso è scaduto: rifallo.", origine); return; }
    // senza rete il gettone si rinnova al prossimo tentativo: apro lo stesso
  }
  const u = new URL(origine);
  const hass = creaHass({ wsUrl: (u.protocol === "https:" ? "wss://" : "ws://") + u.host + "/api/websocket",
    ottieniToken: auth.ottieniToken, WS: WebSocket });
  await import("./panel_main.js" + (await suffissoCodice()));
  const el = document.createElement("assistente-panel");
  document.body.appendChild(el);
  el.narrow = window.innerWidth < 870;
  window.addEventListener("resize", () => { el.narrow = window.innerWidth < 870; });
  el.hass = hass;
  // tornando all'app il telefono puo' aver chiuso il collegamento: lo riapro subito
  document.addEventListener("visibilitychange", () => { if (!document.hidden) hass.riconnetti(); });
  window.addEventListener("pageshow", () => hass.riconnetti());
  registraServiceWorker();
}
parti();
