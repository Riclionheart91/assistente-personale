/* Pannello "Assistente" per Home Assistant (solo admin).
 * Custom element senza dipendenze. Parla col backend (AppDaemon) con eventi:
 *   invio:     fire_event assistente_cmd   {req_id, cmd, args}
 *   risposta:  evento assistente_reply     {req_id, ok, data | error}
 * Nessun dato viene scritto nei log del browser e nessun contenuto
 * viene inserito come HTML: tutto passa da textContent. */

/* ---- Configurazione (modificabile qui) ------------------------------- */
const CONFIG = {
  AGENT_ID: null, // es. "conversation.google_generative_ai"; null = agente predefinito
  CALENDAR_MAIN: "calendar.personale",
  OTHER_CALENDARS: ["calendar.home", "calendar.cuna", "calendar.kiwi", "calendar.trash_sync"],
  TIMEOUT_MS: 25000,
  AGENDA_DAYS: 14,
  CMD_EVENT: "assistente_cmd",
  REPLY_EVENT: "assistente_reply",
};

const MESI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];
const MESI_LUNGHI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
  "agosto", "settembre", "ottobre", "novembre", "dicembre"];
const GIORNI = ["Domenica", "Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato"];

/* ---- Utilita' DOM ----------------------------------------------------- */
const SVG_NS = "http://www.w3.org/2000/svg";

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  if (attrs) {
    for (const k of Object.keys(attrs)) {
      const v = attrs[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = String(v);
      else if (k.slice(0, 2) === "on" && typeof v === "function") e.addEventListener(k.slice(2).toLowerCase(), v);
      else e.setAttribute(k, v === true ? "" : String(v));
    }
  }
  append(e, kids);
  return e;
}

function all_(n, f, out = []) {
  if (!n) return out;
  if (f(n)) out.push(n);
  const k = n.children || [];
  for (let i = 0; i < k.length; i++) all_(k[i], f, out);
  return out;
}

function append(e, kids) {
  for (const k of kids) {
    if (k === null || k === undefined || k === false) continue;
    if (Array.isArray(k)) append(e, k);
    else if (typeof k === "string" || typeof k === "number") e.appendChild(document.createTextNode(String(k)));
    else e.appendChild(k);
  }
}

function clear(e) {
  while (e.firstChild) e.removeChild(e.firstChild);
}

const W = typeof window !== "undefined" ? window : globalThis;
/* Moduli extra (aggiornamento, coda offline, gesti, azioni, notifiche): se non si caricano, Lio funziona uguale. */
const SFX = typeof import.meta !== "undefined" ? new URL(import.meta.url).search : "";
/* Centro di Lio: modulo pesante e secondario, caricato solo quando serve (import dinamico, una volta sola). */
let CENTRO = null;
let _centroP = null;
function caricaCentro(el) {
  if (!_centroP) _centroP = import("./lio_extra_centro.js" + SFX).then((m) => { CENTRO = m; return m; }).catch(() => null);
  return _centroP.then((m) => {
    if (m && el && el.shadowRoot && !el._cssCentro) { el._cssCentro = true; const st = document.createElement("style"); st.textContent = m.CSS; el.shadowRoot.appendChild(st); }
    return m;
  });
}
/* Letture lente di sola lettura con copia locale + elenco proposte leggero (modulo piccolo, non blocca l'avvio). */
let LET = null;
const LETTURA = import("./lio_extra_lettura.js" + SFX).then((m) => { LET = m; return m; }).catch(() => null);
const EXTRA = await import("./lio_extra_integra.js" + (typeof import.meta !== "undefined" ? new URL(import.meta.url).search : "")).catch(() => null);
/* Barra in basso e menu: ordine e visibilita' delle sezioni (modulo facoltativo: senza, la barra ha le 5 voci di base). */
const MUSE = await import("./lio_extra_muse.js" + (typeof import.meta !== "undefined" ? new URL(import.meta.url).search : "")).catch(() => null);
const BARRA_BASE = [["chat", "Chat", "chat"], ["feed", "Feed", "feed"], ["wallet", "Soldi", "portafoglio"]];
const TAB_APRIBILI = ["chat", "feed", "idee", "obiettivi", "libreria", "posta", "agenda", "wallet", "casa"];
const ICONS = {
  oggi: ["M12 8a4 4 0 100 8 4 4 0 000-8z", "M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"],
  posta: ["M22 12h-6l-2 3h-4l-2-3H2", "M5.5 5.1L2 12v6a2 2 0 002 2h16a2 2 0 002-2v-6l-3.5-6.9A2 2 0 0016.8 4H7.2a2 2 0 00-1.7 1.1z"],
  agenda: ["M5 4h14a2 2 0 012 2v14a2 2 0 01-2 2H5a2 2 0 01-2-2V6a2 2 0 012-2z", "M16 2v4M8 2v4M3 10h18"],
  wallet: ["M3 7a2 2 0 012-2h13a1 1 0 011 1v2", "M3 7v11a2 2 0 002 2h14a1 1 0 001-1v-3", "M21 10h-5a2 2 0 000 4h5z"],
  chat: ["M21 12a8 8 0 01-11.6 7.1L4 20l1-4.6A8 8 0 1121 12z"],
  impostazioni: ["M12 9a3 3 0 100 6 3 3 0 000-6z", "M19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z"],
  indietro: ["M15 18l-6-6 6-6"],
  invia: ["M22 2L11 13", "M22 2l-7 20-4-9-9-4 20-7z"],
  chiudi: ["M6 6l12 12", "M18 6L6 18"],
  notifiche: ["M18 8a6 6 0 10-12 0c0 7-3 9-3 9h18s-3-2-3-9", "M13.7 21a2 2 0 01-3.4 0"],
  privacy: ["M5 11h14v10H5z", "M8 11V7a4 4 0 018 0v4"],
  impara: ["M12 2a7 7 0 00-4 12.7V17h8v-2.3A7 7 0 0012 2z", "M9 21h6"],
  casa: ["M3 11l9-8 9 8", "M5 10v10h14V10", "M10 20v-6h4v6"],
  persona: ["M12 12a4 4 0 100-8 4 4 0 000 8z", "M4 21a8 8 0 0116 0"],
  nuvola: ["M18 10a6 6 0 00-11.7-1.5A4.5 4.5 0 007 18h11a4 4 0 000-8z"],
  lista: ["M8 6h13", "M8 12h13", "M8 18h13", "M3 6h.01", "M3 12h.01", "M3 18h.01"],
  cartella: ["M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z"],
  cestino: ["M4 7h16", "M10 11v6", "M14 11v6", "M6 7l1 13h10l1-13", "M9 7V4h6v3"],
  spunta: ["M5 12l5 5L20 7"],
  mail: ["M3 6h18v12H3z", "M3 7l9 6 9-6"],
  altro: ["M5 12h.01", "M12 12h.01", "M19 12h.01"],
  microfono: ["M12 3a3 3 0 00-3 3v6a3 3 0 006 0V6a3 3 0 00-3-3z", "M19 11a7 7 0 01-14 0", "M12 18v3"],
  fotocamera: ["M23 19a2 2 0 01-2 2H3a2 2 0 01-2-2V8a2 2 0 012-2h4l2-3h6l2 3h4a2 2 0 012 2z", "M12 9a4 4 0 100 8 4 4 0 000-8z"],
  altoparlante: ["M11 5L6 9H3v6h3l5 4z", "M15.5 8.5a5 5 0 010 7", "M18.5 5.5a9 9 0 010 13"],
  fattura: ["M6 2h9l5 5v15H6z", "M14 2v6h6", "M9 13h6", "M9 17h6"],
  grafico: ["M4 20V10", "M10 20V4", "M16 20v-8", "M22 20H2"],
  lampo: ["M13 2L4 14h7l-1 8 9-12h-7z"],
  carrello: ["M6 6h15l-2 9H8z", "M6 6L5 3H2", "M9 20h.01", "M18 20h.01"],
  freccia: ["M9 6l6 6-6 6"],
  collega: ["M10 13a5 5 0 007 0l3-3a5 5 0 00-7-7l-1 1", "M14 11a5 5 0 00-7 0l-3 3a5 5 0 007 7l1-1"],
};

function icon(name, size) {
  const s = document.createElementNS(SVG_NS, "svg");
  s.setAttribute("aria-hidden", "true");
  s.setAttribute("width", String(size || 24));
  s.setAttribute("height", String(size || 24));
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("fill", "none");
  s.setAttribute("stroke", "currentColor");
  s.setAttribute("stroke-width", "1.8");
  s.setAttribute("stroke-linecap", "round");
  s.setAttribute("stroke-linejoin", "round");
  for (const d of ICONS[name] || []) {
    const p = document.createElementNS(SVG_NS, "path");
    p.setAttribute("d", d);
    s.appendChild(p);
  }
  return s;
}

/* Byte -> base64, a blocchi (String.fromCharCode con troppi argomenti fa traboccare lo stack). */
function bytesToB64(u8) {
  let out = "";
  for (let i = 0; i < u8.length; i += 0x8000) out += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
  return btoa(out);
}

/* ---- Utilita' date ---------------------------------------------------- */
function parseData(s) {
  if (!s) return null;
  const str = String(s);
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(str);
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const d = new Date(str);
  return isNaN(d.getTime()) ? null : d;
}

function giornoChiave(d) {
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
}

function giornoMese(iso) {
  const d = parseData(iso);
  return d ? d.toLocaleDateString("it-IT", { day: "numeric", month: "short" }) : iso;
}

function dataBreve(s) {
  const d = parseData(s);
  return d ? d.getDate() + " " + MESI[d.getMonth()] : "";
}

function dataLunga(s) {
  const d = parseData(s) || new Date();
  return GIORNI[d.getDay()] + " " + d.getDate() + " " + MESI_LUNGHI[d.getMonth()];
}

function oraBreve(d) {
  return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}

/* Saluto in base all'ora DEL TELEFONO (stesse soglie del server): titolo e barra compatta usano questa sola funzione. */
export function salutoOra(d) {
  const o = (d instanceof Date ? d : new Date()).getHours();
  return o < 13 ? "Buongiorno" : o < 18 ? "Buon pomeriggio" : "Buonasera";
}
function giorniA(s) {
  const d = parseData(s);
  if (!d) return null;
  const oggi = new Date();
  const a = new Date(oggi.getFullYear(), oggi.getMonth(), oggi.getDate());
  const b = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  return Math.round((b - a) / 86400000);
}

function euro(n) {
  if (n === null || n === undefined || n === "") return "";
  const v = Number(n);
  if (isNaN(v)) return "";
  return v.toLocaleString("it-IT", { style: "currency", currency: "EUR" });
}

function listaDa(r) {
  if (Array.isArray(r)) return r;
  if (r && Array.isArray(r.pratiche)) return r.pratiche;
  if (r && Array.isArray(r.items)) return r.items;
  return [];
}

/* Campo di ricerca con la X per svuotarlo (come su iPhone). */
function conX(campo, dopo) {
  const x = h("button", { class: "clearx", type: "button", "aria-label": "Svuota la ricerca" }, "\u00D7");
  const agg = () => { x.hidden = !campo.value; };
  campo.addEventListener("input", agg);
  x.addEventListener("click", () => { campo.value = ""; agg(); campo.focus(); campo.dispatchEvent(new Event("input")); if (dopo) dopo(); });
  agg();
  return h("div", { class: "campox" }, campo, x);
}

/* ---- Stili ------------------------------------------------------------ */
const VERSIONE_APP = "2026-12-21 \u00B7 navigazione";
const CSS = `
:host{display:block;height:100vh;height:100dvh;overflow:hidden;
  --r-card:24px;--r-ctl:16px;--r-sheet:28px;--r-bolla:22px;--r-pill:999px;
  --sp-1:4px;--sp-2:8px;--sp-3:12px;--sp-4:16px;--sp-5:24px;--sp-6:32px;
  --bg:#F5F6F5;--card:#FFFFFF;--text:#101312;--sub:#66706E;--accent:#0F6E64;--sep:#DFE3E1;--on-accent:#FFFFFF;--tile-fg:#0B1211;
  --tint-bg:#E1F0ED;--tint-fg:#0B5750;--warn-bg:#FBEBD5;--warn-fg:#8A4A06;
  --danger-bg:#FBE9E7;--danger-fg:#A52A1E;--ok-bg:#E3F3E7;--ok-fg:#1B6B34;
  --bme:#0F6E64;--bai:#FFFFFF;
  --chip:#E9EDEB;--chip-fg:#1A1F1E;--field:#EBEEED;--overlay:rgba(0,0,0,.4);--tabbar:rgba(250,251,250,.94);--tabsep:#D3D8D6;
  --elev:#FFFFFF;--sw-off:#CDD3D0;--sombra:0 8px 28px rgba(16,19,18,.16);
  font-family:-apple-system,"SF Pro Text","SF Pro",system-ui,Inter,sans-serif;color:var(--text);-webkit-font-smoothing:antialiased}
@media (prefers-color-scheme: dark){:host{
  --bg:#0E0F0F;--card:#1A1C1C;--text:#F2F4F3;--sub:#9AA3A1;--accent:#4FB8A8;--sep:#2A2D2D;--on-accent:#06201C;
  --tint-bg:#14332E;--tint-fg:#8ADCCD;--warn-bg:#3A2A12;--warn-fg:#FFB866;
  --danger-bg:#3B1F1C;--danger-fg:#FF8A7D;--ok-bg:#16301F;--ok-fg:#7BD99A;
  --bme:#0F6E64;--bai:#222525;
  --chip:#262929;--chip-fg:#F2F4F3;--field:#242727;--overlay:rgba(0,0,0,.6);--tabbar:rgba(22,24,24,.94);--tabsep:#323636;
  --elev:#2A2D2D;--sw-off:#3C4141;--sombra:0 8px 28px rgba(0,0,0,.5)}}
@media (max-width:870px){:host{position:fixed;inset:0;height:auto}}
*{box-sizing:border-box}
button,input,textarea{font-family:inherit;font-size:inherit;color:inherit}
:where(input:not([type=checkbox]):not([type=radio]),textarea,select){font-size:max(16px,1em)}
button{cursor:pointer}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px;border-radius:8px}
.app{width:100%;max-width:100vw;box-sizing:border-box;overflow-x:hidden;height:100%;padding-top:env(safe-area-inset-top,0px);display:flex;flex-direction:column;background:var(--bg);overflow:hidden}
.scroll{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;max-width:100%;-webkit-overflow-scrolling:touch;display:flex;flex-direction:column}
.scroll>*{flex:none}
.page{width:100%;min-width:0;box-sizing:border-box;max-width:720px;margin:0 auto;padding:14px 14px 22px;display:flex;flex-direction:column;gap:14px}
.narrow .page{padding-top:12px}
.head{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;position:sticky;top:0;z-index:3;background:var(--bg);padding:8px 0}
.head .t{flex:1}
.head .t{display:flex;flex-direction:column;gap:2px;min-width:0}
.eyebrow{font-size:calc(12px * var(--ts,1));font-weight:600;letter-spacing:.04em;color:var(--sub);text-transform:uppercase}
h1{margin:0;font-size:calc(34px * var(--ts,1));line-height:40px;font-weight:800;letter-spacing:-.025em}
h2{margin:0;font-size:calc(17px * var(--ts,1));font-weight:700}
.icon-btn{width:44px;height:44px;border:none;background:var(--card);color:var(--accent);border-radius:var(--r-pill,22px);
  display:flex;align-items:center;justify-content:center;flex:none;padding:0}
.back{display:flex;align-items:center;gap:2px;min-height:44px;border:none;background:none;color:var(--accent);
  font-size:calc(16px * var(--ts,1));padding:0 4px 0 0;align-self:flex-start}
.card{background:var(--card);border-radius:var(--r-card,22px);padding:var(--sp-4,16px) var(--sp-5,18px);display:flex;flex-direction:column;gap:8px}
.card .lbl{font-size:calc(12px * var(--ts,1));font-weight:650;letter-spacing:.06em;text-transform:uppercase;color:var(--accent)}
.card p{margin:0;font-size:calc(14px * var(--ts,1));line-height:20px;white-space:pre-wrap;overflow-wrap:anywhere}
.sec{display:flex;flex-direction:column;gap:8px}
.sec-h{display:flex;justify-content:space-between;align-items:baseline;padding:0 4px}
.link{border:none;background:none;color:var(--accent);font-size:calc(14px * var(--ts,1));min-height:44px;padding:0 4px}
.list{background:var(--card);border-radius:var(--r-card,22px);display:flex;flex-direction:column;overflow:hidden;overflow:clip;isolation:isolate}
@supports (overflow:clip){.list{overflow:clip}}
.row{min-width:0;max-width:100%;box-sizing:border-box;display:flex;align-items:center;gap:12px;padding:10px 14px;min-height:48px;border:none;border-bottom:1px solid var(--sep);
  background:transparent;text-align:left;width:100%}
.row:last-child{border-bottom:none}
.dot{width:12px;height:12px;border-radius:6px;background:var(--sub);flex:none}
.dot.s-rosso,.dot.s-rimbalzo{background:#C4372C}.dot.s-arancio{background:#D9822B}.dot.s-attesa{background:#8A8A80}.dot.s-leggere{background:#0F6E64}.dot.s-pub,.dot.s-auto,.dot.s-spam,.dot.s-fatto{background:#C9C7BD}
.dot.alta{background:#E5484D}.dot.media{background:#F5A524}.dot.bassa{background:#34C759}
.row .m{flex:1;min-width:0;display:flex;flex-direction:column;gap:1px}
.row .tt{font-size:calc(15px * var(--ts,1));line-height:20px;font-weight:600;white-space:normal;overflow-wrap:anywhere}
.row .ss{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub);white-space:normal;overflow-wrap:anywhere}
.emo{flex:none;width:28px;text-align:center;font-size:calc(20px * var(--ts,1));line-height:1}
.row.rimbalzo{box-shadow:inset 4px 0 0 var(--danger-fg)}
.selc{flex:none;width:24px;height:24px;border-radius:50%;border:2px solid var(--muted,#8e8e93);display:inline-flex;align-items:center;justify-content:center;font-size:calc(15px * var(--ts,1));line-height:1;color:transparent}
.row[aria-checked=true] .selc{background:var(--accent,#007AFF);border-color:var(--accent,#007AFF);color:#fff}
.tabella{background:var(--card);border-radius:12px;padding:4px 14px;font-variant-numeric:tabular-nums}
.trow{display:grid;grid-template-columns:minmax(0,1.7fr) 1fr 1fr 1fr;gap:6px;align-items:center;min-height:44px;border-bottom:.5px solid var(--sep);font-size:calc(14px * var(--ts,1))}
.trow .v{overflow-wrap:anywhere;line-height:1.2;padding:6px 0}
.trow .n{text-align:right;white-space:nowrap}
.trow .over{color:var(--danger-fg);font-weight:700}
.trow.th{min-height:34px;color:var(--sub);font-size:calc(11px * var(--ts,1));text-transform:uppercase;letter-spacing:.04em}
.trow.figlia{padding-left:14px;color:var(--sub)}
.trow.tot{font-weight:700;border-bottom:none;border-top:1.5px solid var(--sep)}
.selbar[hidden]{display:none!important}
.selbar{position:sticky;bottom:0;z-index:3;background:var(--card);padding:8px 0;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.selbar .n{flex:1;min-width:90px;font-weight:600}
.badge{font-size:calc(12px * var(--ts,1));font-weight:600;border-radius:8px;padding:4px 8px;background:var(--chip);color:var(--chip-fg);white-space:nowrap}
.badge.warn{background:var(--warn-bg);color:var(--warn-fg)}
.badge.danger{background:var(--danger-bg);color:var(--danger-fg)}
.badge.ok{background:var(--ok-bg);color:var(--ok-fg)}
.badge.tint{background:var(--tint-bg);color:var(--tint-fg)}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chips.riga{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;-webkit-overflow-scrolling:touch}
.chips.riga::-webkit-scrollbar{display:none}
.chips.riga .badge{flex:none}
.page h1.sm{font-size:calc(19px * var(--ts,1));line-height:25px;margin:0}
.clamp{display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
.icon-btn[aria-pressed="true"]{background:var(--danger-fg);color:#fff}
.avviso{display:flex;align-items:center;gap:10px;background:rgba(255,69,58,.14);color:var(--danger-fg);border-radius:14px;padding:10px 12px;font-size:calc(13px * var(--ts,1));line-height:18px}
.avviso .m{flex:1;min-width:0}.avviso b{display:block;font-weight:600}
.avviso .btn{min-height:44px;flex:none}
.sintesi{margin:0;font-size:calc(20px * var(--ts,1));line-height:26px;font-weight:600}
.adesso{background:var(--card);border-radius:var(--r-card,22px);padding:var(--sp-5,20px);display:flex;flex-direction:column;gap:6px}
.adesso .eb{font-size:calc(12px * var(--ts,1));font-weight:650;letter-spacing:.06em;text-transform:uppercase;color:var(--accent)}
.adesso .sub{margin:0;font-size:calc(14px * var(--ts,1));line-height:20px;color:var(--sub)}
.conta{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.conta div{background:var(--card);border-radius:16px;padding:14px;display:flex;flex-direction:column;gap:2px}
.conta b{font-size:calc(26px * var(--ts,1));line-height:30px;font-weight:650}
.conta span{font-size:calc(12.5px * var(--ts,1));color:var(--sub)}
.page,.card,.list,.row,.row .m,.drow,.drow .dm,.adesso,.conta,.conta div,.blocco,.blocco-c,.dec,.sec,.tabbar,.sheet{min-width:0;max-width:100%;overflow-wrap:anywhere}
.tabbar{box-sizing:border-box;width:100%}
.scroll>*,.page>*{min-width:0;max-width:100%}
.tile{flex:none;width:40px;height:40px;border-radius:12px;display:flex;align-items:center;justify-content:center;background:var(--c,var(--accent));color:var(--tile-fg)}
.row .chev{flex:none;color:var(--sub);opacity:.7;display:flex}
.list .row{padding:12px 16px;gap:14px;min-height:60px}
.list .row .tt{font-size:calc(16px * var(--ts,1));line-height:21px}
.list .row.fine{border-bottom:none}
.list .slot{display:contents}
.eyebrow{letter-spacing:.09em;font-size:calc(11.5px * var(--ts,1))}
.row .imp{flex:none;font-size:calc(15px * var(--ts,1));font-weight:650}
.row .ss.rosso{color:var(--danger-fg)}
.row .ora{flex:none;min-width:52px;font-size:calc(14px * var(--ts,1));font-weight:650;color:var(--accent)}
.row .ss{white-space:normal}
h2.sez{padding:0 4px;margin:4px 0 0}
.drow .tt{font-size:calc(15.5px * var(--ts,1))}
.drow .ss{white-space:normal;font-size:calc(13px * var(--ts,1))}
.drow .btn.primary{min-height:44px}
.sintesi .quieto{font-weight:400;color:var(--muted,inherit)}
.blocco{display:flex;flex-direction:column;gap:10px}
.blocco-h{display:flex;align-items:center;gap:8px;width:100%;background:none;border:none;color:inherit;padding:4px;min-height:44px;text-align:left;font-size:calc(17px * var(--ts,1));font-weight:700}
.blocco-h .chev{margin-left:auto;transition:transform .15s}
.blocco-h[aria-expanded="false"] .chev{transform:rotate(-90deg)}
.blocco-c{display:flex;flex-direction:column;gap:10px}
.blocco-c[hidden],.blocco[hidden],.list[hidden]{display:none}
.drow{display:flex;align-items:center;gap:10px;background:var(--card);border-radius:var(--r-ctl,18px);padding:10px 12px}
.drow .dm{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;background:none;border:none;color:inherit;text-align:left;padding:0;min-height:44px;justify-content:center}
.drow .dm .tt{white-space:normal;word-break:break-word}
.drow .up{font-size:calc(11px * var(--ts,1));font-weight:700;letter-spacing:.04em;text-transform:uppercase;opacity:.65}
.drow .dbt{display:flex;gap:6px;flex:none}
.drow .btn{min-height:44px;padding:0 14px}
.abar{position:sticky;bottom:10px;align-self:center;display:flex;gap:2px;background:var(--card);border:1px solid var(--sep);border-radius:30px;padding:6px 8px;box-shadow:0 6px 22px rgba(0,0,0,.35);z-index:4;max-width:100%}
.abar button{flex:none;min-width:54px;min-height:48px;border:none;background:none;border-radius:16px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;font-size:calc(10px * var(--ts,1));font-weight:600;color:var(--tint-fg);padding:4px 6px}
.abar button.d{color:var(--danger-fg)}
.abar button:disabled{opacity:.4}
.abar button:active{background:var(--tint-bg)}
.pratica-fondo{height:8px;flex:none}
select{width:100%;box-sizing:border-box;padding:12px;border-radius:12px;border:none;background:var(--field);color:var(--text);font-size:max(16px,calc(16px * var(--ts,1)))}
.bar{height:6px;border-radius:3px;background:var(--field);overflow:hidden;margin-top:4px}
.bar>i{display:block;height:100%;background:var(--accent);border-radius:3px}
.big{font-size:calc(26px * var(--ts,1));font-weight:700;letter-spacing:-.5px}
.seg{display:flex;flex-wrap:wrap;gap:6px;max-width:100%}
.briefing{gap:4px}
.navbar{display:flex;align-items:center;justify-content:space-between;padding:0 12px}
.navbar .icon-btn{font-size:calc(26px * var(--ts,1));line-height:1}
.navbar .icon-btn:disabled{opacity:.3}
.briefing .link{min-height:44px;align-self:flex-start}
p.brief{font-size:calc(14px * var(--ts,1));line-height:20px}
p.brief.clamp{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.imp-row{display:flex;align-items:center;gap:12px;padding:8px 14px;min-height:44px;border:none;border-bottom:1px solid var(--sep);background:transparent;text-align:left;width:100%;box-sizing:border-box}
.imp-row:last-child{border-bottom:none}
.imp-ico{flex:none;width:30px;height:30px;border-radius:7px;display:flex;align-items:center;justify-content:center;color:#fff}
.imp-row .nm{flex:1;min-width:0;font-size:calc(15px * var(--ts,1))}
.imp-row .v{color:var(--sub);font-size:calc(14px * var(--ts,1));white-space:nowrap}
.imp-row .v:empty{display:none}
.imp-row .chev{color:var(--sub);opacity:.6;font-size:calc(22px * var(--ts,1));line-height:1}
.imp-foot{font-size:calc(12px * var(--ts,1));line-height:16px;color:var(--sub);padding:0 16px}
h1.big-t{font-size:calc(28px * var(--ts,1));line-height:34px}
.posta .seg{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;gap:8px}
.posta .seg::-webkit-scrollbar{display:none}
.posta .pill{min-height:34px;padding:0 12px;flex:none;font-size:calc(13px * var(--ts,1))}
.posta .pill::after{content:"";position:absolute;left:0;right:0;top:-5px;bottom:-5px}
.posta .search{min-height:38px;font-size:max(16px,calc(15px * var(--ts,1)))}
.posta h1{font-size:calc(24px * var(--ts,1));line-height:28px}
.posta .kv{font-size:calc(12px * var(--ts,1));margin-top:-4px}
.posta .row{padding:7px 12px;min-height:44px;gap:8px}
.posta .row .tt{font-size:calc(13.5px * var(--ts,1));font-weight:600}
.posta .row .ss{font-size:calc(11.5px * var(--ts,1))}
.posta .row .emo{width:18px;font-size:calc(14px * var(--ts,1))}
.posta .badge{font-size:calc(11px * var(--ts,1));padding:2px 6px}
.posta .eyebrow{font-size:calc(11px * var(--ts,1))}
.posta.page,.posta{gap:8px}
.pill{position:relative;min-height:44px;padding:0 13px;flex:1 1 auto;border:none;border-radius:20px;background:var(--chip);color:var(--chip-fg);font-size:calc(13px * var(--ts,1));font-weight:600;white-space:nowrap}
.pill[aria-pressed="true"]{background:var(--accent);color:var(--on-accent)}
.pills{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
.campox{position:relative;width:100%}
.campox .search{padding-right:44px}
.clearx{position:absolute;right:4px;top:50%;transform:translateY(-50%);width:36px;height:36px;border:none;border-radius:18px;background:var(--chip);color:var(--sub);font-size:calc(20px * var(--ts,1));line-height:1;padding:0}
.clearx[hidden]{display:none}
input[type=search]::-webkit-search-cancel-button{-webkit-appearance:none;appearance:none}
.search{min-height:44px;border:none;border-radius:12px;background:var(--card);padding:0 14px;font-size:max(16px,calc(16px * var(--ts,1)));width:100%}
.btns{display:flex;flex-direction:column;gap:8px}
.btn-row{display:flex;flex-wrap:wrap;align-items:stretch;gap:8px}
.btn-row>*{flex:1 1 auto;min-width:0}
.btn-row>.btn{white-space:nowrap}
.btn-row>.btn.plain:not(:first-child),.btn-row>.btn.danger:not(:first-child){flex:0 0 auto}
a.btn{display:inline-flex;align-items:center;justify-content:center;text-decoration:none}
.btn{min-height:44px;border:none;border-radius:12px;padding:0 14px;font-size:calc(14px * var(--ts,1));font-weight:600;background:var(--tint-bg);color:var(--tint-fg)}
.btn.primary{background:var(--accent);color:var(--on-accent)}
.btn.danger{background:var(--danger-bg);color:var(--danger-fg)}
.btn.plain{background:transparent;border:1.5px solid var(--tabsep);color:var(--text)}
.btn[disabled]{opacity:.5;cursor:default}
.note{font-size:calc(12px * var(--ts,1));color:var(--sub);line-height:16px}
.msg{font-size:calc(14px * var(--ts,1));color:var(--sub);text-align:center;padding:20px 8px;line-height:20px}
.msg.err{color:var(--danger-fg)}
.spin{display:flex;justify-content:center;padding:24px}
.spin i{width:24px;height:24px;border-radius:50%;border:3px solid var(--sep);border-top-color:var(--accent);animation:r 1s linear infinite}
@keyframes r{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion: reduce){.spin i{animation:none}}
.body{margin:0;font-family:inherit;font-size:calc(14px * var(--ts,1));line-height:21px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:none;overflow:visible;color:var(--text)}
.kv{font-size:calc(12px * var(--ts,1));color:var(--sub);overflow-wrap:anywhere}
.anteprime{display:flex;flex-direction:column;gap:8px;margin:8px 0}
.anteprime img{max-width:100%;max-height:360px;object-fit:contain;border-radius:10px;background:var(--tabsep)}
.alleg-riga{display:flex;align-items:center;gap:10px;min-height:44px;font-size:calc(14px * var(--ts,1));overflow-wrap:anywhere}
.alleg-riga input{width:22px;height:22px;flex:none}
.kv.err{color:var(--danger-fg)}
.doc-in{position:absolute;width:1px;height:1px;opacity:0;pointer-events:none}
.doc-sez{display:flex;flex-direction:column;gap:10px}
.doc-et{display:flex;flex-direction:column;gap:4px}
.doc-due{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.doc-strip{display:flex;gap:10px;overflow-x:auto;padding:2px 0 6px;-webkit-overflow-scrolling:touch}
.doc-pag{position:relative;flex:none;width:84px;height:112px;border-radius:10px;background:var(--tabsep);overflow:hidden}
.doc-pag img{width:100%;height:100%;object-fit:cover;display:block}
.doc-pag .n{position:absolute;left:4px;bottom:4px;font-size:11px;font-weight:700;background:rgba(0,0,0,.6);color:#fff;border-radius:6px;padding:1px 6px}
.doc-pag .x{position:absolute;right:3px;top:3px;width:28px;height:28px;border:none;border-radius:14px;background:rgba(0,0,0,.6);color:#fff;display:flex;align-items:center;justify-content:center;padding:0}
.doc-pag.carica img{opacity:.5}
.doc-pag .spin{position:absolute;inset:0;padding:0;align-items:center}
.doc-riepilogo{background:var(--chip);color:var(--text);border-radius:12px;padding:10px 12px;display:flex;flex-direction:column;gap:4px;font-size:calc(13px * var(--ts,1))}
.chip-b{min-height:36px;padding:0 12px;border-radius:18px;border:1.5px solid var(--tabsep);background:transparent;color:var(--text);font-weight:600;font-size:calc(13px * var(--ts,1))}
.chip-b[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:#fff}
.sheet input[type=date],.sheet input[type=time]{min-height:44px;box-sizing:border-box;border-radius:12px;padding:8px 12px;font-size:max(16px,calc(16px * var(--ts,1)))}
.field{width:100%;min-height:44px;border:none;border-radius:12px;background:var(--field);padding:10px 12px;font-size:max(16px,calc(16px * var(--ts,1)));resize:vertical}
.tabbar{flex:none;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px;background:var(--tabbar);
  border:1px solid var(--tabsep);border-radius:32px;padding:6px;margin:0 auto calc(var(--gap,0px) + 8px);
  box-shadow:0 8px 28px rgba(0,0,0,.35);
  width:calc(100% - 28px);max-width:420px;align-self:center;position:relative;z-index:6}
.tabbar{touch-action:none;-webkit-user-select:none;user-select:none}
.tab{min-height:48px;border:none;background:none;border-radius:26px;transition:background .15s;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;
  font-size:calc(11px * var(--ts,1));font-weight:500;color:var(--sub)}
.tab[aria-current="page"]{color:var(--accent);font-weight:600;background:var(--bg)}
.day{display:flex;flex-direction:column;gap:6px}
.day h3{margin:0;font-size:calc(14px * var(--ts,1));font-weight:700;padding:0 4px}
.ev{display:flex;gap:10px;padding:10px 16px;border-bottom:1px solid var(--sep);align-items:flex-start}
.ev:last-child{border-bottom:none}
.ev .h{width:52px;flex:none;font-size:calc(12px * var(--ts,1));color:var(--sub);padding-top:2px}
.ev .m{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;overflow-wrap:anywhere}
.scroll>.chat,.sheet.chatsheet>.chat{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;overflow:hidden}
.sheet.chatsheet{height:88%;max-width:640px;padding:8px 0 0;gap:0;overflow:hidden}
.app>.scroll.chatmode{padding:0 0 calc(var(--fondo-barra,113px) - 28px);overflow:hidden}   /* la barra e' una pillola sopra i contenuti: il campo di scrittura le sta sopra */
@media (min-width:900px){.app>.scroll.chatmode{padding-bottom:0}}
:host([data-kb]) .app>.scroll.chatmode{padding-bottom:0}
.scroll>.sheet.chatsheet.chatpage{flex:1 1 auto;min-height:0;height:auto;max-height:none;width:100%;max-width:720px;margin:0 auto;padding:0;border-radius:0;display:flex;flex-direction:column;overflow:hidden}
.sheet.chatsheet .grab{width:40px;height:5px;border-radius:3px;background:var(--tabsep);margin:0 auto 6px}
.sheet.chatsheet .ch-h{display:grid;grid-template-columns:96px 1fr 96px;align-items:center;padding:0 12px 6px;border-bottom:1px solid var(--sep)}
.sheet.chatsheet .ch-h h2{font-size:calc(15px * var(--ts,1));text-align:center}
.sheet.chatsheet .ch-h .link{justify-self:end;font-weight:600;min-height:36px}
.sheet.chatsheet .ch-h .icon-btn{width:36px;height:36px;justify-self:start;background:var(--chip);color:var(--sub)}
.app{position:relative}
.scroll{padding-bottom:156px}
.sugg{display:flex;gap:8px;padding:4px 14px 6px;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;background:var(--card)}
.sugg::-webkit-scrollbar{display:none}
.sugg .pill{min-height:32px;font-size:calc(13px * var(--ts,1));flex:none}
.sugg .pill::after{content:"";position:absolute;left:0;right:0;top:-6px;bottom:-6px}
.dec{display:flex;flex-direction:column;gap:12px}
.dec .q{font-size:calc(14px * var(--ts,1));line-height:20px;background:var(--bg);border-radius:10px;padding:8px 10px;overflow-wrap:anywhere}
@media (min-width:900px){
  .app{display:grid;grid-template-columns:220px minmax(0,1fr);grid-template-rows:minmax(0,1fr) auto;grid-template-areas:"nav main" "nav cmd"}
  .app>.scroll{grid-area:main}
  .app>.tabbar{grid-area:nav;display:flex;flex-direction:column;justify-content:flex-start;gap:4px;border:none;border-right:1px solid var(--tabsep);border-radius:0;margin:0;width:auto;max-width:none;align-self:stretch;box-shadow:none;padding:18px 12px;backdrop-filter:none;-webkit-backdrop-filter:none}
  .app>.tabbar .tab{flex-direction:row;justify-content:flex-start;gap:12px;padding:0 12px;font-size:calc(15px * var(--ts,1));border-radius:10px}
  .app>.tabbar .tab[aria-current="page"]{background:var(--bg);color:var(--accent)}
  .page{max-width:780px}
  .scroll>.split{flex:1 1 auto;min-height:0;display:grid;grid-template-columns:minmax(320px,400px) minmax(0,1fr)}
  .split>.lp,.split>.dp{min-height:0;overflow-y:auto;overflow-x:hidden}
  .split>.lp{border-right:1px solid var(--tabsep)}
  .split .page{max-width:none;margin:0}
  .split .back,.split .navbar{display:none}
  .split .row.sel{background:var(--tint-bg);box-shadow:inset 4px 0 0 var(--accent)}
  .split .vuoto{margin:auto;color:var(--sub);text-align:center;padding:40px 16px}
  .split>.lp,.split>.dp{padding-bottom:110px}
  .split .row:focus-visible{outline-offset:-3px}
  .split .row.sel .tt{color:var(--tint-fg)}
}
/* Mouse e tastiera: controlli piu' compatti. Sugli schermi tattili restano i 44px. */
@media (min-width:900px) and (pointer:fine){
  .btn,.pill{min-height:36px}
  .icon-btn{width:36px;height:36px;border-radius:18px}
  .app>.tabbar .tab{min-height:40px}
  .row{min-height:44px}
}
.chat .log{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden}
.bubbles{max-width:720px;margin:0 auto;padding:8px 14px;display:flex;flex-direction:column;gap:2px}
.b{position:relative;max-width:80%;padding:10px 14px;border-radius:var(--r-bolla,18px);font-size:calc(15px * var(--ts,1));line-height:20px;white-space:pre-wrap;overflow-wrap:anywhere}
.b.first{margin-top:8px}
.b.me{align-self:flex-end;background:var(--bme);color:#fff}
.b.ai{align-self:flex-start;background:var(--bai);color:var(--text)}
.b.last::before,.b.last::after{content:"";position:absolute;bottom:0;height:16px}
.b.me.last::before{right:-7px;width:20px;background:var(--bme);border-bottom-left-radius:16px 14px}
.b.me.last::after{right:-26px;width:26px;background:var(--card);border-bottom-left-radius:10px}
.b.ai.last::before{left:-7px;width:20px;background:var(--bai);border-bottom-right-radius:16px 14px}
.b.ai.last::after{left:-26px;width:26px;background:var(--card);border-bottom-right-radius:10px}
.b.wait{padding:0}
.typing{display:inline-flex;gap:4px;padding:12px 14px}
.typing i{width:7px;height:7px;border-radius:50%;background:var(--sub);opacity:.5;animation:ty 1.2s infinite}
.typing i:nth-child(2){animation-delay:.2s}.typing i:nth-child(3){animation-delay:.4s}
@keyframes ty{0%,60%,100%{opacity:.35}30%{opacity:1}}
@media (prefers-reduced-motion: reduce){.typing i{animation:none}}
.composer{flex:none;max-width:720px;width:100%;margin:0 auto;display:flex;align-items:flex-end;gap:8px;padding:6px 12px calc(8px + env(safe-area-inset-bottom,0px));background:var(--card)}
.composer .icon-btn{width:36px;height:36px;min-width:36px;min-height:36px;background:var(--chip);color:var(--sub)}
.composer .icon-btn[aria-pressed="true"]{background:var(--danger-fg);color:#fff}
.pillfield{flex:1;min-width:0;display:flex;align-items:flex-end;gap:6px;border:1px solid var(--tabsep);border-radius:var(--r-pill,19px);padding:3px 4px 3px 16px;background:var(--card)}
.pillfield .field{flex:1;min-width:0;min-height:30px;max-height:96px;padding:5px 0;border-radius:0;background:transparent;font-size:max(16px,calc(16px * var(--ts,1)));line-height:20px;resize:none}
.pillfield .send{width:30px;height:30px;min-height:30px;padding:0;border:none;border-radius:15px;background:var(--bme);color:#fff;flex:none;display:flex;align-items:center;justify-content:center}
.pillfield .send[disabled]{background:var(--chip);color:var(--sub);opacity:1}
.btn-row{padding:8px 0}
.sheet .btn-row{position:sticky;bottom:0;background:var(--card);z-index:2}
.adesso .btn-row,.card .btn-row,.row .btn-row{position:static;background:transparent;padding:4px 0 0}
.btns{padding:8px 0}
.composer .field{flex:1;min-height:44px;resize:none}
.sw-row{display:flex;align-items:center;gap:12px;padding:9px 14px;min-height:46px;border-bottom:1px solid var(--sep)}
.sw-row:last-child{border-bottom:none}
.sw-row .m{flex:1;min-width:0}
.sw-row .tt{font-size:calc(15px * var(--ts,1));font-weight:500}
.sw-row .ss{font-size:calc(12px * var(--ts,1));line-height:16px;color:var(--sub)}
.sw{width:52px;height:32px;border-radius:var(--r-pill);border:none;background:var(--sw-off);position:relative;flex:none;padding:0}
.sw::after{content:"";position:absolute;top:2px;left:2px;width:27px;height:27px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.3);transition:left .15s}
.sw[aria-checked="true"]{background:var(--accent)}
.sw[aria-checked="true"]::after{left:22px}
.sw[disabled]{opacity:.5}
.modal{position:absolute;inset:0;background:var(--overlay);display:flex;align-items:flex-end;justify-content:center;z-index:10}
.sheet{background:var(--card);width:100%;max-width:520px;border-radius:var(--r-sheet,20px) var(--r-sheet,20px) 0 0;padding:20px 16px calc(16px + env(safe-area-inset-bottom,0px));
  display:flex;flex-direction:column;gap:12px;max-height:88%;box-sizing:border-box}
.sheet .list.scroll{overflow-y:auto;flex:1 1 auto;min-height:0;-webkit-overflow-scrolling:touch;overscroll-behavior:contain;touch-action:pan-y}
.sheet .list.scroll .tt{word-break:break-word}
@media (min-width:900px){
  .modal{align-items:center;padding:24px;box-sizing:border-box}
  .sheet{max-width:480px;border-radius:20px;max-height:min(88%,720px);padding-bottom:16px}
  .modal:has(.chatsheet){justify-content:flex-end;align-items:stretch;padding:0}
  .sheet.chatsheet{max-width:480px;height:100%;max-height:100%;border-radius:20px 0 0 20px}
}
@media (min-width:700px){.modal{align-items:center}.sheet{border-radius:20px}}
.modal.lato{justify-content:flex-start;align-items:stretch;padding:0}
.modal.lato .sheet{width:min(340px,86%);max-width:none;height:100%;max-height:100%;border-radius:0 20px 20px 0;box-sizing:border-box}
.modal.lato .grab{display:none}
.sheet .search,.sheet .field,.sheet select,.sheet input{background:var(--field);color:var(--text);border:none}
.sheet input::placeholder,.sheet textarea::placeholder{color:var(--sub);opacity:1}
.sheet label,.sheet .kv{color:var(--sub)}
.sheet{overflow-x:hidden;overflow-y:auto;min-width:0}
.sheet>*{min-width:0;max-width:100%}
.sheet select{height:48px;line-height:1.2;text-overflow:ellipsis;white-space:nowrap;overflow:hidden;-webkit-appearance:none;appearance:none;padding-right:34px;
  background-image:linear-gradient(45deg,transparent 50%,var(--sub) 50%),linear-gradient(135deg,var(--sub) 50%,transparent 50%);background-position:calc(100% - 20px) 21px,calc(100% - 14px) 21px;background-size:6px 6px;background-repeat:no-repeat}
.sheet .pills,.sheet .chips{flex-wrap:wrap}
.sheet .search,.sheet .field{min-height:48px}
.sheet h2{font-size:calc(17px * var(--ts,1))}
.sheet p{margin:0;font-size:calc(14px * var(--ts,1));line-height:20px;color:var(--text)}
.row{-webkit-touch-callout:none}
.toast-btn{border:none;background:transparent;color:var(--accent);font:inherit;font-weight:600;padding:6px 4px 6px 10px;min-height:32px;cursor:pointer}
.toast{position:absolute;left:50%;bottom:100px;transform:translateX(-50%);background:var(--elev);color:var(--text);border-radius:var(--r-pill);
  padding:10px 16px;font-size:calc(14px * var(--ts,1));max-width:90%;z-index:20;text-align:center}
/* Struttura ispirata a Volley Coach: titoli grandi, schede morbide, righe con avatar e separatori rientrati */
h1{font-size:calc(34px * var(--ts,1));line-height:40px;font-weight:700;letter-spacing:-.5px}
.sec-h h2{font-size:calc(13px * var(--ts,1));font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--sub)}
.card,.list,.adesso{border-radius:18px}
.row{position:relative;border-bottom:none}
.row:not(:last-child)::after{content:"";position:absolute;left:14px;right:0;bottom:0;height:1px;background:var(--sep)}
.row:not(.posta .row):has(.emo:not(:empty))::after{left:68px}
.page:not(.posta) .row .emo{width:40px;height:40px;border-radius:50%;background:var(--bg);display:inline-flex;align-items:center;justify-content:center;font-size:calc(19px * var(--ts,1))}
.row .tt{font-weight:600}
.btn{border-radius:999px;min-height:44px;font-weight:700}
.icon-btn{box-shadow:0 1px 0 var(--sep)}
.conta div{border-radius:18px}
`;

const CSS_IOS = `
/* --- Aspetto iPhone: un solo linguaggio per tutte le schermate --- */
h1{font-size:calc(34px * var(--ts,1));line-height:41px;font-weight:700;letter-spacing:.2px}
h2{font-size:calc(20px * var(--ts,1));font-weight:700}
.head{padding:4px 0 2px}
.eyebrow{font-size:calc(13px * var(--ts,1));font-weight:400;letter-spacing:0;text-transform:uppercase;color:var(--sub)}
.sec>.eyebrow,.sec-h .eyebrow{padding:0 16px}
.list,.card,.adesso,.drow{border-radius:12px}
.card,.adesso{padding:16px}
.list .row,.imp-row{min-height:52px;padding:10px 16px}
.row{border-bottom:.5px solid var(--sep)}
.list .row .tt{font-size:calc(17px * var(--ts,1));line-height:22px;font-weight:400}
.list .row .ss{font-size:calc(15px * var(--ts,1));line-height:20px}
.row .imp,.row .chev{color:var(--sub);font-weight:400}
.tile{width:30px;height:30px;border-radius:7px}
.tile svg{width:18px;height:18px}
.icon-btn{background:transparent;color:var(--accent);width:44px;height:44px}
.btn{border-radius:12px;min-height:50px;font-size:calc(17px * var(--ts,1));font-weight:600}
.btn.plain{border:none;background:var(--field);color:var(--accent)}
.btn.danger{color:var(--danger-fg)}
.drow .btn,.row .btn{min-height:36px;border-radius:18px;font-size:calc(15px * var(--ts,1));padding:0 14px}
.page{gap:20px;padding:8px 16px 24px}
.scroll{padding-bottom:128px}
/* filtri: controllo segmentato, non pulsanti-pillola */
.seg,.pills,.posta .seg{display:flex;flex-wrap:nowrap;gap:0;background:var(--field);border-radius:9px;padding:2px;margin:0;overflow-x:auto;scrollbar-width:none}
.seg::-webkit-scrollbar,.pills::-webkit-scrollbar{display:none}
.seg .pill,.pills .pill,.posta .pill{flex:1 0 auto;min-height:30px;padding:0 12px;border-radius:7px;background:transparent;color:var(--text);font-size:calc(13px * var(--ts,1));font-weight:500;box-shadow:none}
.seg .pill[aria-pressed="true"],.pills .pill[aria-pressed="true"],.posta .pill[aria-pressed="true"]{background:var(--card);color:var(--text);font-weight:600;box-shadow:0 1px 3px rgba(0,0,0,.25)}
.chip-b{border-radius:8px;min-height:32px}
/* barra delle schede: galleggiante a pillola, voce attiva evidenziata (stile Volley Coach, colori Lio) */
@media (max-width:899px){
.tabbar{width:calc(100% - 44px);max-width:460px;margin:0 auto max(4px,calc(env(safe-area-inset-bottom,0px) - 26px));border:.5px solid var(--tabsep);border-radius:32px;box-shadow:0 8px 28px rgba(0,0,0,.4);gap:4px;
  padding:6px;background:var(--tabbar);-webkit-backdrop-filter:saturate(180%) blur(20px);backdrop-filter:saturate(180%) blur(20px)}
.tab{min-height:48px;border-radius:26px;background:none;font-size:calc(11px * var(--ts,1));font-weight:500;gap:2px}
.tab[aria-current="page"]{color:var(--accent);font-weight:600;background:var(--bg)}
:host([data-pwa]) .tabbar{margin:0 auto max(4px,calc(env(safe-area-inset-bottom,0px) - 26px))}
.seg .pill,.pills .pill,.posta .pill{min-height:44px}
.posta .seg .pill{padding:0 7px;font-size:calc(12px * var(--ts,1));flex:1 1 auto}
.page{padding-bottom:88px}
.chip-b{min-height:44px}
}
.row .btn-row>.btn{flex:1 1 0}
.pillfield .field,.composer .field{border:none!important;background:transparent}
.navbar{justify-content:space-between;gap:4px}.navbar .back{margin-right:auto}
.row .btn-row{gap:8px}
.back{font-size:calc(17px * var(--ts,1))}
.sheet{border-radius:14px 14px 0 0}
/* niente ritaglio/isolamento sulle liste lunghe: su iPhone lasciava una fascia che copriva il testo durante lo scorrimento */
.list{overflow:visible!important;isolation:auto!important;contain:none}
.list>.row:first-child,.list>.imp-row:first-child{border-radius:12px 12px 0 0}
.list>.row:last-child,.list>.imp-row:last-child{border-radius:0 0 12px 12px;border-bottom:none}
.list>.row:only-child,.list>.imp-row:only-child{border-radius:12px}
/* Forme e misure dal design Volley Coach; i colori seguono il tema di iPhone */
.card,.blocco,.blocco-c{border-radius:16px;padding:14px 16px;gap:10px;border:none}
.list>.row,.list>.imp-row{border-bottom:1px solid var(--sep)}
h2,.sec-t,.card>h3{font-size:calc(17px * var(--ts,1));font-weight:700}
.nota,.sub,.small,.meta{color:var(--sub);font-size:calc(13px * var(--ts,1));line-height:18px}
.btn{border-radius:999px;min-height:44px;font-size:calc(15px * var(--ts,1));font-weight:700}
::placeholder{color:var(--sub)}
input[type=checkbox]{appearance:none;-webkit-appearance:none;width:22px;height:22px;border:2px solid var(--accent);border-radius:5px;background:transparent;display:inline-grid;place-content:center;flex:none;margin:0}
input[type=checkbox]:checked{background:var(--accent)}
input[type=checkbox]:checked::after{content:"";width:10px;height:5px;border-left:2.5px solid var(--on-accent);border-bottom:2.5px solid var(--on-accent);transform:rotate(-45deg) translate(1px,-1px)}
.back,.link,.icon-btn,.tab{min-height:44px}
.sheet{border-radius:20px 20px 0 0}
.icon-btn{min-width:44px;min-height:44px}
.row.scarto input[type=checkbox]{min-width:24px!important;max-width:24px!important;padding:0!important;appearance:none!important;-webkit-appearance:none!important;width:24px!important;height:24px!important;min-height:0!important;border:2px solid var(--accent)!important;border-radius:6px!important;background:transparent!important;flex:none;margin:2px 0 0;display:inline-grid;place-content:center}
.row.scarto input[type=checkbox]::before{display:none!important}
.row.scarto input[type=checkbox]:checked{background:var(--accent)!important}
.row.scarto input[type=checkbox]:checked::after{content:"";width:11px;height:6px;border-left:2.5px solid var(--on-accent);border-bottom:2.5px solid var(--on-accent);transform:rotate(-45deg) translate(1px,-1px);position:static!important;background:none!important;box-shadow:none!important}
.head .icon-btn{background:none;border:none;box-shadow:none;border-radius:22px;color:var(--accent)}
.row,.imp-row,.trow:not(.th){min-height:44px}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important;scroll-behavior:auto!important}}
`;

const CSS_STILE = `
/* --- Stile base: un solo linguaggio per tutte le schermate (raggi, spazi e colori arrivano dai token in :host) --- */
.page{padding:var(--sp-3) var(--sp-4) var(--sp-5);gap:var(--sp-4)}
@media (max-width:899px){.page{padding-bottom:104px}}
.dec:empty,.sec:empty,.blocco-c:empty,.list:empty{display:none}
.sec{gap:var(--sp-2)}
/* intestazioni: eyebrow piccolo e tenue sopra, titolo grande */
h1{font-size:calc(34px * var(--ts,1));line-height:1.12;font-weight:750;letter-spacing:-.02em}
.page h1.sm{font-size:calc(22px * var(--ts,1));line-height:1.25;letter-spacing:-.01em}
.posta h1,h1.big-t{font-size:calc(34px * var(--ts,1));line-height:1.12}
.posta.page,.posta{gap:var(--sp-4)}
.head{padding:var(--sp-2) 0}
.eyebrow,.sec-h h2,.day h3,.mu-tit{font-size:calc(12px * var(--ts,1));font-weight:650;letter-spacing:.08em;text-transform:uppercase;color:var(--sub);line-height:16px}
.sec>.eyebrow,.sec-h .eyebrow,.day h3{padding:0 var(--sp-2)}
.card .lbl,.adesso .eb{font-size:calc(12px * var(--ts,1));font-weight:650;letter-spacing:.08em;color:var(--sub)}
h2,.sec-t,.card>h3{font-size:calc(20px * var(--ts,1));font-weight:700;letter-spacing:-.01em}
.back{min-height:44px;font-size:calc(16px * var(--ts,1));font-weight:600;gap:var(--sp-1)}
.head .icon-btn,.icon-btn{background:var(--card);color:var(--text);box-shadow:none;border:none;border-radius:var(--r-pill)}
.head-azioni{gap:var(--sp-2)}
/* schede, liste, blocchi */
.card,.adesso{border-radius:var(--r-card);padding:var(--sp-4) var(--sp-5);gap:var(--sp-2)}
.adesso{gap:var(--sp-2)}
.list{border-radius:var(--r-card)}
.list>.row:first-child,.list>.imp-row:first-child{border-radius:var(--r-card) var(--r-card) 0 0}
.list>.row:last-child,.list>.imp-row:last-child{border-radius:0 0 var(--r-card) var(--r-card)}
.list>.row:only-child,.list>.imp-row:only-child{border-radius:var(--r-card)}
.drow{border-radius:var(--r-ctl);padding:var(--sp-3) var(--sp-4);gap:var(--sp-3)}
.conta{gap:var(--sp-3)}
.conta div{border-radius:var(--r-ctl);padding:var(--sp-4);gap:var(--sp-1)}
.blocco,.blocco-c{border-radius:0;padding:0;gap:var(--sp-3)}
.blocco{gap:var(--sp-2)}
.blocco-h{background:var(--card);border-radius:var(--r-card);padding:0 var(--sp-5);min-height:56px;font-size:calc(16px * var(--ts,1));font-weight:650;gap:var(--sp-3)}
.sintesi{font-size:calc(20px * var(--ts,1));line-height:1.3;font-weight:650;letter-spacing:-.01em}
/* righe: respiro, filetto sottile e sobrio (niente bordi pesanti) */
.row,.list>.row,.imp-row,.list>.imp-row,.sw-row,.ev{border-bottom:none;position:relative}
.list .row,.imp-row,.sw-row{min-height:56px;padding:var(--sp-3) var(--sp-4);gap:var(--sp-3)}
.list .row .tt,.sw-row .tt{font-size:calc(16px * var(--ts,1));line-height:21px;font-weight:600}
.list .row .ss,.sw-row .ss{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub)}
.row:not(:last-child)::after,.imp-row:not(:last-child)::after,.sw-row:not(:last-child)::after,.ev:not(:last-child)::after{content:"";position:absolute;left:var(--sp-4);right:var(--sp-4);bottom:0;height:1px;background:var(--sep);opacity:.7}
.row.fine::after{display:none}
.row:not(.posta .row):has(.emo:not(:empty))::after,.row:has(.tile)::after,.imp-row::after{left:calc(var(--sp-4) + 40px + var(--sp-3))}
.row.rimbalzo{box-shadow:inset 3px 0 0 var(--danger-fg)}
.posta .row{padding:var(--sp-3) var(--sp-4);min-height:56px;gap:var(--sp-3)}
.posta .row .tt{font-size:calc(15px * var(--ts,1));line-height:20px}
.posta .row .ss{font-size:calc(13px * var(--ts,1));line-height:18px}
.posta .row .emo{width:24px;font-size:calc(16px * var(--ts,1))}
.posta .badge{font-size:calc(12px * var(--ts,1));padding:3px 10px}
.posta .eyebrow{font-size:calc(12px * var(--ts,1))}
.posta .kv,.kv{font-size:calc(13px * var(--ts,1));line-height:18px}
/* icone in tondo tenue (come nel menu) */
.tile,.imp-ico{flex:none;width:40px;height:40px;border-radius:50%;background:var(--tint-bg);color:var(--tint-fg)}
.imp-ico{display:flex;align-items:center;justify-content:center}
.tile svg,.imp-ico svg{width:20px;height:20px}
.page:not(.posta) .row .emo{width:40px;height:40px;border-radius:50%;background:var(--chip)}
.imp-row .nm{font-size:calc(16px * var(--ts,1));font-weight:600}
.imp-row .v{font-size:calc(14px * var(--ts,1))}
.imp-foot{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub);padding:0 var(--sp-2)}
.dot.s-leggere{background:var(--accent)}.dot.s-rosso,.dot.s-rimbalzo{background:var(--danger-fg)}
/* pulsanti: primario teal pieno, secondari a fondo chip, tutti a pillola */
.btn{min-height:48px;border-radius:var(--r-pill);padding:0 var(--sp-5);font-size:calc(15px * var(--ts,1));font-weight:650;background:var(--chip);color:var(--chip-fg);border:none}
.btn.primary{background:var(--accent);color:var(--on-accent)}
.btn.plain{background:var(--chip);color:var(--chip-fg);border:none}
.btn.danger{background:var(--danger-bg);color:var(--danger-fg)}
.row .btn,.drow .btn{min-height:44px;border-radius:var(--r-pill);font-size:calc(14px * var(--ts,1));padding:0 var(--sp-4)}
.btn-row,.row .btn-row{gap:var(--sp-2)}
.link{font-weight:600}
/* chip e filtri a pillola */
.seg,.pills,.posta .seg,.ag-tabs{display:flex;flex-wrap:wrap;gap:var(--sp-2);background:none;border-radius:0;padding:0;margin:0;box-shadow:none}
.posta .seg{flex-wrap:nowrap;overflow-x:auto}
.seg .pill,.pills .pill,.posta .pill,.ag-tabs button,.pill{min-height:44px;padding:0 var(--sp-4);border-radius:var(--r-pill);background:var(--chip);color:var(--chip-fg);border:none;box-shadow:none;font-size:calc(14px * var(--ts,1));font-weight:600}
.ag-tabs button{flex:1 1 auto;cursor:pointer;font-family:inherit}
.seg .pill[aria-pressed="true"],.pills .pill[aria-pressed="true"],.posta .pill[aria-pressed="true"],.pill[aria-pressed="true"],.ag-tabs button[aria-selected="true"]{background:var(--accent);color:var(--on-accent);box-shadow:none}
.posta .seg .pill{padding:0 var(--sp-4);font-size:calc(14px * var(--ts,1));flex:none}
.sugg .pill{min-height:40px}
.chip-b{min-height:44px;padding:0 var(--sp-4);border-radius:var(--r-pill);border:none;background:var(--chip);color:var(--chip-fg);font-weight:600}
.chip-b[aria-pressed="true"]{background:var(--accent);color:var(--on-accent)}
.badge{border-radius:var(--r-pill);padding:4px 10px;font-weight:650}
.chips{gap:var(--sp-2)}
.avviso{border-radius:var(--r-ctl);background:var(--danger-bg);padding:var(--sp-3) var(--sp-4);gap:var(--sp-3)}
.note{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub);padding:0 var(--sp-2)}
/* campi: fondo --field, niente bordo, raggio dei controlli */
input:not([type=checkbox]):not([type=radio]):not([type=range]),textarea,.field,.search,select{background-color:var(--field);color:var(--text);border:none;border-radius:var(--r-ctl);min-height:48px}
.search{padding:0 var(--sp-4)}
.field{padding:var(--sp-3) var(--sp-4)}
.pillfield .field,.composer .field{background:transparent;border:none}
:host .app select{border-radius:var(--r-ctl);-webkit-appearance:none;appearance:none;padding:0 38px 0 var(--sp-4);height:48px;background-image:linear-gradient(45deg,transparent 50%,var(--sub) 50%),linear-gradient(135deg,var(--sub) 50%,transparent 50%);background-position:calc(100% - 22px) 21px,calc(100% - 16px) 21px;background-size:6px 6px;background-repeat:no-repeat}
.sheet select{background-color:var(--field)}
.sheet input[type=date],.sheet input[type=time]{border-radius:var(--r-ctl)}
input[type=checkbox]{border-radius:7px}
.clearx{background:var(--chip)}
/* interruttori */
.sw{width:52px;height:32px;border-radius:var(--r-pill);background:var(--sw-off)}
.sw::after{top:2px;left:2px;width:28px;height:28px}
.sw[aria-checked="true"]{background:var(--accent)}
.sw[aria-checked="true"]::after{left:22px}
/* tabelle */
.tabella{border-radius:var(--r-card);padding:var(--sp-2) var(--sp-4)}
.trow{border-bottom:1px solid var(--sep);gap:var(--sp-2)}
.trow.th{border-bottom-color:transparent}
.trow.tot{border-top:1px solid var(--sep)}
.bar,.bar>i{border-radius:var(--r-pill)}
.bar{height:8px}
/* Agenda */
.day{gap:var(--sp-2)}
.ev{width:100%;background:transparent;border:none;color:inherit;font:inherit;text-align:left;padding:var(--sp-3) var(--sp-4);gap:var(--sp-3);min-height:56px;align-items:center}
.ev .h{width:64px;font-size:calc(13px * var(--ts,1));color:var(--accent);font-weight:650;padding-top:0}
.ev .tt{font-size:calc(16px * var(--ts,1));font-weight:600;line-height:21px}
.doc-riepilogo,.dec .q{border-radius:var(--r-ctl)}
.anteprime img,.doc-pag{border-radius:var(--r-ctl)}
.abar{border:none;border-radius:var(--r-pill);box-shadow:var(--sombra);background:var(--elev)}
.abar button{border-radius:var(--r-ctl)}
/* stati vuoti e caricamento: testo calmo */
.msg,.vuoto{font-size:calc(15px * var(--ts,1));line-height:22px;color:var(--sub);text-align:center;padding:var(--sp-6) var(--sp-4)}
/* fogli e conferme */
.sheet{border-radius:var(--r-sheet) var(--r-sheet) 0 0;padding:var(--sp-3) var(--sp-5) calc(var(--sp-5) + env(safe-area-inset-bottom,0px));gap:var(--sp-3);box-shadow:var(--sombra)}
@media (min-width:700px){.sheet{border-radius:var(--r-sheet)}}
.sheet>.grab{flex:none;width:40px;height:5px;border-radius:var(--r-pill);background:var(--sep);margin:0 auto var(--sp-2)}
.sheet h2{font-size:calc(20px * var(--ts,1));font-weight:700;text-align:left}
.sheet p{font-size:calc(15px * var(--ts,1));line-height:21px;color:var(--text)}
.sheet .kv{font-size:calc(13px * var(--ts,1));line-height:18px}
.sheet .btn-row{padding:var(--sp-2) 0 0}
.sheet .btn-row>.btn{flex:1 1 0}
.sheet .list{background:var(--bg)}
.sheet .list .row{background:transparent}
/* avvisi */
.toast{background:var(--elev);color:var(--text);border-radius:var(--r-pill);padding:var(--sp-3) var(--sp-5);box-shadow:var(--sombra);bottom:112px;line-height:20px;max-width:calc(100% - 2 * var(--sp-5))}
.toast-btn{color:var(--accent);min-height:44px;padding:0 var(--sp-2) 0 var(--sp-3)}
.spin i{border-color:var(--sep);border-top-color:var(--accent)}
/* i moduli facoltativi (layout, hig_*) ridefiniscono qualche forma con piu' specificita': qui si rimette il linguaggio dei token */
:host .sheet h2{text-align:left;font-size:calc(20px * var(--ts,1));font-weight:700}
:host .sheet{border-radius:var(--r-sheet) var(--r-sheet) 0 0;padding:var(--sp-3) var(--sp-5) calc(var(--sp-5) + env(safe-area-inset-bottom,0px))}
@media (min-width:700px){:host .sheet{border-radius:var(--r-sheet)}}
:host .sheet .btn-row .btn,:host .sheet>.btn-row>.btn:last-child{border-radius:var(--r-pill);min-height:48px}
:host .app .btn,:host .app .btn.plain{background:var(--chip);color:var(--accent);border-radius:var(--r-pill)}
:host .app .btn.primary{background:var(--accent);color:var(--on-accent)}
:host .app .btn.danger{background:var(--danger-bg);color:var(--danger-fg)}
:host .app .search{border-radius:var(--r-ctl)}
`;

/* ---- Pannello --------------------------------------------------------- */
const TIPI_RISPOSTA = { conferma: "Conferma", rifiuto: "Rifiuto", richiesta_informazioni: "Richiesta informazioni",
  ringraziamento: "Ringraziamento", sollecito: "Sollecito", risposta_informativa: "Risposta informativa" };
const ETICHETTE_REGISTRO = { pratica_riaperta: "Pratica riaperta", risposta_inviata: "Risposta inviata", mail_inviata: "Mail inviata", bozza_scartata: "Bozza scartata",
  pratica_chiusa: "Pratica chiusa", mail_spostata: "Mail spostata", mail_cestinata: "Mail nel cestino", mail_tenute: "Mail tenute", wallet_approvate: "Spese approvate",
  wallet_categorie: "Categorie Wallet", wallet_etichette: "Etichette Wallet", mail_annullata: "Spostamento annullato", mail_sparite: "Mail tolte dall'elenco", evento_auto: "Scadenza messa in calendario", pratica_creata: "Pratica aperta", wallet_regola: "Regola sui movimenti", wallet_regola_auto: "Regola applicata da sola", wallet_cambio_esterno: "Cambio fatto in Wallet", backup: "Copia di sicurezza", mega_invio: "Invio a MEGA", sparite_chiuse: "Pratiche chiuse (mail tolte da Outlook)", sparite_ignorate: "Sparite lasciate aperte", bolletta_archiviata: "Bolletta archiviata", stile_impara: "Stile imparato", stile_azzera: "Stile azzerato",
  memoria_eliminata: "Memoria eliminata", casa: "Casa" };

const EMOJI_BARRA = { chat: "\uD83D\uDCAC", cartella: "\uD83D\uDCC1", spunta: "\u2705", altro: "\u2795" };
const emojiVoce = (v) => {
  const n = String(v.nome || "").toLowerCase();
  const e = v.pericolo ? "\uD83D\uDDD1\uFE0F" : /calendario/.test(n) ? "\uD83D\uDCC5" : /apri in mail/.test(n) ? "\u2709\uFE0F" : /ignora/.test(n) ? "\uD83D\uDE48" : /non attinente|togli/.test(n) ? "\u2705" : "";
  return e ? e + " " : "";
};
class AssistentePanel extends HTMLElement {
  constructor() {
    super();
    this._hass = null;
    this._narrow = false;
    this._tab = "chat";   // prima schermata: la chat a tutto schermo
    this._filtro = "vedere";
    this._q = "";
    this._detailId = null;
    this._showSettings = false;
    this._showRegistro = false;
    this._menuUnico = true;   // la pressione lunga sulle righe apre solo il menu del pannello (non quello di hig_titoli)
    this._pending = new Map();
    this._subscribing = null;
    this._reqSeq = 0;
    this._chat = [];
    this._chats = { main: this._chat };   // messaggi di ogni chat (principale + laterali)
    this._tid = "main";
    this._pendT = {};                     // risposte in attesa, per chat: si puo' scrivere senza aspettare
    this._catena = {};                    // coda per chat: le risposte tornano nell'ordine in cui scrivi
    this._chatId = null;
    this._gen = 0; // evita aggiornamenti di schermate ormai chiuse
    this._built = false;
    this.attachShadow({ mode: "open" });
    // Home Assistant puo' assegnare hass/narrow/panel/route prima che l'elemento sia "promosso":
    // quei valori finirebbero come proprieta' normali e oscurerebbero i setter. Li rimettiamo sui setter.
    for (const k of ["panel", "route", "narrow", "hass"]) {
      if (Object.prototype.hasOwnProperty.call(this, k)) {
        const v = this[k];
        delete this[k];
        this[k] = v;
      }
    }
  }

  set hass(v) {
    const prima = this._hass;
    this._hass = v;
    if (!this._built) {
      this._built = true;
      this._build();
      this._go(this._tab);
    }
    void prima;
  }
  get hass() { return this._hass; }
  set narrow(v) { this._narrow = !!v; if (this._app) this._app.classList.toggle("narrow", this._narrow); }
  get narrow() { return this._narrow; }
  set panel(v) { this._panelCfg = v; }
  get panel() { return this._panelCfg; }

  /* Quanto il fondo del pannello sta sotto la parte di schermo davvero visibile (nell'app iOS puo' variare): la barra schede si alza di tanto. */
  _misuraBordo() {
    try {
      if (typeof window === "undefined") return;
      const vv = window.visualViewport;
      const r = this.getBoundingClientRect();
      let visibile = vv ? vv.offsetTop + vv.height : window.innerHeight;
      // contenitori di Home Assistant che tagliano il fondo: si prende il piu' alto
      let n = this;
      for (let i = 0; i < 30 && n; i++) {
        const p = n.parentNode || (n.getRootNode && n.getRootNode().host) || null;
        n = p && p.nodeType === 11 ? p.host : p;
        if (!n || n.nodeType !== 1) continue;
        const cs = window.getComputedStyle(n);
        const clip = (cs.overflowY && cs.overflowY !== "visible") || cs.contain === "paint" || cs.contain === "strict" || cs.contain === "content";
        const b = n.getBoundingClientRect();
        if (clip && b.height > 200 && b.bottom < visibile) visibile = b.bottom;
      }
      const gap = Math.max(0, Math.min(240, Math.round(r.bottom - visibile)));
      this.style.setProperty("--gap", gap + "px");
      // tastiera aperta sulla chat: la barra sparisce e la pagina segue l'altezza davvero visibile, cosi' il campo resta sopra la tastiera
      const kb = !!(vv && this._tab === "chat" && !this._largo && window.innerHeight - vv.height > 120);
      this.toggleAttribute("data-kb", kb);
      if (this._app && this._app.style) this._app.style.height = kb ? Math.round(vv.height) + "px" : "";
      if (kb && window.scrollTo) window.scrollTo(0, 0);
    } catch (e) { /* niente */ }
  }

  disconnectedCallback() {
    if (this._misura && typeof window !== "undefined") {
      window.removeEventListener("resize", this._misura);
      if (window.visualViewport) window.visualViewport.removeEventListener("resize", this._misura);
      this._misura = null;
    }
    if (this._unsub) { try { this._unsub(); } catch (e) { /* niente */ } this._unsub = null; }
    this._subscribing = null;
  }

  /* -- backend ---------------------------------------------------------- */
  _ensureSub() {
    if (this._subscribing) return this._subscribing;
    this._subscribing = Promise.resolve(
      this._hass.connection.subscribeEvents((ev) => this._onReply(ev), CONFIG.REPLY_EVENT)
    ).then((u) => { this._unsub = u; }, (e) => { this._subscribing = null; throw e; });
    return this._subscribing;
  }

  _onReply(ev) {
    const d = (ev && ev.data) || {};
    const p = this._pending.get(d.req_id);
    if (!p) return;
    this._pending.delete(d.req_id);
    clearTimeout(p.timer);
    if (d.ok === false || d.error) {
      const er = new Error(typeof d.error === "string" && d.error ? d.error : "Qualcosa non ha funzionato.");
      er.dati = d.data;      // il controllore di sicurezza puo' chiedere una conferma (lio_extra_controllore.js)
      p.reject(er);
    } else {
      p.resolve(d.data !== undefined ? d.data : d.result !== undefined ? d.result : {});
    }
  }

  _svuotaCopie() {
    // dopo una scrittura le copie salvate (Oggi, Posta, Soldi) non valgono piu': non si deve rivedere il vecchio
    try {
      for (let i = localStorage.length - 1; i >= 0; i--) {
        const k = localStorage.key(i);
        if (k && /^assistente_cache_(oggi|posta|wallet|r_)/.test(k)) localStorage.removeItem(k);
      }
    } catch (e) { /* ignora */ }
    if (this._copie) this._copie.svuota();
  }

  /* Copie locali delle letture di sola lettura (null se il modulo non e' ancora arrivato o manca lo storage). */
  _copieOra() {
    if (!this._copie && LET) { try { this._copie = LET.creaCopie({ storage: localStorage }); } catch (e) { /* ignora */ } }
    return this._copie || null;
  }

  /* Lettura con copia: onCopia(dati) mostra subito l'ultimo dato noto; il valore ritornato e' quello fresco.
     Solo per i comandi elencati in lio_extra_lettura.js; per tutto il resto e' identica a call(). */
  async _leggi(cmd, args, onCopia) {
    await LETTURA;
    const c = this._copieOra();
    if (!c) return this.call(cmd, args);
    return c.leggiConCopia((x, a) => this.call(x, a), cmd, args || {}, onCopia);
  }

  call(cmd, args, attesaMs) {
    if (args && args.conferma === true) this._svuotaCopie();
    return this._ensureSub().then(() => new Promise((resolve, reject) => {
      this._reqSeq += 1;
      const req_id = "p" + Date.now().toString(36) + this._reqSeq + Math.random().toString(36).slice(2, 6);
      const timer = setTimeout(() => {
        this._pending.delete(req_id);
        reject(new Error("L'assistente non risponde. Controlla che AppDaemon sia acceso e riprova."));
      }, attesaMs || CONFIG.TIMEOUT_MS);
      this._pending.set(req_id, { resolve, reject, timer });
      this._hass.callWS({ type: "fire_event", event_type: CONFIG.CMD_EVENT,
        event_data: { req_id, cmd, args: args || {} } }).catch((e) => {
        if (this._pending.has(req_id)) {
          this._pending.delete(req_id);
          clearTimeout(timer);
          reject(new Error("Non riesco a contattare Home Assistant."));
        }
        void e;
      });
    }));
  }

  /* -- struttura -------------------------------------------------------- */
  _build() {
    const root = this.shadowRoot;
    clear(root);
    if (!this._misura && typeof window !== "undefined" && window.addEventListener) {
      this._misura = () => this._misuraBordo();
      window.addEventListener("resize", this._misura);
      if (window.visualViewport) window.visualViewport.addEventListener("resize", this._misura);
      setTimeout(this._misura, 0);
      setTimeout(this._misura, 800);
      // schermo intero: la pagina ospite (Home Assistant) puo' non chiedere di usare anche le aree sotto la barra di stato e l'indicatore Home
      try {
        let mv = document.querySelector('meta[name="viewport"]');
        if (!mv) { mv = document.createElement("meta"); mv.setAttribute("name", "viewport"); mv.setAttribute("content", "width=device-width, initial-scale=1"); document.head.appendChild(mv); }
        const c = mv.getAttribute("content") || "";
        if (!/viewport-fit\s*=\s*cover/i.test(c)) mv.setAttribute("content", c + (c ? ", " : "") + "viewport-fit=cover");
      } catch (e) { /* niente */ }
      // app installata sulla Home: lo schermo e' tutto del pannello, la barra sta sopra l'indicatore Home
      try {
        const st = (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || window.navigator.standalone === true;
        this.toggleAttribute("data-pwa", !!st);
      } catch (e) { /* niente */ }
    }
    const style = document.createElement("style");
    style.textContent = CSS + CSS_IOS + CSS_STILE + (EXTRA ? EXTRA.CSS_INTEGRA : "");
    this._content = h("div", { class: "scroll", role: "main" });
    this._tabbar = h("nav", { class: "tabbar", "aria-label": "Schede" });
    this._overlay = h("div");
    this._app = h("div", { class: "app" + (this._narrow ? " narrow" : "") }, this._content, this._tabbar, this._overlay);
    root.appendChild(style);
    root.appendChild(this._app);
    this._initLargo();
    this._scalaTesto();
    this._drawTabs();
    this._barraScorrimento();
    this._doppioTocco();
    if (EXTRA) EXTRA.integra(this, W);
    import("./lio_extra_push.js" + SFX).then((m) => m.installaNavigazione && m.installaNavigazione(this, W)).catch(() => {});
  }

  /* Scorrendo verso il basso la barra "Chiedi a Lio" si ritira (piu' spazio al contenuto); torna scorrendo su o a fine pagina. */
  /* Doppio tocco rapido sul bordo alto del telefono: torna all'inizio della pagina (anche nei fogli e nel dettaglio). */
  _doppioTocco() {
    let t0 = 0;
    this.addEventListener("pointerup", (e) => {
      const t = e.target && e.target.closest ? e.target.closest("button,a,input,textarea,select") : null;
      if (e.clientY > 110 || t) { t0 = 0; return; }
      const ora = Date.now();
      if (ora - t0 < 400) {
        t0 = 0;
        const el = this.shadowRoot && this.shadowRoot.querySelector(".sheet .sec, .sheet .log");
        const sc = el || this._detPane || this._content;
        if (sc && sc.scrollTo) sc.scrollTo({ top: 0, behavior: "smooth" }); else if (sc) sc.scrollTop = 0;
      } else t0 = ora;
    });
  }

  /* Finestra "Mail da scartare": si vede cosa sono, si sceglie mail per mail (o tutto il blocco) se cestinare o tenere. */
  /* Archivia / «Non mi interessa»: da elenco (Seleziona), dal dettaglio e dalla finestra Da scartare. Sempre con conferma. */
  async _archivia(btn, keys, dopo) {
    const si = await this._conferma({ titolo: "Archiviare " + (keys.length === 1 ? "la mail?" : keys.length + " mail?"), conferma: "Archivia",
      testo: "Vanno nell'archivio di Outlook: non vengono cancellate. Le pratiche collegate si chiudono." });
    if (si) this._azione(btn, () => this.call("mail_archivia", { keys, conferma: true }), "Mail archiviate.", dopo);
  }

  async _nonInteressa(btn, keys, dopo) {
    const si = await this._conferma({ titolo: "Non ti interessano?", conferma: "Non mi interessa",
      testo: "Da ora le mail di questi mittenti vanno tra quelle da scartare. Non tocco Outlook e puoi cambiare idea dall'elenco dei mittenti scartati." });
    if (si) this._azione(btn, () => this.call("mail_non_interessa", { keys, conferma: true }), "Fatto: andranno tra quelle da scartare.", dopo);
  }

  /* Centro di Lio: proposte, controlli, autonomia, IA, fornitori. Se il modulo non c'e' lo dice e basta. */
  _apriCentro(sez) {
    caricaCentro(this).then((C) => {
      if (!C) { this._toast("Questa parte non è ancora disponibile sul tuo Lio."); return; }
      C.apriCentro(this, h, sez);
    });
  }

  _apriMittentiScartati(dopo) {
    this._foglio("Mittenti che non ti interessano", (cp) => {
      const box = h("div", { class: "sec" });
      cp.appendChild(box);
      const mostra = (d) => {
        clear(box);
        const l = (d && d.mittenti) || [];
        if (!l.length) { box.appendChild(this._msg("Nessun mittente scartato.")); return; }
        box.appendChild(h("div", { class: "list" }, l.map((a) => {
          const b = h("button", { class: "btn" }, "Riprendi");
          b.addEventListener("click", () => this._azione(b, () => this.call("mittente_riprendi", { addr: a, conferma: true }), "Di nuovo tra le tue mail.", () => { carica(); if (dopo) dopo(); }));
          return h("div", { class: "row" }, h("div", { class: "m" }, h("span", { class: "tt", text: a })), b);
        })));
      };
      const carica = () => this._leggi("mittenti_rifiutati", {}, mostra).then(mostra, () => { clear(box); box.appendChild(this._msg("Non riesco a leggere l'elenco adesso.")); });
      carica();
    });
  }

  /* Accantonamenti: una % dello stipendio del mese messa da parte in un salvadanaio di Wallet. */
  _apriAccantonamenti() {
    this._foglio("Accantonamenti", (cp, chiudi) => {
      const box = h("div", { class: "sec" });
      cp.appendChild(box);
      const carica = () => this._leggi("accantonamenti", {}, (d) => disegna(d || {})).then((d) => disegna(d || {}), () => { clear(box); box.appendChild(this._msg("Non riesco a leggere gli accantonamenti adesso.")); });
      const pc = (n) => String(n).replace(".", ",") + "%";
      const modifica = (v, d) => {
        const nome = h("input", { class: "search", type: "text", maxlength: "40", placeholder: "Nome (es. Vacanze)", "aria-label": "Nome", value: v.nome || "" });
        const perc = h("input", { class: "search", type: "text", inputmode: "decimal", placeholder: "Percentuale dello stipendio (es. 10)", "aria-label": "Percentuale", value: v.perc ? String(v.perc).replace(".", ",") : "" });
        const conto = h("select", { class: "search", "aria-label": "Salvadanaio di Wallet" }, h("option", { value: "" }, "Salvadanaio: scegli"),
          (d.salvadanai || []).map((c) => h("option", { value: c.id, selected: c.id === v.conto }, c.nome)));
        const prima = h("div", { class: "sec" });
        this._foglio(v.id ? "Modifica accantonamento" : "Nuovo accantonamento", (c2, chiudi2) => {
          c2.appendChild(nome); c2.appendChild(perc); c2.appendChild(conto);
          const salva = h("button", { class: "btn" }, "Salva");
          c2.appendChild(h("div", { class: "btn-row" }, salva, v.id ? h("button", { class: "btn danger", onclick: async () => { const si = await this._conferma({ titolo: "Eliminare l'accantonamento?", pericolo: true, conferma: "Elimina", testo: "Smetto di mettere da parte questa percentuale. I soldi già nel salvadanaio restano dove sono.", dettagli: [v.nome || ""] }); if (si) this._azione(document.createElement("button"), () => this.call("accantonamento_elimina", { id: v.id, conferma: true }), "Accantonamento tolto.", () => { this._apriAccantonamenti(); }); } }, "Elimina") : null));
          salva.addEventListener("click", () => this._azione(salva, () => this.call("accantonamento_salva", { conferma: true, id: v.id || "", nome: nome.value, perc: String(perc.value).replace(",", "."), conto: conto.value, conto_nome: conto.selectedOptions && conto.selectedOptions[0] ? conto.selectedOptions[0].textContent : "" }), "Salvato.", () => { this._apriAccantonamenti(); }));
        });
      };
      const disegna = (d) => {
        clear(box);
        const voci = d.voci || [];
        box.appendChild(h("p", { class: "sub", text: d.stipendio ? "Stipendio di " + d.mese + ": " + euro(d.stipendio) + (d.stipendio_data ? " (arrivato il " + dataBreve(d.stipendio_data) + ")" : "") : "Lo stipendio di questo mese non è ancora arrivato: gli importi appaiono appena lo vedo in Wallet." }));
        if (!voci.length) box.appendChild(this._msg("Nessun accantonamento. Aggiungine uno: scegli un nome, la % e il salvadanaio."));
        const scelti = new Set(voci.filter((x) => !x.fatto && x.importo).map((x) => x.id));
        const reg = h("button", { class: "btn" });
        const agg = () => { reg.textContent = "Registra in Wallet" + (scelti.size ? " · " + scelti.size : ""); reg.disabled = !scelti.size || !d.stipendio; };
        box.appendChild(h("div", { class: "list" }, voci.map((x) => {
          const pronto = !x.fatto && x.importo;
          const cb = h("input", { type: "checkbox", role: "checkbox", "aria-label": "Registra " + x.nome, checked: !!pronto, disabled: !pronto, style: "min-width:24px;max-width:24px;width:24px;height:24px;margin-right:8px",
            onchange: () => { if (cb.checked) scelti.add(x.id); else scelti.delete(x.id); agg(); } });
          return h("div", { class: "row" }, cb, h("button", { class: "m", style: "background:none;border:none;text-align:left;padding:0;color:inherit", onclick: () => modifica(x, d) },
            h("span", { class: "tt", text: x.nome + " · " + pc(x.perc) }),
            h("span", { class: "ss", text: (x.fatto ? "Registrato: " + euro(x.fatto_importo) : (x.importo ? euro(x.importo) : "—")) + (x.conto_nome ? " \u2192 " + x.conto_nome : " \u00B7 scegli il salvadanaio") })));
        })));
        if (voci.length) box.appendChild(h("p", { class: "sub", text: "In totale " + pc(d.totale_perc) + (d.totale_importo ? " = " + euro(d.totale_importo) : "") + " dello stipendio." }));
        agg();
        const nuovo = h("button", { class: "btn plain", onclick: () => modifica({}, d) }, "Nuovo accantonamento");
        const righe = [nuovo];
        if (voci.length) righe.unshift(reg);
        box.appendChild(h("div", { class: "btn-row" }, righe));
        reg.addEventListener("click", async () => {
          const ids = [...scelti]; if (!ids.length) return;
          const mancano = voci.filter((x) => ids.includes(x.id) && !x.conto);
          if (mancano.length) { this._toast("Scegli il salvadanaio per " + mancano[0].nome + "."); return; }
          const tot = voci.filter((x) => ids.includes(x.id)).reduce((a, x) => a + (x.importo || 0), 0);
          const si = await this._conferma({ titolo: "Registrare gli accantonamenti?", conferma: "Registra in Wallet",
            testo: "Lio scrive in Wallet un movimento positivo sul salvadanaio per ciascuno, in tutto " + euro(tot) + ". Non sposta soldi veri in banca.",
            dettagli: voci.filter((x) => ids.includes(x.id)).map((x) => x.nome + ": " + euro(x.importo)) });
          if (!si) return;
          this._azione(reg, () => this.call("accantonamenti_registra", { conferma: true, ids }), "Accantonamenti registrati in Wallet.", () => carica());
        });
      };
      carica();
    });
  }

  _apriScarti(lista, dopoCambio) {
    const carica = lista ? Promise.resolve(lista) : this.call("mail", { filtro: "scartare", limit: 100 }).then((r) => ((r && r.mail) || []).filter((x) => !x.pratica_id));
    const rinfresca = () => { if (dopoCambio) dopoCambio(); else this._go(this._tab); };
    carica.then((tutte) => {
      let el = tutte.slice();
      if (!el.length) { this._foglio("Mail da scartare", (cp) => { cp.appendChild(this._msg("Niente da scartare. Bene così.")); }); return; }
      const sel = new Set(el.map((x) => x.key));
      let corpoFoglio = null, scorso = 0;
      /* Dopo ogni scelta la finestra resta aperta con le mail rimaste, nello stesso punto. */
      const mostra = () => { this._foglio("Mail da scartare", (cp) => {
        corpoFoglio = cp;
        if (!el.length) { cp.appendChild(this._msg("Hai finito: non c'è altro da scartare.")); return; }
        const righe = new Map();
        cp.appendChild(h("p", { class: "sub", text: el.length + " mail tra pubblicità e notifiche automatiche. Tocca una mail per leggerla; spunta quelle su cui vuoi agire." }));
        cp.appendChild(h("button", { class: "btn plain", onclick: () => this._apriMittentiScartati(rinfresca) }, "Mittenti che non ti interessano"));
        const barra = h("div", { class: "btn-row" });
        const tutteNessuna = h("button", { class: "btn plain" });
        const cestina = h("button", { class: "btn danger" });
        const tieni = h("button", { class: "btn plain", "aria-label": "Tieni le mail scelte: non sono pubblicità" });
        const aggiorna = () => {
          const n = sel.size;
          tutteNessuna.textContent = n === el.length ? "Nessuna" : "Tutte";
          cestina.textContent = "Cestina " + n; cestina.disabled = n === 0;
          tieni.textContent = "Tieni " + n; tieni.disabled = n === 0;
          for (const [k, r] of righe) { const c = r.querySelector("input"); if (c) c.checked = sel.has(k); }
        };
        tutteNessuna.addEventListener("click", () => { if (sel.size === el.length) sel.clear(); else el.forEach((x) => sel.add(x.key)); aggiorna(); });
        const agisci = async (btn, keys, tipo) => {
          const mail = el.filter((x) => keys.includes(x.key));
          if (!mail.length) return;
          scorso = (corpoFoglio && corpoFoglio.scrollTop) || 0;
          const fatte = () => {
            el = el.filter((x) => !keys.includes(x.key)); keys.forEach((k) => sel.delete(k));
            rinfresca(); mostra();
          };
          if (tipo === "cestina") {
            const si = await this._conferma({ titolo: "Cestinare " + mail.length + (mail.length === 1 ? " mail?" : " mail?"), pericolo: true, conferma: "Sposta nel cestino",
              testo: "Vanno in «Posta eliminata» di Outlook. Non vengono cancellate per sempre: le puoi recuperare da Outlook.",
              dettagli: mail.slice(0, 8).map((x) => x.titolo).concat(mail.length > 8 ? ["… e altre " + (mail.length - 8)] : []) });
            mostra();   // la domanda di conferma aveva preso il posto della finestra
            if (!si) return;
            this._azione(btn, () => this.call("mail_cestina", { keys, conferma: true }), "Mail nel cestino.", fatte);
          } else {
            this._azione(btn, () => this.call("mail_tieni", { keys, conferma: true }), "Tenute: non sono pubblicità.", fatte);
          }
        };
        cestina.addEventListener("click", () => agisci(cestina, Array.from(sel), "cestina"));
        tieni.addEventListener("click", () => agisci(tieni, Array.from(sel), "tieni"));
        barra.appendChild(tutteNessuna); barra.appendChild(tieni); barra.appendChild(cestina);
        cp.appendChild(barra);
        const lst = h("div", { class: "list" });
        for (const x of el) {
          const cb = h("input", { type: "checkbox", role: "checkbox", "aria-label": "Scegli: " + x.titolo, checked: sel.has(x.key) });
          cb.addEventListener("change", () => { if (cb.checked) sel.add(x.key); else sel.delete(x.key); aggiorna(); });
          const corpo = h("div", { class: "scarto-corpo", hidden: true });
          const testo = h("button", { class: "m", "aria-expanded": "false", style: "text-align:left;background:none;border:none;flex:1;min-width:0;padding:0" },
            h("span", { class: "tt", text: x.titolo }),
            h("span", { class: "ss", text: [x.mittente, x.etichetta, x.ricevuta ? dataBreve(x.ricevuta) : null].filter(Boolean).join(" · ") }));
          let caricato = false;
          testo.addEventListener("click", () => {
            corpo.hidden = !corpo.hidden; testo.setAttribute("aria-expanded", corpo.hidden ? "false" : "true");
            if (corpo.hidden || caricato) return;
            caricato = true; corpo.textContent = "Carico…";
            this.call("mail_dettaglio", { key: x.key }).then((d) => {
              corpo.textContent = "";
              corpo.appendChild(h("p", { class: "kv", text: "Da: " + (d.da || x.mittente) + (d.da_addr ? " <" + d.da_addr + ">" : "") }));
              corpo.appendChild(h("p", { class: "body", text: String(d.corpo || "").slice(0, 700) + (String(d.corpo || "").length > 700 ? "…" : "") }));
              const t = h("button", { class: "btn plain", onclick: () => agisci(t, [x.key], "tieni") }, "Tieni questa");
              const c = h("button", { class: "btn danger", onclick: () => agisci(c, [x.key], "cestina") }, "Cestina questa");
              corpo.appendChild(h("div", { class: "btn-row" }, t, c));
            }, () => { corpo.textContent = "Non riesco a leggerla adesso. Aprila in Outlook."; });
          });
          const riga = h("div", { class: "row scarto", style: "flex-wrap:wrap;align-items:flex-start;gap:12px" }, cb, testo, corpo);
          corpo.style.cssText = "flex-basis:100%;padding-left:36px";
          righe.set(x.key, riga);
          lst.appendChild(riga);
        }
        cp.appendChild(lst);
        aggiorna();
        cp.scrollTop = scorso;
      }); };
      mostra();
    }, () => this._toast && this._toast("Non riesco a caricare le mail."));
  }

  _barraScorrimento() {
    let ultimo = 0, blocco = 0;
    this._content.addEventListener("scroll", () => {
      const c = this._content, t = c.scrollTop, ora = Date.now();
      if (ora < blocco) { ultimo = t; return; }
      const fine = c.scrollHeight - c.clientHeight - t < 24;
      let scorre = (this._app.className || "").indexOf("scorre") >= 0;
      if (!scorre && t > 90 && t - ultimo > 10 && !fine) scorre = true;
      else if (scorre && (ultimo - t > 10 || fine || t < 40)) scorre = false;
      else { ultimo = t; return; }
      this._app.className = "app" + (this._narrow ? " narrow" : "") + (scorre ? " scorre" : "");
      blocco = ora + 300;
      ultimo = t;
    }, { passive: true });
  }

  /* Microfono: il flusso gia' autorizzato si riusa finche' l'app e' in uso, cosi' iPhone non richiede il permesso a ogni
     registrazione. Si spegne da solo dopo 3 minuti di inattivita' o quando l'app va in secondo piano. */
  _micOttieni(md) {
    const vivo = this._micStream && this._micStream.getTracks && this._micStream.getTracks().some((t) => t.readyState === "live");
    clearTimeout(this._micTimer);
    if (vivo) { this._micStream.getTracks().forEach((t) => { t.enabled = true; }); return Promise.resolve(this._micStream); }
    if (!this._micVis) {
      this._micVis = true;
      document.addEventListener("visibilitychange", () => { if (document.hidden) this._micChiudi(); });
    }
    return md.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }).then((st) => {
      this._micStream = st;
      try { localStorage.setItem("lio_mic_ok", "1"); } catch (e) { /* ok */ }
      return st;
    });
  }

  _micRilascia(stream) {
    if (stream !== this._micStream) { try { stream.getTracks().forEach((t) => t.stop()); } catch (e) { /* ok */ } return; }
    try { stream.getTracks().forEach((t) => { t.enabled = false; }); } catch (e) { /* ok */ }
    clearTimeout(this._micTimer);
    this._micTimer = setTimeout(() => this._micChiudi(), 180000);
  }

  _micChiudi() {
    clearTimeout(this._micTimer);
    try { if (this._micStream) this._micStream.getTracks().forEach((t) => t.stop()); } catch (e) { /* ok */ }
    this._micStream = null;
  }

  /* Segue la dimensione del testo scelta su iPhone (Impostazioni > Schermo e luminosita' > Dimensione testo). */
  _scalaTesto() {
    try { if (W.localStorage.getItem("lio_dim_testo") && W.localStorage.getItem("lio_dim_testo") !== "auto") return; } catch (e) { /* auto */ }
    try {
      if (!this.style || !this.style.setProperty) return;
      const sonda = document.createElement("span");
      sonda.style.cssText = "position:absolute;visibility:hidden;font:-apple-system-body";
      sonda.textContent = "A";
      this.shadowRoot.appendChild(sonda);
      const px = parseFloat(getComputedStyle(sonda).fontSize);
      sonda.remove();
      const ts = px > 8 && px < 60 ? Math.max(0.8, Math.min(1.6, px / 17)) : 1;
      this.style.setProperty("--ts", String(Math.round(ts * 100) / 100));
    } catch (e) { /* resta la scala 1 */ }
    if (!this._tsOn) {
      this._tsOn = true;
      document.addEventListener("visibilitychange", () => { if (!document.hidden) this._scalaTesto(); });
    }
  }

  /* Layout largo (>=900px): lista a sinistra e dettaglio a destra per la Posta. Sotto resta tutto come prima. */
  _initLargo() {
    const mq = typeof globalThis.matchMedia === "function" ? globalThis.matchMedia("(min-width:900px)") : null;
    this._largo = !!(mq && mq.matches);
    if (mq && mq.addEventListener) mq.addEventListener("change", (e) => {
      if (this._largo === !!e.matches) return;
      this._largo = !!e.matches;
      if (this._built) this._go(this._tab);
    });
    this._app.addEventListener("keydown", (ev) => this._tastoLargo(ev));
  }
  _splitAttivo() { return !!(this._largo && !this._showSettings && this._detailId !== "bollette" && this._detPane); }
  _tastoLargo(ev) {
    // Esc chiude il foglio aperto (come un tocco fuori dal foglio), solo sul desktop
    if (this._largo && ev.key === "Escape" && this._overlay.firstChild) {
      ev.preventDefault && ev.preventDefault();
      try { this._overlay.firstChild.click(); } catch (e) { /* ok */ }
      return;
    }
    if (!this._splitAttivo() || this._overlay.firstChild) return;
    const t = ev.target, tag = t && t.tag ? t.tag : (t && t.tagName ? String(t.tagName).toLowerCase() : "");
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault && ev.preventDefault(); this._selDelta(ev.key === "ArrowDown" ? 1 : -1); }
    else if (ev.key === "Escape" && this._detailId !== null) { ev.preventDefault && ev.preventDefault(); this._selLargo(null); }
  }
  /* Ordine delle voci selezionabili: l'elenco della Posta, oppure le righe con data-id viste nella colonna sinistra. */
  _ordineSplit() {
    if (this._tab === "posta" && (this._ordineLista || []).length) return this._ordineLista.map(String);
    const out = [];
    for (const r of all_(this._lstPane, (n) => n.getAttribute && n.getAttribute("data-id") !== null)) {
      const v = r.getAttribute("data-id");
      if (out.indexOf(v) < 0) out.push(v);
    }
    return out;
  }
  _selDelta(d) {
    const l = this._ordineSplit();
    if (!l.length) return;
    const i = l.map(String).indexOf(String(this._detailId));
    const j = i < 0 ? (d > 0 ? 0 : l.length - 1) : Math.max(0, Math.min(l.length - 1, i + d));
    this._selLargo(l[j]);
  }
  /* Seleziona (o con null chiude) il dettaglio nel riquadro destro, senza ridisegnare la lista. */
  _selLargo(id, lista) {
    if (!this._detPane) return;
    this._detailId = id;
    if (id !== null) this._nav = Array.isArray(lista) && lista.length ? lista.map(String) : this._ordineSplit();
    this._segnaSel();
    clear(this._detPane);
    this._detPane.scrollTop = 0;
    if (id === null) { this._detPane.appendChild(h("div", { class: "vuoto", text: this._tab === "posta" ? "Scegli una mail o una pratica dall'elenco." : "Scegli una pratica dall'elenco." })); return; }
    if (typeof id === "string" && id.startsWith("m:")) this._viewMail(id.slice(2), this._detPane);
    else this._viewDettaglio(id, this._detPane);
  }
  _segnaSel() {
    const sid = this._detailId === null ? null : String(this._detailId);
    for (const r of all_(this._lstPane, (n) => n.getAttribute && n.getAttribute("data-id") !== null)) {
      const on = sid !== null && r.getAttribute("data-id") === sid;
      r.classList.toggle("sel", on);
      r.setAttribute("aria-current", on ? "true" : "false");
      if (on && r.scrollIntoView) r.scrollIntoView({ block: "nearest" });
    }
  }
  /* Desktop: colonna sinistra = la scheda (Oggi, Posta o Soldi), colonna destra = il dettaglio della voce scelta. */
  _viewSplit(tab) {
    this._lstPane = h("div", { class: "lp" });
    this._detPane = h("div", { class: "dp", role: "region", "aria-label": "Dettaglio" });
    this._content.appendChild(h("div", { class: "split" }, this._lstPane, this._detPane));
    if (tab === "wallet") this._viewWallet(this._lstPane);
    else this._viewPosta(this._lstPane);
    this._selLargo(this._detailId);
  }
  _viewPostaLargo() { this._viewSplit("posta"); }

  /* Voci della barra in basso: [id, nome, icona]. La persona con codice (partner) ha le sue; altrimenti seguono l'ordine scelto in "Menu e sezioni" (max 5). */
  _voceBarra() {
    if (this._vociTab) return this._vociTab.map((v) => [v[0], v[1], v[2] || v[0]]);
    try { if (MUSE && MUSE.vociBarra && MUSE.leggiMenu) return MUSE.vociBarra(MUSE.leggiMenu()); } catch (e) { /* barra di base */ }
    return BARRA_BASE;
  }
  _idBarra() { return this._voceBarra().map((v) => v[0]).filter((id) => id !== "impostazioni"); }
  _drawTabs() {
    clear(this._tabbar);
    const voci = this._voceBarra();
    this._tabbar.style.gridTemplateColumns = "repeat(" + voci.length + ",minmax(0,1fr))";
    for (const [id, nome, ico] of voci) {
      if (id === "impostazioni") {
        this._tabbar.appendChild(h("button", { class: "tab", "aria-label": nome, "aria-current": this._showSettings ? "page" : null,
          onclick: () => { this._showRegistro = false; this._detailId = null; this._showSettings = true; this._impSez = null; this._go(this._tab); } }, icon("impostazioni"), nome));
        continue;
      }
      const attivo = !this._showSettings && !this._detailId && this._tab === id;
      const n = id === "chat" && !this._soloTab ? Number(this._nProposte || 0) : 0;   // proposte di Lio ancora da guardare
      const aria = n ? nome + ", " + n + (n === 1 ? " proposta aperta" : " proposte aperte") : nome;
      let ic = null;
      try { ic = MUSE && MUSE.svg && (ICONS[ico] ? null : MUSE.svg(ico, 24)); } catch (e) { ic = null; }
      this._tabbar.appendChild(h("button", {
        class: "tab", "data-tab": id, "aria-label": aria, "aria-current": attivo ? "page" : null,
        onclick: () => { this._showSettings = false; this._detailId = null; if (id === "posta") this._postaElenco = false; this._go(id); },
      }, ic || icon(ICONS[ico] ? ico : id), nome, n ? h("span", { class: "tab-badge", "aria-hidden": "true", text: n > 9 ? "9+" : String(n) }) : null));
    }
  }

  /* Chiude le schermate "vive" (chat, libreria) prima di disegnare altro: niente ascolto o aggiornamenti dietro le quinte. */
  _smontaPagina() {
    const c = this._chiudiChat; this._chiudiChat = null;
    if (c) { try { c(); } catch (e) { /* gia' chiusa */ } }
    const f = this._agFermaPag; this._agFermaPag = null;
    if (f) { try { f(); } catch (e) { /* gia' ferma */ } }
    if (this._content && this._content.classList) this._content.classList.toggle("chatmode", false);
    try { this.toggleAttribute("data-kb", false); if (this._app && this._app.style) this._app.style.height = ""; } catch (e) { /* ok */ }
  }

  _go(tab) {
    if (tab === "oggi") tab = "chat";   // la vecchia schermata "Oggi" non c'e' piu': e' nella Chat (stato, Adesso, proposte) e nel Feed ("Da fare adesso")
    if (this._soloTab) tab = this._soloTab;
    this._smontaPagina();   // persona con codice: una sola schermata (Casa)
    const morbido = !!(this._morbido && tab === this._tab);
    const scroll0 = morbido ? this._content.scrollTop : 0;
    this._tab = tab;
    this._gen += 1;
    this._drawTabs();
    clear(this._content);
    this._content.scrollTop = scroll0;
    if (morbido && scroll0) for (const ms of [60, 200, 500, 1000]) setTimeout(() => { if (this._content && this._tab === tab) this._content.scrollTop = scroll0; }, ms);
    if (this._showSettings && this._showRegistro) return this._viewRegistro();
    if (this._showSettings) return this._viewImpostazioni();
    this._detPane = null;
    if (this._largo && (tab === "posta" || tab === "wallet") && this._detailId !== "bollette") return this._viewSplit(tab);
    if (this._detailId === "bollette") return this._viewBollette();
    if (this._detailId !== null) this._installaSwipe();
    if (typeof this._detailId === "string" && this._detailId.startsWith("m:")) return this._viewMail(this._detailId.slice(2));
    if (this._detailId !== null) return this._viewDettaglio(this._detailId);
    if (tab === "chat") { const o = this._chatOpz; this._chatOpz = null; this._chatCostruisci(o, true); }
    else if (tab === "feed") this._viewFeed();
    else if (tab === "idee") this._viewIdee();
    else if (tab === "obiettivi") this._viewObiettivi();
    else if (tab === "libreria") this._viewLibreria();
    else if (tab === "posta") this._viewPosta();
    else if (tab === "agenda") this._viewAgenda();
    else if (tab === "casa") this._viewCasa();
    else if (tab === "wallet") this._viewWallet();
    else this._chatCostruisci(null, true);
  }

  /* Feed: la posta in forma di flusso (stessa schermata di prima, ora una voce della barra). */
  _montaFeed(fb) {
    if (!(EXTRA && EXTRA.caricaFeed)) { fb.appendChild(this._msg("Il feed non è disponibile.", true)); return; }
    EXTRA.caricaFeed().then((M) => {
      if (!M) { fb.appendChild(this._msg("Il feed non è disponibile.", true)); return; }
      if (!this._cssFeed) { this._cssFeed = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
      const agente = EXTRA.caricaAgente ? EXTRA.caricaAgente() : Promise.resolve(null);
      agente.then((A) => { if (A && A.CSS && !this._cssAgente) { this._cssAgente = true; const st = document.createElement("style"); st.textContent = A.CSS; this.shadowRoot.appendChild(st); } }, () => {}).then(() => M.monta(this, h, fb));
    }, () => fb.appendChild(this._msg("Il feed non è disponibile.", true)));
  }
  /* Pagina di una voce della barra: titolo con le azioni di sempre e un corpo che riempie il modulo. */
  _paginaVoce(classe, titolo) {
    const box = h("div", { class: "page " + classe });
    this._content.appendChild(box);
    box.appendChild(this._head(null, titolo, true));
    const corpo = h("div", { class: "sec" });
    box.appendChild(corpo);
    return corpo;
  }
  _viewFeed() {
    const corpo = this._paginaVoce("pag-feed", "Feed");
    if (!this._soloTab) { const daFare = h("div", { class: "dec" }); corpo.appendChild(daFare); this._daFareAdesso(daFare); }   // «Da fare adesso»: era la schermata Oggi
    const flusso = h("div", {});
    corpo.appendChild(flusso);
    this._montaFeed(flusso);
  }
  _viewIdee() {
    const corpo = this._paginaVoce("pag-idee", "Idee");
    if (!(EXTRA && EXTRA.caricaIdee)) { corpo.appendChild(this._msg("Le idee non sono disponibili.", true)); return; }
    const box = h("section", { class: "id-box", "aria-label": "Idee" });
    corpo.appendChild(box);
    EXTRA.caricaIdee().then((M) => {
      if (!M) { corpo.appendChild(this._msg("Le idee non sono disponibili.", true)); return; }
      if (M.CSS && !this._cssIdee) { this._cssIdee = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
      M.monta(this, h, box);
      corpo.appendChild(h("div", { class: "note", text: "Le idee nascono da posta, scadenze e casa." }));
    }, () => corpo.appendChild(this._msg("Le idee non sono disponibili.", true)));
  }
  _viewObiettivi() {
    const corpo = this._paginaVoce("pag-obiettivi", "Obiettivi");
    if (!(EXTRA && EXTRA.caricaObiettivi)) { corpo.appendChild(this._msg("Gli obiettivi non sono disponibili.", true)); return; }
    EXTRA.caricaObiettivi().then((M) => {
      if (!M) { corpo.appendChild(this._msg("Gli obiettivi non sono disponibili.", true)); return; }
      if (M.CSS && !this._cssObiettivi) { this._cssObiettivi = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
      M.monta(this, h, corpo, { apri: null, dire: (m) => this._toast(m) });
    }, () => corpo.appendChild(this._msg("Gli obiettivi non sono disponibili.", true)));
  }
  _viewLibreria() {
    const corpo = this._paginaVoce("pag-libreria", "Libreria");
    if (!(EXTRA && EXTRA.caricaAgente)) { corpo.appendChild(this._msg("La libreria non è disponibile.", true)); return; }
    const gen = this._gen;
    EXTRA.caricaAgente().then((M) => {
      if (!M || typeof M.montaAssistente !== "function") { corpo.appendChild(this._msg("La libreria non è disponibile.", true)); return; }
      if (M.CSS && !this._cssAgente) { this._cssAgente = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
      const r = M.montaAssistente(this, h, corpo);
      if (gen !== this._gen) { try { if (r && r.ferma) r.ferma(); } catch (e) { /* ok */ } return; }
      this._agFermaPag = r && r.ferma;
    }, () => corpo.appendChild(this._msg("La libreria non è disponibile.", true)));
  }

  _apriDettaglio(id, lista) {
    // Desktop con due colonne: il dettaglio si apre a destra, l'elenco resta dov'e'
    if (this._detPane && this._largo && id !== "bollette" && !this._showSettings) { this._selLargo(id, lista); return; }
    const sid = String(id);
    if (Array.isArray(lista) && lista.map(String).indexOf(sid) >= 0) this._nav = lista.map(String);
    else if (!this._nav || this._nav.indexOf(sid) < 0) this._nav = [sid];
    this._detailId = id; this._showSettings = false; this._go(this._tab);
  }
  _chiudiDettaglio() { if (this._detPane && this._largo) { this._selLargo(null); return; } this._detailId = null; this._go(this._tab); }
  _tornaHome() { this._detailId = null; this._go("chat"); }
  /* Mail precedente / successiva dell'elenco da cui hai aperto (d = -1 o +1). */
  _vaiNav(d) {
    const l = this._nav || [];
    const j = l.indexOf(String(this._detailId)) + d;
    if (j < 0 || j >= l.length || !l.length) return false;
    this._detailId = l[j];
    this._go(this._tab);
    return true;
  }
  _navAttiva() { const l = this._nav || []; return l.length >= 2 && l.indexOf(String(this._detailId)) >= 0; }
  _barraNav() {
    const l = this._nav || [];
    const i = l.indexOf(String(this._detailId));
    if (l.length < 2 || i < 0) return null;
    return h("div", { class: "navbar", role: "group", "aria-label": "Naviga tra le mail" },
      h("button", { class: "back", "aria-label": "Torna all'elenco", onclick: () => this._chiudiDettaglio() }, icon("indietro", 22), "Indietro"),
      h("button", { class: "icon-btn", "aria-label": "Mail precedente", disabled: i === 0, onclick: () => this._vaiNav(-1) }, "\u2039"),
      h("span", { class: "kv", "aria-live": "polite", text: (i + 1) + " di " + l.length }),
      h("button", { class: "icon-btn", "aria-label": "Mail successiva", disabled: i === l.length - 1, onclick: () => this._vaiNav(1) }, "\u203A"));
  }
  _installaSwipe() {
    if (this._swipeOk) return;
    this._swipeOk = true;
    let p = null;
    this._content.addEventListener("touchstart", (e) => {
      const t = e.touches[0];
      p = (e.touches.length === 1 && this._detailId && this._detailId !== "bollette") ? { x: t.clientX, y: t.clientY, t: Date.now(), el: e.target } : null;
    }, { passive: true });
    this._content.addEventListener("touchend", (e) => {
      if (!p || !this._detailId || this._overlay.firstChild) { p = null; return; }
      const t = e.changedTouches[0];
      const dx = t.clientX - p.x, dy = t.clientY - p.y, dt = Date.now() - p.t;
      const el = p.el; p = null;
      if (Math.abs(dx) < 70 || Math.abs(dx) < Math.abs(dy) * 2 || dt > 800) return;
      if (el && el.closest && el.closest("input,textarea,select,pre,.noswipe")) return;
      this._vaiNav(dx < 0 ? 1 : -1);
    }, { passive: true });
  }
  _impApri(sez) { this._showSettings = true; this._showRegistro = false; this._impSez = sez || null; this._detailId = null; this._go(this._tab); }
  _apriImpostazioni() { this._showSettings = true; this._showRegistro = false; this._impSez = null; this._detailId = null; this._go(this._tab); }

  /* -- pezzi comuni ----------------------------------------------------- */
  _head(eyebrow, titolo, conImpostazioni, extra) {
    const imp = conImpostazioni ? h("button", { class: "icon-btn", "aria-label": "Impostazioni", onclick: () => this._apriImpostazioni() }, icon("impostazioni", 22)) : null;
    // unico ingresso della chat: da li' si scrive, si parla (microfono) e con "+" si fotografa un documento o si appunta
    const chat = conImpostazioni && !this._senzaChat ? h("button", { class: "icon-btn", "aria-label": "Chiedi a Lio: scrivi o parla", onclick: () => this._apriChiedi() }, icon("chat", 22)) : null;
    // intestazione standard: titolo a sinistra, al massimo due azioni a destra (schermate principali: chat e impostazioni; sottoschermate: una sola azione di testo)
    const menu = conImpostazioni && !this._soloTab ? h("button", { class: "icon-btn", "aria-label": "Menu delle sezioni", onclick: () => this._apriMenu() }, icon("lista", 22)) : null;
    const bottoni = [extra, imp, menu, chat].filter(Boolean);
    const h1 = h("h1", { text: titolo });
    this._ultimoH1 = h1;
    return h("header", { class: "head" },
      h("div", { class: "t" }, eyebrow ? h("div", { class: "eyebrow", text: eyebrow }) : null, h1),
      bottoni.length ? h("div", { class: "head-azioni" }, ...bottoni) : null);
  }

  _spinner() { return h("div", { class: "spin", role: "status", "aria-label": "Caricamento" }, h("i")); }
  _msg(testo, errore) { return h("div", { class: "msg" + (errore ? " err" : ""), role: errore ? "alert" : null, text: testo }); }

  /* Carica dati dentro un contenitore, con caricamento / errore / vuoto. */
  _carica(box, fn, disegna, cacheKey) {
    // Mostra subito l'ultimo risultato salvato sul telefono (se c'e'), poi lo aggiorna con quello fresco.
    const gen = this._gen;
    const chiave = cacheKey ? "assistente_cache_" + cacheKey : null;
    let vecchio = null;
    if (chiave) {
      try { vecchio = JSON.parse(localStorage.getItem(chiave) || "null"); } catch (e) { vecchio = null; }
    }
    clearTimeout(box._retry);
    // Aggiornamento dopo un'azione (categoria, risposta...): lascio quello che si vede e cambio solo se i dati sono cambiati,
    // senza spinner e senza far saltare lo scorrimento.
    const morbido = !!(this._morbido && box._disegnato && box._ultimi !== undefined);
    if (!morbido) {
      clear(box);
      if (vecchio && vecchio.d !== undefined) { disegna(vecchio.d, box); box._disegnato = true; box._ultimi = JSON.stringify(vecchio.d); }
      else { box.appendChild(this._spinner()); box._disegnato = false; box._ultimi = undefined; }
    }
    const testoVecchio = morbido ? box._ultimi : (vecchio ? JSON.stringify(vecchio.d) : null);
    return fn().then((dati) => {
      if (gen !== this._gen) return;
      if (chiave) { try { localStorage.setItem(chiave, JSON.stringify({ t: Date.now(), d: dati })); } catch (e) { /* ignora */ } }
      const nuovo = JSON.stringify(dati);
      if (testoVecchio !== null && testoVecchio === nuovo) return;  // niente da cambiare
      const sc = this._content ? this._content.scrollTop : 0;
      clear(box);
      disegna(dati, box);
      box._disegnato = true; box._ultimi = nuovo;
      if (morbido && this._content) this._content.scrollTop = sc;
    }, (e) => {
      if (gen !== this._gen) return;
      if (vecchio || morbido) return;  // resta quello che si vede
      box._disegnato = false;
      clear(box);
      const spento = /^L'assistente non risponde/.test(e.message || "");
      clearTimeout(box._retry);
      box.appendChild(this._msg(spento ? "L'assistente si sta avviando (dopo un riavvio pu\u00F2 volerci qualche minuto) oppure \u00E8 spento. Riprovo da solo ogni 15 secondi." : e.message, true));
      box.appendChild(h("button", { class: "btn plain", onclick: () => this._carica(box, fn, disegna, cacheKey) }, "Riprova adesso"));
      if (spento) {
        box._retry = setTimeout(() => { if (gen === this._gen && box.isConnected !== false) this._carica(box, fn, disegna, cacheKey); }, 15000);
      }
    });
  }

  _toast(testo) {
    const t = h("div", { class: "toast", role: "status", text: testo });
    this._overlay.appendChild(t);
    setTimeout(() => { if (t.parentNode) t.parentNode.removeChild(t); }, 3200);
  }

  /* Avviso con "Annulla" per l'ultimo spostamento/cestino: resta qualche secondo; il backend lo concede per 10 minuti. */
  _toastAnnulla(testo) {
    let t;
    const togli = () => { if (t && t.parentNode) t.parentNode.removeChild(t); };
    const ann = h("button", { class: "toast-btn", "aria-label": "Annulla l'ultima azione", text: "Annulla" });
    ann.addEventListener("click", async () => {
      ann.disabled = true;
      try {
        const r = await this.call("annulla_ultimo", { conferma: true });
        togli(); this._toast((r && r.msg) || "Fatto.");
        if (r && r.pratica_id) this._apriDettaglio(r.pratica_id); else this._go(this._tab);
      } catch (e) { togli(); this._toast(e.message); }
    });
    t = h("div", { class: "toast", role: "status" }, h("span", { text: testo + " " }), ann);
    this._overlay.appendChild(t);
    setTimeout(togli, 8000);
  }

  /* Avviso generico con "Annulla": `annulla` e' una funzione che rimette le cose com'erano. */
  _toastConAnnulla(testo, annulla) {
    let t;
    const togli = () => { if (t && t.parentNode) t.parentNode.removeChild(t); };
    const ann = h("button", { class: "toast-btn", "aria-label": "Annulla: " + testo, text: "Annulla" });
    ann.addEventListener("click", async () => { ann.disabled = true; try { await annulla(); togli(); } catch (e) { togli(); this._toast(e.message); } });
    t = h("div", { class: "toast", role: "status" }, h("span", { text: testo + " " }), ann);
    this._overlay.appendChild(t);
    setTimeout(togli, 8000);
  }

  /* Conferma esplicita: nessuna azione parte senza un tocco su "Conferma". */
  _conferma({ titolo, testo, dettagli, conferma, pericolo }) {
    const text = testo;
    return new Promise((resolve) => {
      const chiudi = (v) => { clear(this._overlay); resolve(v); };
      const annulla = h("button", { class: "btn plain", onclick: () => chiudi(false) }, "Annulla");
      const ok = h("button", { class: "btn " + (pericolo ? "danger" : "primary"), onclick: () => chiudi(true) }, conferma);
      const sheet = h("div", { class: "sheet", role: "alertdialog", "aria-modal": "true", "aria-label": titolo },
        h("div", { class: "grab", "aria-hidden": "true" }), h("h2", { text: titolo }), h("p", { text }),
        (dettagli || []).map((d) => h("div", { class: "kv", text: d })),
        h("div", { class: "btn-row" }, annulla, ok));
      clear(this._overlay);
      this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(false); } }, sheet));
      annulla.focus();
    });
  }

  /* Sheet con elenco categorie Wallet: ritorna {cat, approva} oppure null. */
  async _sceltaCategoria({ titolo, testo, dettagli, corrente, conferma, conApprova }) {
    let cats;
    try { cats = await this.call("wallet_categorie_elenco"); } catch (e) { this._toast(e.message); return null; }
    cats = Array.isArray(cats) ? cats : [];
    if (!cats.length) { this._toast("Non trovo le categorie di Wallet."); return null; }
    return new Promise((resolve) => {
      const chiudi = (v) => { clear(this._overlay); resolve(v); };
      const sel = h("select", { "aria-label": "Categoria" });
      sel.appendChild(h("option", { value: "" }, "Scegli la categoria\u2026"));
      for (const c of cats) { const o = h("option", { value: c.id }, c.nome); if (corrente && c.nome === corrente) o.selected = true; sel.appendChild(o); }
      const vai = (approva) => () => { if (!sel.value) { this._toast("Scegli una categoria."); return; } chiudi({ cat: sel.value, nome: sel.options[sel.selectedIndex].text, approva }); };
      const btns = [h("button", { class: "btn plain", onclick: () => chiudi(null) }, "Annulla"),
        h("button", { class: "btn primary", onclick: vai(false) }, conferma || "Cambia")];
      if (conApprova) btns.push(h("button", { class: "btn primary", onclick: vai(true) }, "Cambia e approva"));
      const sheet = h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": titolo },
        h("div", { class: "grab", "aria-hidden": "true" }), h("h2", { text: titolo }), testo ? h("p", { text: testo }) : null,
        (dettagli || []).map((d) => h("div", { class: "kv", text: d })), sel, h("div", { class: "btn-row" }, btns));
      clear(this._overlay);
      this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(null); } }, sheet));
      sel.focus();
    });
  }

  _riga(card, onApri) {
    const g = giorniA(card.scadenza);
    let badge = null;
    if (card.scadenza) {
      const cls = g !== null && g < 0 ? "danger" : g !== null && g <= 7 ? "warn" : "";
      badge = h("span", { class: "badge " + cls, text: dataBreve(card.scadenza) });
    }
    const sotto = [card.mittente, card.ricevuta ? dataBreve(card.ricevuta) : null,
      card.importo !== null && card.importo !== undefined && card.importo !== "" ? euro(card.importo) : null].filter(Boolean).join(" · ");
    const riga = h("button", { class: "row", "aria-label": "Apri la pratica " + (card.titolo || ""), "data-id": card.id !== undefined && card.id !== null ? String(card.id) : null, onclick: onApri },
      h("span", { class: "dot " + (card.priorita || ""), "aria-hidden": "true" }),
      h("span", { class: "m" }, h("span", { class: "tt", text: card.titolo || "(senza titolo)" }), h("span", { class: "ss", text: sotto })),
      card.invio_fallito ? h("span", { class: "badge danger", text: "Invio fallito" }) : null,
      card.ha_bozza ? h("span", { class: "badge tint", text: "Bozza" }) : null,
      badge);
    if (card.id !== undefined && card.id !== null) this._tocoLungo(riga, () => this._menuPratica(card, onApri));
    return riga;
  }

  /* Tocco lungo (mezzo secondo) o tasto destro: apre il menu rapido senza far partire il tocco normale. */
  _tocoLungo(el, fn) {
    let t = null, scattato = false;
    const via = () => { if (t) { clearTimeout(t); t = null; } };
    el.addEventListener("touchstart", () => { scattato = false; via(); t = setTimeout(() => { scattato = true; t = null; fn(); }, 500); }, { passive: true });
    for (const ev of ["touchend", "touchmove", "touchcancel"]) el.addEventListener(ev, via, { passive: true });
    el.addEventListener("contextmenu", (e) => { e.preventDefault(); fn(); });
    el.addEventListener("click", (e) => { if (scattato) { e.stopImmediatePropagation(); e.preventDefault(); scattato = false; } }, true);
  }

  /* Menu a pressione lunga di una riga di Posta (l'unico): scorciatoie Archivia / Non mi interessa, poi le altre. */
  _menuMail(x, onApri, dopo) {
    const voci = [
      { nome: "Apri", fn: onApri },
      { nome: "Archivia", fn: () => this._archivia(h("button", {}), [x.key], dopo) },
      { nome: "Non mi interessa", fn: () => this._nonInteressa(h("button", {}), [x.key], dopo) },
      { nome: "Rimanda", fn: () => this._rimanda("m:" + x.key, dopo) },
    ];
    if (x.pratica_id) voci.push({ nome: "Chiudi la pratica", fn: async () => {
      const si = await this._conferma({ titolo: "Chiudere la pratica?", conferma: "Chiudi", testo: "La segno come risolta. La mail non si sposta.", dettagli: [x.titolo || ""] });
      if (si) this._azione(h("button", {}), () => this.call("chiudi", { id: Number(x.pratica_id), conferma: true }), "Pratica chiusa.", dopo);
    } });
    voci.push({ nome: "Cestina", pericolo: true, fn: async () => {
      const si = await this._conferma({ titolo: "Cestinare la mail?", pericolo: true, conferma: "Sposta nel cestino",
        testo: "Va in «Posta eliminata» di Outlook. Non viene cancellata per sempre: la puoi recuperare da Outlook. La pratica collegata si chiude.", dettagli: [x.titolo || ""] });
      if (si) this._azione(h("button", {}), () => this.call("mail_cestina", { keys: [x.key], conferma: true }), "Mail nel cestino.", dopo);
    } });
    this._foglioAzioni(x.titolo || "Mail", voci);
  }

  _menuPratica(card, onApri) {
    this._foglioAzioni(card.titolo || "Pratica", [
      { nome: "Apri", fn: onApri },
      { nome: "Chiedi all'assistente su questa pratica", fn: () => this._apriChiedi({ precompila: "Sulla pratica \u00AB" + (card.titolo || "") + "\u00BB: " }) },
      { nome: "Chiudi la pratica", fn: async () => {
        const si = await this._conferma({ titolo: "Chiudere la pratica?", conferma: "Chiudi", testo: "La segno come risolta. La mail non si sposta.", dettagli: [card.titolo || ""] });
        if (si) this._azione(h("button", {}), () => this.call("chiudi", { id: Number(card.id) }), "Pratica chiusa.", () => this._go(this._tab));
      } },
      { nome: "Non attinente: togli", fn: async () => {
        const si = await this._conferma({ titolo: "Togliere la pratica?", pericolo: true, conferma: "Togli", testo: "Non c'entra con te (per esempio una mail promozionale). La tolgo dall'elenco e azzero importo e scadenza. La mail non viene spostata né cancellata.", dettagli: [card.titolo || ""] });
        if (si) this._azione(h("button", {}), () => this.call("non_attinente", { id: Number(card.id), conferma: true }), "Tolta.", () => this._go(this._tab));
      } },
    ]);
  }

  /* -- Oggi ------------------------------------------------------------- */
  /* Blocco a scomparsa: titolo, numero e freccia. Ritorna {el, corpo, num(n)}. */
  _blocco(titolo, aperto) {
    const corpo = h("div", { class: "blocco-c" });
    const num = h("span", { class: "badge tint", text: "" });
    num.hidden = true;
    const hd = h("button", { class: "blocco-h", "aria-expanded": aperto ? "true" : "false" }, h("span", { text: titolo }), num, h("span", { class: "chev", "aria-hidden": "true" }, icon("indietro", 18)));
    corpo.hidden = !aperto;
    hd.addEventListener("click", () => { const a = hd.getAttribute("aria-expanded") !== "true"; hd.setAttribute("aria-expanded", a ? "true" : "false"); corpo.hidden = !a; });
    return { el: h("section", { class: "blocco" }, hd, corpo), corpo, num: (n) => { num.textContent = String(n); num.hidden = !n; } };
  }

  /* Foglio dal basso: titolo, contenuto e Chiudi. Il contenuto lo disegna `costruisci(corpo, chiudi)`. */
  /* Obiettivi a lungo termine: card in Oggi (max 2) e foglio con elenco, nuovo e dettaglio. Modulo caricato solo quando serve. */
  _obiettiviOggi(box) {
    EXTRA.caricaObiettivi().then((M) => {
      if (!M || typeof M.cardOggi !== "function") return;
      if (M.CSS && !this._cssObiettivi) { this._cssObiettivi = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
      M.cardOggi(this, h, box, (id) => this._obiettiviApri(id, M));
    }, () => {});
  }

  _obiettiviApri(id, M) {
    this._foglio("Obiettivi", (corpo) => { M.monta(this, h, corpo, { apri: id || null, dire: (m) => this._toast(m) }); });
  }

  /* Assistente (ricerca approfondita, analista, compiti): modulo caricato solo quando serve */
  _persSaluto(base, nome) {
    const c = this._persCfg;
    if (!c) { if (!this._persCaricando && EXTRA && EXTRA.caricaPersonalita) { this._persCaricando = true; this.call("personalita_stato", {}).then((r) => { this._persCfg = r && r.config; }, () => {}); } return base + (nome ? ", " + nome : ""); }
    const n = c.soprannome || nome || "";
    return (c.saluto || base) + (n ? ", " + n : "");
  }

  _ideeOggi(b) {
    if (!(EXTRA && EXTRA.caricaIdee)) return;
    const box = h("section", { class: "id-box", "aria-label": "Idee" });
    b.appendChild(box);
    EXTRA.caricaIdee().then((M) => {
      if (!M) return;
      if (M.CSS && !this._cssIdee) { this._cssIdee = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
      M.monta(this, h, box);
    }, () => {});
  }

  _apriAssistente() {
    if (!(EXTRA && EXTRA.caricaAgente)) { this._toast("Assistente non disponibile."); return; }
    EXTRA.caricaAgente().then((M) => {
      if (!M || typeof M.montaAssistente !== "function") { this._toast("Assistente non disponibile."); return; }
      if (M.CSS && !this._cssAgente) { this._cssAgente = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
      this._foglio("Assistente", (corpo, chiudi) => { const r = M.montaAssistente(this, h, corpo); this._agFerma = r && r.ferma; });
    }, () => this._toast("Assistente non disponibile."));
  }

  _foglio(titolo, costruisci) {
    const chiudi = () => clear(this._overlay);
    const corpo = h("div", { class: "sec", style: "overflow-y:auto;min-height:0;-webkit-overflow-scrolling:touch" });
    clear(this._overlay);
    this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(); } },
      h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": titolo },
        h("div", { class: "grab", "aria-hidden": "true" }), h("h2", { text: titolo }), corpo,
        h("div", { class: "btn-row" }, h("button", { class: "btn plain", onclick: chiudi }, "Chiudi")))));
    costruisci(corpo, chiudi);
  }

  /* Riga semplice: titolo, riga sotto e un valore a destra. */
  /* ico: [nome icona, colore] -> quadratino colorato a sinistra; senza testo a destra compare la freccia. */
  _rigaVoce(titolo, sotto, destra, onclick, dataId, ico) {
    const ss = h("span", { class: "ss", text: sotto || "" });
    const r = h("button", { class: "row", "data-id": dataId !== undefined && dataId !== null ? String(dataId) : null, onclick },
      ico ? h("span", { class: "tile", style: "--c:" + ico[1], "aria-hidden": "true" }, icon(ico[0], 22)) : null,
      h("span", { class: "m" }, h("span", { class: "tt", text: titolo }), sotto || ico ? ss : null),
      destra ? h("span", { class: "imp", text: destra }) : h("span", { class: "chev", "aria-hidden": "true" }, icon("freccia", 18)));
    r._ss = ss;
    return r;
  }

  /* L'ultima riga di una lista non ha il filetto sotto, anche quando le righe arrivano a pezzi. */
  _bordi(lista) {
    const righe = [];
    const raccogli = (n) => { for (const c of n.children || []) { if (c.className && String(c.className).split(" ").includes("row")) righe.push(c); else raccogli(c); } };
    raccogli(lista);
    righe.forEach((r, i) => r.classList.toggle("fine", i === righe.length - 1));
  }

  /* "Dopo": rimando solo la comparsa nelle schermate Oggi e Posta, mai la scadenza. Si ricorda sul telefono. */
  _dopoLeggi() { try { const o = JSON.parse(W.localStorage.getItem("lio_dopo") || "{}"); return o && typeof o === "object" ? o : {}; } catch (e) { return {}; } }
  _dopoImposta(id, ms) {
    try {
      const o = this._dopoLeggi(), ora = Date.now();
      for (const k of Object.keys(o)) if (o[k] < ora) delete o[k];
      o[String(id)] = ms;
      W.localStorage.setItem("lio_dopo", JSON.stringify(o));
    } catch (e) { /* senza memoria locale il rimando vale solo finche' resti qui */ }
  }
  _dopoAttivo(id) { return (this._dopoLeggi()[String(id)] || 0) > Date.now(); }
  _dopoQuando(id) {
    const ms = this._dopoLeggi()[String(id)] || 0;
    if (!ms) return "";
    const d = new Date(ms), o = new Date(), g0 = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
    const diff = Math.round((g0(d) - g0(o)) / 86400000);
    if (diff <= 0) return "Stasera";
    if (diff === 1) return "Domani";
    if (d.getDay() === 1 && diff < 8) return "Lunedì";
    return dataBreve(d.toISOString().slice(0, 10));
  }
  /* Salva un buono/coupon: una pratica che resta aperta finché non la chiudi tu. Chiede conferma. */
  async _salvaBuono(x, btn, dopo) {
    const si = await this._conferma({ titolo: "Salvare questo buono?", conferma: "Salva",
      testo: "Lo tengo tra le pratiche, con la scadenza se la trovo, finché non lo chiudi tu.", dettagli: [x.titolo || ""] });
    if (si) this._azione(btn, () => this.call("mail_salva", { key: x.key, conferma: true }), "Buono salvato.", dopo);
  }
  /* Nuovo mittente: tre risposte. "Sempre così" propone una regola, che nasce solo se la confermi. */
  _nuovoMittente(c, dopo) {
    const addr = (c.mittente_addr || "").toLowerCase();
    const decidi = (dec, msg) => async () => {
      try {
        const r = await this.call("mittente_decidi", { addr: c.mittente_addr || addr, decisione: dec, conferma: true });
        const t = r && r.proposta_testo;
        this._toast(msg);
        if (t && await this._conferma({ titolo: "Creare una regola?", conferma: "Crea la regola", testo: t + ". La regola resta disattivabile dalle Impostazioni." })) {
          try {
            const pr = await this.call("regola_proponi", { testo: t });
            if (pr && pr.struttura) { await this.call("regola_salva", { testo: t, struttura: pr.struttura, conferma: true }); this._toast("Regola creata."); }
          } catch (e) { this._toast("Non riesco a scriverla come regola: la puoi creare dalle Impostazioni."); }
        }
      } catch (e) { this._toast("Non ci sono riuscito."); }
      dopo();
    };
    return h("div", { class: "sec", "aria-label": "Nuovo mittente" },
      h("p", { class: "sub", text: "Prima volta che scrive " + (c.mittente || "questo indirizzo") + ". Lo conosci?" }),
      h("div", { class: "btn-row" },
        h("button", { class: "btn", onclick: decidi("si", "Segnato: lo conosci.") }, "Sì"),
        h("button", { class: "btn plain", onclick: decidi("no", "Va bene, non mi interessa.") }, "No"),
        h("button", { class: "btn plain", onclick: decidi("sempre", "Segnato.") }, "Sempre così")));
  }
  _rimanda(id, dopo) {
    const adesso = new Date();
    const alle = (d, ore, min) => new Date(d.getFullYear(), d.getMonth(), d.getDate(), ore, min || 0).getTime();
    const domani = new Date(adesso.getTime() + 86400000);
    const lun = new Date(adesso.getTime());
    do { lun.setDate(lun.getDate() + 1); } while (lun.getDay() !== 1);
    let stasera = alle(adesso, 18);
    if (stasera <= adesso.getTime() + 600000) stasera = adesso.getTime() + 2 * 3600000;
    const voci = [["Stasera", stasera, "stasera"], ["Domani mattina", alle(domani, 7, 30), "domani mattina"], ["Lunedì", alle(lun, 7, 30), "lunedì"]];
    this._foglioAzioni("Rimanda a…", voci.map(([nome, ms, frase]) => ({ nome, fn: () => {
      this._dopoImposta(id, ms);
      this._toast("Te lo riporto " + frase + ". La scadenza non cambia.");
      dopo();
    } })));
  }

  /* La cosa che conta adesso: una sola, con tre tocchi. */
  _praticheAdesso(t) {
    const viste = new Set();
    const tutte = [];
    for (const c of (t.urgenti || []).concat(t.scadenze || [])) {
      if (c.id === undefined || c.id === null || viste.has(String(c.id))) continue;
      viste.add(String(c.id));
      if (!this._dopoAttivo("p:" + c.id)) tutte.push(c);
    }
    tutte.sort((a, c) => {
      const sa = a.scadenza ? String(a.scadenza) : "9999", sc = c.scadenza ? String(c.scadenza) : "9999";
      return sa < sc ? -1 : sa > sc ? 1 : (a.priorita === "alta" ? -1 : 0) - (c.priorita === "alta" ? -1 : 0);
    });
    return tutte;
  }
  _cardAdesso(t, soloSeCe) {
    const tutte = this._praticheAdesso(t);
    const sec = h("section", { class: "adesso", "aria-label": "Adesso" });
    const c = tutte[0];
    this._adessoId = c ? c.id : null;   // «Cosa farei ora» non la ripete
    if (!c) {
      if (soloSeCe) return null;
      sec.appendChild(h("div", { class: "eb", text: "Adesso" }));
      sec.appendChild(h("p", { class: "sintesi", role: "status", text: "Niente di urgente: giornata libera." }));
      return sec;
    }
    const g = giorniA(c.scadenza);
    const bolletta = /bolletta|fattura/i.test(c.titolo || "") || (c.importo !== null && c.importo !== undefined && c.importo !== "");
    const quando = !c.scadenza ? "" : g === null ? "Scade il " + dataBreve(c.scadenza) + "." :
      g < 0 ? "Scaduta il " + dataBreve(c.scadenza) + "." : g === 0 ? "Scade oggi." : g === 1 ? "Scade domani, " + dataBreve(c.scadenza) + "." :
      "Scade il " + dataBreve(c.scadenza) + ", tra " + g + " giorni.";
    const lista = tutte.map((x) => x.id);
    sec.appendChild(h("div", { class: "eb", text: "Adesso · " + (bolletta ? "Bolletta" : "Pratica") }));
    sec.appendChild(h("p", { class: "sintesi", text: (c.titolo || "(senza titolo)") + (c.importo !== null && c.importo !== undefined && c.importo !== "" ? ", " + euro(c.importo) : "") }));
    if (quando) sec.appendChild(h("p", { class: "sub" + (g !== null && g < 0 ? " rosso" : ""), text: quando }));
    const apri = h("button", { class: "btn primary", "aria-label": "Apri: " + (c.titolo || "la pratica"), onclick: () => this._apriDettaglio(c.id, lista) }, "Apri");
    const fatto = h("button", { class: "btn plain", "aria-label": "Chiudi: " + (c.titolo || "la pratica") }, "Chiudi");
    fatto.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Chiudere la pratica?", conferma: "Chiudi", testo: "La segno come risolta. La mail non si sposta.", dettagli: [c.titolo || ""] });
      if (si) this._azione(fatto, () => this.call("chiudi", { id: Number(c.id), conferma: true }), "Pratica chiusa.", () => this._via(fatto));
    });
    const dopo = h("button", { class: "btn plain", "aria-label": "Rimanda: " + (c.titolo || "la pratica"), title: "Dopo", onclick: () => this._rimanda("p:" + c.id, () => this._via(dopo)) }, "\u23F0");
    // Cestino = elimina la pratica E la mail (Posta eliminata di Outlook, recuperabile). "Togli" = via dalle pratiche, la mail resta.
    const cest = h("button", { class: "btn plain danger", type: "button", "aria-label": "Elimina pratica e mail: " + (c.titolo || "la pratica"), title: "Elimina pratica e mail" }, "\uD83D\uDDD1\uFE0F");
    cest.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Eliminare pratica e mail?", pericolo: true, conferma: "Elimina",
        testo: "La pratica sparisce e l'email va in \u00ABPosta eliminata\u00BB di Outlook (la puoi recuperare da l\u00EC).", dettagli: [c.titolo || ""] });
      if (si) this._azione(cest, () => this.call("cestina", { id: Number(c.id), conferma: true }).then((r) => { if (r && r.annulla) this._toastAnnulla("Pratica e mail eliminate."); else this._toast("Pratica e mail eliminate."); return r; }), "", () => this._via(cest));
    });
    const togli = h("button", { class: "btn plain", type: "button", "aria-label": "Togli dalle pratiche, la mail resta: " + (c.titolo || "la pratica"), title: "Togli dalle pratiche (la mail resta)" }, "\u2705");
    togli.addEventListener("click", () => this._azione(togli, () => this.call("chiudi", { id: Number(c.id), conferma: true }), "Tolta dalle pratiche. La mail resta.", () => this._via(togli)));
    sec.appendChild(h("div", { class: "btn-row" }, soloSeCe ? [apri, dopo, togli, cest] : [apri, fatto, dopo, togli, cest]));
    return sec;
  }

  /* Ricollega Outlook senza Home Assistant: mostra il codice e il link di Microsoft; l'accesso lo confermi tu sul loro sito. */
  _ricollegaOutlook() {
    this._foglio("Ricollega Outlook", (corpo, chiudi) => {
      const box = h("div", { class: "dec" });
      corpo.appendChild(box);
      const dire = (t) => { clear(box); box.appendChild(h("p", { class: "sub", role: "status", text: t })); };
      let timer = null;
      const ferma = () => { if (timer) { clearInterval(timer); timer = null; } };
      const mostra = (d) => {
        clear(box);
        box.appendChild(h("p", { class: "sub", text: "1. Apri la pagina di Microsoft. 2. Inserisci questo codice. 3. Accedi e conferma. Password e permessi li gestisci tu, lì." }));
        box.appendChild(h("div", { class: "sintesi", role: "status", "aria-label": "Codice " + d.codice.split("").join(" "), style: "font-size:32px;font-weight:700;letter-spacing:.18em;text-align:center;margin:12px 0", text: d.codice }));
        const cp = h("button", { class: "btn plain", type: "button" }, "Copia il codice");
        cp.addEventListener("click", () => { try { navigator.clipboard.writeText(d.codice); this._toast("Codice copiato."); } catch (e) { /* si legge a vista */ } });
        const ap = h("a", { class: "btn primary", href: d.url, target: "_blank", rel: "noopener", style: "text-align:center;text-decoration:none;display:flex;align-items:center;justify-content:center" }, "Apri Microsoft");
        box.appendChild(h("div", { class: "btn-row" }, ap, cp));
        box.appendChild(h("p", { class: "sub", text: "Il codice vale qualche minuto. Quando hai finito torno qui da solo." }));
      };
      const controlla = async () => {
        if (!corpo.isConnected) { ferma(); return; }
        try {
          const r = await this.call("outlook_ricollega_stato");
          if (r && r.stato === "collegato") { ferma(); dire("Outlook è collegato. Grazie!"); this._toast("Outlook collegato."); setTimeout(() => { try { chiudi(); this._go(this._tab); } catch (e) { /* gia' chiuso */ } }, 1200); }
          else if (r && r.stato === "scaduto") { ferma(); dire("Il codice è scaduto."); box.appendChild(h("button", { class: "btn primary", onclick: avvia }, "Nuovo codice")); }
        } catch (e) { /* si riprova al prossimo giro */ }
      };
      const avvia = async () => {
        ferma(); dire("Preparo il codice…");
        try {
          const d = await this.call("outlook_ricollega_avvia", { conferma: true });
          if (!d || !d.codice) { dire("Non ho ricevuto il codice. Riprova."); return; }
          mostra(d); timer = setInterval(controlla, 3000);
        } catch (e) { dire((e && e.message) || "Non riesco ad avviare il collegamento adesso."); }
      };
      avvia();
    });
  }

  _viewCasa() {
    const box = h("div", { class: "page" });
    this._content.appendChild(box);
    const corpo = h("div", { class: "casa-corpo" });
    box.appendChild(this._head(null, "Casa", true));
    box.appendChild(corpo);
    const gen = this._gen;
    const nonDisp = () => { if (gen === this._gen) { clear(corpo); corpo.appendChild(this._msg("La schermata Casa non è disponibile.", true)); } };
    if (!EXTRA || !EXTRA.apriCasa) { nonDisp(); return; }
    corpo.appendChild(this._spinner());
    // il modulo Casa si scarica solo ora; l'ultimo stato noto (max 10 min) si vede subito, poi arriva quello fresco
    LETTURA.then(() => {
      const c = this._copieOra();
      const k = c ? c.leggi("casa_home", {}) : null;
      return EXTRA.apriCasa(h, corpo, (cmd, a) => this.call(cmd, a), {
        copia: k ? k.dati : null, senzaTitolo: true,
        salvaCopia: (d) => { if (c) c.salva("casa_home", {}, d); },
        approva: async (v, cmd, btn, dopo) => { const m = await caricaCentro(this); const call = (x, y) => this.call(x, y); if (m && m.approvaProposta) m.approvaProposta(this, call, v, cmd, btn, dopo); else { try { await call(cmd, { id: v.id, conferma: true }); } catch (e) { this._toast("Non riesco adesso."); } dopo(); } },
        ignora: async (v, cmd, btn, dopo) => { const m = await caricaCentro(this); const call = (x, y) => this.call(x, y); if (m && m.ignoraProposta) m.ignoraProposta(this, call, v, cmd.replace("approva", "rifiuta"), btn, dopo); else { try { await call(cmd, { id: v.id, conferma: true }); } catch (e) { this._toast("Non riesco adesso."); } dopo(); } },
        onImpostazioni: () => this._impApri("casa"),
        apriCentro: () => this._apriCentro("proposte") }, this);
    }).then((ok) => { if (!ok) nonDisp(); }, nonDisp);
  }

  /* Chat, subito sotto il saluto: avvisi di sistema, "Adesso" (pratica con Apri/Chiudi/Dopo) e "Lio ha N cose da farti guardare".
     Ogni scheda compare solo se c'e' qualcosa da dire. `home` e' la risposta del comando che alimenta anche il saluto. */
  _statoChat(box, home, vivo) {
    const gen = this._gen;
    const ok = () => gen === this._gen && (!vivo || vivo());
    clear(box);
    const t = (home && home.today) || {};
    const st = (home && home.status) || null;
    // avvisi sempre in vista (barra sottile); una sola scheda, le altre dietro "Un'altra cosa da guardare"
    const voci = []; let esteso = false;
    const disegna = () => {
      clear(box);
      const avvisi = voci.filter((v) => v.classList.contains("avviso")), schede = voci.filter((v) => !v.classList.contains("avviso"));
      const vis = avvisi.concat(esteso ? schede : schede.slice(0, 1)), resto = schede.length - (esteso ? schede.length : Math.min(1, schede.length));
      for (const v of vis) box.appendChild(v);
      if (schede.length > 1) {
        const b = h("button", { class: "ch-stato-altro", type: "button", "aria-expanded": esteso ? "true" : "false",
          onclick: () => { esteso = !esteso; disegna(); } }, esteso ? "Meno \u203A" : (resto === 1 ? "Un\u2019altra cosa da guardare" : resto + " altre cose da guardare") + " \u203A");
        box.appendChild(b);
      }
    };
    const aggiungi = (el) => { voci.push(el); disegna(); };
    if (st && typeof st.lio_giro_ore === "number" && st.lio_giro_ore >= 3) {
      aggiungi(h("div", { class: "avviso", role: "status" },
        h("div", { class: "m" }, h("b", { text: "Lio è fermo da " + Math.floor(st.lio_giro_ore) + " ore" }), h("span", { text: "Non sta controllando posta e scadenze. Riavvia AppDaemon dall'app Home Assistant." }))));
    }
    if (st && st.outlook_collegato === false) {
      aggiungi(h("div", { class: "avviso", role: "status" },
        h("div", { class: "m" }, h("b", { text: "Outlook non collegato" }), h("span", { text: "Non leggo la posta. Controlla la notifica con il codice." })),
        h("button", { class: "btn", onclick: () => this._ricollegaOutlook() }, "Sistema")));
    }
    const adesso = this._cardAdesso(t, true);
    if (adesso) aggiungi(adesso);
    if (ok()) this._cardProposte(box, ok, () => {});   // il conteggio resta nella riga di stato sotto "Lio"; la scheda in Chat non serve
  }

  /* Feed, in cima: tutto cio' che prima stava in "Oggi" sotto "Poi" (mail da rispondere, da decidere, da comprare, scadenze, agenda). */
  _daFareAdesso(box) {
    const gen = this._gen;
    const costruisci = (home) => {
      if (gen !== this._gen) return;
      const t = (home && home.today) || {};
      const prima = this._praticheAdesso(t)[0];
      this._adessoId = prima ? prima.id : null;   // la pratica gia' in «Adesso» (Chat) non si ripete
      const sez = h("section", { class: "sec", "aria-label": "Da fare adesso" }, h("div", { class: "eyebrow", text: "Da fare adesso" }));
      box.appendChild(sez);
      const avvisi = h("div", { class: "dec" });
      sez.appendChild(avvisi);
      const lioBox = h("div", { class: "dec" });
      const pLio = this._lioSchede(lioBox, "oggi", true);   // il titolo e' "Da fare adesso"
      sez.appendChild(lioBox);   // «Cosa farei ora» (max 3, ordinate per urgenza)
      const slot = { mail: h("div", { class: "list" }), soldi: h("div", { class: "list" }), spesa: h("div", { class: "list" }), scad: h("div", { class: "list" }), cons: h("div", { class: "list" }) };
      for (const k of ["mail", "soldi", "spesa", "scad", "cons"]) sez.appendChild(slot[k]);
      this.call("mail", { filtro: "vedere", limit: 100 }).then((r) => {
        if (gen !== this._gen) return;
        const el = ((r && r.mail) || []).filter((x) => x.semaforo !== "attesa" && !x.rimbalzo && !this._dopoAttivo("m:" + x.key));
        if (!el.length) return;
        slot.mail.appendChild(this._rigaVoce(el.length + (el.length === 1 ? " mail da rispondere" : " mail da rispondere"),
          "La più urgente è di " + (el[0].mittente || "un mittente"), "", () => { this._postaElenco = false; this._go("posta"); }, null, ["mail", "#7CC4FF"]));
      }, () => {});
        const altri = this._blocco("Altro da decidere", true);
        altri.el.hidden = true;
        let nAltri = 0;
        const rigaDec = this._rigaVoce("Da decidere", "", "", () => this._foglio("Da decidere", (corpo) => {
          corpo.appendChild(altri.el);
        }), "oggi-da-decidere", ["lampo", "var(--accent)"]);
        const bloccoDec = h("div", { class: "list" }, rigaDec);
        bloccoDec.hidden = true;
        const aggDec = () => {
          if (gen !== this._gen) return;
          const n = nAltri;
          bloccoDec.hidden = !n;
          const sub = rigaDec._ss;
          if (sub) sub.textContent = n === 1 ? "1 cosa da guardare" : n + " cose da guardare";
        };
        let nSchede = 0;
        Promise.resolve(pLio).then((n) => { nSchede = n || 0; aggDec(); }, () => {});
        // la riga delle spese e' qui sopra, nel blocco restano bozze, sparite, proposte
        this._decisioni(altri.corpo, avvisi, (n, d) => {
          if (gen !== this._gen) return;
          altri.num(n); altri.el.hidden = !n; nAltri = n; aggDec();
          const sp = d && d.spese;
          if (sp && sp.n) {
            slot.soldi.appendChild(this._rigaVoce(sp.n + (sp.n === 1 ? " spesa da verificare" : " spese da verificare"),
              (sp.prime || []).slice(0, 2).map((x) => (x.desc || "Spesa") + " " + euro(x.importo)).join(" · ") || "Categorie già proposte", "", () => this._go("wallet"), null, ["wallet", "#FFC46B"]));
          }
        }, true);
        sez.appendChild(bloccoDec);
        this.call("inventario_manca").then((d) => {
          if (gen !== this._gen || !d || !(d.voci || []).length) return;
          slot.spesa.appendChild(this._rigaVoce("Da comprare · " + (d.totale || d.voci.length), "Ciò che manca in casa", "", () => this._foglio("Da comprare", (corpo) => {
            const righe = (lista) => h("div", { class: "list" }, lista.slice(0, 30).map((v) => h("div", { class: "row" }, h("div", { class: "m" },
              h("span", { class: "tt", text: v.nome }), v.quantita ? h("span", { class: "ss", text: String(v.quantita) }) : null))));
            corpo.appendChild(righe(d.voci));
            if ((d.finendo || []).length) {
              corpo.appendChild(h("div", { class: "lbl", text: "Stanno finendo" }));
              corpo.appendChild(righe(d.finendo));
            }
          }), null, ["carrello", "#9BE3A8"]));
        }, () => {});
        const scadenze = (t.scadenze || []).slice().sort((a, c) => String(a.scadenza).localeCompare(String(c.scadenza)));
        if (scadenze.length) {
          const lista = scadenze.map((c) => c.id);
          slot.scad.appendChild(this._rigaVoce("Scadenze · " + scadenze.length, "La prossima: " + (scadenze[0].titolo || "una pratica") + ", " + dataBreve(scadenze[0].scadenza), "", () => this._foglio("Scadenze", (corpo, chiudi) => {
            corpo.appendChild(h("div", { class: "list" }, scadenze.slice(0, 20).map((c) => this._riga(c, () => { chiudi(); this._apriDettaglio(c.id, lista); }))));
          }), null, ["agenda", "#FF9E9E"]));
        }
        // 5) Agenda: riga sempre presente; sotto, se ci sono, gli impegni di oggi e di stasera (solo calendario principale)
        const rigaAg = this._rigaVoce("Agenda", "Impegni e scadenze", "", () => this._go("agenda"), null, ["agenda", "#FF9E9E"]);
        sez.appendChild(h("section", { class: "sec" }, h("div", { class: "list" }, rigaAg)));
        const agBox = h("div", { class: "dec" });
        sez.appendChild(agBox);
        this._datiAgenda().then((d) => {
          if (this._gen !== gen) return;
          const k = giornoChiave(new Date());
          const adesso = Date.now();
          const ev = d.eventi.filter((e) => giornoChiave(e.s) === k && !e.altri && (e.tuttoGiorno || (e.f ? e.f.getTime() : e.s.getTime() + 3600000) >= adesso)).sort((a, c) => a.s - c.s);
          rigaAg._ss.textContent = ev.length ? ev.length + (ev.length === 1 ? " impegno oggi" : " impegni oggi") : "Niente in agenda oggi";
          if (!ev.length) return;
          const sera = (e) => !e.tuttoGiorno && e.s.getHours() >= 18;
          const gruppo = (titolo, lista) => {
            if (!lista.length) return;
            agBox.appendChild(h("div", { class: "eyebrow", text: titolo }));
            agBox.appendChild(h("div", { class: "list" }, lista.slice(0, 4).map((e) =>
              h("div", { class: "row" }, h("span", { class: "ora", text: e.tuttoGiorno ? "Tutto il giorno" : oraBreve(e.s) }), h("span", { class: "m" }, h("span", { class: "tt", text: e.titolo }))))));
          };
          gruppo("Oggi", ev.filter((e) => !sera(e)));
          gruppo("Stasera", ev.filter(sera));
        }).catch(() => {});
    };
    this.call("home").then(costruisci, () => costruisci(null));
  }

  /* Lio propone: al massimo 3 schede con azioni da toccare. Le azioni che scrivono chiedono sempre conferma. */
  /* "Lio ha N cose da farti guardare": si vede solo se ci sono proposte aperte; ogni errore e' ignorato. */
  _cardProposte(box, ok, aggiungi) {
    const gen = this._gen;
    LETTURA.then((L) => (L ? L.elencoProposte((c, a) => this.call(c, a)) : null)).then((r) => {
      if (!r) return;
      const n = Math.min(3, r.voci.length);   // un aiuto, non un arretrato: ne mostro 3 alla volta
      if (this._nProposte !== n) { this._nProposte = n; this._drawTabs(); }
      try { if (this._aggStatoLio) this._aggStatoLio(); } catch (e) { /* solo la riga di stato */ }
      if (gen !== this._gen || !n || (ok && !ok())) return;
      const l = h("div", { class: "list" }, this._rigaVoce("Lio ha " + n + (n === 1 ? " cosa" : " cose") + " per te", "Le più utili adesso", "", () => this._apriCentro("proposte"), "centro-proposte", ["lampo", "var(--accent)"]));
      { const el = h("section", { class: "sec" }, l); if (aggiungi) aggiungi(el); else box.appendChild(el); }
    }, () => {});
  }

  _lioSchede(box, tab, senzaTitolo) {
    const gen = this._gen;
    return this.call("lio_suggerimenti", { tab }).then((d) => {
      if (gen !== this._gen || !d || !(d.schede || []).length) return 0;
      // una pratica gia' mostrata in «Adesso» non si ripete qui sotto; e ogni pratica compare una sola volta
      const viste = new Set(tab === "oggi" && this._adessoId != null ? [String(this._adessoId)] : []);
      const schede = d.schede.filter((sc) => {
        if (sc.pratica_id === undefined || sc.pratica_id === null) return true;
        const k = String(sc.pratica_id);
        if (viste.has(k)) return false;
        viste.add(k);
        return true;
      }).slice(0, 3);
      if (!schede.length) return 0;
      const sez = h("section", { class: "sec" }, senzaTitolo ? null : h("div", { class: "eyebrow", text: tab === "oggi" ? "Cosa farei ora" : "Lio ti propone" }));
      for (const sc of schede) {
        const riga = h("div", { class: "adesso" }, h("div", { class: "eb", text: sc.tipo === "casa" ? "Casa" : sc.tipo === "prova" ? "Chiudo?" : sc.tipo === "ferma" ? "Ferma" : "Da fare" }),
          h("p", { class: "sintesi", text: sc.titolo }), sc.testo ? h("p", { class: "sub", text: sc.testo }) : null);
        const bt = h("div", { class: "btn-row" });
        (sc.azioni || []).forEach((az, i) => {
          const b = h("button", { class: "btn " + (i === 0 ? "primary" : "plain") }, az.etichetta);
          b.addEventListener("click", async () => {
            if (az.conferma_richiesta) {
              const si = await this._conferma({ titolo: sc.titolo, conferma: az.etichetta, testo: sc.testo || "Vuoi che lo faccia?", pericolo: !!sc.sensibile });
              if (!si) return;
            }
            const args = Object.assign({}, az.args || {});
            if (az.conferma_richiesta) args.conferma = true;
            if (az.cmd === "chat") { this._apriChiedi({ precompila: args.text || "" }); return; }
            // azioni di sola navigazione: aprono la schermata, non chiamano il server
            if (az.cmd === "pratica" && args.id != null) { this._apriDettaglio(args.id); return; }
            if (az.cmd === "mail" && args.filtro === "scartare") { this._apriScarti(); return; }
            if (az.cmd === "mail") { this._detailId = null; this._showSettings = false; this._go("posta"); return; }
            if (az.cmd === "wallet_verifica") { this._detailId = null; this._showSettings = false; this._go("wallet"); return; }
            this._azione(b, () => this.call(az.cmd, args), az.cmd === "lio_snooze" ? "Te lo riproporr\u00F2 domani." : az.cmd === "pratica_rimanda" ? "Te lo riproporr\u00F2 pi\u00F9 avanti." : az.cmd === "pratica_delega" ? "Delegata." : "Fatto.", () => { riga.remove(); if (!sez.querySelector(".adesso")) sez.remove(); });
          });
          bt.appendChild(b);
        });
        if (sc.pratica_id !== undefined && sc.pratica_id !== null) {   // cestino: elimina la pratica E la mail (Posta eliminata, recuperabile)
          const cest = h("button", { class: "btn plain danger", type: "button", "aria-label": "Elimina pratica e mail: " + (sc.titolo || ""), title: "Elimina pratica e mail" }, "\uD83D\uDDD1\uFE0F");
          cest.addEventListener("click", async () => {
            const si = await this._conferma({ titolo: "Eliminare pratica e mail?", pericolo: true, conferma: "Elimina",
              testo: "La pratica sparisce e l'email va in \u00ABPosta eliminata\u00BB di Outlook (la puoi recuperare da l\u00EC).", dettagli: [sc.titolo || ""] });
            if (si) this._azione(cest, () => this.call("cestina", { id: Number(sc.pratica_id), conferma: true }).then((r) => { if (r && r.annulla) this._toastAnnulla("Pratica e mail eliminate."); else this._toast("Pratica e mail eliminate."); return r; }), "", () => this._via(cest));
          });
          bt.appendChild(cest);
        }
        riga.appendChild(bt);
        sez.appendChild(riga);
      }
      box.appendChild(sez);
      return schede.length;
    }).catch(() => 0);
  }

  /* Carta compatta con cio' che manca in casa (sola lettura, dall'inventario). Se non c'e' niente, non compare. */
  _daComprare(box, conta) {
    const gen = this._gen;
    this.call("inventario_manca").then((d) => {
      if (gen !== this._gen || !d || !(d.voci || []).length) return;
      if (conta) conta(1);
      const voci = d.voci.slice(0, 5);
      const altre = (d.totale || d.voci.length) - voci.length;
      box.appendChild(h("section", { class: "card" }, h("div", { class: "lbl", text: "Da comprare" }),
        h("div", { class: "list" }, voci.map((v) => h("div", { class: "row" }, h("div", { class: "m" },
          h("span", { class: "tt", text: v.nome }), v.quantita ? h("span", { class: "ss", text: String(v.quantita) }) : null)))),
        altre > 0 ? h("p", { class: "brief", text: "e altre " + altre }) : null,
        d.consiglio ? h("p", { class: "brief", text: d.consiglio }) : null));
    }).catch(() => {});
  }

  /* Carta compatta "Consigli": al massimo 3, ognuno con la fonte. Niente carta se non c'e' nulla da dire. */
  _consigli(box, conta) {
    const gen = this._gen;
    this.call("consigli").then((d) => {
      if (gen !== this._gen || !d || !Array.isArray(d.consigli) || !d.consigli.length) return;
      clear(box);
      if (conta) conta(1);
      const lista = h("div", { class: "list" });
      for (const c of d.consigli.slice(0, 3)) {
        lista.appendChild(h("div", { class: "row" }, h("span", { class: "m" }, h("span", { class: "tt", text: c.testo }), h("span", { class: "ss", text: "Fonte: " + c.fonte }))));
      }
      box.appendChild(h("section", { class: "card" }, h("div", { class: "lbl", text: "Consigli" }), lista));
    }, () => {});
  }

  /* Riga compatta di una decisione: etichetta, titolo, e uno o due tocchi a destra. */
  _rigaDec(etichetta, titolo, sotto, bottoni, onApri) {
    return h("div", { class: "drow" },
      h("button", { class: "dm", "aria-label": "Apri: " + titolo, onclick: onApri || (() => {}) },
        h("span", { class: "up", text: etichetta }), h("span", { class: "tt", text: titolo }), sotto ? h("span", { class: "ss", text: sotto }) : null),
      h("div", { class: "dbt" }, bottoni));
  }

  /* Tutto cio' che aspetta una tua decisione. Gli avvisi di sistema (mail non consegnate) vanno nella striscia in alto. */
  _decisioni(box, avvisi, fatto, senzaSpese) {
    const gen = this._gen;
    Promise.all([this.call("decisioni"), this.call("proposte_pronte").catch(() => null)]).then(([d, pp]) => {
      if (gen !== this._gen) return;
      d = d || {};
      clear(box);
      const voci = [];
      for (const bz of (d.bozze || [])) {
        const invia = h("button", { class: "btn primary", "aria-label": "Invia la risposta: " + (bz.titolo || "") }, "Invia");
        invia.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Inviare la risposta?", conferma: "Invia", testo: "La mando cos\u00EC com'\u00E8.", dettagli: [bz.titolo, bz.anteprima] });
          if (si) this._azione(invia, () => this.call("bozza", { id: bz.id, azione: "send", conferma: true }), "Risposta inviata.", () => this._go(this._tab));
        });
        voci.push(this._rigaDec("Bozza pronta" + (bz.tipo ? " \u00B7 " + bz.tipo : ""), bz.titolo || "Risposta", bz.anteprima, [invia], () => this._apriDettaglio(bz.pratica_id)));
      }
      if ((d.sparite || []).length) {
        const sp = d.sparite;
        const lavora = (ignora) => async () => {
          const si = await this._conferma({ titolo: ignora ? "Lasciare aperte?" : "Chiudere " + sp.length + (sp.length === 1 ? " pratica?" : " pratiche?"),
            conferma: ignora ? "Lascia aperte" : "Chiudi", testo: ignora ? "Non te le segnalo pi\u00F9 come sparite; restano aperte." : "Le segno come chiuse. Le mail non le tocco.",
            dettagli: sp.slice(0, 6).map((x) => x.titolo).concat(sp.length > 6 ? ["\u2026 e altre " + (sp.length - 6)] : []) });
          if (si) this._azione(document.createElement("button"), () => this.call("sparite_chiudi", { conferma: true, ids: sp.map((x) => x.id), ignora }),
            ignora ? "Restano aperte." : "Pratiche chiuse.", () => this._go(this._tab));
        };
        voci.push(this._rigaDec("Sparite da Outlook", sp.length + (sp.length === 1 ? " pratica" : " pratiche") + " senza pi\u00F9 la mail",
          sp.slice(0, 2).map((x) => x.titolo || "(senza titolo)").join(" \u00B7 "),
          [h("button", { class: "btn primary", "aria-label": "Chiudi le pratiche sparite", onclick: lavora(false) }, "Chiudi"),
           h("button", { class: "btn plain", "aria-label": "Lascia aperte le pratiche sparite", onclick: lavora(true) }, "Lascia")],
          () => this._apriDettaglio(sp[0].id, sp.map((y) => y.id))));
      }
      if (d.spese && d.spese.n && !senzaSpese) {
        const prime = (d.spese.prime || []).map((x) => (x.desc || "Spesa") + " " + euro(x.importo));
        voci.push(this._rigaDec("Wallet", d.spese.n + (d.spese.n === 1 ? " spesa da verificare" : " spese da verificare"), prime.join(" \u00B7 "),
          [h("button", { class: "btn primary", onclick: () => this._go("wallet") }, "Controlla")], () => this._go("wallet")));
      }
      for (const bo of (d.bollette || [])) {
        voci.push(this._rigaDec("Bolletta", bo.titolo, bo.testo, [h("button", { class: "btn primary", onclick: () => this._go("wallet") }, "Soldi")], () => this._go("wallet")));
      }
      for (const rb of (d.rimbalzi || [])) {
        const dove = avvisi || box;
        dove.appendChild(h("div", { class: "avviso", role: "status" },
          h("div", { class: "m" }, h("b", { text: "Mail non consegnata" + (rb.destinatario ? " a " + rb.destinatario : "") }), h("span", { text: rb.motivo || "" })),
          h("button", { class: "btn", onclick: () => { this._filtro = "vedere"; this._postaElenco = true; this._go("posta"); } }, "Posta")));
      }
      // proposte gia' pronte: un tocco per ciascuna, o tutte insieme
      const mosse = (pp && pp.spostamenti) || [], eventi = (pp && pp.eventi) || [];
      const dopo = () => this._go(this._tab);
      const faiMossa = (m) => this.call("sposta", { id: m.id, cartella: m.cartella, conferma: true }).then((r) => { if (r && r.annulla) this._toastAnnulla(r.msg); return r; });
      const faiEvento = (e) => this.call("evento", { id: e.id, azione: "add" });
      if (mosse.length) {
        const bt = h("button", { class: "btn primary", "aria-label": "Sposta tutte le mail proposte" }, mosse.length === 1 ? "Sposta" : "Sposta tutte (" + mosse.length + ")");
        bt.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Spostare " + (mosse.length === 1 ? "la mail?" : mosse.length + " mail?"), conferma: "Sposta",
            testo: "Le metto nelle cartelle che ti propongo. Non cancello niente.", dettagli: mosse.map((m) => m.titolo + " \u2192 " + m.cartella) });
          if (!si) { dopo(); return; }
          bt.disabled = true;
          let fatte = 0;
          for (const m of mosse) { try { await faiMossa(m); fatte += 1; } catch (e) { /* una fallita non ferma le altre */ } }
          this._toast(fatte + (fatte === 1 ? " mail spostata." : " mail spostate.")); dopo();
        });
        voci.push(this._rigaDec("Pronto da sistemare", mosse.length + (mosse.length === 1 ? " mail da archiviare" : " mail da archiviare"),
          mosse.slice(0, 2).map((m) => m.cartella).join(" \u00B7 "), [bt], () => this._go("posta")));
      }
      if (eventi.length) {
        const bt = h("button", { class: "btn primary", "aria-label": "Aggiungi le scadenze al calendario" }, eventi.length === 1 ? "Aggiungi" : "Aggiungi (" + eventi.length + ")");
        bt.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Aggiungere al calendario?", conferma: "Aggiungi", testo: "Metto queste scadenze nel tuo calendario.",
            dettagli: eventi.map((e) => e.titolo + " \u00B7 " + dataBreve(e.scadenza)) });
          if (!si) { dopo(); return; }
          bt.disabled = true;
          let fatte = 0;
          for (const e of eventi) { try { await faiEvento(e); fatte += 1; } catch (err) { /* continua */ } }
          this._toast(fatte + (fatte === 1 ? " scadenza aggiunta." : " scadenze aggiunte.")); dopo();
        });
        voci.push(this._rigaDec("Pronto da sistemare", eventi.length + (eventi.length === 1 ? " scadenza da mettere in calendario" : " scadenze da mettere in calendario"),
          eventi.slice(0, 2).map((e) => e.titolo).join(" \u00B7 "), [bt], () => this._go("posta")));
      }
      // fiducia a gradini: se approvi sempre le stesse cose, offro di farle da sola
      for (const off of (d.offerte || [])) {
        const si = h("button", { class: "btn primary" }, "S\u00EC, da sola");
        const no = h("button", { class: "btn plain" }, "No grazie");
        si.addEventListener("click", async () => {
          const ok = await this._conferma({ titolo: "Spostare da sola?", conferma: "Attiva", testo: "Da ora sposto da sola le mail delle pratiche chiuse nelle cartelle che ti propongo. Non cancello niente e puoi annullare ogni spostamento." });
          if (ok) this._azione(si, () => this.call("settings_set", { key: "auto_move", value: true, conferma: true }), "Fatto: da ora le sposto da sola.", dopo); else dopo();
        });
        no.addEventListener("click", () => this._azione(no, () => this.call("fiducia_rifiuta", { tipo: off.tipo, conferma: true }), "Ok, non te lo richiedo.", dopo));
        voci.push(this._rigaDec("Posso fare di pi\u00F9", off.testo, "", [si, no], null));
      }
      for (const v of voci) box.appendChild(v);
      if (fatto) fatto(voci.length, d);
    }).catch(() => { if (fatto) fatto(0, null); });
  }

  /* -- Posta ------------------------------------------------------------ */
  /* Posta: una mail alla volta, la piu' urgente. L'elenco completo resta a un tocco ("Tutte le mail"). */
  _viewPosta(dest) {
    if (dest || this._postaElenco) return this._viewPostaElenco(dest);
    const box = h("div", { class: "page posta" });
    this._content.appendChild(box);
    const conta = h("div", { class: "kv", "aria-live": "polite" });
    box.appendChild(this._head(null, "Posta", true));
    if (EXTRA && EXTRA.caricaFeed) {
      // Lista / Feed: due modi di vedere la stessa posta (non e' una quinta scheda della barra)
      const modo = this._postaModo === "feed" ? "feed" : "lista";
      const sw = h("div", { class: "ag-tabs", role: "tablist", "aria-label": "Come vedere la posta", style: "margin:0 0 12px" });
      [["lista", "Lista"], ["feed", "Feed"]].forEach(([id, nome]) => {
        const b = h("button", { role: "tab", "aria-selected": modo === id ? "true" : "false", style: "min-height:44px", onclick: () => { if (modo !== id) { this._postaModo = id; this._go(this._tab); } } }, nome);
        sw.appendChild(b);
      });
      box.appendChild(sw);
      if (modo === "feed") {
        const fb = h("div", { class: "sec" });
        box.appendChild(fb);
        this._montaFeed(fb);
        return;
      }
    }
    box.appendChild(conta);
    const corpo = h("div", { class: "sec" });
    box.appendChild(corpo);
    this._carica(corpo, () => Promise.all([
      this.call("mail", { filtro: "vedere", limit: 100 }),
      this.call("mail", { filtro: "scartare", limit: 100 }).catch(() => null),
      this.call("mail", { filtro: "salvare", limit: 50 }).catch(() => null),
      this.call("mail", { filtro: "tutte", limit: 100 }).catch(() => null),
    ]), ([rv, rs, rsal, rtut], b) => {
      const dasalvare = (rsal && rsal.mail) || [];
      const giaViste = new Set();  // la stessa ricevuta arrivata due volte (stesso mittente, titolo, importo e giorno) si vede una volta sola
      const oggiIso = (() => { const d = new Date(); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); })();
      const ricevute = ((rtut && rtut.mail) || []).filter((x) => x.ricevuta_tipo && !["spam", "pub", "auto"].includes(x.semaforo)).filter((x) => x.scadenza && String(x.scadenza).slice(0, 10) >= oggiIso).filter((x) => {
        const k = [x.mittente_addr || x.mittente, x.titolo, x.importo, (x.ricevuta || "").slice(0, 10)].join("|");
        if (giaViste.has(k)) return false;
        giaViste.add(k); return true;
      });
      const tutte = (rv && rv.mail) || [];
      const tocca = tutte.filter((x) => x.semaforo !== "attesa" && !x.rimbalzo);
      const attive = tocca.filter((x) => !this._dopoAttivo("m:" + x.key));
      const rimandate = tocca.filter((x) => this._dopoAttivo("m:" + x.key));
      const attesa = tutte.filter((x) => x.semaforo === "attesa" && !x.rimbalzo);
      const promo = (rs && rs.mail) || [];
      conta.textContent = attive.length ? "1 di " + attive.length + " da decidere" : "";
      const c = attive[0];
      const rinfresca = () => this._go(this._tab);
      if (!c) {
        b.appendChild(h("section", { class: "adesso" }, h("div", { class: "eb", text: "Da decidere" }), h("p", { class: "sintesi", text: "Niente da decidere: posta a posto." })));
      } else {
        const idx = c.pratica_id ? c.pratica_id : "m:" + c.key;
        const ordine = attive.map((x) => (x.pratica_id ? x.pratica_id : "m:" + x.key));
        const fatti = [c.etichetta, c.importo !== null && c.importo !== undefined && c.importo !== "" ? euro(c.importo) : null, c.scadenza ? "scade il " + dataBreve(c.scadenza) : null].filter(Boolean);
        const lio = fatti.length || c.pratica_id
          ? "Lio: " + (fatti.length ? fatti.join(", ") + "." : "") + (c.pratica_id ? " La tengo tra le pratiche finché non la chiudi tu." : "") : "";
        const card = h("section", { class: "adesso", "aria-label": "Mail da decidere" },
          h("div", { class: "kv", text: [c.mittente, c.ricevuta ? dataBreve(c.ricevuta) : null].filter(Boolean).join(" · ") }),
          h("p", { class: "sintesi", text: c.titolo || "(senza oggetto)" }),
          lio ? h("p", { class: "sub", text: lio }) : null);
        const rispondi = h("button", { class: "btn primary", "aria-label": "Rispondi: " + c.titolo, onclick: () => this._apriDettaglio(idx, ordine) }, "Rispondi");
        const dopo = h("button", { class: "btn plain", "aria-label": "Rimanda: " + c.titolo, onclick: () => this._rimanda("m:" + c.key, rinfresca) }, "Dopo");
        const arch = h("button", { class: "btn plain", "aria-label": "Archivia: " + c.titolo, onclick: () => this._archivia(arch, [c.key], rinfresca) }, "Archivia");
        const noi = h("button", { class: "btn plain", "aria-label": "Non mi interessa: " + c.titolo, onclick: () => this._nonInteressa(noi, [c.key], rinfresca) }, "Non mi interessa");
        card.appendChild(h("div", { class: "btn-row" }, rispondi, arch, dopo));
        card.appendChild(h("div", { class: "btn-row" }, noi));
        b.appendChild(card);
        if (c.nuovo) b.appendChild(this._nuovoMittente(c, rinfresca));
      }
      if (promo.length) {
        b.appendChild(h("div", { class: "eyebrow", text: "In blocco" }));
        const tutte2 = h("button", { class: "row", "aria-label": "Rivedi le " + promo.length + " mail promozionali" },
          h("span", { class: "m" }, h("span", { class: "tt", text: promo.length + (promo.length === 1 ? " promozionale" : " promozionali") }), h("span", { class: "ss", text: "Guarda cosa sono, poi scegli mail per mail" })),
          h("span", { class: "imp", text: "Rivedi" }));
        tutte2.addEventListener("click", () => this._apriScarti(promo, rinfresca));
        b.appendChild(h("div", { class: "list" }, tutte2));
      }
      b.appendChild(h("div", { class: "eyebrow", text: "Altro" }));
      const altro = h("div", { class: "list" });
      if (dasalvare.length) {
        altro.appendChild(this._rigaVoce("Da salvare · " + dasalvare.length, "Buoni, coupon e codici: non li butto", "", () => this._foglio("Da salvare", (cp, chiudi) => {
          cp.appendChild(h("div", { class: "list" }, dasalvare.map((x) => {
            const bt = h("button", { class: "btn primary" }, "Salva");
            bt.addEventListener("click", () => this._salvaBuono(x, bt, () => { chiudi(); rinfresca(); }));
            return h("div", { class: "row" }, h("span", { class: "m" }, h("span", { class: "tt", text: x.titolo || "(senza oggetto)" }), h("span", { class: "ss", text: x.mittente || "" })), bt);
          })));
        })));
      }
      if (ricevute.length) {
        altro.appendChild(this._rigaVoce("Ricevute e bollette · " + ricevute.length, "Fatture e bollette con una scadenza in arrivo", "", () => this._foglio("Ricevute e bollette", (cp, chiudi) => {
          cp.appendChild(h("div", { class: "list" }, ricevute.map((x) => this._rigaVoce(x.titolo || "(senza oggetto)", [x.mittente, x.ricevuta ? dataBreve(x.ricevuta) : null].filter(Boolean).join(" · "), x.importo ? euro(x.importo) : "", () => { chiudi(); this._apriDettaglio(x.pratica_id ? x.pratica_id : "m:" + x.key); }))));
        })));
      }
      altro.appendChild(this._rigaVoce("Tutte le mail", "L'elenco completo, con filtri e ricerca", "", () => { this._postaElenco = true; this._go("posta"); }));
      if (attesa.length) altro.appendChild(this._rigaVoce("Aspetti una risposta · " + attesa.length, "Mail inviate senza risposta", "", () => { this._filtro = "vedere"; this._postaElenco = true; this._go("posta"); }));
      if (rimandate.length) {
        altro.appendChild(this._rigaVoce("Da rispondere dopo · " + rimandate.length, "Le hai rimandate: tornano da sole", "", () => this._foglio("Da rispondere dopo", (cp, chiudi) => {
          cp.appendChild(h("div", { class: "list" }, rimandate.map((x) => this._rigaVoce(x.titolo || "(senza oggetto)", x.mittente || "", this._dopoQuando("m:" + x.key), () => { chiudi(); this._apriDettaglio(x.pratica_id ? x.pratica_id : "m:" + x.key); }))));
        })));
      }
      altro.appendChild(this._rigaVoce("Mittenti che non ti interessano", "Le mail di chi hai scartato: li puoi riprendere", "", () => this._apriMittentiScartati(rinfresca)));
      altro.appendChild(this._rigaVoce("Pratiche aperte", "Restano aperte finché non le chiudi tu", "", () => this._foglio("Pratiche aperte", (cp, chiudi) => {
        cp.appendChild(this._spinner());
        this.call("pratiche", { filtro: "aperte", q: "", limit: 60 }).then((r) => {
          clear(cp);
          const el = listaDa(r);
          if (!el.length) { cp.appendChild(this._msg("Nessuna pratica aperta.")); return; }
          cp.appendChild(h("div", { class: "list" }, el.map((x) => this._riga(x, () => { chiudi(); this._apriDettaglio(x.id, el.map((y) => y.id)); }))));
        }, (e) => { clear(cp); cp.appendChild(this._msg(e.message, true)); });
      })));
      b.appendChild(altro);
      b.appendChild(h("div", { class: "pratica-fondo" }));
    }, "posta");
  }

  _viewPostaElenco(dest) {
    const incorporata = !!dest;
    dest = dest || this._content;
    const page = h("div", { class: "page posta" });
    const lista = h("div", { class: "posta-lista" });
    const filtri = [["vedere", "Da vedere"], ["leggere", "Da leggere"], ["scartare", "Da scartare"],
      ["salvare", "Da salvare"], ["chiuse", "Chiuse"], ["tutte", "Tutte"]];
    const PRINC = ["vedere", "leggere", "scartare"];
    let altre = !PRINC.includes(this._filtro);
    const seg = h("div", { class: "seg", role: "group", "aria-label": "Filtro mail" });
    const riepilogo = h("div", { class: "kv", "aria-live": "polite" });
    const disegnaSeg = () => {
      clear(seg);
      for (const [id, nome] of filtri) {
        if (!altre && !PRINC.includes(id)) continue;
        seg.appendChild(h("button", { class: "pill", "aria-pressed": this._filtro === id ? "true" : "false",
          onclick: () => { this._filtro = id; disegnaSeg(); carica(); } }, nome));
      }
      seg.appendChild(h("button", { class: "pill", "aria-expanded": altre ? "true" : "false", onclick: () => { altre = !altre; disegnaSeg(); } }, altre ? "Meno" : "Altre"));
    };
    const sel = new Set();
    let modo = false;
    const barra = h("div", { class: "selbar", role: "toolbar", "aria-label": "Azioni sulle mail selezionate" });
    barra.hidden = true;
    let visibili = [];
    const bSel = h("button", { class: "link", "aria-pressed": "false" }, "Seleziona");
    const aggiornaBarra = () => {
      clear(barra);
      barra.hidden = !modo;
      page.className = "page posta" + (modo ? " con-selbar" : "");   // con la barra fissa in fondo la pagina non lascia il vuoto della barra schede
      bSel.setAttribute("aria-pressed", modo ? "true" : "false");
      bSel.textContent = modo ? "Fine" : "Seleziona";
      if (!modo) return;
      const tutte = h("button", { class: "link" }, sel.size === visibili.length && visibili.length ? "Nessuna" : "Tutte");
      tutte.addEventListener("click", () => {
        if (sel.size === visibili.length) sel.clear(); else visibili.forEach((x) => sel.add(x.key));
        segnaSelezione(); aggiornaBarra();
      });
      const cest = h("button", { class: "btn danger" }, "Cestina" + (sel.size ? " (" + sel.size + ")" : ""));
      cest.disabled = !sel.size;
      cest.addEventListener("click", async () => {
        const scelte = visibili.filter((x) => sel.has(x.key));
        if (!scelte.length) return;
        const si = await this._conferma({ titolo: "Cestinare " + scelte.length + (scelte.length === 1 ? " mail?" : " mail?"), pericolo: true, conferma: "Sposta nel cestino",
          testo: "Vanno in «Posta eliminata» di Outlook. Non vengono cancellate per sempre: le puoi recuperare da Outlook. Le pratiche collegate si chiudono.",
          dettagli: scelte.slice(0, 8).map((x) => x.titolo).concat(scelte.length > 8 ? ["\u2026 e altre " + (scelte.length - 8)] : []) });
        if (si) this._azione(cest, () => this.call("mail_cestina", { keys: scelte.map((x) => x.key), conferma: true }), "Mail nel cestino.",
          () => { sel.clear(); modo = false; aggiornaBarra(); carica(); });
      });
      const arch = h("button", { class: "btn" }, "Archivia");
      const noi = h("button", { class: "btn" }, "Non mi interessa");
      arch.disabled = noi.disabled = !sel.size;
      const dopoSel = () => { sel.clear(); modo = false; aggiornaBarra(); carica(); };
      arch.addEventListener("click", () => { const k = visibili.filter((x) => sel.has(x.key)).map((x) => x.key); if (k.length) this._archivia(arch, k, dopoSel); });
      noi.addEventListener("click", () => { const k = visibili.filter((x) => sel.has(x.key)).map((x) => x.key); if (k.length) this._nonInteressa(noi, k, dopoSel); });
      // barra azioni standard: sopra, quante sono scelte e "Tutte"; sotto, le tre azioni (la distruttiva e' l'ultima)
      barra.appendChild(h("div", { class: "selbar-info" },
        h("span", { class: "n", "aria-live": "polite", text: sel.size ? sel.size + (sel.size === 1 ? " selezionata" : " selezionate") : "Tocca le mail da gestire" }), tutte));
      barra.appendChild(h("div", { class: "btn-row" }, arch, noi, cest));
    };
    const segnaSelezione = () => {
      for (const r of lista.querySelectorAll ? lista.querySelectorAll(".row[data-key]") : []) {
        r.setAttribute("aria-checked", sel.has(r.getAttribute("data-key")) ? "true" : "false");
      }
    };
    bSel.addEventListener("click", () => { modo = !modo; sel.clear(); aggiornaBarra(); carica(); });
    const SEM = [["rimbalzo", "non consegnate"], ["rosso", "urgenti"], ["arancio", "importanti"], ["attesa", "in attesa"], ["leggere", "da leggere"], ["salvare", "da salvare"],
      ["pub", "pubblicit\u00E0"], ["auto", "automatiche"], ["spam", "spam"]];
    const rigaMail = (x) => {
      const sotto = [x.etichetta, x.mittente, x.ricevuta ? dataBreve(x.ricevuta) : null,
        x.importo !== null && x.importo !== undefined && x.importo !== "" ? euro(x.importo) : null].filter(Boolean).join(" \u00B7 ");
      const idx = x.pratica_id ? x.pratica_id : "m:" + x.key;
      const apri = () => (this._detPane ? this._selLargo(idx) : this._apriDettaglio(idx, this._ordineLista));
      if (modo) {
        let riga = null;
        const tocca = () => {
          if (sel.has(x.key)) sel.delete(x.key); else sel.add(x.key);
          if (riga) riga.setAttribute("aria-checked", sel.has(x.key) ? "true" : "false");
          aggiornaBarra();
        };
        const sotto2 = [x.etichetta, x.mittente, x.ricevuta ? dataBreve(x.ricevuta) : null].filter(Boolean).join(" \u00B7 ");
        riga = h("button", { class: "row", role: "checkbox", "data-key": String(x.key), "aria-checked": sel.has(x.key) ? "true" : "false",
          "aria-label": x.titolo, onclick: tocca },
          h("span", { class: "selc", "aria-hidden": "true", text: "\u2713" }),
          h("span", { class: "m" }, h("span", { class: "tt", text: x.titolo }), h("span", { class: "ss", text: sotto2 })));
        return riga;
      }
      const rb = x.rimbalzo || null;
      const rigaM = h("button", { class: "row" + (rb ? " rimbalzo" : ""), "data-id": String(idx), "data-mkey": String(x.key), "aria-label": x.etichetta + ": " + x.titolo, onclick: apri },
        h("span", { class: "dot s-" + (x.semaforo || "x"), "aria-hidden": "true" }),
        h("span", { class: "m" }, h("span", { class: "tt", text: x.titolo }),
          h("span", { class: "ss", text: rb ? (rb.destinatario ? "A " + rb.destinatario + ": " : "") + (rb.motivo || "") : sotto })),
        rb ? h("span", { class: "badge danger", text: "Non consegnata" }) : null,
        x.semaforo === "salvare" ? h("span", { class: "badge", text: "Da salvare" }) : null,
        x.scadenza ? h("span", { class: "badge", text: dataBreve(x.scadenza) }) : null);
      this._tocoLungo(rigaM, () => this._menuMail(x, apri, () => carica()));
      return rigaM;
    };
    const carica = () => this._carica(lista,
      () => this.call("mail", { filtro: this._filtro, q: this._q, limit: 100 }),
      (r, b) => {
        const c = (r && r.conteggi) || {};
        riepilogo.textContent = SEM.filter(([k]) => c[k]).map(([k, e]) => c[k] + " " + e).join(" \u00B7 ");
        const el = (r && r.mail) || [];
        const _id = (x) => x.pratica_id ? x.pratica_id : "m:" + x.key;
        this._ordineLista = (this._filtro === "vedere")
          ? [(x) => x.semaforo !== "attesa" && !x.rimbalzo, (x) => x.semaforo === "attesa" && !x.rimbalzo, (x) => !!x.rimbalzo].reduce((a, f) => a.concat(el.filter(f).map(_id)), [])
          : el.map(_id);
        visibili = el;
        if (modo) { for (const k of Array.from(sel)) if (!el.some((x) => x.key === k)) sel.delete(k); aggiornaBarra(); }
        if (!el.length) { b.appendChild(this._msg(this._q ? "Nessuna mail corrisponde alla ricerca." : "Niente qui. Bene così.")); return; }
        if (modo) { b.appendChild(h("div", { class: "list" }, el.map(rigaMail))); return; }
        if (this._filtro === "scartare") {
          const tutte = h("button", { class: "btn danger" }, "Cestina tutte (" + el.length + ")");
          tutte.addEventListener("click", async () => {
            const si = await this._conferma({ titolo: "Cestinare " + el.length + " mail?", pericolo: true, conferma: "Sposta nel cestino",
              testo: "Pubblicità, notifiche automatiche e spam che vedi qui vanno in «Posta eliminata» di Outlook. Non vengono cancellate per sempre: le puoi recuperare da Outlook.",
              dettagli: el.slice(0, 8).map((x) => x.titolo).concat(el.length > 8 ? ["… e altre " + (el.length - 8)] : []) });
            if (si) this._azione(tutte, () => this.call("mail_cestina", { keys: el.map((x) => x.key), conferma: true }), "Mail nel cestino.", carica);
          });
          b.appendChild(h("div", { class: "btn-row" }, tutte));
        }
        if (this._filtro === "vedere") {
          const gruppi = [["Tocca a te", (x) => x.semaforo !== "attesa" && !x.rimbalzo], ["Aspetti una risposta", (x) => x.semaforo === "attesa" && !x.rimbalzo], ["Non consegnate", (x) => !!x.rimbalzo]];
          for (const [titolo, f] of gruppi) {
            const g = el.filter(f);
            if (!g.length) continue;
            const lg = h("div", { class: "list" }, g.slice(0, 5).map(rigaMail));
            const sec = h("section", { class: "sec" }, h("div", { class: "eyebrow", text: titolo + (g.length > 5 ? " (" + g.length + ")" : "") }), lg);
            if (g.length > 5) {
              const piu = h("button", { class: "link" }, "Mostra le altre " + (g.length - 5));
              piu.addEventListener("click", () => { g.slice(5).forEach((x) => lg.appendChild(rigaMail(x))); piu.remove(); });
              sec.appendChild(piu);
            }
            b.appendChild(sec);
          }
          return;
        }
        b.appendChild(h("div", { class: "list" }, el.map(rigaMail)));
        if (this._detPane) this._segnaSel();
      }, this._q ? null : "posta_" + this._filtro);
    let timer = null;
    const cerca = h("input", { class: "search", type: "search", placeholder: "Cerca nelle mail", "aria-label": "Cerca nelle mail", value: this._q, inputmode: "search", enterkeyhint: "search", autocapitalize: "off", autocorrect: "off", spellcheck: "false" });
    cerca.value = this._q;
    cerca.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => { this._q = cerca.value.trim(); carica(); }, 300);
    });
    disegnaSeg();
    // intestazione standard: sottoschermata = indietro, titolo e una sola azione (Seleziona/Fine); in colonna larga e' la scheda Posta e "Seleziona" sta accanto al riepilogo
    if (!incorporata) page.appendChild(h("button", { class: "back", "aria-label": "Torna a Posta", onclick: () => { this._postaElenco = false; this._go("posta"); } }, icon("indietro", 22), "Posta"));
    page.appendChild(this._head(null, incorporata ? "Posta" : "Tutte le mail", incorporata, incorporata ? null : bSel));
    page.appendChild(conX(cerca));
    page.appendChild(seg);
    page.appendChild(incorporata ? h("div", { class: "riepilogo-riga" }, riepilogo, bSel) : riepilogo);
    page.appendChild(lista);
    page.appendChild(barra);
    dest.appendChild(page);
    carica();
  }

  /* Sheet con le etichette di Wallet: ogni tocco cicla fra niente, "+" (aggiungi) e "−" (togli).
     Ritorna {aggiungi, togli} oppure null. Con soloAggiungi il tocco alterna soltanto niente / "+". */
  async _sceltaEtichette({ titolo, testo, dettagli, conferma, soloAggiungi, presenti }) {
    let eti;
    try { eti = await this.call("wallet_etichette_elenco"); } catch (e) { this._toast(e.message); return null; }
    eti = Array.isArray(eti) ? eti : [];
    if (!eti.length) { this._toast("Non trovo le etichette di Wallet."); return null; }
    return new Promise((resolve) => {
      const chiudi = (v) => { clear(this._overlay); resolve(v); };
      const stato = {};
      const lista = h("div", { class: "pills", role: "group", "aria-label": "Etichette" });
      const segno = (s) => (s > 0 ? "+ " : s < 0 ? "− " : "");
      for (const e of eti) {
        const hai = (presenti || []).indexOf(e.id) >= 0;
        const b = h("button", { class: "pill", "aria-pressed": "false" }, e.nome + (hai ? " (presente)" : ""));
        const disegna = () => { b.textContent = segno(stato[e.id] || 0) + e.nome + (hai ? " (presente)" : ""); b.setAttribute("aria-pressed", stato[e.id] ? "true" : "false"); };
        b.addEventListener("click", () => {
          const s = stato[e.id] || 0;
          stato[e.id] = soloAggiungi ? (s ? 0 : 1) : (s === 0 ? 1 : s === 1 ? -1 : 0);
          disegna();
        });
        lista.appendChild(b);
      }
      const vai = () => {
        const aggiungi = eti.filter((e) => stato[e.id] > 0).map((e) => e.id);
        const togli = eti.filter((e) => stato[e.id] < 0).map((e) => e.id);
        if (!aggiungi.length && !togli.length) { this._toast("Scegli almeno un'etichetta."); return; }
        chiudi({ aggiungi, togli, nomi: eti.filter((e) => stato[e.id]).map((e) => segno(stato[e.id]) + e.nome) });
      };
      const sheet = h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": titolo },
        h("h2", { text: titolo }), testo ? h("p", { text: testo }) : null,
        (dettagli || []).map((d) => h("div", { class: "kv", text: d })),
        h("div", { class: "kv", text: soloAggiungi ? "Tocca per aggiungere." : "Tocca una volta per aggiungere (+), due per togliere (−)." }),
        lista,
        h("div", { class: "btn-row" }, h("button", { class: "btn plain", onclick: () => chiudi(null) }, "Annulla"),
          h("button", { class: "btn primary", onclick: vai }, conferma || "Applica")));
      clear(this._overlay);
      this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(null); } }, sheet));
    });
  }

  /* Cambia le etichette di uno o più movimenti dopo conferma esplicita nel foglio. voci: [{id, desc, importo, etichette}] */
  async _etichetteMovimenti(voci, dopo) {
    const presenti = [].concat.apply([], voci.map((x) => (x.etichette || []).map((e) => e.id)));
    const r = await this._sceltaEtichette({ titolo: voci.length === 1 ? "Etichette della spesa" : "Etichette di " + voci.length + " spese", conferma: "Applica",
      testo: "Scrivo le etichette su Wallet. Le altre etichette dei movimenti restano com'èrano.",
      dettagli: voci.slice(0, 5).map((x) => (x.desc || "?") + " · " + euro(x.importo)).concat(voci.length > 5 ? ["… e altre " + (voci.length - 5)] : []), presenti });
    if (!r) return;
    this._azione(document.createElement("button"),
      () => this.call("wallet_etichette_imposta", { conferma: true, ids: voci.map((x) => x.id), aggiungi: r.aggiungi, togli: r.togli }).then((res) => {
        const coda = (res && res.in_coda) || 0;
        this._toast(coda
          ? (coda === voci.length ? "In sospeso in banca: " : coda + " in sospeso: ") + "le etichette le applico io appena la banca conferma."
          : "Etichette aggiornate (" + r.nomi.join(", ") + ").");
        return res;
      }), "", dopo);
  }

  /* Apre una pratica "manca la ricevuta" per un movimento: resta aperta finche' non la chiudi tu. */
  async _praticaDaMovimento(x) {
    const si = await this._conferma({ titolo: "Aprire una pratica?", conferma: "Apri la pratica",
      testo: "Creo una pratica per cercare la ricevuta o la fattura di questa spesa. Non cambia niente su Wallet.",
      dettagli: [(x.desc || "?") + " \u00B7 " + euro(x.importo)] });
    if (!si) return;
    try {
      const r = await this.call("pratica_da_movimento", { conferma: true, id: x.id, desc: x.desc, importo: x.importo, data: x.data });
      this._toast(r && r.gia ? "C'\u00E8 gi\u00E0 una pratica aperta per questa spesa." : "Pratica aperta.");
      if (r && r.id) this._apriDettaglio(r.id);
    } catch (e) { this._toast(e.message); }
  }

  /* "Cosa so di te": appunti che mi hai detto di ricordare e cose che tengo d'occhio. Tutto modificabile da te. */
  _sezioneAppunti(b, soloOsservatori) {
    const lista = h("div");
    const att = h("div");
    const campo = h("input", { class: "search", type: "text", maxlength: "160", placeholder: "Es. Marco \u00E8 l'amministratore del condominio", "aria-label": "Nuovo appunto" });
    const aggiungi = h("button", { class: "btn primary" }, "Aggiungi");
    if (!soloOsservatori) {
      b.appendChild(h("div", { class: "imp-foot", text: "Quello che mi dici di ricordare, anche in chat (\u00ABricorda che\u2026\u00BB). Va ai modelli solo mascherato." }));
      b.appendChild(lista);
      b.appendChild(h("div", { class: "btn-row", style: "align-items:center" }, campo, aggiungi));
    }
    b.appendChild(h("div", { class: "eyebrow", text: "Cose che tengo d'occhio" }));
    b.appendChild(att);
    const disegna = (d) => {
      clear(lista); clear(att);
      const fatti = (d && d.fatti) || [], oss = (d && d.osservatori) || [];
      if (!fatti.length) lista.appendChild(this._msg("Ancora niente."));
      else lista.appendChild(h("div", { class: "list" }, fatti.map((f) => h("div", { class: "row" },
        h("span", { class: "m" }, h("span", { class: "tt", text: f.testo })),
        h("button", { class: "btn plain", "aria-label": "Togli: " + f.testo, onclick: async () => {
          const si = await this._conferma({ titolo: "Toglierlo dagli appunti?", conferma: "Togli", pericolo: true, testo: "Lo dimentico.", dettagli: [f.testo] });
          if (!si) { this._impVai("appunti"); return; }
          this.call("appunti_elimina", { id: f.id, conferma: true }).then(() => this._impVai("appunti"), (e) => this._toast(e.message));
        } }, "Togli")))));
      if (!oss.length) att.appendChild(this._msg("Niente. In chat: \u00ABavvisami quando risponde Marco\u00BB."));
      else att.appendChild(h("div", { class: "list" }, oss.map((o) => h("div", { class: "row" },
        h("span", { class: "m" }, h("span", { class: "tt", text: "Risposta di " + o.chi }),
          h("span", { class: "ss", text: o.entro ? "Ti avviso se non risponde entro il " + dataBreve(o.entro) : "Ti avviso quando risponde" })),
        h("button", { class: "btn plain", "aria-label": "Smetti di tenere d'occhio " + o.chi, onclick: () =>
          this.call("osservatore_elimina", { id: o.id, conferma: true }).then(() => this._impVai("appunti"), (e) => this._toast(e.message)) }, "Smetti")))));
    };
    aggiungi.addEventListener("click", () => {
      const t = campo.value.trim();
      if (t.length < 4) { this._toast("Scrivi una frase un po' pi\u00F9 lunga."); return; }
      this._azione(aggiungi, () => this.call("appunti_aggiungi", { testo: t, conferma: true }), "Me lo ricordo.", () => this._impVai("appunti"));
    });
    this._carica(lista, () => this.call("appunti_elenco"), (d, box) => { clear(box); disegna(d); }, null);
  }

  /* Foglio per creare/modificare una regola sui movimenti. bozza: {id?, nome, testo, cat_id, label_ids, auto, attiva}. */
  async _formRegolaMov(bozza, dopo) {
    let cats, eti;
    try { [cats, eti] = await Promise.all([this.call("wallet_categorie_elenco"), this.call("wallet_etichette_elenco")]); } catch (e) { this._toast(e.message); return; }
    cats = Array.isArray(cats) ? cats : []; eti = Array.isArray(eti) ? eti : [];
    const v = Object.assign({ nome: "", testo: "", cat_id: "", label_ids: [], auto: false, attiva: true }, bozza || {});
    v.label_ids = (v.label_ids || []).slice();
    const chiudi = () => clear(this._overlay);
    const nome = h("input", { class: "search", type: "text", "aria-label": "Nome della regola", placeholder: "Nome (es. Esselunga)", value: v.nome || "" });
    const testo = h("input", { class: "search", type: "text", "aria-label": "Il movimento contiene", placeholder: "Il movimento contiene (es. esselunga)", value: v.testo || "" });
    const sel = h("select", { "aria-label": "Categoria" });
    sel.appendChild(h("option", { value: "" }, "Nessuna categoria"));
    for (const c of cats) { const o = h("option", { value: c.id }, c.nome); if (c.id === v.cat_id) o.selected = true; sel.appendChild(o); }
    const pills = h("div", { class: "pills", role: "group", "aria-label": "Etichette della regola" });
    for (const e of eti) {
      const b = h("button", { class: "pill", "aria-pressed": v.label_ids.indexOf(e.id) >= 0 ? "true" : "false" }, e.nome);
      b.addEventListener("click", () => {
        const i = v.label_ids.indexOf(e.id);
        if (i >= 0) v.label_ids.splice(i, 1); else v.label_ids.push(e.id);
        b.setAttribute("aria-pressed", i >= 0 ? "false" : "true");
      });
      pills.appendChild(b);
    }
    const auto = h("button", { class: "sw", role: "switch", "aria-checked": v.auto ? "true" : "false", "aria-label": "Applica da sola ai nuovi movimenti" });
    auto.addEventListener("click", () => { v.auto = !v.auto; auto.setAttribute("aria-checked", v.auto ? "true" : "false"); });
    const leggi = () => { v.nome = nome.value.trim(); v.testo = testo.value.trim(); v.cat_id = sel.value; };
    const salva = async () => {
      leggi();
      if (v.testo.length < 3) { this._toast("Scrivi cosa deve contenere il movimento."); return; }
      if (!v.cat_id && !v.label_ids.length) { this._toast("Scegli una categoria o un'etichetta."); return; }
      const inAuto = v.auto && !(bozza && bozza.id && bozza.auto);
      if (inAuto) {
        const si = await this._conferma({ titolo: "Applicare la regola da sola?", conferma: "Applica da sola", pericolo: false,
          testo: "Da ora scrivo su Wallet categoria ed etichette dei nuovi movimenti senza categoria che corrispondono, senza chiederti ogni volta. Lo trovi nel registro e puoi spegnerla quando vuoi." });
        if (!si) { this._formRegolaMov(Object.assign({}, v, { id: bozza && bozza.id }), dopo); return; }
      }
      const args = { nome: v.nome, testo: v.testo, cat_id: v.cat_id || null, label_ids: v.label_ids, auto: v.auto, attiva: v.attiva, conferma: true };
      if (bozza && bozza.id) args.id = bozza.id;
      this._azione(document.createElement("button"), () => this.call("wallet_regola_salva", args).then(() => chiudi()), "Regola salvata.", dopo);
    };
    const righe = [h("button", { class: "btn plain", onclick: chiudi }, "Annulla")];
    if (bozza && bozza.id) {
      righe.push(h("button", { class: "btn danger", onclick: async () => {
        const si = await this._conferma({ titolo: "Eliminare la regola?", conferma: "Elimina", pericolo: true, testo: "Elimino solo la regola. I movimenti restano come sono." });
        if (si) this._azione(document.createElement("button"), () => this.call("wallet_regola_elimina", { id: bozza.id, conferma: true }).then(() => chiudi()), "Regola eliminata.", dopo);
        else this._formRegolaMov(Object.assign({}, v, { id: bozza.id }), dopo);
      } }, "Elimina"));
    }
    righe.push(h("button", { class: "btn primary", onclick: salva }, "Salva"));
    const sheet = h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": "Regola sui movimenti" },
      h("h2", { text: bozza && bozza.id ? "Modifica regola" : "Nuova regola" }),
      h("p", { text: "Quando un movimento contiene il testo, propongo questa categoria e queste etichette. Non scrivo su Wallet finché non confermi." }),
      nome, testo, sel, pills,
      h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Applica da sola ai nuovi movimenti" }), h("div", { class: "ss", text: "Spenta: ti propone e aspetta la tua conferma." })), auto),
      h("div", { class: "btn-row" }, righe));
    clear(this._overlay);
    this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(); } }, sheet));
  }

  /* "Fai diventare regola": parte dalla descrizione, dalla categoria e dalle etichette del movimento. */
  async _regolaDaMovimento(x, dopo) {
    let bozza;
    try { bozza = await this.call("wallet_regola_proponi", { desc: x.desc, cat_id: x.cat_id || "", label_ids: x.etichette_ids || (x.etichette || []).map((e) => e.id) }); }
    catch (e) { this._toast(e.message); return; }
    this._formRegolaMov(bozza, dopo);
  }

  /* Impostazioni > Soldi > Regole sui movimenti */
  _sezioneRegoleMovimenti(b) {
    const sec = h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Regole sui movimenti" }));
    const elenco = h("div", { class: "list" });
    const imparato = h("div", { class: "list" });
    sec.appendChild(h("div", { class: "note", text: "Associano un testo (es. Esselunga) a categoria ed etichette di Wallet. Propongono; se le metti automatiche scrivono da sole." }));
    sec.appendChild(elenco);
    sec.appendChild(h("div", { class: "btn-row" }, h("button", { class: "btn primary", onclick: () => this._formRegolaMov(null, carica) }, "Nuova regola")));
    sec.appendChild(h("div", { class: "eyebrow", text: "Cambi che ho notato" }));
    sec.appendChild(imparato);
    b.appendChild(sec);
    const carica = () => this.call("wallet_regole_elenco").then((d) => {
      clear(elenco); clear(imparato);
      const regole = (d && d.regole) || [];
      if (!regole.length) elenco.appendChild(this._msg("Non hai ancora regole."));
      for (const r of regole) {
        const sw = h("button", { class: "sw", role: "switch", "aria-checked": r.attiva ? "true" : "false", "aria-label": "Attiva: " + r.nome });
        sw.addEventListener("click", () => this._azione(sw, () => this.call("wallet_regola_salva", { id: r.id, attiva: !r.attiva }), null, carica));
        const dest = [r.cat_nome].concat(r.label_nomi || []).filter(Boolean).join(" + ");
        elenco.appendChild(h("div", { class: "sw-row" },
          h("button", { class: "m", style: "background:none;border:none;text-align:left;padding:0;color:inherit", "aria-label": "Modifica la regola " + r.nome, onclick: () => this._formRegolaMov(r, carica) },
            h("span", { class: "tt", text: r.nome }),
            h("span", { class: "ss", text: "«" + r.testo + "» → " + dest + (r.auto ? " · automatica" : "") })), sw));
      }
      const imp = (d && d.imparato) || [];
      if (!imp.length) imparato.appendChild(this._msg("Qui compaiono le categorie che cambi in Wallet."));
      for (const c of imp.slice(0, 4)) {
        imparato.appendChild(h("div", { class: "row" }, h("span", { class: "m" }, h("span", { class: "tt", text: c.desc }),
          h("span", { class: "ss", text: c.da + " → " + c.a + (c.etichette && c.etichette.length ? " · " + c.etichette.join(", ") : "") }))));
      }
    }, (e) => { clear(elenco); elenco.appendChild(this._msg(e.message, true)); });
    carica();
  }

  /* -- Wallet ----------------------------------------------------------- */
  _viewWallet(dest) {
    const page = h("div", { class: "page" });
    const corpo = h("div", { class: "sec" });
    const saldoBox = h("div", { class: "sec" });
    const prop = h("div", { class: "sec" });
    const rigaBollette = this._rigaVoce("Bollette", "Da pagare, scadenze, costi e confronto offerte", "", () => this._apriDettaglio("bollette"), null, ["wallet", "#FFC46B"]);
    rigaBollette.setAttribute("aria-label", "Apri le bollette");
    const ver = h("div", { class: "sec" });
    const etichetteTesto = (x) => ((x.etichette || []).length ? " \u00B7 #" + x.etichette.map((e) => e.nome).join(" #") : "");
    const caricaVerifica = () => this._carica(ver, () => this.call("wallet_verifica"), (el, b) => {
      el = Array.isArray(el) ? el : [];
      if (!el.length) return;
      const vai = async (voci, titolo) => {
        const si = await this._conferma({ titolo, conferma: "Approva",
          testo: "Le segno come verificate: non te le chiedo più. Se una spesa segue una tua regola, scrivo su Wallet la categoria e le etichette della regola. Per cambiare la categoria tocca la spesa.",
          dettagli: voci.slice(0, 8).map((x) => (x.desc || "?") + " \u00B7 " + euro(x.importo)).concat(voci.length > 8 ? ["\u2026 e altre " + (voci.length - 8)] : []) });
        if (si) this._azione(document.createElement("button"), () => this.call("wallet_approva", { conferma: true, items: voci.map((x) => ({ id: x.id })) }),
          "Spese approvate.", () => carica());
      };
      const dettaglio = h("div", { class: "sec" });
      dettaglio.hidden = el.length > 1;   // con una sola spesa non serve il riepilogo: c'e' gia' la riga con Approva
      const rivedi = h("button", { class: "btn plain", "aria-expanded": "false" }, "Rivedi una per una");
      rivedi.addEventListener("click", () => { dettaglio.hidden = !dettaglio.hidden; rivedi.setAttribute("aria-expanded", dettaglio.hidden ? "false" : "true"); rivedi.textContent = dettaglio.hidden ? "Rivedi una per una" : "Nascondi"; });
      if (el.length > 1) b.appendChild(h("section", { class: "adesso" },
        h("div", { class: "eb", text: "Da verificare" }),
        h("p", { class: "sintesi", text: el.length + (el.length === 1 ? " spesa nuova" : " spese nuove") }),
        h("p", { class: "sub", text: "Se le categorie ti sembrano giuste, approvale tutte in un tocco." }),
        h("div", { class: "btn-row" }, h("button", { class: "btn primary", onclick: () => vai(el, "Approvare " + el.length + " spese?") }, "Approva tutte (" + el.length + ")"), rivedi)));
      b = dettaglio;
      const cambia = async (x) => {
        const r = await this._sceltaCategoria({ titolo: "Categoria della spesa", dettagli: [(x.desc || "?") + " \u00B7 " + euro(x.importo)],
          corrente: x.cat_nome, conApprova: true });
        if (!r) return;
        const f = r.approva
          ? () => this.call("wallet_approva", { conferma: true, items: [{ id: x.id, categoryId: r.cat }] })
          : () => this.call("wallet_ricategorizza", { conferma: true, ids: [x.id], categoryId: r.cat });
        this._azione(document.createElement("button"), f, r.approva ? "Categoria cambiata e spesa approvata." : "Categoria cambiata in " + r.nome + ".", () => carica());
      };
      b.appendChild(h("div", { class: "list" }, el.map((x) =>
        h("div", { class: "row", style: "flex-wrap:wrap" },
          h("button", { class: "m", style: "background:none;border:none;text-align:left;padding:0;color:inherit", "aria-label": "Cambia categoria di " + (x.desc || "questa spesa"), onclick: () => cambia(x) },
            h("span", { class: "tt", text: x.desc || "(senza descrizione)" }),
            h("span", { class: "ss", text: dataBreve(x.data) + " \u00B7 " + euro(x.importo) + " \u00B7 " + (x.cat_nome || "senza categoria") + etichetteTesto(x) + " \u203A" })),
          h("button", { class: "btn plain", "aria-label": "Approva " + (x.desc || ""), onclick: () => vai([x], "Approvare questa spesa?") }, "Approva"),
          h("div", { class: "btn-row", style: "width:100%" },
            h("button", { class: "btn plain", "aria-label": "Etichette di " + (x.desc || "questa spesa"), onclick: () => this._etichetteMovimenti([x], () => carica()) }, "Etichette"),
            h("button", { class: "btn plain", "aria-label": "Fai diventare regola " + (x.desc || "questa spesa"), onclick: () => this._regolaDaMovimento(x) }, "Regola"))))));
      ver.appendChild(dettaglio);
    });
    /* Bollette: una sola porta, qui in Soldi. Il riepilogo di cio' che c'e' da pagare compare sotto il titolo della riga. */
    const caricaPagare = () => {
      const gen = this._gen;
      this.call("pagamenti_prossimi", { limite: 40 }).then((d) => {
        if (gen !== this._gen) return;
        const n = ((d && d.voci) || []).length;
        if (n && rigaBollette._ss) rigaBollette._ss.textContent = n + (n === 1 ? " pagamento da fare" : " pagamenti da fare") + " \u00B7 " + euro((d && d.totale) || 0);
      }, () => {});
    };
    const carica = () => {
      caricaVerifica();
      caricaPagare();
      return this._carica(corpo, () => this.call("wallet_scheda", { mese: "" }), (w, b) => {
        const sa = w.saldo;
        clear(saldoBox);
        if (sa && (sa.conti || []).length) {
          const conto = (nome) => (sa.conti || []).find((c) => String(c.nome || "").trim().toLowerCase() === nome);
          const col = (et, valore) => h("div", { class: "card", style: "flex:1;min-width:0;margin:0;padding:var(--sp-3)" },
            h("div", { class: "lbl", style: "white-space:nowrap", text: et }),
            h("div", { class: "big", style: "font-size:1.05em;white-space:nowrap", text: valore }));
          const cond = conto("home - condominio"), fisse = conto("home - spese fisse");
          saldoBox.appendChild(h("div", { style: "display:flex;gap:8px" },
            col("Saldo", euro(sa.totale)),
            cond ? col("Condominio", euro(-cond.saldo)) : null,
            fisse ? col("Spese fisse", euro(-fisse.saldo)) : null));
        }
        const sp = w.spese;
        const conf = w.confronto;
        if (conf && (conf.righe || []).length) {
          const casella = h("div", {});
          let ytd = null, inAnno = false, carico = false;
          const disegna = () => {
            clear(casella);
            casella.appendChild(this._tabellaSpese(inAnno && ytd ? ytd : conf, inAnno, w.budget, () => {
              if (carico) return;
              if (inAnno) { inAnno = false; disegna(); return; }
              if (ytd) { inAnno = true; disegna(); return; }
              carico = true;
              this.call("wallet_ytd", {}).then((d) => { ytd = d; inAnno = true; carico = false; disegna(); },
                (e) => { carico = false; this._toast ? this._toast(e.message || "Non riesco a leggere l'anno.") : null; });
            }, carico));
          };
          disegna();
          b.appendChild(casella);
        }
        if (sp && sp.troncato) b.appendChild(h("div", { class: "kv", role: "status", text: "Wallet ha restituito molti movimenti: i pi\u00F9 vecchi del periodo potrebbero mancare dal totale." }));
        const altri = this._blocco("Condominio e Splitwise", false);
        const co = w.condominio;
        if (co && co.accantonato !== undefined) {
          const righe = ["Accantonato: " + euro(co.accantonato)];
          if (co.versamento_mensile) righe.push("Versamento mensile: " + euro(co.versamento_mensile));
          if (co.ultimo_rilascio) righe.push("Ultima rata rilasciata: " + euro(co.ultimo_rilascio.importo) + " il " + dataBreve(co.ultimo_rilascio.data));
          for (const x of co.da_rilasciare || []) righe.push("Da rilasciare: " + euro(x.importo) + " pagati il " + dataBreve(x.data));
          altri.corpo.appendChild(h("div", { class: "card" }, h("div", { class: "lbl", text: "Condominio" }),
            righe.map((t) => h("p", { text: t }))));
        }
        const sw = w.splitwise;
        if (sw && sw.saldo !== undefined && sw.saldo !== null) {
          altri.corpo.appendChild(h("div", { class: "card" }, h("div", { class: "lbl", text: "Splitwise" }),
            h("p", { text: "Saldo nel conto Wallet: " + euro(sw.saldo) }),
            (sw.ultimi || []).slice(0, 3).map((u) => h("div", { class: "kv", text: dataBreve(u.data) + " \u00B7 " + euro(u.importo) + (u.nota ? " \u00B7 " + u.nota : "") }))));
        }
        if (altri.corpo.children.length) b.appendChild(altri.el);
        if (!sp && !co && !sw) b.appendChild(this._msg("Nessun dato da Wallet adesso.", true));
        else if ((w.errori || []).length) b.appendChild(h("div", { class: "kv", text: "Alcune sezioni non sono disponibili adesso." }));
      }, "wallet_" + (this._wmese || "corrente"));
    };
    const cerca = h("button", { class: "btn plain" }, "Controlla spese senza categoria");
    cerca.addEventListener("click", () => {
      clear(prop);
      prop.appendChild(this._spinner());
      this.call("wallet_categorie").then((el) => {
        clear(prop);
        el = Array.isArray(el) ? el : [];
        if (!el.length) { prop.appendChild(this._msg("Tutte le spese hanno già una categoria.")); return; }
        const pronte = el.filter((x) => x.cat_id);
        prop.appendChild(h("div", { class: "list" }, el.map((x) =>
          h("div", { class: "row", style: "flex-wrap:wrap" },
            h("span", { class: "m" },
              h("span", { class: "tt", text: x.desc || "(senza descrizione)" }),
              h("span", { class: "ss", text: dataBreve(x.data) + " \u00B7 " + euro(x.importo) + " \u2192 " + (x.cat_nome || "da scegliere tu") +
                ((x.etichette_nomi || []).length ? " \u00B7 #" + x.etichette_nomi.join(" #") : "") }),
              x.spiegazione ? h("span", { class: "ss", text: x.spiegazione + (x.confidenza ? " \u00B7 sicurezza " + Math.round(x.confidenza * 100) + "%" : "") }) : null),
            h("button", { class: "btn plain", "aria-label": "Fai diventare regola " + (x.desc || "questa spesa"), onclick: () => this._regolaDaMovimento(x) }, "Regola")))));
        if (pronte.length) {
          const ap = h("button", { class: "btn primary" }, "Applica " + pronte.length + " categorie");
          ap.addEventListener("click", async () => {
            const si = await this._conferma({ titolo: "Cambiare " + pronte.length + " categorie in Wallet?", conferma: "Applica",
              testo: "Scrivo categoria ed etichette proposte su questi movimenti. Gli altri restano come sono.",
              dettagli: pronte.slice(0, 8).map((x) => (x.desc || "?") + " \u2192 " + x.cat_nome + ((x.etichette_nomi || []).length ? " + #" + x.etichette_nomi.join(" #") : "")).concat(pronte.length > 8 ? ["\u2026 e altri " + (pronte.length - 8)] : []) });
            if (si) this._azione(ap, () => this.call("wallet_categorie_applica", { conferma: true }), "Categorie aggiornate.", () => { clear(prop); carica(); });
          });
          prop.appendChild(h("div", { class: "btn-row" }, ap));
        }
      }, (e) => { clear(prop); prop.appendChild(this._msg(e.message, true)); });
    });
    const trova = h("div", { class: "sec" });
    const q = h("input", { class: "search", type: "search", placeholder: "Cerca spese (es. Esselunga)", "aria-label": "Cerca spese da ricategorizzare", inputmode: "search", enterkeyhint: "search", autocapitalize: "off", autocorrect: "off", spellcheck: "false" });
    const esito = h("div");
    const disegnaTrovate = (r) => {
      clear(esito);
      const el = (r && r.movimenti) || [];
      if (!el.length) { esito.appendChild(this._msg("Nessuna spesa trovata negli ultimi " + ((r && r.giorni) || 120) + " giorni.")); return; }
      const rec = async (voci, titolo) => {
        const sc = await this._sceltaCategoria({ titolo, conferma: "Cambia", testo: "Scrivo la nuova categoria su Wallet, anche dove ce n'\u00E8 gi\u00E0 una.",
          dettagli: voci.slice(0, 6).map((x) => (x.desc || "?") + " \u00B7 " + euro(x.importo) + (x.cat_nome ? " (ora: " + x.cat_nome + ")" : "")).concat(voci.length > 6 ? ["\u2026 e altre " + (voci.length - 6)] : []) });
        if (sc) this._azione(document.createElement("button"), () => this.call("wallet_ricategorizza", { conferma: true, ids: voci.map((x) => x.id), categoryId: sc.cat }),
          voci.length + (voci.length === 1 ? " spesa" : " spese") + " in " + sc.nome + ".", () => { carica(); this.call("wallet_cerca", { q: q.value.trim() }).then(disegnaTrovate, () => clear(esito)); });
      };
      esito.appendChild(h("div", { class: "kv", text: r.n + (r.n === 1 ? " spesa trovata" : " spese trovate") + (r.n > el.length ? " (mostro le pi\u00F9 recenti)" : "") + ". Tocca una riga per cambiarla da sola." }));
      const ricarica = () => { carica(); this.call("wallet_cerca", { q: q.value.trim() }).then(disegnaTrovate, () => clear(esito)); };
      esito.appendChild(h("div", { class: "list" }, el.map((x) => h("div", { class: "row", style: "flex-wrap:wrap" },
        h("button", { class: "m", style: "background:none;border:none;text-align:left;padding:0;color:inherit", "aria-label": "Cambia categoria di " + x.desc, onclick: () => rec([x], "Categoria della spesa") },
          h("span", { class: "tt", text: x.desc || "(senza descrizione)" }),
          h("span", { class: "ss", text: dataBreve(x.data) + " \u00B7 " + euro(x.importo) + " \u00B7 " + (x.cat_nome || "senza categoria") + etichetteTesto(x) + (x.sospeso ? " \u00B7 in sospeso" : "") })),
        h("div", { class: "btn-row", style: "width:100%" },
          h("button", { class: "btn plain", "aria-label": "Etichette di " + x.desc, onclick: () => this._etichetteMovimenti([x], ricarica) }, "Etichette"),
          h("button", { class: "btn plain", "aria-label": "Fai diventare regola " + x.desc, onclick: () => this._regolaDaMovimento(x) }, "Regola"),
          h("button", { class: "btn plain", "aria-label": "Apri una pratica: manca la ricevuta di " + x.desc, onclick: () => this._praticaDaMovimento(x) }, "Ricevuta"))))));
      esito.appendChild(h("div", { class: "btn-row" },
        h("button", { class: "btn primary", onclick: () => rec(el, "Cambiare " + el.length + " spese?") }, "Cambia tutte (" + el.length + ")"),
        h("button", { class: "btn plain", onclick: () => this._etichetteMovimenti(el, ricarica) }, "Etichette a tutte (" + el.length + ")")));
    };
    let tq = null;
    q.addEventListener("input", () => {
      clearTimeout(tq);
      const v = q.value.trim();
      if (v.length < 2) { clear(esito); return; }
      tq = setTimeout(() => { this.call("wallet_cerca", { q: v }).then(disegnaTrovate, (e) => { clear(esito); esito.appendChild(this._msg(e.message, true)); }); }, 500);
    });
    trova.appendChild(conX(q, () => clear(esito)));
    trova.appendChild(esito);
    page.appendChild(this._head(null, "Soldi", true));
    page.appendChild(saldoBox);
    page.appendChild(h("div", { class: "sec" }, h("div", { class: "list" }, this._rigaVoce("Accantonamenti", "Una % dello stipendio da mettere da parte", "", () => this._apriAccantonamenti()))));
    page.appendChild(ver);
    page.appendChild(corpo);
    page.appendChild(h("div", { class: "sec" }, h("div", { class: "list" }, rigaBollette)));
    const strumenti = this._blocco("Strumenti", false);
    strumenti.corpo.appendChild(h("div", { class: "btn-row" }, cerca));
    strumenti.corpo.appendChild(prop);
    strumenti.corpo.appendChild(trova);
    page.appendChild(strumenti.el);
    (dest || this._content).appendChild(page);
    carica();
  }

  /* -- Bollette --------------------------------------------------------- */
  _viewBollette() {
    const box = h("div", { class: "page" });
    this._content.appendChild(box);
    box.appendChild(h("button", { class: "back", "aria-label": "Torna indietro", onclick: () => this._chiudiDettaglio() }, icon("indietro", 22), "Indietro"));
    box.appendChild(h("header", { class: "head" }, h("div", { class: "t" }, h("h1", { text: "Bollette" }))));
    const corpo = h("div", { class: "sec" });
    box.appendChild(corpo);
    const EMO = { luce: "\u{1F4A1}", gas: "\u{1F525}", acqua: "\u{1F4A7}", internet: "\u{1F310}", telefono: "\u{1F4F1}", rifiuti: "\u{1F5D1}\uFE0F" };
    const gen = this._gen;
    const ricarica = () => this._carica(corpo, () => this.call("bollette"), (d, b) => {
      const r = d.riepilogo || {};
      const sc = d.scansione || {};
      b.appendChild(h("div", { class: "card" }, h("div", { class: "lbl", text: "Da pagare" }),
        h("div", { class: "big", text: euro(r.da_pagare || 0) }),
        h("div", { class: "kv", text: (r.n_da_pagare || 0) + ((r.n_da_pagare || 0) === 1 ? " bolletta" : " bollette") + (r.scadute ? " \u00B7 " + r.scadute + " gi\u00E0 scadute" : "") })));
      b.appendChild(h("div", { class: "list" }, this._rigaVoce("Uscite previste", "Bollette e pratiche con una scadenza in arrivo", "", () => this._foglioUscite(ricarica))));
      const cerca = h("button", { class: "btn plain" }, sc.stato === "in_corso" ? "Cerco nella posta\u2026" : "Cerca nella posta");
      cerca.disabled = sc.stato === "in_corso";
      cerca.addEventListener("click", () => {
        cerca.disabled = true;
        this.call("bollette_scansiona").then(() => {
          const ciclo = async () => {
            if (gen !== this._gen) return;
            try {
              const x = await this.call("bollette");
              if (x.scansione && x.scansione.stato === "in_corso") return setTimeout(ciclo, 4000);
              this._toast(x.scansione && x.scansione.stato === "finito" ? "Trovate " + x.scansione.trovate + " nuove bollette." : "Ricerca non riuscita.");
            } catch (e) { this._toast(e.message); }
            ricarica();
          };
          setTimeout(ciclo, 3000);
        }, (e) => { cerca.disabled = false; this._toast(e.message); });
      });
      const rileggi = h("button", { class: "btn plain" }, "Rileggi dalle mail");
      rileggi.addEventListener("click", async () => {
        rileggi.disabled = true;
        try {
          const p = await this.call("bollette_riallinea");
          const cambio = (c) => {
            const t = [c.dopo.importo !== undefined ? "importo " + euro(c.prima.importo) + " \u2192 " + euro(c.dopo.importo) : null,
              c.dopo.scadenza ? "scadenza " + dataBreve(c.dopo.scadenza) : null].filter(Boolean).join(", ");
            return "Correggo " + (c.fornitore || "bolletta") + ": " + (t || "completo i dati");
          };
          const righe = (p.corrette || []).map(cambio).concat((p.nuove || []).map((n) =>
            "Aggiungo " + [n.tipo, n.fornitore].filter(Boolean).join(" ") + ": " + euro(n.importo) + (n.scadenza ? ", scade " + dataBreve(n.scadenza) : "")));
          if (!righe.length) { this._toast("Le bollette sono gi\u00E0 in ordine."); return; }
          const si = await this._conferma({ titolo: "Aggiorno le bollette?", conferma: "Aggiorna",
            testo: "Ho riletto le mail gi\u00E0 salvate. Faccio una copia di sicurezza e cambio solo questo:", dettagli: righe });
          if (si) { await this.call("bollette_riallinea", { conferma: true }); this._toast("Bollette aggiornate."); ricarica(); }
        } catch (e) { this._toast(e.message); } finally { rileggi.disabled = false; }
      });
      b.appendChild(h("div", { class: "btn-row" }, cerca, rileggi));
      for (const o of d.avvisi_risparmio || []) {
        b.appendChild(h("div", { class: "note", role: "note", text: "Offerta " + o.nome + ": a occhio risparmieresti circa " + euro(o.esito.risparmio_annuo) + " all'anno (oltre la tua soglia di " + euro(d.soglia_risparmio) + ")." }));
      }
      const el = d.bollette || [];
      if (!el.length) b.appendChild(this._msg(sc.stato === "mai" || !sc.stato ? "Non ho ancora cercato le bollette: tocca «Cerca nella posta»." : "Nessuna bolletta trovata."));
      else b.appendChild(h("div", { class: "list" }, el.map((x) => {
        const g = x.giorni;
        const cls = x.stato === "pagata" ? "ok" : g !== null && g < 0 ? "danger" : g !== null && g <= 7 ? "warn" : "";
        const sotto = [x.scadenza ? "scade " + dataBreve(x.scadenza) : null, x.consumo ? x.consumo + " " + (x.unita || "") : null,
          x.stato === "pagata" ? "pagata" : null].filter(Boolean).join(" \u00B7 ");
        return h("button", { class: "row", "aria-label": "Apri la bolletta " + x.fornitore, onclick: () => this._sheetBolletta(x, ricarica) },
          h("span", { class: "m" }, h("span", { class: "tt", text: x.fornitore + " \u00B7 " + x.tipo }), h("span", { class: "ss", text: sotto }),
            (x.anomalie || []).length ? h("span", { class: "chips" }, x.anomalie.map((a) => h("span", { class: "badge " + (a.gravita === "alta" ? "danger" : a.gravita === "media" ? "warn" : "tint"), text: a.titolo }))) : null),
          h("span", { class: "badge " + cls, text: euro(x.importo) }));
      })));
      // costo per unita' e confronto con un'offerta
      for (const t of r.per_tipo || []) {
        if (t.unitario_ultimo) b.appendChild(h("div", { class: "kv", text: t.tipo + ": " + t.unitario_ultimo.toFixed(3).replace(".", ",") + " \u20AC per unit\u00E0 nell'ultima bolletta" +
          (t.variazione !== null ? " (" + (t.variazione > 0 ? "+" : "") + t.variazione.toString().replace(".", ",") + "% dalla prima)" : "") }));
      }
      this._offerteSalvate(b, d.offerte || [], d.soglia_risparmio, ricarica);
      this._contrattoScheda(b, d.contratti || {}, ricarica);
      this._confrontoMercato(b);
      this._confrontoOfferta(b, ricarica);
      b.appendChild(h("div", { class: "kv", style: "text-align:center;opacity:.6;font-size:.75em", text: "Versione " + VERSIONE_APP }));
    }, "wallet_bollette");
    ricarica();
  }

  /* Uscite previste: bollette da pagare e pratiche aperte con importo e scadenza, dalle piu' vicine (senza doppioni). */
  _foglioUscite(ricarica) {
    this._foglio("Uscite previste", (cp, chiudi) => {
      cp.appendChild(this._spinner());
      this.call("pagamenti_prossimi", { limite: 40 }).then((d) => {
        clear(cp);
        const voci = (d && d.voci) || [];
        if (!voci.length) { cp.appendChild(this._msg("Niente da pagare nei prossimi giorni.")); return; }
        const lista = voci.filter((v) => v.fonte === "pratica").map((v) => v.id);
        cp.appendChild(h("div", { class: "list" }, voci.map((v) => {
          const quando = v.scadenza ? (v.giorni !== null && v.giorni < 0 ? "scaduta il " : "scade ") + dataBreve(v.scadenza) : "";
          const sotto = [quando, v.mittente].filter(Boolean).join(" \u00B7 ");
          const apri = v.fonte === "bolletta" ? () => { chiudi(); this._sheetBolletta(v.bolletta, ricarica); } : () => { chiudi(); this._apriDettaglio(v.id, lista); };
          return this._rigaVoce(v.titolo || "(senza titolo)", sotto, euro(v.importo), apri, v.fonte === "pratica" ? v.id : null);
        })));
      }, (e) => { clear(cp); cp.appendChild(this._msg(e.message, true)); });
    });
  }

  _sheetBolletta(x, ricarica) {
    const chiudi = () => clear(this._overlay);
    const vai = (fn, ok) => { chiudi(); this._azione(document.createElement("button"), fn, ok, ricarica); };
    const bt = [];
    /* Cambio di stato: prima una conferma, poi un avviso con "Annulla" che rimette lo stato di prima. */
    const cambiaStato = async (nuovo, titolo, conferma, testo, msg) => {
      const si = await this._conferma({ titolo, conferma, testo, dettagli: [(x.fornitore || "") + " \u00B7 " + (x.oggetto || "")] });
      if (!si) { this._sheetBolletta(x, ricarica); return; }
      const prima = x.stato || "da_pagare";
      this._azione(document.createElement("button"), () => this.call("bolletta_stato", { id: x.id, stato: nuovo }), "", () => {
        this._toastConAnnulla(msg, () => this.call("bolletta_stato", { id: x.id, stato: prima }).then(() => { this._toast("Rimessa com'era."); ricarica(); }));
        ricarica();
      });
    };
    if (x.stato !== "pagata") bt.push(h("button", { class: "btn primary", onclick: () => cambiaStato("pagata", "Segnare come pagata?", "Segna come pagata", "La tolgo dalle bollette da pagare. Non faccio nessun pagamento: tiene solo il conto.", "Segnata come pagata.") }, "Segna come pagata"));
    else bt.push(h("button", { class: "btn plain", onclick: () => vai(() => this.call("bolletta_stato", { id: x.id, stato: "da_pagare" }), "Rimessa da pagare.") }, "Rimetti da pagare"));
    bt.push(h("button", { class: "btn plain", onclick: async () => {
      chiudi();
      const si = await this._conferma({ titolo: "Salvare gli allegati?", conferma: "Salva",
        testo: "Salvo una copia degli allegati sul Raspberry, in ordine per anno e tipo. La mail resta dov'\u00E8.", dettagli: [x.fornitore + " \u00B7 " + (x.oggetto || "")] });
      if (si) this._azione(document.createElement("button"), () => this.call("bolletta_archivia", { id: x.id, conferma: true }), "Allegati salvati.", ricarica);
    } }, x.archiviata ? "Salva di nuovo gli allegati" : "Salva gli allegati"));
    bt.push(h("button", { class: "btn plain", onclick: () => cambiaStato("ignorata", "Non è una bolletta?", "Nascondi", "La nascondo dall'elenco delle bollette. Non cancello la mail.", "Bolletta nascosta.") }, "Non \u00E8 una bolletta"));
    if (x.msg_key) bt.push(h("button", { class: "btn plain", onclick: () => { chiudi(); this._apriDettaglio("m:" + x.msg_key); } }, "Apri la mail"));
    bt.push(h("button", { class: "btn plain", onclick: chiudi }, "Chiudi"));
    const righe = [x.oggetto, x.importo !== null ? "Importo: " + euro(x.importo) : null, x.scadenza ? "Scadenza: " + dataBreve(x.scadenza) : null,
      x.periodo_dal && x.periodo_al ? "Periodo: " + dataBreve(x.periodo_dal) + " \u2013 " + dataBreve(x.periodo_al) : null,
      x.consumo ? "Consumo: " + x.consumo + " " + (x.unita || "") : null].filter(Boolean);
    const an = x.anomalie || [];
    const blocchi = an.map((a) => h("div", { class: "note", role: "note" }, h("span", { class: "badge " + (a.gravita === "alta" ? "danger" : a.gravita === "media" ? "warn" : "tint"), text: a.titolo }), " " + a.testo));
    const reclamo = h("div", { class: "kv", "aria-live": "polite" });
    const mostraReclamo = (testo) => {
      clear(reclamo);
      const ta = h("textarea", { class: "field", rows: "9", readonly: "readonly", "aria-label": "Bozza di reclamo" });
      ta.value = testo;
      const copia = h("button", { class: "btn plain" }, "Copia");
      copia.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(testo); this._toast("Bozza copiata."); } catch (e) { ta.select(); this._toast("Selezionata: copiala a mano."); }
      });
      reclamo.appendChild(ta);
      reclamo.appendChild(h("div", { class: "kv", text: "Non l'ho inviata: copiala e mandala tu dal tuo programma di posta." }));
      reclamo.appendChild(h("div", { class: "btn-row" }, copia));
    };
    if (an.length) {
      const prepara = h("button", { class: "btn plain" }, x.reclamo ? "Rifai la bozza di reclamo" : "Prepara una bozza di reclamo");
      prepara.addEventListener("click", async () => {
        const si = await this._conferma({ titolo: "Preparare la bozza di reclamo?", conferma: "Prepara", testo: "Scrivo il testo da copiare. Non lo invio a nessuno.", dettagli: [x.fornitore || x.oggetto || ""] });
        if (!si) { this._sheetBolletta(x, ricarica); return; }
        prepara.disabled = true;
        this.call("bolletta_reclamo", { id: x.id, conferma: true }).then((r) => { x.reclamo = r.testo; this._sheetBolletta(x, ricarica); },
          (e) => { prepara.disabled = false; this._toast(e.message); });
      });
      bt.unshift(prepara);
      if (x.reclamo) mostraReclamo(x.reclamo);
    }
    const sheet = h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": "Bolletta" },
      h("h2", { text: x.fornitore + " \u00B7 " + x.tipo }), righe.map((t) => h("div", { class: "kv", text: t })), blocchi, reclamo, h("div", { class: "btn-row" }, bt));
    clear(this._overlay);
    this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(); } }, sheet));
  }

  _offerteSalvate(b, offerte, soglia, ricarica) {
    if (!offerte.length) return;
    const lista = h("div", { class: "list" }, offerte.map((o) => {
      const e = o.esito;
      const testo = !e ? "Non ho abbastanza bollette per il confronto." : e.risparmio_annuo > 0 ? "Risparmieresti circa " + euro(e.risparmio_annuo) + " all'anno" + (e.risparmio_annuo > soglia ? "" : " (sotto la tua soglia)") : "Spenderesti circa " + euro(-e.risparmio_annuo) + " in pi\u00F9 all'anno";
      const del = h("button", { class: "btn plain", "aria-label": "Elimina l'offerta " + o.nome }, "Elimina");
      del.addEventListener("click", async () => {
        const si = await this._conferma({ titolo: "Eliminare l'offerta?", conferma: "Elimina", testo: "La tolgo dall'elenco delle offerte che tengo d'occhio.", dettagli: [o.nome] });
        if (si) this._azione(del, () => this.call("offerta_elimina", { id: o.id, conferma: true }), "Offerta eliminata.", ricarica);
      });
      return h("div", { class: "kv" }, h("strong", { text: o.nome + " \u00B7 " + o.tipo }), " " + testo + " ", o.quando ? h("div", { class: "note", text: o.quando.frase }) : null, del);
    }));
    b.appendChild(h("section", { class: "card", "aria-label": "Offerte che tengo d'occhio" }, h("div", { class: "lbl", text: "Offerte che tengo d'occhio" }), lista));
  }

  _contrattoScheda(b, contratti, ricarica) {
    const tipo = h("select", { class: "search", "aria-label": "Fornitura del contratto" }, h("option", { value: "luce" }, "Luce"), h("option", { value: "gas" }, "Gas"));
    const fine = h("input", { class: "search", type: "date", "aria-label": "Scadenza del contratto o del prezzo bloccato" });
    const penale = h("input", { class: "search", type: "text", inputmode: "decimal", placeholder: "Penale se esci prima (euro), 0 se non c'\u00E8", "aria-label": "Penale di uscita" });
    const preavviso = h("input", { class: "search", type: "text", inputmode: "numeric", placeholder: "Preavviso in giorni, es. 30", "aria-label": "Preavviso in giorni" });
    const bloccato = h("input", { type: "checkbox", "aria-label": "Prezzo bloccato fino alla scadenza" });
    const num = (v) => parseFloat(String(v).replace(",", "."));
    const riempi = () => {
      const c = contratti[tipo.value] || {};
      fine.value = c.fine || ""; penale.value = c.penale ? String(c.penale).replace(".", ",") : ""; preavviso.value = c.preavviso ? String(c.preavviso) : ""; bloccato.checked = !!c.bloccato;
    };
    tipo.addEventListener("change", riempi);
    riempi();
    const salva = h("button", { class: "btn plain" }, "Salva a mano");
    salva.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Salvare i dati del contratto?", conferma: "Salva", testo: "Al posto di quelli letti dalle bollette. Li uso solo per dirti se e quando conviene cambiare fornitore.",
        dettagli: [tipo.value + (fine.value ? " \u00B7 fino al " + fine.value : "") + (penale.value ? " \u00B7 penale " + penale.value + " \u20AC" : "")] });
      if (si) this._azione(salva, () => this.call("contratto_salva", { tipo: tipo.value, fine: fine.value || null, penale: num(penale.value || "0") || 0, preavviso: parseInt(preavviso.value || "30", 10) || 30, bloccato: bloccato.checked, conferma: true }), "Contratto salvato.", ricarica);
    });
    const dataIt = (iso) => { const d = parseData(iso); return d ? d.toLocaleDateString("it-IT", { day: "numeric", month: "long", year: "numeric" }) : iso; };
    const righe = ["luce", "gas"].filter((t) => contratti[t]).map((t) => {
      const c = contratti[t];
      const pezzi = [c.fine ? "scade il " + dataIt(c.fine) : "scadenza non trovata",
        c.penale ? "penale " + euro(c.penale) : "nessuna penale",
        "preavviso " + (c.preavviso || 30) + " giorni",
        c.bloccato ? "prezzo bloccato" : "prezzo non bloccato"];
      const fonte = c.origine === "manuale" ? "scritto da te" : "letto dalla bolletta" + (c.fornitore ? " " + c.fornitore : "") + (c.bolletta ? " del " + dataBreve(c.bolletta) : "");
      return h("div", { class: "kv" }, h("strong", { text: (t === "luce" ? "Luce" : "Gas") + ": " }), pezzi.join(" \u00B7 "), h("div", { class: "kv", text: fonte }));
    });
    const stato = h("div", {}, righe.length ? righe : h("div", { class: "kv", text: "Non ho ancora trovato scadenza e penale nelle tue bollette." }));
    const cerca = h("button", { class: "btn plain" }, "Cerca nelle bollette");
    cerca.addEventListener("click", () => this._azione(cerca, () => this.call("contratto_rileva", {}), "Ho riletto le bollette.", ricarica));
    const manuale = h("div", {}, tipo, fine, penale, preavviso, h("label", { class: "kv" }, bloccato, " Prezzo bloccato fino alla scadenza"), h("div", { class: "btn-row" }, salva));
    manuale.hidden = true;
    const apri = h("button", { class: "link", "aria-expanded": "false" }, "Correggi a mano");
    apri.addEventListener("click", () => { manuale.hidden = !manuale.hidden; apri.setAttribute("aria-expanded", manuale.hidden ? "false" : "true"); });
    b.appendChild(h("section", { class: "card", "aria-label": "Il mio contratto" }, h("div", { class: "lbl", text: "Il mio contratto" }),
      h("div", { class: "kv", text: "Scadenza, penale e preavviso li leggo dalle tue bollette: mi servono per dirti se conviene cambiare adesso o aspettare." }),
      stato, h("div", { class: "btn-row" }, cerca, apri), manuale));
    // prima volta senza dati: li cerco da solo
    if (!righe.length && !this._contrattoCercato) {
      this._contrattoCercato = true;
      this.call("contratto_rileva", {}).then((r) => { if (r && r.contratti && Object.keys(r.contratti).length) ricarica(); }, () => {});
    }
  }

  /* Grafico a barre doppie: consumi (kWh) e spesa (euro) mese per mese sugli ultimi 12 mesi, con la curva a campana dei consumi. */
  _graficoConsumi(g) {
    const NS = "http://www.w3.org/2000/svg";
    const el = (tag, at, parent, txt) => {
      const e = document.createElementNS(NS, tag);
      for (const k of Object.keys(at || {})) e.setAttribute(k, String(at[k]));
      if (txt !== undefined) e.textContent = txt;
      if (parent) parent.appendChild(e);
      return e;
    };
    const mesi = g.mesi || [];
    if (!mesi.length) return null;
    const W = 340, H = 210, L = 34, R = 34, T = 24, B = 26;
    const pw = W - L - R, ph = H - T - B;
    const maxK = Math.max(1, ...mesi.map((m) => Math.max(m.kwh || 0, m.curva || 0))) * 1.1;
    const conEuro = mesi.some((m) => m.euro !== null && m.euro !== undefined);
    const maxE = conEuro ? Math.max(1, ...mesi.map((m) => m.euro || 0)) * 1.1 : 1;
    const svg = el("svg", { viewBox: "0 0 " + W + " " + H, width: "100%", role: "img", preserveAspectRatio: "xMidYMid meet",
      "aria-label": "Consumi e spesa degli ultimi 12 mesi, con la curva a campana dei consumi. Picco a " + mesi.reduce((a, m) => (m.kwh > a.kwh ? m : a), mesi[0]).mese + "." });
    el("title", {}, svg, "Consumi e spesa per mese");
    const y = (v, max) => T + ph - (v / max) * ph;
    for (let i = 0; i <= 3; i++) {  // linee guida
      const yy = T + (ph * i) / 3;
      el("line", { x1: L, x2: W - R, y1: yy, y2: yy, stroke: "currentColor", "stroke-opacity": i === 3 ? 0.35 : 0.12, "stroke-width": 1 }, svg);
    }
    const nl = (v) => Number(v).toLocaleString("it-IT", { maximumFractionDigits: 0 });
    el("text", { x: L - 4, y: T + 8, "text-anchor": "end", "font-size": 10, fill: "currentColor", "fill-opacity": 0.7 }, svg, nl(maxK));
    el("text", { x: L - 4, y: T + ph + 3, "text-anchor": "end", "font-size": 10, fill: "currentColor", "fill-opacity": 0.7 }, svg, "0");
    el("text", { x: L - 4, y: T - 4, "text-anchor": "end", "font-size": 9, fill: "var(--accent)" }, svg, "kWh");
    if (conEuro) {
      el("text", { x: W - R + 4, y: T + 8, "text-anchor": "start", "font-size": 10, fill: "currentColor", "fill-opacity": 0.7 }, svg, nl(maxE));
      el("text", { x: W - R + 4, y: T - 4, "text-anchor": "start", "font-size": 9, fill: "#D9822B" }, svg, "\u20AC");
    }
    const slot = pw / mesi.length, bw = Math.min(11, slot / 2 - 1);
    const lett = ["G", "F", "M", "A", "M", "G", "L", "A", "S", "O", "N", "D"];
    const punti = [];
    mesi.forEach((m, i) => {
      const cx = L + slot * i + slot / 2, reale = m.reale !== false;
      const kh = (Math.max(0, m.kwh) / maxK) * ph;
      el("rect", { x: cx - bw - 0.5, y: T + ph - kh, width: bw, height: kh, rx: 2, fill: "var(--accent)", "fill-opacity": reale ? 1 : 0.4,
        stroke: reale ? "none" : "var(--accent)", "stroke-dasharray": reale ? "" : "3 2" }, svg);
      if (conEuro && m.euro !== null && m.euro !== undefined) {
        const eh = (Math.max(0, m.euro) / maxE) * ph;
        el("rect", { x: cx + 0.5, y: T + ph - eh, width: bw, height: eh, rx: 2, fill: "#D9822B", "fill-opacity": reale ? 1 : 0.4,
          stroke: reale ? "none" : "#D9822B", "stroke-dasharray": reale ? "" : "3 2" }, svg);
      }
      el("text", { x: cx, y: H - 12, "text-anchor": "middle", "font-size": 10, fill: "currentColor", "fill-opacity": 0.8 }, svg, lett[parseInt(m.mese.slice(5, 7), 10) - 1]);
      if (i === 0 || m.mese.slice(5, 7) === "01") el("text", { x: cx, y: H - 2, "text-anchor": "middle", "font-size": 8, fill: "currentColor", "fill-opacity": 0.55 }, svg, m.mese.slice(0, 4));
      punti.push((cx).toFixed(1) + "," + y(m.curva || 0, maxK).toFixed(1));
    });
    el("polyline", { points: punti.join(" "), fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
    const sw = (c, t, tratteggio) => h("span", { style: "display:inline-flex;align-items:center;gap:4px;margin-right:12px" },
      h("span", { "aria-hidden": "true", style: "display:inline-block;width:12px;height:" + (tratteggio === "linea" ? "3px;background:currentColor" : "10px;border-radius:2px;background:" + c) }), t);
    const legenda = h("div", { class: "kv", style: "display:flex;flex-wrap:wrap;margin-top:4px" }, sw("var(--accent)", "Consumi (kWh)"));
    if (conEuro) legenda.appendChild(sw("#D9822B", "Spesa (\u20AC)"));
    legenda.appendChild(sw("", "Curva a campana", "linea"));
    const nota = mesi.some((m) => m.reale === false) ? h("div", { class: "kv", text: "Le barre chiare tratteggiate sono mesi stimati con la curva." }) : null;
    const scheda = h("div", { style: "margin:8px 0" }, h("div", { class: "lbl", text: "Consumi e spesa, ultimi 12 mesi" }), svg, legenda, nota,
      conEuro ? h("div", { class: "kv", text: "La spesa del mese \u00E8 calcolata con i prezzi della tua ultima bolletta (canone TV compreso da gennaio a ottobre)." }) : null);
    return scheda;
  }

  /* Confronto automatico con le offerte del mercato (ARERA), voce per voce, per il contratto che scegli. */
  _confrontoMercato(b) {
    const scelta = h("select", { "aria-label": "Contratto da confrontare" });
    const esito = h("div", { class: "kv", "aria-live": "polite" });
    const vai = h("button", { class: "btn primary" }, "Confronta con il mercato");
    const grid = "display:grid;grid-template-columns:minmax(0,1.5fr) 1fr 1fr 1fr;gap:2px 8px;font-size:.85em;padding:4px 0;border-top:1px solid rgba(128,128,128,.25);";
    const cella = (t, st) => h("span", { style: "text-align:right;white-space:nowrap;" + (st || ""), text: t });
    const segno = (v) => (v > 0 ? "+" : v < 0 ? "\u2212" : "") + euro(Math.abs(v));
    const n0 = (x) => Number(x || 0).toLocaleString("it-IT", { maximumFractionDigits: 0 });
    const frase = (c, unita) => {
      const u = (unita || "kwh").replace("kwh", "kWh").replace("smc", "Smc");
      if (c.origine === "grafico") return "Consumo annuo letto dal grafico della bolletta: " + n0(c.annuo) + " " + u + ".";
      if (c.origine === "grafico_stimato") return "Nel grafico ho " + c.reali + " mesi di consumi reali: gli altri " + c.stimati + " li ho stimati con una curva a campana con il picco in estate. Consumo annuo circa " + n0(c.annuo) + " " + u + ".";
      if (c.origine === "bolletta") return "Consumo annuo indicato in bolletta: " + n0(c.annuo) + " " + u + ".";
      return "Consumo annuo ricavato dalle tue bollette: " + n0(c.annuo) + " " + u + ".";
    };
    const mostra = (r) => {
      clear(esito);
      esito.appendChild(h("p", { text: frase(r.consumo, r.consumo.unita) + " Oggi spendi circa " + euro(r.attuale_annuo) + " all'anno. Ho valutato " + r.valutate +
        " offerte a prezzo fisso per la casa, senza quelle con pannello solare." + (r.stimato ? " Non ho letto le voci della bolletta: la ripartizione \u00E8 una stima." : "") }));
      if (r.grafico) { const gr = this._graficoConsumi(r.grafico); if (gr) esito.appendChild(gr); }
      if (!r.offerte.length) esito.appendChild(h("div", { class: "note", role: "note", text: "Nessuna offerta adatta trovata." }));
      for (const o of r.offerte) {
        const carta = h("div", { class: "card", style: "padding:var(--sp-3) var(--sp-4);background:var(--bg)" });
        carta.appendChild(h("div", { style: "display:flex;justify-content:space-between;gap:8px" },
          h("strong", { text: (o.nome || "Offerta") + (o.venditore ? " \u00B7 " + o.venditore : "") }),
          h("strong", { style: "white-space:nowrap;color:" + (o.risparmio_annuo > 0 ? "var(--accent)" : "inherit"), text: (o.risparmio_annuo > 0 ? "\u2212" : "+") + euro(Math.abs(o.risparmio_annuo)) + "/anno" })));
        carta.appendChild(h("div", { style: grid + "border-top:none;opacity:.7;font-size:.75em;text-transform:uppercase" }, h("span", { text: "Voce" }), cella("Oggi"), cella("Offerta"), cella("Diff.")));
        for (const x of o.righe) carta.appendChild(h("div", { style: grid }, h("span", { text: x.voce }), cella(euro(x.attuale)), cella(euro(x.nuova)),
          cella(x.diff === 0 ? "uguale" : segno(x.diff), x.diff < 0 ? "color:var(--accent)" : "")));
        carta.appendChild(h("div", { style: grid + "font-weight:700" }, h("span", { text: "Totale" }), cella(euro(r.attuale_annuo)), cella(euro(o.totale_nuovo)), cella(segno(o.totale_nuovo - r.attuale_annuo))));
        if (o.quando) carta.appendChild(h("div", { class: "note", role: "note", text: o.quando.frase }));
        carta.appendChild(h("div", { class: "kv", text: "Cambia solo la materia prima: costi di sistema e altri costi sono regolati e uguali per tutti; le imposte seguono l'IVA." +
          (o.fine ? " Offerta valida fino al " + o.fine.split("-").reverse().join("/") + "." : "") }));
        if (o.url && /^https?:\/\//.test(o.url)) carta.appendChild(h("a", { class: "link", href: o.url, target: "_blank", rel: "noopener noreferrer", text: "Vedi l'offerta" }));
        esito.appendChild(carta);
      }
    };
    const esegui = (giri) => {
      this.call("offerte_mercato", { contratto: scelta.value }).then((r) => {
        if (r && r.in_attesa) {
          if (giri > 0) { esito.textContent = "Sto scaricando le offerte dal Portale ARERA\u2026"; setTimeout(() => esegui(giri - 1), 6000); return; }
          vai.disabled = false;
          esito.textContent = "Il download non \u00E8 ancora finito. Riprova tra qualche minuto.";
          return;
        }
        vai.disabled = false; mostra(r);
      }, (e) => { vai.disabled = false; clear(esito); esito.appendChild(this._msg(e.message, true)); });
    };
    vai.addEventListener("click", () => { vai.disabled = true; esito.textContent = "Confronto in corso\u2026"; esegui(20); });
    const etichetta = (c) => (c.fornitore || "Fornitore") + " \u00B7 " + c.tipo + (/^\d{5,}$/.test(c.id) ? " \u00B7 conto \u2026" + c.id.slice(-4) : "") +
      (c.importo != null ? " \u00B7 ultima " + euro(c.importo) : "");
    scelta.hidden = true;
    this.call("mercato_contratti", {}).then((r) => {
      const lista = (r && r.contratti) || [];
      for (const c of lista) scelta.appendChild(h("option", { value: c.id }, etichetta(c)));
      scelta.hidden = lista.length < 2;
      vai.disabled = lista.length === 0;
      if (!lista.length) esito.textContent = "Non ho ancora bollette di luce o gas da confrontare.";
    }, () => {});
    b.appendChild(h("section", { class: "card", "aria-label": "Confronto con il mercato" },
      h("div", { class: "lbl", text: "Confronto con il mercato" }),
      h("div", { class: "kv", text: "Cerco nel Portale Offerte ARERA le offerte a prezzo fisso e le confronto con il tuo contratto, voce per voce. Consumi e costi li leggo dalla tua ultima bolletta." }),
      scelta, h("div", { class: "btn-row" }, vai), esito));
  }

  _confrontoOfferta(b, ricarica) {
    const tipo = h("select", { "aria-label": "Tipo di fornitura" }, h("option", { value: "luce" }, "Luce (\u20AC/kWh)"), h("option", { value: "gas" }, "Gas (\u20AC/Smc)"));
    const prezzo = h("input", { class: "search", type: "text", inputmode: "decimal", placeholder: "Prezzo all-in per unit\u00E0, es. 0,24", "aria-label": "Prezzo per unit\u00E0" });
    const quota = h("input", { class: "search", type: "text", inputmode: "decimal", placeholder: "Quota fissa al mese, es. 8", "aria-label": "Quota fissa mensile" });
    const esito = h("div", { class: "kv", "aria-live": "polite" });
    const vai = h("button", { class: "btn primary" }, "Calcola");
    const num = (v) => parseFloat(String(v).replace(",", "."));
    vai.addEventListener("click", () => {
      clear(esito);
      vai.disabled = true;
      this.call("bollette_confronta", { tipo: tipo.value, prezzo: num(prezzo.value), quota_mensile: num(quota.value || "0") }).then((r) => {
        vai.disabled = false;
        const ris = r.risparmio_annuo;
        esito.appendChild(h("p", { text: "Con le tue bollette (" + r.bollette + ") consumi circa " + r.consumo_annuo.toString().replace(".", ",") + " " + (r.unita || "") + " all'anno. " +
          "Oggi spendi circa " + euro(r.attuale_annuo) + ", con l'offerta " + euro(r.nuovo_annuo) + ": " + (ris > 0 ? "risparmi circa " + euro(ris) : "spenderesti " + euro(-ris) + " in pi\u00F9") + " all'anno." +
          (r.stimato ? " Stima approssimativa: non ho letto i periodi di fatturazione." : "") }));
        if (r.quando) esito.appendChild(h("div", { class: "note", role: "note", text: r.quando.frase }));
        esito.appendChild(h("div", { class: "kv", text: "Usa il prezzo comprensivo di imposte e oneri, come lo mostra l'offerta. Controlla anche durata e penali." }));
        const salva = h("button", { class: "btn plain" }, "Tieni d'occhio questa offerta");
        salva.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Salvare l'offerta?", conferma: "Salva", testo: "La confronto con le tue bollette e te ne parlo nel briefing solo se fa risparmiare oltre la soglia che hai scelto.",
            dettagli: [tipo.value + " \u00B7 " + prezzo.value + " per unit\u00E0" + (quota.value ? " + " + quota.value + " al mese" : "")] });
          if (si) this._azione(salva, () => this.call("offerta_salva", { tipo: tipo.value, prezzo: num(prezzo.value), quota_mensile: num(quota.value || "0"), conferma: true }), "Offerta salvata.", ricarica);
        });
        esito.appendChild(h("div", { class: "btn-row" }, salva));
      }, (e) => { vai.disabled = false; esito.appendChild(this._msg(e.message, true)); });
    });
    b.appendChild(h("section", { class: "card", "aria-label": "Confronto con un'offerta" },
      h("div", { class: "lbl", text: "Confronta un'offerta" }),
      h("div", { class: "kv", text: "Inserisci il prezzo di un'offerta che hai visto: calcolo quanto cambierebbe la spesa in un anno." }),
      tipo, prezzo, quota, h("div", { class: "btn-row" }, vai), esito));
  }

  /* "Spese per voce": per ogni voce nome, barra (speso su budget, o su mese scorso se non c'e' budget) e importi.
     Mese contro mese scorso, oppure dall'inizio dell'anno contro lo stesso tratto dell'anno scorso. */
  _tabellaSpese(conf, anno, bud, alterna, inCorso) {
    const n0 = (x) => Number(x || 0).toLocaleString("it-IT", { maximumFractionDigits: 0 });
    const sopra = (r) => r.budget && r.cur > r.budget + 0.005;
    const num = (t, cls) => h("span", { class: "n" + (cls ? " " + cls : ""), text: t });
    const riga = (r, figlia) => h("div", { class: "trow" + (figlia ? " figlia" : "") },
      h("span", { class: "v", text: (r.figli && r.figli.length ? "\u203A " : "") + r.nome }),
      num(n0(r.cur), sopra(r) ? "over" : ""), num(n0(r.prec)), num(r.budget ? n0(r.budget) : "\u2013"));
    const blocco = h("section", { class: "sec" });
    const periodo = h("div", { class: "seg", role: "group", "aria-label": "Periodo" },
      h("button", { class: "pill", "aria-pressed": anno ? "false" : "true", onclick: () => { if (anno) alterna(); } }, "Mese"),
      h("button", { class: "pill", "aria-pressed": anno ? "true" : "false", onclick: () => { if (!anno) alterna(); } }, inCorso ? "Carico\u2026" : "Da inizio anno"));
    blocco.appendChild(h("div", { class: "eyebrow", text: "Spese per voce" }));
    blocco.appendChild(periodo);
    blocco.appendChild(h("div", { class: "kv", style: "padding:0 4px", text: anno
      ? "Da inizio anno (" + giornoMese(conf.cur.dal) + " \u2013 " + giornoMese(conf.cur.al) + "), contro lo stesso tratto dell'anno scorso"
      : "Dal " + giornoMese(conf.cur.dal) + " al " + giornoMese(conf.cur.al) + ", contro il mese scorso" }));
    const lista = h("div", { class: "tabella", role: "table" });
    blocco.appendChild(lista);
    lista.appendChild(h("div", { class: "trow th" }, h("span", { class: "v", text: "Voce" }), num(anno ? "Anno" : "Mese"), num("Prima"), num("Budget")));
    for (const r of conf.righe) {
      const el = riga(r, false);
      lista.appendChild(el);
      if (r.figli && r.figli.length) {
        const sotto = h("div", {}, r.figli.map((f) => riga({ nome: f.nome, cur: f.cur, prec: f.prec, budget: null, figli: [] }, true)));
        sotto.hidden = true;
        el.style.cursor = "pointer";
        el.setAttribute("role", "button");
        el.setAttribute("aria-label", "Mostra il dettaglio di " + r.nome);
        el.addEventListener("click", () => { sotto.hidden = !sotto.hidden; });
        lista.appendChild(sotto);
      }
    }
    const t = conf.totale || {};
    lista.appendChild(h("div", { class: "trow tot" }, h("span", { class: "v", text: "Totale" }),
      num(n0(t.cur), t.budget && t.cur > t.budget ? "over" : ""), num(n0(t.prec)), num(t.budget ? n0(t.budget) : "\u2013")));
    if (bud && bud.n) blocco.appendChild(h("div", { class: "kv", style: "padding:0 4px", text: anno
      ? "Budget da inizio anno: limiti annuali divisi per 12 e moltiplicati per i mesi trascorsi. Tocca una voce con \u203A per le categorie."
      : "Budget: limiti annuali di Wallet divisi per 12 (" + bud.n + " budget). Tocca una voce con \u203A per le categorie." }));
    return blocco;
  }

  /* -- Dettaglio pratica ------------------------------------------------ */
  _viewDettaglio(id, dest) {
    dest = dest || this._content;
    const box = h("div", { class: "page" });
    const nb = dest === this._content ? this._barraNav() : null; if (nb) dest.appendChild(nb);
    dest.appendChild(box);
    const ricarica = () => this._carica(box, () => this.call("pratica", { id }), (p, b) => this._disegnaPratica(p || {}, b, id, ricarica));
    ricarica();
  }

  /* Corpo mail leggibile: via i link lunghi (restano il dominio) e le righe vuote a raffica. */
  _pulisciCorpo(t) {
    t = String(t || "");
    const dom = (u) => { const m = /^https?:\/\/([^\/\s?#]+)/i.exec(u); return m ? m[1].replace(/^www\./, "") : "link"; };
    t = t.replace(/\[\s*(https?:\/\/[^\]\s]+)\s*\]/gi, (_x, u) => "(" + dom(u) + ")");
    t = t.replace(/https?:\/\/[^\s)>\]]{25,}/gi, (u) => "(" + dom(u) + ")");
    t = t.replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
    return t;
  }

  /* -- Dettaglio di una mail che non e' una pratica ------------------------ */
  _viewMail(key, dest) {
    dest = dest || this._content;
    const box = h("div", { class: "page" });
    const nb = dest === this._content ? this._barraNav() : null; if (nb) dest.appendChild(nb);
    dest.appendChild(box);
    this._carica(box, () => this.call("mail_dettaglio", { key }), (m, b) => {
      m = m || {};
      if (!nb) b.appendChild(h("button", { class: "back", "aria-label": "Torna all'elenco", onclick: () => this._chiudiDettaglio() }, icon("indietro", 22), "Indietro"));
      b.appendChild(h("h1", { text: m.oggetto || "(senza oggetto)" }));
      b.appendChild(h("div", { class: "chips" }, m.rimbalzo
        ? h("span", { class: "badge danger", text: "Non consegnata" })
        : h("span", { class: "badge tint", text: (m.etichetta || "") })));
      if (m.rimbalzo) b.appendChild(h("div", { class: "note", role: "note", text: (m.rimbalzo.destinatario ? "A " + m.rimbalzo.destinatario + ": " : "") + (m.rimbalzo.motivo || "") + (m.rimbalzo.codice ? " (codice " + m.rimbalzo.codice + ")" : "") }));
      b.appendChild(h("section", { class: "card", "aria-label": "Email" },
        h("div", { class: "kv", text: "Da: " + (m.da || "") + (m.da_addr ? " <" + m.da_addr + ">" : "") }),
        m.ricevuta ? h("div", { class: "kv", text: "Ricevuta: " + dataBreve(m.ricevuta) }) : null,
        h("pre", { class: "body", text: this._pulisciCorpo(m.corpo) || "(testo non disponibile)" })));
      this._sezioneAllegati(b, m, key);
      const cestina = h("button", { class: "btn danger" }, "Cestina");
      cestina.addEventListener("click", async () => {
        const si = await this._conferma({ titolo: "Spostare nel cestino?", pericolo: true, conferma: "Sposta nel cestino",
          testo: "L'email va in «Posta eliminata» di Outlook. Non viene cancellata per sempre: la puoi recuperare da Outlook.",
          dettagli: ["Da: " + (m.da || ""), "Oggetto: " + (m.oggetto || "")] });
        if (si) this._azione(cestina, () => this.call("mail_cestina", { keys: [key], conferma: true }), "Email nel cestino.", () => this._chiudiDettaglio());
      });
      const chiedi = h("button", { class: "btn" }, "Chiedi all'assistente");
      chiedi.addEventListener("click", () => this._apriChiedi({ key, oggetto: m.oggetto }));
      const mid = String(m.message_id || "").replace(/^<|>$/g, "");
      const apple = mid
        ? h("a", { class: "btn", href: "message://%3C" + encodeURIComponent(mid) + "%3E", role: "button", "aria-label": "Apri questa mail nell'app Mail di Apple" }, "Apri in Mail")
        : h("button", { class: "btn", disabled: "true", title: "Questa mail non ha un identificativo da aprire in Mail" }, "Apri in Mail");
      const archD = h("button", { class: "btn" }, "Archivia");
      archD.addEventListener("click", () => this._archivia(archD, [key], () => this._chiudiDettaglio()));
      const noiD = h("button", { class: "btn" }, "Non mi interessa");
      noiD.addEventListener("click", () => this._nonInteressa(noiD, [key], () => this._chiudiDettaglio()));
      b.appendChild(h("div", { class: "btns" }, h("div", { class: "btn-row" }, chiedi, apple), h("div", { class: "btn-row" }, archD, noiD, cestina)));
      if (mid) b.appendChild(h("div", { class: "imp-foot", text: "«Apri in Mail» funziona se la stessa casella \u00E8 configurata nell'app Mail di Apple." }));
    });
  }

  /* -- Allegati di una mail: anteprime a richiesta, elenco, archiviazione su MEGA -- */
  _dimAllegato(n) {
    n = Number(n) || 0;
    if (n >= 1000000) return (n / 1000000).toFixed(1).replace(".", ",") + " MB";
    return Math.max(1, Math.round(n / 1000)) + " KB";
  }

  _sezioneAllegati(b, m, key) {
    const al = Array.isArray(m.allegati) ? m.allegati : [];
    const ext = Number(m.immagini_esterne) || 0;
    const arch = m.archivio || {};
    if (!al.length && !ext) return;
    const sec = h("section", { class: "card", "aria-label": "Allegati" }, h("div", { class: "lbl", text: "Allegati e immagini" }));
    if (ext) sec.appendChild(h("div", { class: "kv", text: "Immagini esterne non caricate per privacy (" + ext + ")." }));
    const imm = al.filter((a) => a.anteprima);
    if (imm.length) {
      const mostra = imm.slice(0, 6);
      const box = h("div", { class: "anteprime", "aria-live": "polite" });
      const btn = h("button", { class: "btn plain" }, "Mostra immagini (" + mostra.length + ")");
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        for (const a of mostra) {
          try {
            const r = await this.call("mail_allegato", { key, id: a.id });
            box.appendChild(h("img", { src: r.data_url, alt: a.nome || "Immagine", loading: "lazy" }));
          } catch (e) { box.appendChild(h("div", { class: "kv", text: (a.nome || "Immagine") + ": " + e.message })); }
        }
        if (btn.parentNode) btn.parentNode.removeChild(btn);
      });
      sec.appendChild(h("div", { class: "btn-row" }, btn));
      sec.appendChild(box);
      if (imm.length > 6) sec.appendChild(h("div", { class: "kv", text: "Mostro le prime 6 immagini su " + imm.length + "." }));
    }
    for (const a of al.filter((x) => !x.anteprima)) sec.appendChild(h("div", { class: "kv", text: a.nome + " · " + this._dimAllegato(a.dimensione) }));
    if (al.length) {
      if (arch.stato && arch.stato.stato === "fatto") sec.appendChild(h("div", { class: "kv", text: "Archiviato su MEGA" + (arch.stato.file ? " (" + arch.stato.file.length + " file)" : "") }));
      else if (arch.stato && arch.stato.stato === "in_corso") sec.appendChild(h("div", { class: "kv", text: "Archiviazione su MEGA in corso…" }));
      else if (arch.stato && arch.stato.stato === "errore") sec.appendChild(h("div", { class: "kv", text: "L'ultima archiviazione non è riuscita: " + (arch.stato.testo || "riprova più tardi") }));
      const bt = h("button", { class: "btn" }, "Archivia allegati");
      bt.addEventListener("click", () => this._foglioAllegati(m, key, al, arch, bt));
      sec.appendChild(h("div", { class: "btn-row" }, bt));
    }
    b.appendChild(sec);
  }

  _foglioAllegati(m, key, al, arch, btn, stato) {
    stato = stato || {};
    const chiudi = () => clear(this._overlay);
    const base = Array.isArray(arch.candidate) && arch.candidate.length ? arch.candidate
      : [{ percorso: arch.cartella || "MEGA Docs/4. Documenti", motivo: "", nuova: false }];
    const cand = base.concat(stato.extra || []);
    let sel = stato.sel !== undefined ? stato.sel : 0;
    const righe = al.map((a) => {
      const cb = h("input", { type: "checkbox", "aria-label": a.nome });
      cb.checked = stato.ids ? stato.ids.indexOf(a.id) >= 0 : !!a.proposto;
      if (a.troppo_grande) cb.disabled = true;
      return { a, cb, el: h("label", { class: "alleg-riga" }, cb,
        h("span", { text: a.nome + " · " + this._dimAllegato(a.dimensione) + (a.troppo_grande ? " (oltre 8 MB, non lo carico)" : a.inline && !a.proposto ? " (incorporata piccola)" : "") })) };
    });
    const idsAttuali = () => righe.filter((r) => r.cb.checked && !r.a.troppo_grande).map((r) => r.a.id);
    const radio = [];
    const scelte = cand.map((c, i) => {
      const rd = h("input", { type: "radio", name: "cartella-mega", "aria-label": c.percorso });
      rd.checked = i === sel;
      rd.addEventListener("click", () => { sel = i; radio.forEach((x, j) => { x.checked = j === i; }); });
      radio.push(rd);
      return h("label", { class: "alleg-riga" }, rd, h("span", {},
        h("span", { text: c.percorso + (c.nuova ? " (cartella nuova)" : "") }),
        c.motivo ? h("span", { class: "kv", style: "display:block", text: c.motivo }) : null));
    });
    const rdSfoglia = h("input", { type: "radio", name: "cartella-mega", "aria-label": "Sfoglia MEGA" });
    rdSfoglia.addEventListener("click", () => {
      this._selettoreMega("MEGA Docs",
        (perc) => {
          const extra = (stato.extra || []).concat([{ percorso: perc, motivo: "scelta da te", nuova: false }]);
          this._foglioAllegati(m, key, al, arch, btn, { ids: idsAttuali(), extra, sel: base.length + extra.length - 1 });
        },
        () => this._foglioAllegati(m, key, al, arch, btn, { ids: idsAttuali(), extra: stato.extra, sel }));
    });
    const ok = h("button", { class: "btn primary" }, "Archivia");
    ok.addEventListener("click", () => {
      const ids = idsAttuali();
      if (!ids.length) { this._toast("Scegli almeno un allegato."); return; }
      if (ids.length > 4) { this._toast("Al massimo 4 file alla volta."); return; }
      const cartella = cand[sel] && cand[sel].percorso;
      if (!cartella) { this._toast("Scegli una cartella."); return; }
      chiudi();
      this._azione(btn, () => this.call("allegati_archivia", { key, ids, cartella, conferma: true }),
        "Carico su MEGA in " + cartella + "\u2026", () => this._attendiArchivio(key, cartella));
    });
    const sheet = h("div", { class: "sheet", role: "alertdialog", "aria-modal": "true", "aria-label": "Archiviare gli allegati?" },
      h("h2", { text: "Archiviare gli allegati?" }),
      h("p", { text: "Carico una copia su MEGA. La mail resta dov'è e niente viene cancellato o sovrascritto." }),
      h("div", { class: "lbl", text: "Cartella" }),
      arch.struttura_letta === false ? h("div", { class: "kv", text: "Non riesco a leggere MEGA adesso: ti propongo le cartelle che conosco." }) : null,
      ...scelte,
      h("label", { class: "alleg-riga" }, rdSfoglia, h("span", { text: "Sfoglia MEGA…" })),
      h("div", { class: "kv", text: "Nome file: AAAA-MM_fornitore_nome. Al massimo 4 file da 8 MB." }),
      ...righe.map((r) => r.el),
      h("div", { class: "btn-row" }, h("button", { class: "btn plain", onclick: chiudi }, "Annulla"), ok));
    clear(this._overlay);
    this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(); } }, sheet));
  }

  // Selettore ad albero delle cartelle esistenti di MEGA Docs (solo lettura): onPick(percorso) o onCancel().
  _selettoreMega(inizio, onPick, onCancel) {
    const RADICE = "MEGA Docs";
    const corpo = h("div", {});
    const mostra = async (perc) => {
      clear(corpo);
      corpo.appendChild(h("div", { class: "kv", text: "Carico le cartelle…" }));
      let r;
      try { r = await this.call("mega_cartelle", { percorso: perc }); }
      catch (e) { clear(corpo); corpo.appendChild(h("div", { class: "kv", text: e.message })); r = null; }
      if (!r) return;
      clear(corpo);
      const corr = r.percorso || perc;
      corpo.appendChild(h("div", { class: "kv", text: corr }));
      if (r.letta === false) corpo.appendChild(h("div", { class: "kv", text: "Non riesco a leggere MEGA adesso: ti mostro le cartelle che conosco." }));
      const lista = h("div", { class: "list" });
      if (r.padre) lista.appendChild(h("button", { class: "btn plain", onclick: () => mostra(r.padre) }, "Su: " + r.padre.split("/").pop()));
      for (const f of (r.figli || [])) lista.appendChild(h("button", { class: "btn plain", onclick: () => mostra(f.percorso) }, f.nome));
      if (!(r.figli || []).length) lista.appendChild(h("div", { class: "kv", text: "Nessuna sottocartella." }));
      corpo.appendChild(lista);
      const usa = h("button", { class: "btn primary" }, "Usa questa cartella");
      if (corr === RADICE) { usa.disabled = true; corpo.appendChild(h("div", { class: "kv", text: "Entra in una cartella per sceglierla." })); }
      usa.addEventListener("click", () => { if (corr !== RADICE) onPick(corr); });
      corpo.appendChild(h("div", { class: "btn-row" }, h("button", { class: "btn plain", onclick: onCancel }, "Indietro"), usa));
    };
    const sheet = h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": "Sfoglia MEGA" },
      h("h2", { text: "Scegli la cartella su MEGA" }), corpo);
    clear(this._overlay);
    this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) onCancel(); } }, sheet));
    mostra(/^MEGA Docs(\/|$)/.test(inizio || "") ? inizio : RADICE);
  }

  /* ---- Documenti fotografati: foto -> PDF sul Raspberry -> copia su MEGA -> evento in calendario ------------------
     Si decide tutto qui, con una conferma sola. Finche' non tocchi "Archivia" le pagine sono file temporanei sul
     Raspberry (spariscono da sole dopo 3 ore) e niente va su MEGA o in calendario. */

  /* Rimpicciolisce la foto (lato lungo 1800 px) e, se serve, la porta in bianco e nero con il bianco della carta
     rimesso a posto: il PDF viene piu' leggibile e pesa meno. Ritorna un Blob JPEG. */
  async _docElabora(file, bn) {
    const url = URL.createObjectURL(file);
    let img;
    try {
      img = await new Promise((ok, ko) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ko(new Error("Non riesco ad aprire questa foto.")); i.src = url; });
    } finally { URL.revokeObjectURL(url); }
    const w = img.naturalWidth, hh = img.naturalHeight;
    if (!w || !hh) throw new Error("Questa foto sembra vuota.");
    const s = Math.min(1, 1800 / Math.max(w, hh));
    const cw = Math.max(1, Math.round(w * s)), ch = Math.max(1, Math.round(hh * s));
    const cv = document.createElement("canvas");
    cv.width = cw; cv.height = ch;
    const cx = cv.getContext("2d", { willReadFrequently: !!bn });
    cx.fillStyle = "#fff"; cx.fillRect(0, 0, cw, ch);
    cx.drawImage(img, 0, 0, cw, ch);
    if (bn) this._docBianconero(cx, cw, ch);
    const blob = await new Promise((ok) => cv.toBlob(ok, "image/jpeg", bn ? 0.7 : 0.75));
    cv.width = 0; cv.height = 0;  // libero subito la memoria del canvas: l'iPhone ne ha poca
    if (!blob) throw new Error("Non riesco a preparare la foto.");
    return blob;
  }

  _docBianconero(cx, w, hh) {
    const im = cx.getImageData(0, 0, w, hh), d = im.data, n = w * hh, ist = new Uint32Array(256);
    for (let i = 0, p = 0; i < n; i += 1, p += 4) {
      const y = (d[p] * 77 + d[p + 1] * 150 + d[p + 2] * 29) >> 8;
      d[p] = y; ist[y] += 1;
    }
    const pct = (q) => { let somma = 0; const soglia = n * q; for (let v = 0; v < 256; v += 1) { somma += ist[v]; if (somma >= soglia) return v; } return 255; };
    const lo = pct(0.01), hi = pct(0.92);  // nero = l'1% piu' scuro; bianco = la carta (la maggior parte della pagina)
    const k = hi - lo >= 40 ? 255 / (hi - lo) : 1;
    for (let i = 0, p = 0; i < n; i += 1, p += 4) {
      const v = k === 1 ? d[p] : Math.max(0, Math.min(255, (d[p] - lo) * k));
      d[p] = d[p + 1] = d[p + 2] = v;
    }
    cx.putImageData(im, 0, 0);
  }

  /* Manda una pagina a pezzi da 144 KB: ogni pezzo aspetta la risposta, quindi arrivano in ordine. Un errore di rete si riprova. */
  async _docInvia(sid, pag) {
    const buf = new Uint8Array(await pag.blob.arrayBuffer());
    const PEZZO = 147456;
    const parti = Math.max(1, Math.ceil(buf.length / PEZZO));
    for (let i = 0; i < parti; i += 1) {
      const args = { sid, pagina: pag.n, parte: i, parti, tipo: pag.tipo, dati: bytesToB64(buf.subarray(i * PEZZO, (i + 1) * PEZZO)) };
      let ultimo = null;
      for (let t = 0; t < 3; t += 1) {
        try { await this.call("documento_foto", args, 60000); ultimo = null; break; } catch (e) {
          ultimo = e;
          if (!/non risponde|contattare Home Assistant/.test(e.message || "")) break;  // errore vero (foto non valida): inutile riprovare
          await new Promise((r) => setTimeout(r, 700));
        }
      }
      if (ultimo) throw ultimo;
    }
  }

  _apriDocumento() {
    const iso = (d) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
    const oggi = iso(new Date());
    const rnd = new Uint8Array(10);
    if (W.crypto && W.crypto.getRandomValues) W.crypto.getRandomValues(rnd); else for (let i = 0; i < rnd.length; i += 1) rnd[i] = Math.floor(Math.random() * 256);
    const sid = Array.from(rnd, (x) => (x % 36).toString(36)).join("");
    const CATEGORIE = ["Condominio", "Contratto", "Banca", "Fiscale", "Salute", "Auto", "Casa", "Lavoro", "Altro"];
    const TITOLI = { Condominio: "Avviso del condominio", Contratto: "Contratto", Banca: "Comunicazione della banca", Fiscale: "Documento fiscale",
      Salute: "Documento sanitario", Auto: "Documento dell'auto", Casa: "Documento di casa", Lavoro: "Documento di lavoro" };
    const st = { pagine: [], prossima: 0, bn: true, occupato: 0, salvando: false, titolo: "", titoloAuto: "", categoria: "", dataDoc: oggi,
      cal: false, calData: "", calOra: "", calLuogo: "", pratica: null, cartella: "", cartellaScelta: false, cartelle: [], cercando: false,
      megaPronto: true, struttura: true, letto: false, lettore: true, leggendo: false, installazione: "", risposto: false, lettoDa: 0,
      suggerito: false, toccato: {}, nota: "" };
    let chiuso = false;

    const chiudi = (scarta) => {
      if (chiuso) return;
      chiuso = true;
      for (const p of st.pagine) if (p.url) URL.revokeObjectURL(p.url);
      clear(this._overlay);
      if (scarta && st.pagine.length) this.call("documento_annulla", { sid }).then(() => {}, () => {});
    };
    const monta = () => {
      clear(this._overlay);
      this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget && !st.pagine.length) chiudi(true); } }, sheet));
    };
    const interruttore = (nome, valore, onChange) => {
      const sw = h("button", { class: "sw", role: "switch", "aria-checked": valore ? "true" : "false", "aria-label": nome });
      sw.addEventListener("click", () => {
        const nuovo = sw.getAttribute("aria-checked") !== "true";
        sw.setAttribute("aria-checked", nuovo ? "true" : "false");
        onChange(nuovo);
      });
      return sw;
    };
    const rigaSw = (titolo, sotto, sw) => h("div", { class: "sw-row", style: "padding-left:0;padding-right:0;border-bottom:none" },
      h("div", { class: "m" }, h("div", { class: "tt", text: titolo }), sotto ? h("div", { class: "ss", text: sotto }) : null), sw);
    const etichetta = (testo, el) => h("label", { class: "doc-et" }, h("span", { class: "kv", text: testo }), el);
    const praticaEff = () => (st.pratica === null ? st.cal : st.pratica);

    /* -- ingresso delle foto -- */
    const inCam = h("input", { type: "file", accept: "image/*", capture: "environment", class: "doc-in", tabindex: "-1", "aria-hidden": "true" });
    const inFile = h("input", { type: "file", accept: "image/*,application/pdf", multiple: true, class: "doc-in", tabindex: "-1", "aria-hidden": "true" });
    const aggiungi = async (files) => {
      for (const f of files) {
        if (chiuso) return;
        const isPdf = f.type === "application/pdf" || /\.pdf$/i.test(f.name || "");
        if (st.pagine.length >= 12) { this._toast("Al massimo 12 pagine."); break; }
        if (st.pagine.length && (isPdf || st.pagine[0].tipo === "pdf")) { this._toast("Non posso unire un PDF e delle foto: scegli solo l'uno o solo l'altro."); continue; }
        if (isPdf && f.size > 4500000) { this._toast("Il PDF pesa troppo (oltre 4 MB): fai una foto del foglio."); continue; }
        const pag = { n: st.prossima, tipo: isPdf ? "pdf" : "jpg", file: f, blob: null, url: "", stato: "carico" };
        st.prossima += 1;
        st.pagine.push(pag);
        st.occupato += 1;
        disegnaPagine(); aggiorna();
        try {
          if (isPdf) pag.blob = f; else { pag.blob = await this._docElabora(f, st.bn); pag.url = URL.createObjectURL(pag.blob); }
          if (chiuso) return;
          disegnaPagine();
          await this._docInvia(sid, pag);
          pag.stato = "ok";
        } catch (e) {
          st.pagine = st.pagine.filter((x) => x !== pag);
          if (pag.url) URL.revokeObjectURL(pag.url);
          this._toast((e && e.message) || "Non riesco a caricare questa pagina.");
        }
        st.occupato -= 1;
        if (chiuso) return;
        disegnaPagine(); aggiorna();
      }
      if (!chiuso && st.pagine.some((p) => p.stato === "ok")) riparti();
    };
    const quandoScelte = (inp) => () => { const lista = Array.from(inp.files || []); inp.value = ""; if (lista.length) aggiungi(lista); };
    inCam.addEventListener("change", quandoScelte(inCam));
    inFile.addEventListener("change", quandoScelte(inFile));

    /* -- cambio bianco e nero: rifa' tutte le foto da quelle originali -- */
    const rifai = async () => {
      const foto = st.pagine.filter((p) => p.tipo === "jpg");
      for (const pag of foto) {
        pag.stato = "carico"; st.occupato += 1; disegnaPagine(); aggiorna();
        try {
          const blob = await this._docElabora(pag.file, st.bn);
          if (pag.url) URL.revokeObjectURL(pag.url);
          pag.blob = blob; pag.url = URL.createObjectURL(blob);
          await this._docInvia(sid, pag);
          pag.stato = "ok";
        } catch (e) { pag.stato = "errore"; this._toast((e && e.message) || "Non riesco a rifare questa pagina."); }
        st.occupato -= 1;
        if (chiuso) return;
        disegnaPagine(); aggiorna();
      }
      if (foto.length && !chiuso && st.pagine.some((p) => p.stato === "ok")) riparti();   // le pagine sono cambiate: il testo va riletto
    };

    /* -- proposte dal Raspberry: cartelle di MEGA e, se sa leggere il foglio, titolo e data --
       Leggere la foto richiede qualche secondo: il Raspberry la legge in sottofondo e risponde subito "leggendo"; il
       pannello richiede ogni pochi secondi e compila titolo, data e calendario appena il testo e' pronto
       (mai sopra cio' che l'utente ha gia' scritto o toccato). */
    let tProp = 0, genProp = 0;
    const MAX_ATTESA_LETTURA = 150000;
    const applicaLetto = (r) => {
      st.suggerito = true;
      if (r.titolo && (!st.titolo.trim() || st.titolo === st.titoloAuto)) { st.titolo = r.titolo; st.titoloAuto = r.titolo; campoTitolo.value = r.titolo; }
      if (r.data_doc && !st.toccato.dataDoc) { st.dataDoc = r.data_doc; campoDataDoc.value = r.data_doc; }
      if (r.evento && !st.toccato.cal) {
        st.cal = true; st.calData = r.evento.data || ""; st.calOra = r.evento.ora || ""; st.calLuogo = r.evento.luogo || "";
        campoCalData.value = st.calData; campoCalOra.value = st.calOra; campoCalLuogo.value = st.calLuogo;
        swCal.setAttribute("aria-checked", "true");
        st.nota = "Letta dal foglio: controlla giorno e ora prima di archiviare.";
      }
    };
    const proponi = (subito, richiamo) => {
      clearTimeout(tProp);
      if (!richiamo) st.cercando = true;
      tProp = setTimeout(async () => {
        if (chiuso) return;
        if (!st.pagine.some((p) => p.stato === "ok")) {
          if (st.pagine.some((p) => p.stato === "carico")) proponi(false, true);   // una pagina si sta ancora caricando (per esempio «Bianco e nero»): riprovo tra poco, il ciclo non si ferma
          return;
        }
        const g = genProp += 1;
        let r = null;
        try { r = await this.call("documento_proponi", { sid, titolo: st.titolo.trim(), categoria: st.categoria }, 120000); } catch (e) { r = null; }
        if (chiuso || g !== genProp) return;
        st.cercando = false;
        let ancora = false;
        if (r) {
          st.cartelle = r.cartelle || []; st.megaPronto = r.mega_pronto !== false; st.struttura = r.struttura_letta !== false;
          st.lettore = !!r.lettore; st.letto = !!r.letto; st.installazione = r.installazione || ""; st.risposto = true;
          st.leggendo = !!r.leggendo;
          if (!st.cartellaScelta) st.cartella = st.megaPronto && st.cartelle[0] ? st.cartelle[0].percorso : "";
          if (st.leggendo) {
            if (!st.lettoDa) st.lettoDa = Date.now();
            if (Date.now() - st.lettoDa < MAX_ATTESA_LETTURA) ancora = true; else st.leggendo = false;
          } else st.lettoDa = 0;
          if (r.letto && !st.leggendo) applicaLetto(r);
        } else st.leggendo = false;
        disegnaCartella(); aggiorna();
        if (ancora) proponi(false, true);
      }, subito ? 50 : (richiamo ? 2500 : 600));
      disegnaCartella();
    };
    // le pagine sono cambiate (aggiunta, rifatta, tolta): la risposta di prima non vale piu', si ricomincia con un nuovo giro di attesa (tetto 150 s per giro)
    const riparti = () => { st.lettoDa = 0; st.risposto = false; aggiorna(); proponi(true); };

    /* -- pezzi della schermata -- */
    const btnCam = h("button", { class: "btn primary" }, "Scatta una foto");
    const btnFile = h("button", { class: "btn" }, "Scegli foto o file");
    btnCam.addEventListener("click", () => inCam.click());
    btnFile.addEventListener("click", () => inFile.click());
    const recenti = h("div", { class: "list" });
    const intro = h("div", { class: "doc-sez" },
      h("p", { class: "kv", text: "Fotografa il foglio: lo trasformo in PDF, lo archivio e, se c'è una data, la metto in calendario. Decidi tutto tu prima di salvare." }),
      h("div", { class: "btn-row" }, btnCam, btnFile),
      h("p", { class: "kv", text: "Su iPhone, in «Scegli file» trovi i tre puntini e «Scansiona documenti»: ritaglia da solo il foglio e il risultato è migliore." }),
      recenti);

    const striscia = h("div", { class: "doc-strip", role: "list", "aria-label": "Pagine del documento" });
    const btnAggCam = h("button", { class: "btn plain" }, "Aggiungi una pagina");
    const btnAggFile = h("button", { class: "btn plain" }, "Da foto o file");
    btnAggCam.addEventListener("click", () => inCam.click());
    btnAggFile.addEventListener("click", () => inFile.click());
    const righeAgg = h("div", { class: "btn-row" }, btnAggCam, btnAggFile);
    const swBn = interruttore("Bianco e nero", st.bn, (v) => { st.bn = v; rifai(); });
    const rigaBn = rigaSw("Bianco e nero", "Più leggibile e leggero: va bene per i fogli", swBn);

    const campoTitolo = h("input", { class: "field", type: "text", maxlength: "80", autocomplete: "off", placeholder: "Titolo, per esempio: Avviso dell'amministratore", "aria-label": "Titolo del documento" });
    campoTitolo.addEventListener("input", () => { st.titolo = campoTitolo.value; aggiorna(); proponi(false); });
    const chipsCat = h("div", { class: "chips", role: "group", "aria-label": "Tipo di documento" });
    const bottoniCat = CATEGORIE.map((c) => {
      const b = h("button", { class: "chip-b", "aria-pressed": "false", text: c });
      b.addEventListener("click", () => {
        st.categoria = st.categoria === c ? "" : c;
        if (st.categoria && TITOLI[st.categoria] && (!st.titolo.trim() || st.titolo === st.titoloAuto)) {
          st.titolo = TITOLI[st.categoria]; st.titoloAuto = st.titolo; campoTitolo.value = st.titolo;
        }
        aggiorna(); proponi(false);
      });
      chipsCat.appendChild(b);
      return b;
    });
    const campoDataDoc = h("input", { class: "field", type: "date", max: oggi, value: oggi, "aria-label": "Data del documento" });
    campoDataDoc.addEventListener("input", () => { st.dataDoc = campoDataDoc.value || oggi; st.toccato.dataDoc = true; aggiorna(); });

    const swCal = interruttore("Metti una data in calendario", false, (v) => { st.cal = v; st.toccato.cal = true; if (!v) st.nota = ""; aggiorna(); });
    const campoCalData = h("input", { class: "field", type: "date", min: oggi, "aria-label": "Giorno dell'evento" });
    const campoCalOra = h("input", { class: "field", type: "time", "aria-label": "Ora dell'evento (facoltativa)" });
    const campoCalLuogo = h("input", { class: "field", type: "text", maxlength: "120", placeholder: "Luogo (facoltativo)", "aria-label": "Luogo dell'evento" });
    campoCalData.addEventListener("input", () => { st.calData = campoCalData.value; st.toccato.cal = true; aggiorna(); });
    campoCalOra.addEventListener("input", () => { st.calOra = campoCalOra.value; st.toccato.cal = true; aggiorna(); });
    campoCalLuogo.addEventListener("input", () => { st.calLuogo = campoCalLuogo.value; st.toccato.cal = true; aggiorna(); });
    const notaCal = h("div", { class: "kv" });
    const sezCal = h("div", { class: "doc-sez" },
      h("div", { class: "doc-due" }, etichetta("Giorno", campoCalData), etichetta("Ora (facoltativa)", campoCalOra)), campoCalLuogo, notaCal);
    const swPratica = interruttore("Tienilo tra le cose da seguire", false, (v) => { st.pratica = v; aggiorna(); });

    const notaLettore = h("div", { class: "kv" });
    const sezCartella = h("div", { class: "doc-sez" });
    const disegnaCartella = () => {
      clear(sezCartella);
      sezCartella.appendChild(h("div", { class: "lbl", text: "Dove lo archivio" }));
      if (!st.megaPronto) { sezCartella.appendChild(h("div", { class: "kv", text: "MEGA non è ancora configurato sul Raspberry: il PDF resta solo lì." })); return; }
      if (st.cercando && !st.cartelle.length) sezCartella.appendChild(h("div", { class: "kv", text: "Cerco la cartella giusta…" }));
      if (!st.struttura) sezCartella.appendChild(h("div", { class: "kv", text: "Non riesco a leggere MEGA adesso: ti propongo le cartelle che conosco." }));
      const voce = (valore, testo, sotto) => {
        const rd = h("input", { type: "radio", name: "doc-cartella-" + sid, value: valore });
        rd.checked = st.cartella === valore;
        rd.addEventListener("change", () => { if (rd.checked) { st.cartella = valore; st.cartellaScelta = true; aggiorna(); } });
        return h("label", { class: "alleg-riga" }, rd, h("span", {}, testo, sotto ? h("span", { class: "kv", style: "display:block", text: sotto }) : null));
      };
      const visti = new Set();
      if (st.cartella && !st.cartelle.some((c) => c.percorso === st.cartella)) { visti.add(st.cartella); sezCartella.appendChild(voce(st.cartella, st.cartella, "scelta da te")); }
      for (const c of st.cartelle) { visti.add(c.percorso); sezCartella.appendChild(voce(c.percorso, c.percorso + (c.nuova ? " (nuova)" : ""), c.motivo)); }
      const sfoglia = h("button", { class: "btn plain" }, "Sfoglia MEGA…");
      sfoglia.addEventListener("click", () => this._selettoreMega(st.cartella, (perc) => { st.cartella = perc; st.cartellaScelta = true; monta(); disegnaCartella(); aggiorna(); }, () => monta()));
      sezCartella.appendChild(sfoglia);
      sezCartella.appendChild(voce("", "Solo sul Raspberry", "Nessuna copia su MEGA"));
    };

    const riepilogo = h("div", { class: "doc-riepilogo", "aria-live": "polite" });
    const annulla = h("button", { class: "btn plain" }, "Annulla");
    annulla.addEventListener("click", () => chiudi(true));
    const ok = h("button", { class: "btn primary" }, "Archivia");

    const disegnaPagine = () => {
      clear(striscia);
      st.pagine.forEach((p, i) => {
        const el = h("div", { class: "doc-pag" + (p.stato === "carico" ? " carica" : ""), role: "listitem" },
          p.url ? h("img", { src: p.url, alt: "Pagina " + (i + 1) }) : h("div", { class: "kv", style: "padding:8px", text: p.tipo === "pdf" ? "PDF" : "…" }),
          h("span", { class: "n", text: String(i + 1) }));
        if (p.stato === "carico") el.appendChild(this._spinner());
        else {
          const x = h("button", { class: "x", "aria-label": "Togli la pagina " + (i + 1) }, icon("chiudi", 16));
          x.addEventListener("click", async () => {
            x.disabled = true;
            try { await this.call("documento_pagina_togli", { sid, pagina: p.n }); } catch (e) { x.disabled = false; this._toast(e.message); return; }
            st.pagine = st.pagine.filter((q) => q !== p);
            if (p.url) URL.revokeObjectURL(p.url);
            disegnaPagine(); aggiorna();
            if (!chiuso && st.pagine.some((q) => q.stato === "ok")) riparti();
          });
          el.appendChild(x);
        }
        if (p.stato === "errore") el.appendChild(h("span", { class: "n", style: "left:auto;right:4px;background:#B3261E", text: "!" }));
        striscia.appendChild(el);
      });
    };

    const modulo = h("div", { class: "doc-sez" },
      striscia, righeAgg, rigaBn,
      h("div", { class: "doc-sez" }, h("div", { class: "lbl", text: "Che documento è" }), campoTitolo, chipsCat, notaLettore),
      etichetta("Data del documento", campoDataDoc),
      rigaSw("Metti una data in calendario", "Un appuntamento o una scadenza scritta sul foglio", swCal), sezCal,
      rigaSw("Tienilo tra le cose da seguire", "Resta nell'elenco finché non lo chiudi tu", swPratica),
      sezCartella, riepilogo);

    const aggiorna = () => {
      const pronte = st.pagine.filter((p) => p.stato === "ok").length;
      const guaste = st.pagine.filter((p) => p.stato === "errore").length;
      const titolo = st.titolo.trim();
      const dataPassata = st.cal && st.calData && st.calData < oggi;
      const calOk = !st.cal || (/^\d{4}-\d{2}-\d{2}$/.test(st.calData) && !dataPassata);
      intro.hidden = st.pagine.length > 0;
      modulo.hidden = st.pagine.length === 0;
      sezCal.hidden = !st.cal;
      swCal.setAttribute("aria-checked", st.cal ? "true" : "false");
      swPratica.setAttribute("aria-checked", praticaEff() ? "true" : "false");
      swBn.disabled = st.occupato > 0;
      rigaBn.hidden = st.pagine.length > 0 && st.pagine[0].tipo === "pdf";
      righeAgg.hidden = st.pagine.length > 0 && st.pagine[0].tipo === "pdf";
      bottoniCat.forEach((b) => b.setAttribute("aria-pressed", b.textContent === st.categoria ? "true" : "false"));
      notaCal.textContent = dataPassata ? "Questa data è già passata." : (st.nota || "Lo metto nel tuo calendario personale, mai negli altri.");
      notaCal.className = "kv" + (dataPassata ? " err" : "");
      notaLettore.textContent = !st.pagine.length ? ""
        : st.leggendo ? "Leggo il foglio… tra poco ti propongo titolo e data, se li trovo."
        : (!st.letto && st.lettore === false) ? (st.installazione === "installazione"
          ? "Sto preparando il lettore del testo (dopo un riavvio ci vuole qualche minuto): per ora scrivi tu titolo e data."
          : st.installazione === "fallita" ? "Non sono riuscito a installare il lettore del testo (riprovo al prossimo riavvio): scrivi tu titolo e data."
          : "Per ora non leggo il testo " + (st.pagine[0].tipo === "pdf" ? "dal PDF" : "dalla foto") + ": scrivi tu titolo e data.")
        : (st.risposto && st.lettore && !st.letto) ? "Non sono riuscito a leggere il testo: scrivi tu titolo e data." : "";
      const n = pronte;
      const righe = ["Creo un PDF di " + n + (n === 1 ? " pagina" : " pagine") + " e lo salvo sul Raspberry.",
        st.cartella ? "Ne copio una su MEGA in " + st.cartella + "." : "Non lo copio su MEGA."];
      if (st.cal && st.calData) righe.push("Aggiungo «" + (titolo || "…") + "» al calendario il " + dataBreve(st.calData) + (st.calOra ? " alle " + st.calOra : "") + ".");
      if (praticaEff()) righe.push("Lo tengo tra le cose da seguire finché non lo chiudi.");
      clear(riepilogo);
      riepilogo.appendChild(h("div", { class: "lbl", text: "Quando confermi" }));
      for (const r of righe) riepilogo.appendChild(h("div", { text: r }));
      if (guaste) riepilogo.appendChild(h("div", { class: "kv err", text: "Una pagina non è arrivata: toglila e rifalla." }));
      ok.disabled = st.salvando || st.occupato > 0 || !pronte || guaste > 0 || !titolo || !calOk;
      ok.textContent = st.salvando ? "Archivio…" : (st.occupato > 0 ? "Carico le pagine…" : "Archivia");
    };

    ok.addEventListener("click", async () => {
      st.salvando = true; aggiorna();
      const titolo = st.titolo.trim();
      const args = { sid, titolo, data_doc: st.dataDoc || oggi, categoria: st.categoria, cartella: st.cartella || null, pratica: praticaEff(),
        evento: st.cal ? { data: st.calData, ora: st.calOra || null, luogo: st.calLuogo.trim(), titolo } : null, conferma: true };
      let r;
      try { r = await this.call("documento_crea", args, 120000); } catch (e) { st.salvando = false; aggiorna(); this._toast(e.message); return; }
      chiudi(false);
      const resto = [];
      if (r.evento) resto.push(r.evento.creato === false ? "evento non creato: riprova dalla pratica" : "evento in calendario");
      this._toast("Archiviato: " + r.nome + (resto.length ? " · " + resto.join(" · ") : ""));
      if (r.mega_stato === "in_corso") this._attendiDocumento(r.id, r.cartella);
      if (r.pratica || r.evento) setTimeout(() => { if (this._detailId === null || this._detailId === undefined) this._go(this._tab); }, 500);
    });

    const corpo = h("div", { class: "sec", style: "overflow-y:auto;min-height:0;-webkit-overflow-scrolling:touch" }, intro, modulo, inCam, inFile);
    const sheet = h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": "Fotografa un documento" },
      h("div", { class: "grab", "aria-hidden": "true" }), h("h2", { text: "Fotografa un documento" }), corpo,
      h("div", { class: "btn-row" }, annulla, ok));
    disegnaPagine(); disegnaCartella(); aggiorna();
    monta();
    this._docRecenti(recenti, chiudi, monta);
  }

  /* Gli ultimi documenti archiviati, con la possibilita' di mandare su MEGA quelli rimasti solo in casa. */
  _docRecenti(box, chiudi, ritorna) {
    this.call("documenti_elenco", { limite: 5 }).then((r) => {
      const el = (r && r.documenti) || [];
      clear(box);
      if (!el.length) return;
      box.appendChild(h("div", { class: "lbl", text: "Archiviati di recente" }));
      for (const d of el) {
        const dove = d.mega ? "su MEGA in " + d.mega.split("/").slice(0, -1).join("/") : d.mega_stato === "in_corso" ? "copia su MEGA in corso"
          : d.mega_stato === "errore" ? "copia su MEGA non riuscita" : "solo sul Raspberry";
        const riga = h("div", { class: "row" }, h("span", { class: "m" }, h("span", { class: "tt", text: d.titolo }),
          h("span", { class: "ss", text: dataBreve(d.data_doc) + " · " + d.pagine + (d.pagine === 1 ? " pagina" : " pagine") + " · " + dove })));
        const az = h("span", { style: "flex:none;display:flex;flex-direction:column;align-items:flex-end;gap:2px" });
        if (!d.mega && d.mega_stato !== "in_corso") {
          const b = h("button", { class: "btn plain", style: "flex:none;min-height:36px", text: "Metti su MEGA" });
          b.addEventListener("click", () => this._selettoreMega(null, (perc) => {
            chiudi(false);
            this.call("documento_carica_mega", { id: d.id, cartella: perc, conferma: true }).then(
              () => { this._toast("Copio su MEGA in " + perc + "…"); this._attendiDocumento(d.id, perc); }, (e) => this._toast(e.message));
          }, () => ritorna()));
          az.appendChild(b);
        }
        if (d.mega_stato !== "in_corso") {
          const x = h("button", { class: "btn plain", style: "flex:none;min-height:36px", "aria-label": "Elimina " + d.titolo, text: "Elimina" });
          x.addEventListener("click", async () => {
            const resta = [];
            if (d.mega) resta.push("La copia su MEGA resta dov'\u00E8: la togli tu.");
            if (d.pratica_id || d.evento) resta.push("La cosa da seguire e l'evento in calendario non li tocco.");
            const si = await this._conferma({ titolo: "Eliminare il documento?", conferma: "Elimina", pericolo: true,
              testo: ("Tolgo il PDF dal Raspberry e dall'elenco. " + resta.join(" ")).trim(), dettagli: [d.titolo] });
            if (!si) { ritorna(); return; }
            let esito;
            try { await this.call("documento_elimina", { id: d.id, conferma: true }); esito = "Documento eliminato."; } catch (e) { esito = e.message; }
            ritorna(); this._docRecenti(box, chiudi, ritorna); this._toast(esito);
          });
          az.appendChild(x);
        }
        riga.appendChild(az);
        box.appendChild(riga);
      }
    }, () => {});
  }

  /* Dopo "Archivia" la copia su MEGA continua in sottofondo: ne seguo l'esito vero e lo dico. */
  _attendiDocumento(id, cartella) {
    let giri = 0;
    const ciclo = async () => {
      giri += 1;
      let d = null;
      try { d = await this.call("documento_stato", { id }); } catch (e) { /* riprovo */ }
      if (d && d.mega_stato === "fatto") { this._toast("Copiato su MEGA in " + String(d.mega || cartella).split("/").slice(0, -1).join("/") + "."); return; }
      if (d && d.mega_stato === "errore") { this._toast("MEGA non ha risposto" + (d.mega_errore ? " (" + d.mega_errore + ")" : "") + ". Il PDF è al sicuro sul Raspberry."); return; }
      if (giri < 45) setTimeout(ciclo, 2500);
      else this._toast("La copia su MEGA sta richiedendo più del previsto: controlla più tardi.");
    };
    setTimeout(ciclo, 2000);
  }

  /* Dopo l'avvio dell'archiviazione ne seguo l'esito vero e lo dico: fatto (con i nomi dei file) oppure errore. */
  _attendiArchivio(key, cartella) {
    let giri = 0;
    const ciclo = async () => {
      giri += 1;
      let st = null;
      try { const d = await this.call("allegati_stato", { key }); st = d && d.stato; } catch (e) { /* riprovo */ }
      if (st && st.stato === "fatto") {
        const nomi = (st.file || []).map((f) => String(f).split("/").pop());
        this._toast("Salvato su MEGA in " + (st.cartella || cartella) + (nomi.length ? ": " + nomi.join(", ") : "") + ".");
        return;
      }
      if (st && st.stato === "errore") { this._toast("Archiviazione non riuscita: " + (st.testo || "riprova pi\u00F9 tardi") + "."); return; }
      if (giri < 40) setTimeout(ciclo, 3000);
      else this._toast("L'archiviazione sta richiedendo pi\u00F9 del previsto: controlla tra poco nella mail.");
    };
    setTimeout(ciclo, 2500);
  }

  /* Toglie solo la scheda toccata (con una breve chiusura), senza ridisegnare e ricaricare tutta la pagina. */
  _via(el) {
    try {
      const c = el && el.closest ? el.closest(".adesso, .row") : null;
      if (!c) { this._go(this._tab); return; }
      const sec = c.parentElement;
      c.style.transition = "opacity .18s, max-height .22s, margin .22s, padding .22s";
      c.style.overflow = "hidden"; c.style.maxHeight = c.offsetHeight + "px";
      requestAnimationFrame(() => { c.style.opacity = "0"; c.style.maxHeight = "0"; c.style.marginTop = "0"; c.style.marginBottom = "0"; c.style.paddingTop = "0"; c.style.paddingBottom = "0"; });
      setTimeout(() => { try { c.remove(); if (sec && !sec.querySelector(".adesso, .row") && sec.classList.contains("sec")) sec.remove(); } catch (e) { /* gia' tolta */ } }, 260);
    } catch (e) { this._go(this._tab); }
  }

  _azione(btn, fn, okMsg, dopo) {
    btn.disabled = true;
    return fn().then(() => {
      if (this._copie) this._copie.svuota();  // dopo una scrittura le copie delle letture (accantonamenti, mittenti...) non valgono piu'
      if (okMsg) this._toast(okMsg);
      if (!dopo) return;
      this._morbido = true;  // il ridisegno che segue tiene scorrimento e contenuto (vedi _carica e _go)
      try { dopo(); } finally { this._morbido = false; }
    },
      (e) => { btn.disabled = false; this._toast(e.message); });
  }

  _disegnaPratica(p, b, id, ricarica) {
    const c = p.card || {};
    const m = p.messaggio || {};
    if (!this._navAttiva()) b.appendChild(h("button", { class: "back", "aria-label": "Torna all'elenco", onclick: () => this._chiudiDettaglio() }, icon("indietro", 22), "Indietro"));
    b.appendChild(h("header", { class: "head" }, h("div", { class: "t" }, h("div", { class: "eyebrow", text: c.stato ? c.stato.replace("_", " ") : "Pratica" }), h("h1", { class: "sm", text: c.titolo || "(senza titolo)" }))));
    const chips = h("div", { class: "chips riga" });
    if (c.scadenza) chips.appendChild(h("span", { class: "badge warn", text: "Scadenza " + dataBreve(c.scadenza) }));
    if (c.importo !== null && c.importo !== undefined && c.importo !== "") chips.appendChild(h("span", { class: "badge", text: euro(c.importo) }));
    if (c.priorita) chips.appendChild(h("span", { class: "badge", text: "Priorit\u00E0 " + c.priorita }));
    if (c.richiede_risposta) chips.appendChild(h("span", { class: "badge tint", text: "Chiede una risposta" }));
    for (const rg of (c.regole || [])) chips.appendChild(h("span", { class: "badge tint", text: rg }));
    if (c.invio_fallito) chips.appendChild(h("span", { class: "badge danger", text: "Invio fallito" }));
    else if (c.attesa_fino) chips.appendChild(h("span", { class: "badge", text: "Aspetto risposta fino al " + dataBreve(c.attesa_fino) }));
    if (chips.firstChild) b.appendChild(chips);
    if (c.invio_fallito && c.motivo_rimbalzo) b.appendChild(h("div", { class: "note", role: "note", text: "La mail non \u00E8 arrivata: " + c.motivo_rimbalzo }));
    if (c.azione) b.appendChild(h("div", { class: "note", role: "note", text: "Cosa serve: " + c.azione }));

    // bozze pronte subito sotto: sono la cosa da decidere
    const pronte = (p.bozze || []).filter((x) => x.stato === "pronta" || x.stato === "notificata");
    for (const bz of pronte) b.appendChild(this._cardBozza(bz, m, id, ricarica));

    // riassunto breve (si espande al tocco), poi il testo della mail
    const rs = h("section", { class: "card", "aria-label": "Riassunto" }, h("div", { class: "lbl", text: "Riassunto" }));
    const rsTesto = h("p", { class: "clamp", text: "Preparo il riassunto\u2026" });
    rsTesto.addEventListener("click", () => rsTesto.classList.toggle("clamp"));
    rs.appendChild(rsTesto);
    b.appendChild(rs);
    this.call("riassunto", { id }).then((r) => {
      if (!rs.isConnected) return;
      rsTesto.textContent = (r && r.testo) || "Non disponibile.";
      const letti = ((r && r.allegati) || []).filter((a) => a.letto).map((a) => a.nome);
      const no = ((r && r.allegati) || []).filter((a) => !a.letto).map((a) => a.nome);
      if (letti.length) rs.appendChild(h("div", { class: "kv", text: "Allegati letti: " + letti.join(", ") }));
      if (no.length) rs.appendChild(h("div", { class: "kv", text: "Non letti: " + no.join(", ") }));
      if (r && r.ia === false) rs.appendChild(h("div", { class: "kv", text: "IA non disponibile: \u00E8 solo l'inizio della mail." }));
    }).catch(() => { rsTesto.textContent = "Riassunto non disponibile."; });

    const diversoOggetto = m.oggetto && m.oggetto !== c.titolo;
    b.appendChild(h("section", { class: "card", "aria-label": "Email originale" },
      h("div", { class: "lbl", text: "Email originale" }),
      h("div", { class: "kv", text: (m.da || "") + (m.da_addr ? " <" + m.da_addr + ">" : "") + (m.ricevuto ? " \u00B7 " + dataBreve(m.ricevuto) : "") }),
      diversoOggetto ? h("div", { class: "kv", text: "Oggetto: " + m.oggetto }) : null,
      h("pre", { class: "body", text: this._pulisciCorpo(m.corpo) || "(corpo non disponibile)" })));

    let midApple = "";
    if (m.key) {
      const slot = h("div", {});
      b.appendChild(slot);
      this.call("mail_dettaglio", { key: m.key }).then((d) => {
        d = d || {};
        if (slot.isConnected !== false) this._sezioneAllegati(slot, d, m.key);
        midApple = String(d.message_id || "").replace(/^<|>$/g, "");
      }).catch(() => {});
    }

    // azioni
    const ev = p.evento;
    const evStato = ev && typeof ev === "object" ? ev.stato : ev;
    const conScadenza = !!(c.scadenza && (evStato === undefined || evStato === null || evStato === 0 || evStato === 1));
    const sposta = async () => {
      const proposte = this.call("sposta_proponi", { id }).then((r) => {
        let cand = (r && r.candidate) || [];
        if (!cand.length && r && (r.cartella || r.cartella_proposta)) cand = [{ percorso: r.cartella || r.cartella_proposta, motivo: "Proposta", nuova: false }];
        return cand;
      }).catch(() => (p.cartella_proposta ? [{ percorso: p.cartella_proposta, motivo: "Proposta", nuova: false }] : []));
      const cartella = await this._scegliCartella(proposte);
      if (!cartella) return;
      const si = await this._conferma({ titolo: "Spostare l'email?", pericolo: false, conferma: "Sposta",
        testo: "L'email e le risposte collegate vanno nella cartella \u00AB" + cartella + "\u00BB di Outlook. Si pu\u00F2 recuperare da Outlook in qualsiasi momento.",
        dettagli: ["Pratica: " + (c.titolo || ""), "Cartella: " + cartella] });
      if (si) {
        this._azione(h("button", {}), () => this.call("sposta", { id, cartella, conferma: true }).then((r) => { if (r && r.annulla) this._toastAnnulla(r.msg); else if (r && r.msg) this._toast(r.msg); return r; }),
          "", () => this._tornaHome());
      }
    };
    const cestina = async () => {
      const si = await this._conferma({ titolo: "Spostare nel cestino?", pericolo: true, conferma: "Sposta nel cestino",
        testo: "L'email va in \u00ABPosta eliminata\u00BB di Outlook. Non viene cancellata per sempre: la puoi recuperare da Outlook.",
        dettagli: ["Pratica: " + (c.titolo || ""), "Da: " + (m.da || "")] });
      if (si) this._azione(h("button", {}), () => this.call("cestina", { id, conferma: true }).then((r) => { if (r && r.annulla) this._toastAnnulla("Email nel cestino."); else this._toast("Email nel cestino."); return r; }), "", () => this._tornaHome());
    };
    const calendario = async () => {
      const si = await this._conferma({ titolo: "Aggiungere al calendario?", conferma: "Aggiungi", testo: "Metto la scadenza nel tuo calendario.", dettagli: [(c.titolo || "") + (c.scadenza ? " \u00B7 " + dataBreve(c.scadenza) : "")] });
      if (si) this._azione(h("button", {}), () => this.call("evento", { id, azione: "add" }), "Aggiunta al calendario.", ricarica);
    };
    const ignoraScadenza = async () => {
      const si = await this._conferma({ titolo: "Ignorare la scadenza?", conferma: "Ignora", testo: "Non la metto nel calendario e non te la riproporrò. La pratica resta aperta.", dettagli: [c.titolo || ""] });
      if (si) this._azione(h("button", {}), () => this.call("evento", { id, azione: "ignore" }), "Ok, niente evento.", ricarica);
    };
    const chiudiPratica = async () => {
      const si = await this._conferma({ titolo: "Chiudere la pratica?", conferma: "Chiudi", testo: "La segno come risolta. La mail non si sposta.", dettagli: [c.titolo || ""] });
      if (si) this._azione(h("button", {}), () => this.call("chiudi", { id, conferma: true }), "Pratica chiusa.", () => this._tornaHome());
    };
    const apriInMail = () => {
      if (!midApple) { this._toast("Non trovo questa mail in Mail."); return; }
      location.href = "message://%3C" + encodeURIComponent(midApple) + "%3E";
    };
    // barra ridotta: le azioni di tutti i giorni; il resto sta in "Altro", con il cestino (rosso) per ultimo
    const voci = [];
    voci.push({ id: "chiedi", ico: "chat", corto: "Rispondi", nome: "Rispondi con Lio: chiedi all'assistente su questa mail",
      fn: () => this._apriChiedi(m.key ? { key: m.key, oggetto: m.oggetto || c.titolo, precompila: "Prepara una risposta" } : null) });
    voci.push({ ico: "cartella", corto: "Sposta", nome: p.cartella_proposta ? "Sposta in " + p.cartella_proposta : "Proponi una cartella e sposta", fn: sposta });
    if (c.stato !== "chiusa") voci.push({ ico: "spunta", corto: "Chiudi", nome: "Chiudi la pratica", fn: chiudiPratica });
    const extra = [];
    if (conScadenza) extra.push({ nome: "Aggiungi la scadenza al calendario", fn: calendario });
    if (m.key) extra.push({ nome: "Apri in Mail", fn: apriInMail });
    if (conScadenza) extra.push({ nome: "Ignora la scadenza", fn: ignoraScadenza });
    extra.push({ nome: "Non attinente: togli", fn: async () => {
      const si = await this._conferma({ titolo: "Togliere la pratica?", pericolo: true, conferma: "Togli", testo: "Non c'entra con te (per esempio una mail promozionale). La tolgo dall'elenco e azzero importo e scadenza. La mail non viene spostata né cancellata.", dettagli: ["Pratica: " + (c.titolo || "")] });
      if (si) this._azione(h("button", {}), () => this.call("non_attinente", { id, conferma: true }), "Tolta.", () => this._tornaHome());
    } });
    extra.push({ nome: "Cestina", pericolo: true, fn: cestina });
    voci.push({ ico: "altro", corto: "Altro", nome: "Altre azioni", fn: () => this._foglioAzioni("Altre azioni", extra) });
    b.appendChild(h("div", { class: "pratica-fondo" }));
    b.appendChild(this._barraAzioni(voci));
  }

  /* Scelta della cartella Outlook: proposta, cartelle esistenti (con ricerca) o una nuova. Ritorna il percorso o null. */
  _scegliCartella(promessa) {
    let cand = [];
    let caricoCand = true, caricoTutte = true, errore = "";
    const proposte = () => cand.map((x) => x.percorso);
    return new Promise((resolve) => {
      let fatto = false;
      const fine = (v) => { if (fatto) return; fatto = true; clear(this._overlay); resolve(v); };
      const campo = h("input", { class: "field", type: "text", placeholder: "Cerca o scrivi una cartella nuova", "aria-label": "Cartella di destinazione", autocomplete: "off" });
      const lista = h("div", { class: "list scroll" });
      let tutte = [];
      const riga = (nome, nota) => h("button", { class: "row", onclick: () => fine(nome) },
        h("span", { class: "m" }, h("span", { class: "tt", text: nome }), nota ? h("span", { class: "ss", text: nota }) : null));
      const disegna = () => {
        clear(lista);
        const q = campo.value.trim().toLowerCase();
        for (const x of cand) if (!q || x.percorso.toLowerCase().includes(q))
          lista.appendChild(riga(x.percorso, (x.nuova ? "Nuova \u00B7 " : "") + (x.motivo || "Proposta")));
        const m = tutte.filter((n) => !proposte().includes(n) && (!q || n.toLowerCase().includes(q))).slice(0, 40);
        for (const n of m) lista.appendChild(riga(n));
        const nuova = campo.value.trim().replace(/^\/+|\/+$/g, "");
        if (nuova && !proposte().concat(tutte).some((n) => n && n.toLowerCase() === nuova.toLowerCase()))
          lista.appendChild(riga(nuova, "Crea cartella nuova"));
        if (!lista.firstChild) lista.appendChild(h("div", { class: "kv", text: (caricoCand || caricoTutte) ? "Carico le cartelle\u2026" : (errore || "Scrivi il nome di una cartella.") }));
        else if (caricoTutte) lista.appendChild(h("div", { class: "kv", text: "Carico le altre cartelle\u2026" }));
      };
      campo.addEventListener("input", disegna);
      clear(this._overlay);
      this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) fine(null); } },
        h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": "Scegli la cartella" },
          h("div", { class: "grab", "aria-hidden": "true" }), h("h2", { text: "Dove la sposto?" }), campo, lista,
          h("div", { class: "btn-row" },
            h("button", { class: "btn plain", onclick: () => {
              caricoTutte = true; errore = ""; disegna();
              this.call("cartelle_outlook", { ricarica: true }).then((r) => { tutte = (r && r.cartelle) || []; })
                .catch((e) => { errore = (e && e.message) || "Non riesco a leggere le cartelle."; })
                .then(() => { caricoTutte = false; if (!fatto) disegna(); });
            } }, "Aggiorna elenco"),
            h("button", { class: "btn plain", onclick: () => fine(null) }, "Annulla")))));
      disegna();
      Promise.resolve(promessa).then((c) => { cand = c || []; }).catch(() => {}).then(() => { caricoCand = false; if (!fatto) disegna(); });
      this.call("cartelle_outlook", {}).then((r) => { tutte = (r && r.cartelle) || []; })
        .catch((e) => { errore = (e && e.message) || "Non riesco a leggere le cartelle."; })
        .then(() => { caricoTutte = false; if (!fatto) disegna(); });
    });
  }

  /* Barra di azioni fluttuante (stile Outlook): icone con abbreviazione sotto, poco ingombro. */
  _barraAzioni(voci) {
    const bar = h("div", { class: "abar", role: "toolbar", "aria-label": "Azioni" });
    const refs = {};
    for (const v of voci) {
      const bt = h("button", { class: v.pericolo ? "d" : "", "aria-label": v.aria || v.nome, title: v.aria || v.nome },
        EMOJI_BARRA[v.ico] ? h("span", { class: "emo", "aria-hidden": "true", text: EMOJI_BARRA[v.ico] }) : icon(v.ico, 22), h("span", { "aria-hidden": "true", text: v.corto || v.nome }));
      if (v.disabilitato) bt.disabled = true;
      bt.addEventListener("click", v.fn);
      bar.appendChild(bt);
      if (v.id) refs[v.id] = bt;
    }
    bar._refs = refs;
    return bar;
  }

  /* Foglio con le azioni meno usate. */
  _foglioAzioni(titolo, voci) {
    const chiudi = () => clear(this._overlay);
    const lista = h("div", { class: "list" }, voci.map((v) => h("button", { class: "row" + (v.pericolo ? " danger" : ""), onclick: () => { chiudi(); v.fn(); } },
      h("span", { class: "m" }, h("span", { class: "tt", text: emojiVoce(v) + v.nome })))));
    clear(this._overlay);
    this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(); } },
      h("div", { class: "sheet", role: "dialog", "aria-modal": "true", "aria-label": titolo },
        h("div", { class: "grab", "aria-hidden": "true" }), h("h2", { text: titolo }), lista)));
  }

  _cardBozza(bz, m, id, ricarica) {
    const istr = h("textarea", { class: "field", rows: "2", placeholder: "Cosa vuoi cambiare? Es. più breve, dai del lei", "aria-label": "Istruzione per modificare la bozza" });
    const invia = h("button", { class: "btn primary" }, "Invia");
    const modifica = h("button", { class: "btn" }, "Modifica");
    const scarta = h("button", { class: "btn danger" }, "Scarta");
    invia.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Inviare la risposta?", pericolo: false, conferma: "Invia",
        testo: "La risposta parte da Outlook a " + (m.da_addr || m.da || "il mittente") + ". Non si può annullare.", dettagli: [bz.testo || ""] });
      if (si) this._azione(invia, () => this.call("bozza", { id: bz.id, azione: "send", conferma: true }), "Risposta inviata.", ricarica);
    });
    modifica.addEventListener("click", () => {
      const t = istr.value.trim();
      if (!t) { this._toast("Scrivimi cosa cambiare."); istr.focus(); return; }
      this._azione(modifica, () => this.call("bozza", { id: bz.id, azione: "edit", istruzione: t }), "Ho rifatto la bozza.", ricarica);
    });
    scarta.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Scartare la bozza?", pericolo: true, conferma: "Scarta", testo: "Il testo preparato va perso. La mail non viene toccata.", dettagli: [bz.testo || ""] });
      if (si) this._azione(scarta, () => this.call("bozza", { id: bz.id, azione: "discard" }), "Bozza scartata.", ricarica);
    });
    return h("section", { class: "card", "aria-label": "Bozza di risposta" },
      h("div", { class: "lbl", text: "Bozza di risposta" }),
      bz.tipo ? h("span", { class: "badge tint", text: TIPI_RISPOSTA[bz.tipo] || String(bz.tipo).replace(/_/g, " ") }) : null,
      h("p", { text: bz.testo || "" }),
      h("div", { class: "note", text: "Parte da Outlook solo dopo il tuo tocco su Invia." }),
      istr, h("div", { class: "btn-row" }, invia, modifica, scarta));
  }

  /* -- Agenda ----------------------------------------------------------- */
  _viewAgenda() {
    const box = h("div", { class: "page" });
    this._content.appendChild(box);
    box.appendChild(h("button", { class: "back", "aria-label": "Torna al Feed", onclick: () => this._go("feed") }, icon("indietro", 22), "Feed"));
    box.appendChild(this._head(null, "Agenda", false));
    const corpo = h("div");
    box.appendChild(corpo);
    this._carica(corpo, () => this._datiAgenda(), (d, b) => this._disegnaAgenda(d, b));
  }

  async _datiAgenda() {
    const ora = new Date();
    const inizio = new Date(ora.getFullYear(), ora.getMonth(), ora.getDate());
    const fine = new Date(inizio.getTime() + CONFIG.AGENDA_DAYS * 86400000);
    const iso = (d) => giornoChiave(d) + "T" + oraBreve(d) + ":00";
    const cal = (CONFIG.CALENDAR_MAIN ? [CONFIG.CALENDAR_MAIN] : []).concat(CONFIG.OTHER_CALENDARS);
    let risp;
    try {
      risp = await this._hass.callWS({ type: "call_service", domain: "calendar", service: "get_events",
        target: { entity_id: cal }, service_data: { start_date_time: iso(inizio), end_date_time: iso(fine) }, return_response: true });
    } catch (e) { throw new Error("Non riesco a leggere i calendari."); }
    const per = (risp && risp.response) || {};
    const eventi = [];
    for (const entita of cal) {
      const lista = (per[entita] && per[entita].events) || [];
      for (const e of lista) {
        const tuttoGiorno = typeof e.start === "string" && e.start.length <= 10;
        const s = parseData(e.start), f = parseData(e.end);
        if (!s) continue;
        eventi.push({ titolo: e.summary || "(senza titolo)", s, f, tuttoGiorno, altri: entita !== CONFIG.CALENDAR_MAIN, cal: entita });
      }
    }
    let scadenze = [];
    try { scadenze = listaDa(await this.call("pratiche", { filtro: "aperte", q: "", limit: 100 })).filter((c) => c.scadenza); } catch (e) { /* l'agenda resta utile anche senza */ }
    return { eventi, scadenze, inizio };
  }

  _disegnaAgenda(d, b) {
    const giorni = new Map();
    const voce = (k) => { if (!giorni.has(k)) giorni.set(k, { eventi: [], scadenze: [] }); return giorni.get(k); };
    for (const e of d.eventi) voce(giornoChiave(e.s)).eventi.push(e);
    for (const s of d.scadenze) { const dt = parseData(s.scadenza); if (dt) voce(giornoChiave(dt)).scadenze.push(s); }
    const chiavi = Array.from(giorni.keys()).sort();
    if (!chiavi.length) { b.appendChild(this._msg("Niente in agenda nei prossimi " + CONFIG.AGENDA_DAYS + " giorni.")); return; }
    const oggiK = giornoChiave(new Date()), domaniK = giornoChiave(new Date(Date.now() + 86400000));
    if (!giorni.has(oggiK)) b.appendChild(h("section", { class: "adesso" }, h("div", { class: "eb", text: "Oggi" }), h("p", { class: "sintesi", text: "Niente in agenda." })));
    const piu = this._blocco("Nei prossimi giorni", false);
    let nPiu = 0;
    for (const k of chiavi) {
      const g = giorni.get(k);
      g.eventi.sort((a, c) => a.s - c.s);
      const nAltri = g.eventi.filter((e) => e.altri).length;
      const righe = [];
      for (const s of g.scadenze) {
        righe.push(h("button", { class: "ev", style: null, "aria-label": "Apri la pratica " + (s.titolo || ""), onclick: () => this._apriDettaglio(s.id) },
          h("span", { class: "h", text: "Scade" }),
          h("span", { class: "m" }, h("span", { class: "tt", text: s.titolo || "" }),
            g.eventi.length ? h("span", { class: "badge warn", text: "Stesso giorno di " + g.eventi.length + (g.eventi.length === 1 ? " impegno" : " impegni") }) : null)));
      }
      g.eventi.forEach((e, i) => {
        let sovr = null;
        if (!e.tuttoGiorno) {
          for (let j = 0; j < g.eventi.length; j++) {
            const o = g.eventi[j];
            if (j === i || o.tuttoGiorno || o.altri === e.altri) continue;
            if (o.s < (e.f || e.s) && e.s < (o.f || o.s)) { sovr = o.titolo; break; }
          }
        }
        righe.push(h("div", { class: "ev" },
          h("span", { class: "h", text: e.tuttoGiorno ? "Tutto il giorno" : oraBreve(e.s) }),
          h("span", { class: "m" }, h("span", { class: "tt", text: e.titolo }),
            e.altri ? h("span", { class: "badge", text: "altri" }) : null,
            sovr ? h("span", { class: "badge danger", text: "Si sovrappone a: " + sovr }) : null)));
      });
      void nAltri;
      const titoloG = k === oggiK ? "Oggi" : k === domaniK ? "Domani" : dataLunga(k);
      const sez = h("section", { class: "day" }, h("h3", { text: titoloG }), h("div", { class: "list" }, righe));
      if (k === oggiK || k === domaniK) b.appendChild(sez); else { piu.corpo.appendChild(sez); nPiu++; }
    }
    if (nPiu) { piu.num(nPiu); b.appendChild(piu.el); }
    b.appendChild(h("div", { class: "note", text: "I calendari degli altri sono solo in lettura e servono a segnalare conflitti." }));
  }

  /* -- Chat ------------------------------------------------------------- */
  /* Chat con Lio. Senza contesto e' la prima schermata (tab "Chat", a tutto schermo); con una mail resta un foglio sopra la mail. */
  _apriChiedi(ctx) {
    if (ctx && ctx.key) { this._chatCostruisci(ctx, false); return; }
    this._chatOpz = ctx || null;
    this._showSettings = false; this._showRegistro = false; this._detailId = null;
    this._go("chat");
  }
  _chatCostruisci(ctx, pagina) {
    const precompila = ctx && ctx.precompila ? String(ctx.precompila) : "";
    const ascolta = !!(ctx && ctx.ascolta);
    ctx = ctx && ctx.key ? ctx : null;
    this._voceOk = undefined;  // ogni volta che apro la chat controllo se Whisper \u00E8 acceso
    const smonta = () => { vivo = false; fermaConversazione(); fermaVoce(); };
    // pagina: la chat resta dov'e', "chiudi" toglie solo i fogli sopra; foglio (mail): chiude tutto
    const chiudi = pagina ? () => clear(this._overlay) : () => { smonta(); clear(this._overlay); };
    let vivo = true;
    if (pagina) this._chiudiChat = smonta;
    const scrivendo = () => (this._pendT[this._tid] || 0) > 0;
    const log = h("div", { class: "log", role: "log", "aria-live": "polite" });
    const bolle = h("div", { class: "bubbles" });
    // prima schermata: saluto di Lio come prima bolla + schede Idee/Obiettivi (nodi fissi, riusati a ogni ridisegno)
    const saluto = pagina ? h("div", { class: "b ai first last mu-saluto" }) : null;
    const hub = pagina ? h("div", { class: "ch-hub", role: "group", "aria-label": "Idee e obiettivi" }) : null;
    const stato = pagina ? h("div", { class: "ch-stato", role: "group", "aria-label": "Da guardare adesso" }) : null;   // avvisi, Adesso, proposte (ex "Oggi")
    log.appendChild(bolle);
    const campo = h("textarea", { class: "field", rows: "1", placeholder: ctx ? "Chiedi qualcosa su questa mail" : "Scrivi a Lio", "aria-label": "Messaggio per Lio", enterkeyhint: "send", autocapitalize: "sentences" });
    if (precompila) campo.value = precompila;
    const invia = h("button", { class: "send", "aria-label": "Invia il messaggio" }, icon("invia", 16));
    let finisciVoce = null;  // quando sto registrando, Invia manda subito l'audio senza aspettare il silenzio
    const statoInvia = () => {
      invia.disabled = !campo.value.trim() && !finisciVoce;
      invia.setAttribute("aria-label", finisciVoce && !campo.value.trim() ? "Invia la registrazione" : "Invia il messaggio");
    };
    let scelte = [];   // letture possibili quando Lio non e' sicuro di cosa intendevo
    let rapide = [];   // azioni rapide sulla casa
    this.call("lio_casa_rapido").then((r) => { if (vivo && r && !r.vuota) { rapide = (r.azioni || []).slice(0, 6); disegna(); } }, () => {});
    let tocco = null;  // conferma che a voce non si da': serve un tocco
    const disegna = () => {
      if (!vivo) return;
      clear(bolle);
      if (pagina) { bolle.appendChild(saluto); bolle.appendChild(stato); bolle.appendChild(hub); }
      else if (!this._chat.length) bolle.appendChild(this._msg("Sono Lio. Chiedimi cosa hai in sospeso, chi ti ha scritto o di ricordarti qualcosa. Prima di scrivere o inviare chiedo sempre conferma."));
      const msgs = this._chat;
      msgs.forEach((m, i) => {
        const ioMsg = m.da === "io";
        const primo = !msgs[i - 1] || (msgs[i - 1].da === "io") !== ioMsg;
        const ultimo = !msgs[i + 1] || (msgs[i + 1].da === "io") !== ioMsg;
        const coda = ultimo && !(scrivendo() && !ioMsg);
        bolle.appendChild(h("div", { class: "b " + (ioMsg ? "me" : "ai") + (primo ? " first" : "") + (coda ? " last" : ""), text: m.testo, role: m.errore ? "alert" : null }));
        if (m.proposta || m.esito || (m.perche && i === msgs.length - 1)) this._cartaMemoria(bolle, m, i === msgs.length - 1 ? manda : null);
        if (m.nota || (m.proposte && m.proposte.length)) {
          bolle.appendChild(h("div", { class: "ct-nota" }, m.nota ? h("div", { text: m.nota }) : null,
            m.proposte && m.proposte.length ? h("button", { onclick: () => { chiudi(); this._apriCentro("proposte"); } }, "Vedi proposte") : null));
        }
      });
      if (scrivendo()) bolle.appendChild(h("div", { class: "b ai wait first last", role: "status", "aria-label": "Sta scrivendo" }, h("span", { class: "typing" }, h("i"), h("i"), h("i"))));
      statoInvia();
      if (scelte.length && !scrivendo()) {
        bolle.appendChild(h("div", { class: "chips", style: "margin:4px 0" }, scelte.map((x) =>
          h("button", { class: "pill", onclick: () => { scelte = []; manda(x.invia || x.testo || x); } }, x.testo || String(x)))));
      }
      if (tocco && !scrivendo()) {
        bolle.appendChild(h("button", { class: "btn primary", style: "align-self:flex-start;margin:4px 0", "aria-label": "Conferma: " + tocco.etichetta,
          onclick: () => { tocco = null; manda("s\u00EC, conferma"); } }, "Conferma: " + tocco.etichetta));
      }
      log.scrollTop = log.scrollHeight;
    };
    /* -- Modalita' vocale: dettatura (riconoscimento del telefono) e lettura ad alta voce -- */
    const SR = W.SpeechRecognition || W.webkitSpeechRecognition;
    let rec = null, inAscolto = false, segnaposto = "";
    const leggi = () => { try { return localStorage.getItem("assistente_voce_letta") === "1"; } catch (e) { return false; } };
    const fermaVoce = () => {
      try { if (rec) rec.abort(); } catch (e) { /* gia' fermo */ }
      try { if (W.speechSynthesis) W.speechSynthesis.cancel(); } catch (e) { /* niente voce */ }
    };
    /* La voce italiana piu' naturale tra quelle del telefono: prima le "Premium"/"Migliorate", poi le migliori note, mai le compatte. */
    const scegliVoce = (voci) => {
      const it = voci.filter((x) => /^it/i.test(x.lang || ""));
      if (!it.length) return null;
      const punti = (x) => {
        const n = (x.name || "") + " " + (x.voiceURI || "");
        let p = 0;
        if (/premium|enhanced|migliorat|neural|natural/i.test(n)) p += 100;
        if (/alice|federica|paola|luca|emma|elsa|silvia|isabella|diego/i.test(n)) p += 20;
        if (/compact|eloquence|novelty/i.test(n)) p -= 50;
        if (x.localService) p += 5;
        return p;
      };
      return it.slice().sort((a, b) => punti(b) - punti(a))[0];
    };
    /* Legge ad alta voce; la promessa si risolve quando ha finito (o dopo un tempo massimo), cos\u00EC in conversazione non mi sento da solo. */
    const parla = (testo) => new Promise((resolve) => {
      try {
        const ss = W.speechSynthesis;
        if (!ss || !testo) { resolve(); return; }
        ss.cancel();
        const maschera = this._VOCE && this._VOCE.mascheraParlato ? this._VOCE.mascheraParlato : (x) => x.replace(/\d{6,}/g, "\u2026");
        const t = maschera(String(testo).slice(0, 600));  // numeri lunghi (IBAN, carte) non si leggono ad alta voce
        const u = new SpeechSynthesisUtterance(t);
        u.lang = "it-IT";
        const imp = this._VOCE && this._VOCE.leggiImpostazioni ? this._VOCE.leggiImpostazioni() : null;
        const voci = ss.getVoices() || [];
        const v = (imp && imp.voce && voci.find((x) => x.voiceURI === imp.voce)) || scegliVoce(voci);
        if (v) u.voice = v;
        u.rate = imp ? imp.vel : 1.02; u.pitch = 1;
        vb.emit({ t: "parla", v: true });
        const fine = setTimeout(() => { vb.emit({ t: "parla", v: false }); resolve(); }, 3000 + t.length * 90);
        u.onend = u.onerror = () => { clearTimeout(fine); vb.emit({ t: "parla", v: false }); resolve(); };
        ss.speak(u);
      } catch (e) { resolve(); }
    });
    const manda = async (testo, davoce) => {
      const t = (testo || campo.value).trim();
      if (!t) return;
      try { if (W.speechSynthesis) W.speechSynthesis.cancel(); } catch (e) { /* ok */ }
      campo.value = "";
      const tid = this._tid, lista = this._chat;
      lista.push({ da: "io", testo: t });
      vb.emit({ t: "utente", testo: t });
      this._pendT[tid] = (this._pendT[tid] || 0) + 1;
      disegna();
      const lavoro = (this._catena[tid] || Promise.resolve()).then(async () => {
        let risposta = "";
        try {
          if (this._ragiona && CENTRO && !ctx) {
            const q = await CENTRO.chiediRagionando((c, a) => this.call(c, a), t, lista);
            risposta = q.testo; if (this._tid === tid) { tocco = null; scelte = []; }
            lista.push({ da: "ai", testo: risposta, nota: q.nota, proposte: q.proposte, errore: q.errore });
            if (!q.errore) vb.emit({ t: "lio", testo: risposta, tocco: null, scelte: [] });
          } else {
            const args = ctx ? { text: t, mail_key: ctx.key } : { text: t, thread: tid };
            if (davoce) args.voce = true;
            const r = await this.call("chat", args, 90000);   // piu' modelli in fila possono superare i 25 secondi
            risposta = (r && r.testo) || "Non ho una risposta per questo.";
            if (this._tid === tid) { tocco = (r && r.tocco) || null; scelte = (r && Array.isArray(r.scelte)) ? r.scelte.slice(0, 6) : []; }
            lista.push({ da: "ai", testo: risposta, proposta: r && r.memoria_proposta, perche: !!(r && r.perche) });   // memoria che cresce
            vb.emit({ t: "lio", testo: risposta, tocco: (r && r.tocco) || null, scelte: (r && Array.isArray(r.scelte)) ? r.scelte.slice(0, 6) : [] });
          }
        } catch (e) {
          const perche = e && e.message ? " (" + String(e.message).slice(0, 140) + ")" : "";
          lista.push({ da: "ai", errore: true, testo: "Non riesco a rispondere adesso. Riprova tra un attimo." + perche });
        }
        this._pendT[tid] = Math.max(0, (this._pendT[tid] || 1) - 1);
        if (this._tid === tid) disegna();
        if (risposta && this._tid === tid && !this._chiamata && (davoce || leggi() || conv.attiva)) await parla(risposta);   // in chiamata legge lei (lio_extra_chiamata.js)
      });
      this._catena[tid] = lavoro.catch(() => {});
      await lavoro;
    };
    invia.addEventListener("click", () => {
      if (finisciVoce && !campo.value.trim()) { finisciVoce(); return; }
      manda();
    });
    const mic = h("button", { class: "icon-btn", "aria-label": "Parla all'assistente", "aria-pressed": "false" }, icon("microfono", 22));
    // l'interruttore "Ragiona su più aree" viene dal Centro: lo carico ora e lo appendo appena pronto
    const ragiona = !ctx ? h("div", { class: "ragiona-slot" }) : null;
    if (ragiona) caricaCentro(this).then((C) => { if (C) ragiona.appendChild(C.interruttoreRagiona(this, h)); });
    const segna = (testo) => { campo.placeholder = testo || segnaposto; };

    /* -- Conversazione a voce: registro, il Raspberry trascrive (Whisper, in casa), rispondo, riascolto. -- */
    const conv = { attiva: false, stato: "fermo", chiudi: null, muto: false };
    /* Canale verso la schermata di voce (lio_extra_voce.js): solo eventi, nessuna logica. */
    const vb = this._voceBus || (this._voceBus = { fn: null, api: null, emit(e) { try { if (this.fn) this.fn(e); } catch (x) { /* la schermata non deve rompere la chat */ } } });
    { let _st = "fermo"; Object.defineProperty(conv, "stato", { get: () => _st, set: (v) => { if (v !== _st) { _st = v; vb.emit({ t: "stato", v }); } }, enumerable: true }); }
    const fermaConversazione = () => {
      if (!conv.attiva) return;
      conv.attiva = false; conv.stato = "fermo"; finisciVoce = null; statoInvia();
      try { if (conv.chiudi) conv.chiudi(); } catch (e) { /* gia' chiuso */ }
      conv.chiudi = null;
      mic.setAttribute("aria-pressed", "false");
      segna("");
    };
    const aBase64 = (u8) => {
      let out = "";
      for (let i = 0; i < u8.length; i += 0x8000) out += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
      return btoa(out);
    };
    /* Float32 a sr Hz -> PCM 16 bit mono a 16 kHz (media per finestre: niente librerie). */
    const aPcm16k = (pezzi, sr) => {
      let n = 0;
      for (const p of pezzi) n += p.length;
      const tutto = new Float32Array(n);
      let o = 0;
      for (const p of pezzi) { tutto.set(p, o); o += p.length; }
      const r = sr / 16000, m = Math.floor(n / r), out = new Int16Array(m);
      for (let i = 0; i < m; i += 1) {
        const da = Math.floor(i * r), a2 = Math.max(da + 1, Math.floor((i + 1) * r));
        let somma = 0;
        for (let k = da; k < a2 && k < n; k += 1) somma += tutto[k];
        const v = Math.max(-1, Math.min(1, somma / (a2 - da)));
        out[i] = v < 0 ? v * 0x8000 : v * 0x7FFF;
      }
      return new Uint8Array(out.buffer);
    };
    const avviaConversazione = async () => {
      if (conv.attiva) { fermaConversazione(); this._toast("Ho smesso di ascoltare."); return; }
      const AC = W.AudioContext || W.webkitAudioContext;
      const md = W.navigator && W.navigator.mediaDevices;
      if (!AC || !md || !md.getUserMedia) { this._toast(W.isSecureContext === false ? "Il telefono blocca il microfono su indirizzi senza HTTPS. Per ora usa quello della tastiera." : "Il microfono non è disponibile in questa app: usa quello della tastiera."); campo.focus(); return; }
      // questi due passaggi devono partire subito dal tocco, altrimenti iPhone blocca audio e microfono
      const ac = this._acPre || new AC();
      this._acPre = null;
      const pronto = ac.resume ? ac.resume() : Promise.resolve();
      const flusso = this._micOttieni(md);
      try { const u0 = new SpeechSynthesisUtterance(" "); u0.volume = 0; W.speechSynthesis && W.speechSynthesis.speak(u0); } catch (e) { /* ok */ }
      let stream;
      try { await pronto; stream = await flusso; } catch (e) {
        try { ac.close(); } catch (e2) { /* ok */ }
        this._toast("Non posso usare il microfono: abilitalo per questa app nelle impostazioni del telefono.");
        return;
      }
      const sr = ac.sampleRate;
      const src = ac.createMediaStreamSource(stream);
      const proc = ac.createScriptProcessor(4096, 1, 1);
      const muto = ac.createGain(); muto.gain.value = 0;
      src.connect(proc); proc.connect(muto); muto.connect(ac.destination);
      conv.attiva = true; conv.stato = "attesa";
      mic.setAttribute("aria-pressed", "true");
      segna("Ti ascolto…");
      conv.chiudi = () => {
        try { proc.onaudioprocess = null; proc.disconnect(); src.disconnect(); } catch (e) { /* ok */ }
        this._micRilascia(stream);  // il permesso resta: il microfono si riusa per qualche minuto senza richiederlo di nuovo
        try { ac.close(); } catch (e) { /* ok */ }
      };
      const bloccoSec = 4096 / sr;
      let pre = [], reg = [], voceBlocchi = 0, silenzio = 0, durata = 0, idle = 0, rumore = 0, calib = 0, voceMedia = 0;
      const ricomincia = () => { pre = []; reg = []; voceBlocchi = 0; silenzio = 0; durata = 0; idle = 0; voceMedia = 0; finisciVoce = null; statoInvia(); conv.stato = "attesa"; segna("Ti ascolto…"); };
      const elabora = async (pezzi) => {
        conv.stato = "pensa"; finisciVoce = null; statoInvia(); segna("Ho sentito, ci penso…");
        try {
          const pcm = aPcm16k(pezzi, sr);
          const r = await this.call("voce_trascrivi", { audio: aBase64(pcm) }, 90000);
          const testo = ((r && r.testo) || "").trim();
          if (!conv.attiva || !vivo) return;
          if (testo.length < 2) { ricomincia(); return; }
          conv.stato = "risponde"; segna("Rispondo…");
          await manda(testo, true);
        } catch (e) {
          if (conv.attiva && vivo) this._toast(e.message || "Non ho capito, riprova.");
        }
        if (conv.attiva && vivo) ricomincia();
      };
      proc.onaudioprocess = (ev) => {
        if (!conv.attiva || conv.stato === "pensa" || conv.stato === "risponde") return;
        if (conv.muto) return;
        const d = ev.inputBuffer.getChannelData(0);
        let q = 0;
        for (let i = 0; i < d.length; i += 1) q += d[i] * d[i];
        const rms = Math.sqrt(q / d.length);
        vb.emit({ t: "livello", v: rms });
        if (calib < 6) { rumore = Math.max(rumore, rms); calib += 1; return; }  // primi ~0,5 s: misuro il rumore di fondo
        const soglia = Math.max(0.015, rumore * 2.5);
        const copia = new Float32Array(d);
        if (conv.stato === "attesa") {
          idle += bloccoSec;
          pre.push(copia); if (pre.length > 4) pre.shift();
          voceBlocchi = rms > soglia ? voceBlocchi + 1 : 0;
          if (voceBlocchi >= 2) {
            reg = pre.slice(); pre = []; conv.stato = "registra"; segna("Ti sento… tocca Invia quando hai finito"); silenzio = 0; durata = reg.length * bloccoSec; idle = 0; voceMedia = rms;
            finisciVoce = () => {  // fine decisa a mano: mando quello che ho registrato
              if (!conv.attiva || conv.stato !== "registra" || !reg.length) return;
              const pezzi = reg; reg = [];
              elabora(pezzi);
            };
            statoInvia();
          }
          else if (idle > 25) { fermaConversazione(); this._toast("Non ti sento più: ho fermato l'ascolto."); }
          return;
        }
        // conv.stato === "registra"
        reg.push(copia); durata += bloccoSec;
        // silenzio = sotto la soglia, oppure molto piu' basso di come stai parlando (stanze rumorose, fruscio costante)
        const parla = rms > soglia && rms > voceMedia * 0.3;
        if (rms > soglia) voceMedia = voceMedia ? voceMedia * 0.9 + rms * 0.1 : rms;
        silenzio = parla ? 0 : silenzio + bloccoSec;
        if (silenzio >= 2.2 || durata >= 22) {  // 2,2 s di pausa: ti lascio il tempo di pensare tra una frase e l'altra
          const pezzi = reg; reg = [];
          if (durata - silenzio < 0.35) { ricomincia(); return; }  // un colpo, non una frase
          elabora(pezzi);
        }
      };
    };

    vb.api = {
      muto: (on) => { conv.muto = !!on; },
      attiva: () => conv.attiva,
      avvia: () => { if (!conv.attiva) mic.click(); },
      fine: () => { if (conv.attiva) fermaConversazione(); },
      manda: (t) => manda(t, true),
      interrompi: () => { try { if (W.speechSynthesis) W.speechSynthesis.cancel(); } catch (e) { /* ok */ } },
    };
    mic.addEventListener("click", async () => {
      if (conv.attiva) { fermaConversazione(); this._toast("Ho smesso di ascoltare."); return; }
      if (inAscolto) { try { rec.stop(); } catch (e) { /* ok */ } return; }
      let ok = false;
      try { ok = localStorage.getItem("assistente_voce_ok2") === "1"; } catch (e) { ok = false; }
      if (!ok) {
        const si = await this._conferma({ titolo: "Parlare con l'assistente?", conferma: "Ho capito",
          testo: "Il telefono registra la tua voce e la manda al Raspberry di casa, che la trascrive con Whisper. L'audio non esce dalla rete di casa e non lo salvo: dopo la trascrizione lo butto. Le risposte le leggo con la voce del telefono.",
          dettagli: ["Si ferma da sola se resti in silenzio", "Mail, soldi e serrature le confermi con un tocco"] });
        // la conferma svuota l'overlay (e quindi la chat): la riapro, e se ha detto sì parto ad ascoltare
        if (!si) { this._apriChiedi(ctx); return; }
        try { localStorage.setItem("assistente_voce_ok2", "1"); } catch (e) { /* ok */ }
        this._apriChiedi(Object.assign({}, ctx || {}, { ascolta: true }));
        return;
      }
      let motivoVoce = "";
      if (!this._voceOk) {  // se prima non rispondeva ricontrollo: Whisper puo' essere partito nel frattempo
        try { const st = await this.call("voce_stato"); this._voceOk = !!(st && st.disponibile); motivoVoce = (st && st.motivo) || ""; } catch (e) { this._voceOk = false; motivoVoce = "L'assistente non risponde"; }
      }
      if (this._voceOk) { avviaConversazione(); return; }
      if (!SR) {
        this._toast("Non raggiungo Whisper" + (motivoVoce ? " (" + motivoVoce + ")" : "") + ". Controlla che sia acceso in Home Assistant; intanto usa il microfono della tastiera.");
        campo.focus(); return;
      }
      try { W.speechSynthesis && W.speechSynthesis.cancel(); } catch (e) { /* ok */ }
      let finale = "";
      rec = new SR();
      rec.lang = "it-IT"; rec.interimResults = true; rec.continuous = false;
      rec.onresult = (ev) => {
        let provvisorio = "";
        for (let i = ev.resultIndex; i < ev.results.length; i += 1) {
          const r = ev.results[i];
          if (r.isFinal) finale += r[0].transcript; else provvisorio += r[0].transcript;
        }
        campo.value = (finale + provvisorio).trim();
      };
      rec.onerror = (ev) => {
        const e = ev && ev.error;
        if (e === "not-allowed" || e === "service-not-allowed") this._toast("Il microfono non è consentito: abilitalo nelle impostazioni del telefono, oppure usa quello della tastiera.");
        else if (e !== "aborted" && e !== "no-speech") this._toast("Non ho sentito bene, riprova.");
        else if (e === "no-speech") this._toast("Non ho sentito niente.");
      };
      rec.onend = () => {
        inAscolto = false; mic.setAttribute("aria-pressed", "false"); campo.placeholder = segnaposto;
        if (vivo && finale.trim()) manda(finale, true);
      };
      segnaposto = campo.placeholder;
      try { rec.start(); inAscolto = true; mic.setAttribute("aria-pressed", "true"); campo.placeholder = "Ti ascolto…"; }
      catch (e) { this._toast("Non riesco ad ascoltare adesso."); }
    });
    // "+": cio' che prima stava nel pulsante tondo (foto di un documento, nota, promemoria); non ha senso dentro una mail
    const piu = ctx ? null : h("button", { class: "icon-btn", "aria-label": "Aggiungi: fotografa un documento, appunta una nota, ricordami qualcosa", onclick: () => this._foglioAggiungi() }, "+");
    const voce = h("button", { class: "icon-btn", "aria-label": "Leggi le risposte ad alta voce", "aria-pressed": leggi() ? "true" : "false" }, icon("altoparlante", 20));
    voce.addEventListener("click", () => {
      const on = !leggi();
      try { localStorage.setItem("assistente_voce_letta", on ? "1" : "0"); } catch (e) { /* ok */ }
      voce.setAttribute("aria-pressed", on ? "true" : "false");
      if (!on) { try { W.speechSynthesis && W.speechSynthesis.cancel(); } catch (e) { /* ok */ } }
      this._toast(on ? "Leggo le risposte ad alta voce." : "Risposte solo scritte.");
    });
    campo.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); manda(); } });
    const sugg = h("div", { class: "sugg" }, (ctx ? ["Riassumila", "Cosa devo fare?", "Prepara una risposta", "Ci sono scadenze?"]
      : [["\uD83D\uDCCB In sospeso", "Cosa ho in sospeso"], ["\uD83D\uDCB6 Spese", "Spese del mese"], ["\uD83E\uDDFE Bollette", "Bollette da pagare"], ["\uD83D\uDCA1 Idee", "Che idee hai per me?"]]).map((t) => {
      const [et, msg] = Array.isArray(t) ? t : [t, t];
      return h("button", { class: "pill", "aria-label": msg, onclick: () => manda(msg) }, et);
    }));
    const titolo = h("h2", { text: this._tid === "main" ? "Lio" : (this._titoliChat && this._titoliChat[this._tid]) || "Chat" });
    const elencoBtn = ctx ? h("span") : h("button", { class: "icon-btn", "aria-label": "Le tue chat e i lavori in corso", onclick: () => this._apriElencoChat() }, icon("chat", 20));
    const rif = ctx ? h("div", { class: "kv", role: "note", text: "Sulla mail: " + (ctx.oggetto || "(senza oggetto)") }) : null;
    const foglio = h("div", { class: "sheet chatsheet" + (pagina ? " chatpage" : ""), role: pagina ? "region" : "dialog", "aria-modal": pagina ? null : "true", "aria-label": pagina ? "Chat con Lio" : "Chiedi all'assistente" },
      pagina ? null : h("div", { class: "grab", "aria-hidden": "true" }),
      h("div", { class: "ch-h" }, h("div", { style: "display:flex" }, elencoBtn, voce), titolo, pagina ? null : h("button", { class: "link", "aria-label": "Chiudi", onclick: chiudi }, "Fine")),
      h("div", { class: "chat" }, rif, log, sugg, ragiona, h("div", { class: "composer" }, piu, mic, h("div", { class: "pillfield" }, campo, invia))));
    campo.addEventListener("input", () => statoInvia());
    if (pagina) {
      this._tab = "chat";
      this._drawTabs();
      clear(this._content);
      this._content.scrollTop = 0;
      this._content.classList.toggle("chatmode", true);
      this._content.appendChild(foglio);
    } else {
      clear(this._overlay);
      this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(); } }, foglio));
    }
    disegna();
    segnaposto = campo.placeholder;
    if (pagina) {
      const base = () => this._persSaluto(salutoOra(), null);
      const frase = (b, t) => { try { return MUSE && MUSE.fraseSaluto ? MUSE.fraseSaluto(b, t) : b + "."; } catch (e) { return b + "."; } };
      saluto.textContent = frase(base(), undefined);
      this.call("home").then((r) => {
        if (!vivo) return;
        const t = (r && r.today) || {};
        // stesso conteggio delle schede: le pratiche rimandate con "Dopo" non contano ne' qui ne' in «Adesso»
        const attive = (l) => (Array.isArray(l) ? l : []).filter((c) => c && (c.id === undefined || c.id === null || !this._dopoAttivo("p:" + c.id)));
        saluto.textContent = frase(this._persSaluto(salutoOra(), t.nome), Object.assign({}, t, { scadenze: attive(t.scadenze), urgenti: attive(t.urgenti) }));
        if (!this._soloTab) this._statoChat(stato, r, () => vivo);
      }, () => {});
      this._museCarica().then((M) => { if (M && vivo && M.montaHubChat) { try { M.montaHubChat(this, h, hub); } catch (e) { hub.hidden = true; } } else if (vivo) hub.hidden = true; });
    }
    // stato del lavoro, carte da scegliere, Invia/Ferma, chiamata a voce, acquisti: modulo a parte, se manca la chat resta com'e'
    if (EXTRA && EXTRA.caricaVoce && !this._VOCE) EXTRA.caricaVoce().then((V) => { if (V) this._VOCE = V; }, () => {});
    if (EXTRA && EXTRA.caricaChat) EXTRA.caricaChat().then((C) => {
      if (!C || !vivo) return;
      if (C.CSS && !this._cssChat) { this._cssChat = true; const st = document.createElement("style"); st.textContent = C.CSS; this.shadowRoot.appendChild(st); }
      this._chatExtra = C.installa(this, h, { foglio, campo, invia, mic, chiudi, apriVoce: () => this._apriVoce(mic), apriChiamata: () => this._apriChiamata(), apriAssistente: () => { chiudi(); this._apriAssistente(); } });
    }, () => {});
    this._museCarica().then((M) => { if (M && vivo && M.decoraChat) { try { M.decoraChat(this, h, { foglio, campo, invia, mic, piu, chiudi, icon }); } catch (e) { /* la chat funziona lo stesso */ } } });
    if (!ctx) this._montaLavoriChat(h, log, () => vivo && foglio.isConnected, disegna);
    this._preparaChiamata().catch(() => {});
    if (this._voceOk === undefined) this.call("voce_stato").then((st) => { this._voceOk = !!(st && st.disponibile); }, () => { this._voceOk = false; });
    if (ascolta) {
      let schermo = false;
      try { schermo = sessionStorage.getItem("lio_voce_schermo") === "1"; sessionStorage.removeItem("lio_voce_schermo"); } catch (e) { schermo = false; }
      if (schermo && this._VOCE && this._VOCE.apri) { this._apriVoce(mic); return; }
    }
    if (ascolta) mic.click();  // dal microfono della schermata Oggi: si parte ad ascoltare subito
  }

  /* Lavori partiti dalla chat (schede da approvare, risultati): modulo a parte, con l'interruttore spento non fa niente. */
  async _montaLavoriChat(h, log, vivo, ridisegna) {
    try {
      const L = await import("./lio_extra_lavori.js" + SFX);
      const A = EXTRA && EXTRA.caricaAgente ? await EXTRA.caricaAgente() : null;
      if (!vivo()) return;
      if (!this._cssLavori) { this._cssLavori = true; const st = document.createElement("style"); st.textContent = L.CSS; this.shadowRoot.appendChild(st); }
      if (A && A.CSS && !this._cssAgente) { this._cssAgente = true; const st = document.createElement("style"); st.textContent = A.CSS; this.shadowRoot.appendChild(st); }
      L.monta(this, h, { log, vivo, ridisegna, lista: () => this._chat, tid: () => this._tid,
        consenso: A && A.consensoCard ? (u, dopo) => A.consensoCard(this, h, u, () => dopo()) : null });
    } catch (e) { /* la chat funziona lo stesso */ }
  }

  /* Schermata di conversazione vocale a tutto schermo; se il modulo manca o manca il consenso, si usa il microfono di sempre. */
  _apriVoce(mic) {
    const V = this._VOCE;
    if (!V || !V.apri) { mic.click(); return; }
    let ok = false;
    try { ok = localStorage.getItem("assistente_voce_ok2") === "1"; } catch (e) { ok = false; }
    if (!ok) { try { sessionStorage.setItem("lio_voce_schermo", "1"); } catch (e) { /* ok */ } mic.click(); return; }
    V.apri(this, h, { bus: this._voceBus, call: (c, a) => this.call(c, a), toast: (t) => this._toast(t) });
  }

  /* Chiamata a voce continua (riconoscimento del browser, a turni); se il modulo manca la chat resta com'e'. */
  _apriChiamata() {
    if (this._chiamata) { this._chiamata.mostra(); return; }
    if (!(EXTRA && EXTRA.caricaChiamata)) { this._toast("La chiamata a voce non \u00E8 disponibile."); return; }
    const apri = (x) => {
      if (!x || !x.M || !x.M.apri) { this._toast("La chiamata a voce non \u00E8 disponibile."); return; }
      x.M.apri(this, h, { bus: this._voceBus, call: (c, a) => this.call(c, a), toast: (t) => this._toast(t), continua: x.continua });
    };
    if (this._chiamataPronta) { apri(this._chiamataPronta); return; }   // subito, dentro il tocco: il microfono parte
    this._preparaChiamata().then(apri);
  }

  /* Carica la chiamata prima del tocco: su iPhone, dopo un'attesa il tocco non vale piu' per accendere il microfono. */
  _preparaChiamata() {
    if (!(EXTRA && EXTRA.caricaChiamata)) return Promise.resolve(null);
    return EXTRA.caricaChiamata().then(async (M) => {
      let continua = null;   // chiamata continua (prova): solo se accesa e pronta, altrimenti resta quella di prima
      try { const D = await import("./lio_extra_dialogo.js" + SFX); continua = await D.preparaContinua(this); } catch (e) { continua = null; }
      this._chiamataPronta = { M, continua };
      return this._chiamataPronta;
    }, () => null);
  }

  /* Grafica Muse-like: modulo a parte (lio_extra_muse.js). Se non c'e' o fallisce, il pannello resta com'e'. */
  _museCarica() {
    if (!(EXTRA && EXTRA.caricaMuse)) return Promise.resolve(null);
    return EXTRA.caricaMuse().then((M) => {
      if (M && M.CSS && !this._cssMuse) { this._cssMuse = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
      return M || null;
    }, () => null);
  }
  _museSezione(sez, b) {
    const box = h("div", { class: "sec" });
    b.appendChild(box);
    this._museCarica().then((M) => {
      try {
        if (!M) throw new Error("no");
        if (sez === "menu") M.montaOrdine(this, h, box); else M.montaIntegrazioni(this, h, box, { icon, extra: EXTRA });
      } catch (e) { box.appendChild(this._msg("Questa schermata non e' disponibile adesso.", true)); }
    });
  }
  _apriMenu() {
    this._museCarica().then((M) => {
      try { if (!M) throw new Error("no"); M.apriMenu(this, h, { icon, extra: EXTRA }); }
      catch (e) { this._toast("Il menu non e' disponibile adesso."); }
    });
  }
  /* Apre una sezione del menu: le schermate della barra e Oggi/Posta/Soldi/Casa con _go, le Integrazioni dalle impostazioni. */
  _vaiSezione(id) {
    this._showSettings = false; this._showRegistro = false; this._detailId = null;
    if (id === "oggi") id = "chat";   // vecchio id della schermata Oggi
    if (TAB_APRIBILI.includes(id)) { if (id === "posta") this._postaElenco = false; this._go(id); return; }
    if (id === "integrazioni") { this._impApri("integrazioni"); return; }
  }

  /* Elenco delle chat e dei lavori: cambiare chat non perde niente, ogni chat ha i suoi messaggi. */
  async _cambiaChat(tid) {
    this._tid = tid;
    if (!this._chats[tid]) {
      this._chats[tid] = [];
      try {
        const T = EXTRA && EXTRA.caricaThread ? await EXTRA.caricaThread() : null;
        const m = await this.call("thread_messaggi", { id: tid });
        if (T) this._chats[tid].push(...T.messaggiDaServer(m.messaggi));
      } catch (e) { /* chat nuova */ }
    }
    this._chat = this._chats[tid];
    try {
      const el = await this.call("thread_elenco");
      this._titoliChat = {}; (el.chat || []).forEach((t) => { this._titoliChat[t.id] = t.titolo; });
    } catch (e) { /* titolo di riserva */ }
    this._apriChiedi();
  }

  _apriElencoChat() {
    if (!(EXTRA && EXTRA.caricaThread)) { this._toast("Le chat non sono disponibili."); return; }
    EXTRA.caricaThread().then((T) => {
      if (!T) { this._toast("Le chat non sono disponibili."); return; }
      if (T.CSS && !this._cssAgente) { /* gli stili dell'elenco sono quelli dell'Assistente */ }
      const mostra = () => T.apriElenco(this, h, { tid: this._tid, cambia: (t) => this._cambiaChat(t), apriLavori: () => this._apriAssistente(), riapri: mostra });
      const avvia = () => mostra();
      if (EXTRA.caricaAgente && !this._cssAgente) EXTRA.caricaAgente().then((M) => { if (M && M.CSS) { this._cssAgente = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); } avvia(); }, avvia);
      else avvia();
    }, () => this._toast("Le chat non sono disponibili."));
  }

  /* «Memoria che cresce»: la proposta e il «perché» sotto la risposta (lio_extra_memoria.js). */
  _cartaMemoria(bolle, m, manda) {
    if (!(EXTRA && EXTRA.caricaMemoria)) return;
    const slot = h("div");
    bolle.appendChild(slot);
    EXTRA.caricaMemoria().then((M) => {
      if (!M) return;
      if (!this._cssMemoria) { this._cssMemoria = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
      M.cartaRisposta(this, h, slot, m, manda);
    });
  }

  /* Foglio "Aggiungi" della chat: foto di un documento, nota, promemoria. */
  _foglioAggiungi() {
    this._foglioAzioni("Aggiungi", [
      { nome: "Fotografa un documento", fn: () => this._apriDocumento() },
      { nome: "Appunta una nota", fn: () => this._apriChiedi({ precompila: "Appunta: " }) },
      { nome: "Ricordami di fare una cosa", fn: () => this._apriChiedi({ precompila: "Ricordami di " }) },
      { nome: "Ragiona su più aree: " + (this._ragiona ? "acceso" : "spento") + " (posta, soldi e casa insieme)", fn: () => { this._ragiona = !this._ragiona; this._toast(this._ragiona ? "Ragiono su più aree." : "Ragiono su un'area alla volta."); } },
      { nome: "Torna alla chat", fn: () => this._apriChiedi() },
    ]);
  }

  /* -- Impostazioni ----------------------------------------------------- */
  async _rimuoviCartellaPratiche() {
    const si = await this._conferma({ titolo: "Eliminare la cartella Pratiche?", pericolo: true, conferma: "Rimetti le mail ed elimina",
      testo: "\u00C8 la cartella che avevo creato io in Outlook. Prima rimetto in Posta in arrivo tutte le mail che contiene, poi la elimino: finisce in Posta eliminata e si recupera da l\u00EC.",
      dettagli: ["Le mail restano tutte, in Posta in arrivo", "Le cartelle Pratiche/anno/nome spariscono"] });
    if (si) this._azione(h("button", {}), () => this.call("pratiche_cartella_elimina", { conferma: true }), "Fatto.", () => this._go(this._tab));
  }

  _impVai(sez) { this._impSez = sez; this._go(this._tab); }

  /* Impostazioni della persona con codice (partner): solo «Come ti avviso», le automazioni in sola lettura e «Esci». */
  _viewImpostazioniPartner() {
    const box = h("div", { class: "page" });
    this._content.appendChild(box);
    box.appendChild(h("header", { class: "head" }, h("div", { class: "t" }, h("h1", { class: "big-t", text: "Impostazioni" }))));
    const corpo = h("div", { class: "page", style: "padding:0" });
    box.appendChild(corpo);
    const P = import("./lio_extra_push.js" + SFX).catch(() => null);
    this._carica(corpo, () => this.call("persona_me"), (me, b) => {
      b.appendChild(h("div", { class: "imp-foot", text: "Sei dentro come " + (me.nome || "") + "." }));
      const att = new Set(me.attive || []);
      const lista = h("div", { class: "list" });
      for (const c of me.categorie || []) {
        const sw = h("button", { class: "sw", role: "switch", "aria-checked": att.has(c.id) ? "true" : "false", "aria-label": c.nome });
        sw.addEventListener("click", async () => {
          const nuovo = sw.getAttribute("aria-checked") !== "true";
          sw.disabled = true;
          try {
            if (nuovo) att.add(c.id); else att.delete(c.id);
            const r = await this.call("persona_prefs_set", { attive: Array.from(att) });
            sw.setAttribute("aria-checked", nuovo ? "true" : "false");
            void r;
          } catch (e) { if (nuovo) att.delete(c.id); else att.add(c.id); this._toast(e.message); }
          sw.disabled = false;
        });
        lista.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: c.nome })), sw));
      }
      b.appendChild(h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Come ti avviso" }), lista,
        h("div", { class: "imp-foot", text: me.categorie && me.categorie.length ? "Scegli di cosa ti avviso su questo telefono." : "Riccardo non ha attivato nessun avviso per te." })));
      const stato = h("div", { class: "imp-foot", text: (me.dispositivi ? "Notifiche attive su " + me.dispositivi + (me.dispositivi === 1 ? " telefono." : " telefoni.") : "Notifiche non ancora attive su questo telefono.") });
      const attiva = h("button", { class: "btn primary", onclick: async () => {
        attiva.disabled = true;
        try {
          const m = await P;
          if (!m || !m.attivaPush) throw new Error("Non riesco ad attivare le notifiche adesso.");
          const call = (c, a) => (c === "push_stato"
            ? Promise.resolve({ pronto: me.push_pronto, chiave: me.chiave_push, motivo: "Le notifiche non sono pronte: dillo a Riccardo." })
            : c === "push_iscrivi" ? this.call("push_registra", { sub: a.sub, ua: a.ua, app: a.app }) : this.call(c, a));
          await m.attivaPush(call);
          stato.textContent = "Notifiche attive su questo telefono.";
          this._toast("Notifiche attivate.");
        } catch (e) { this._toast(e.message || "Non riesco ad attivare le notifiche."); }
        attiva.disabled = false;
      } }, "Attiva le notifiche su questo telefono");
      b.appendChild(h("div", { class: "btn-row" }, attiva));
      b.appendChild(stato);
      // automazioni della casa: si vedono, non si cambiano (il server rifiuta comunque ogni modifica)
      const listaAuto = h("div", { class: "list" });
      const secAuto = h("section", { class: "sec", style: "display:none" }, h("div", { class: "eyebrow", text: "Automazioni" }), listaAuto,
        h("div", { class: "imp-foot", text: "Le vedi tutte. Solo Riccardo può cambiarle." }));
      b.appendChild(secAuto);
      if (EXTRA && EXTRA.caricaAutomazioni) EXTRA.caricaAutomazioni().then((M) => {
        const fn = M && M.apriAutomazioni;
        if (typeof fn !== "function") return;
        if (M.CSS && !this._cssAuto) { this._cssAuto = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
        listaAuto.appendChild(this._impRiga("casa", "#A87B0B", "Automazioni della casa", "", () => { Promise.resolve(fn(this, h)).catch(() => this._toast("Non riesco ad aprire le automazioni adesso.")); }));
        secAuto.style.display = "";
      }, () => {});
      b.appendChild(h("section", { class: "sec" }, h("div", { class: "list" },
        h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Altre impostazioni" }), h("div", { class: "ss", text: "Solo Riccardo può cambiarle." }))))));
      b.appendChild(h("div", { class: "btn-row" }, h("button", { class: "btn danger", onclick: async () => {
        const si = await this._conferma({ titolo: "Uscire da Lio?", conferma: "Esci", testo: "Per rientrare ti serve di nuovo il codice." });
        if (si && this._esci) this._esci();
      } }, "Esci")));
    });
  }

  _viewImpostazioni() {
    if (this._soloTab) return this._viewImpostazioniPartner();
    const box = h("div", { class: "page" });
    this._content.appendChild(box);
    const sez = this._impSez || null;
    const titoli = { posta: "Posta", giri: "Giri automatici", notifiche: "Notifiche", privacy: "Privacy e IA", soldi: "Soldi", impara: "Memoria", appunti: "Memoria", copie: "Copie e cloud", assistente: "Intelligenza artificiale", g_collega: "Collegamenti", g_dati: "Privacy e dati", g_avanzate: "Avanzate", cloud: "Copie e cloud", casa: "Casa", collegamenti: "Collegamenti", integrazioni: "Integrazioni", menu: "Menu e sezioni" };
    const PADRE = { integrazioni: "g_collega", posta: "g_collega", soldi: "g_collega", casa: "g_collega", privacy: "g_dati", copie: "g_dati", giri: "g_avanzate", menu: "g_avanzate" };
    const padre = PADRE[sez] || null;
    if (sez) box.appendChild(h("button", { class: "back", "aria-label": "Torna alle impostazioni", onclick: () => this._impVai(padre) }, icon("indietro", 22), padre ? titoli[padre] : "Impostazioni"));
    else box.appendChild(h("button", { class: "back", "aria-label": "Torna indietro", onclick: () => { this._showSettings = false; this._go(this._tab); } }, icon("indietro", 22), "Indietro"));
    box.appendChild(h("header", { class: "head" }, h("div", { class: "t" }, h("h1", { class: sez ? "" : "big-t", text: sez ? (titoli[sez] || "Impostazioni") : "Impostazioni" }))));
    const corpo = h("div", { class: "page", style: "padding:0" });
    box.appendChild(corpo);
    this._carica(corpo, () => Promise.all([this.call("settings_get"), this.call("servizio_stato").catch(() => [])]),
      ([s, serv], b) => this._disegnaImpostazioni(s || {}, serv, b));
  }

  /* Riga stile iPhone: icona colorata, nome, valore a destra, freccia. */
  _impRiga(ico, colore, nome, valore, onclick) {
    const v = h("span", { class: "v", text: valore || "" });
    const r = h("button", { class: "imp-row", onclick },
      h("span", { class: "imp-ico", "aria-hidden": "true" }, icon(ico, 20)),
      h("span", { class: "nm", text: nome }), v, h("span", { class: "chev", "aria-hidden": "true", text: "\u203A" }));
    r._v = v;
    return r;
  }

  /* Gruppo di interruttori; la descrizione sta sotto, piccola, come nelle Impostazioni di iPhone. */
  /* Fase 1: la chat di adesso e «un solo cervello» sulle stesse frasi inventate, con il modello vero. */
  _provaChat(b) {
    const esito = h("div", { class: "imp-foot", role: "status" });
    const riga = (nome, r) => nome + ": " + r.giusti + " su " + r.totale + (r.senza_risposta ? " (" + r.senza_risposta + " senza risposta)" : "");
    const leggi = () => this.call("ia_prova_chat_stato").then((d) => {
      esito.textContent = !d || (!d.quando && !d.in_corso && !d.errore) ? "Mai provata." : d.errore ? "La prova non è riuscita (" + d.errore + ")."
        : d.in_corso ? "Prova in corso: ci vogliono alcuni minuti. Tocca «Aggiorna esito»."
        : riga("Chat di adesso", d.adesso) + " · " + riga("Un solo cervello", d.cervello);
    }, () => { esito.textContent = "Esito non disponibile."; });
    const via = h("button", { class: "btn plain", style: "min-height:44px" }, "Prova la chat con il modello");
    via.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Avviare la prova?", conferma: "Avvia", testo: "Usa la tua quota del modello (qualche decina di richieste). Le frasi sono inventate: non legge e non cambia niente di tuo." });
      if (si) this._azione(via, () => this.call("ia_prova_chat", { conferma: true }), "Prova avviata.", () => { via.disabled = false; leggi(); });
    });
    const agg = h("button", { class: "btn plain", style: "min-height:44px", onclick: leggi }, "Aggiorna esito");
    b.appendChild(h("div", { class: "list" }, h("div", { class: "row" }, via), h("div", { class: "row" }, agg)));
    b.appendChild(esito);
    leggi();
  }

  _gruppoInterruttori(b, s, righe, piede, attAuto) {
    const lista = h("div", { class: "list" });
    for (const [chiave, nome] of righe) {
      const sw = h("button", { class: "sw", role: "switch", "aria-checked": s[chiave] ? "true" : "false", "aria-label": nome });
      sw.addEventListener("click", async () => {
        const nuovo = sw.getAttribute("aria-checked") !== "true";
        if (chiave === "auto_move" && nuovo) {
          const si = await this._conferma({ titolo: "Attivare lo spostamento automatico?", pericolo: false, conferma: "Attiva",
            testo: "Da ora sposto da sola le email delle pratiche chiuse nelle cartelle che ti avevo proposto. Non cancello niente e puoi recuperare tutto da Outlook." });
          if (!si) return;
        }
        sw.disabled = true;
        try {
          await this.call("settings_set", { key: chiave, value: nuovo, conferma: true });
          sw.setAttribute("aria-checked", nuovo ? "true" : "false");
          s[chiave] = nuovo;
          if (chiave === "auto_move" && attAuto) attAuto.hidden = !nuovo;
        } catch (e) { this._toast(e.message); }
        sw.disabled = false;
      });
      lista.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: nome })), sw));
    }
    b.appendChild(h("section", { class: "sec" }, lista, piede ? h("div", { class: "imp-foot", text: piede }) : null));
  }

  /* Regole scritte in italiano: propongono; spostano da sole solo se accendi "Automatica". */
  _sezioneRegole(b) {
    const sec = h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Le mie regole" }));
    const campo = h("textarea", { class: "field", rows: "2", placeholder: "Es. le fatture di Dolomiti Energia vanno nella cartella Bollette", "aria-label": "Scrivi una regola" });
    const anteprima = h("div", { class: "list" });
    const elenco = h("div", { class: "list" });
    const vai = h("button", { class: "btn primary" }, "Vedi anteprima");
    sec.appendChild(h("div", { class: "note", text: "Una regola cambia priorità, categoria o scadenza e propone la cartella. Non invia né cancella mai." }));
    sec.appendChild(campo);
    sec.appendChild(h("div", { class: "btn-row" }, vai));
    sec.appendChild(anteprima);
    sec.appendChild(elenco);
    b.appendChild(sec);
    const disegnaElenco = (regole) => {
      clear(elenco);
      if (!regole || !regole.length) { elenco.appendChild(this._msg("Non hai ancora regole.")); return; }
      for (const r of regole) {
        const interruttore = (nome, attivo, on) => {
          const sw = h("button", { class: "sw", role: "switch", "aria-checked": attivo ? "true" : "false", "aria-label": nome + ": " + r.testo });
          sw.addEventListener("click", async () => {
            const nuovo = sw.getAttribute("aria-checked") !== "true";
            if (nuovo) {
              const si = await this._conferma({ titolo: nome === "Automatica" ? "Attivare lo spostamento automatico?" : "Attivare la regola?", conferma: "Attiva", pericolo: false,
                testo: nome === "Automatica" ? "Da ora sposto da sola in «" + ((r.struttura && r.struttura.azione && r.struttura.azione.sposta_in) || "") + "» le nuove mail che corrispondono. Non cancello niente e le ritrovi su Outlook."
                  : "Da ora applico la regola alle nuove mail, senza spostare niente da sola." });
              if (!si) return;
            }
            sw.disabled = true;
            try {
              const d = await this.call("regola_attiva", Object.assign({ id: r.id, conferma: true }, on(nuovo)));
              disegnaElenco(d && d.regole);
            } catch (e) { this._toast(e.message); sw.disabled = false; }
          });
          return h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: nome })), sw);
        };
        const el = h("button", { class: "btn plain" }, "Elimina");
        el.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Eliminare la regola?", conferma: "Elimina", pericolo: true, testo: "Elimino solo la regola. Le mail restano dove sono." });
          if (si) this._azione(el, () => this.call("regola_elimina", { id: r.id, conferma: true }).then((d) => disegnaElenco(d && d.regole)), "Regola eliminata.");
        });
        const righe = [h("div", { class: "sw-row", style: "flex-direction:column;align-items:stretch" },
          h("div", { class: "m" }, h("div", { class: "tt", text: r.testo }), h("div", { class: "ss", text: r.descrizione || "" })))];
        righe.push(interruttore("Attiva", r.attiva, (v) => ({ attiva: v })));
        if (r.puo_spostare) righe.push(interruttore("Automatica", r.auto, (v) => ({ auto: v })));
        righe.push(h("div", { class: "btn-row" }, el));
        for (const x of righe) elenco.appendChild(x);
      }
    };
    vai.addEventListener("click", () => {
      const testo = (campo.value || "").trim();
      if (testo.length < 6) { this._toast("Scrivi la regola in una frase."); return; }
      clear(anteprima);
      vai.disabled = true;
      this.call("regola_proponi", { testo }).then((d) => {
        vai.disabled = false;
        const n = d.corrispondenti || 0;
        const salva = h("button", { class: "btn primary" }, "Salva la regola");
        salva.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Salvare la regola?", conferma: "Salva", pericolo: false, testo: d.descrizione + " Resta una proposta: non sposta niente da sola." });
          if (!si) return;
          this._azione(salva, () => this.call("regola_salva", { testo: d.testo, struttura: d.struttura, conferma: true }).then((x) => { disegnaElenco(x && x.regole); clear(anteprima); campo.value = ""; }), "Regola salvata.");
        });
        anteprima.appendChild(h("div", { class: "sw-row", style: "flex-direction:column;align-items:stretch" },
          h("div", { class: "m" }, h("div", { class: "tt", text: d.descrizione }),
            h("div", { class: "ss", text: n ? "Si applicherebbe a " + n + (n === 1 ? " mail già letta" : " mail già lette") + (d.esempi && d.esempi.length ? ": " + d.esempi.join(" · ") : "") : "Non corrisponde a nessuna mail già letta." })),
          h("div", { class: "btn-row" }, salva)));
      }, (e) => { vai.disabled = false; anteprima.appendChild(this._msg(e.message, true)); });
    });
    this.call("regole").then((r) => disegnaElenco(r), (e) => { clear(elenco); elenco.appendChild(this._msg(e.message, true)); });
  }

  /* Stile di scrittura imparato dalla posta inviata (tutto sul Raspberry). */
  _sezioneStile(b) {
    const sec = h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Stile di scrittura" }));
    const corpo = h("div", { class: "list" });
    sec.appendChild(corpo);
    b.appendChild(sec);
    const gen = this._gen;
    const disegna = (st) => {
      clear(corpo);
      st = st || {};
      let testo = "Non ho ancora imparato come scrivi.";
      if (st.stato === "in_corso") testo = "Sto leggendo la posta inviata\u2026";
      else if (st.stato === "finito") testo = "Imparato da " + st.adatte + " tue mail.";
      else if (st.stato === "poche") testo = "Mail adatte troppo poche (" + (st.adatte || 0) + "): servono almeno 5.";
      else if (st.stato === "errore") testo = st.errore || "Non \u00E8 riuscito.";
      const riga = [h("div", { class: "m" }, h("div", { class: "tt", text: testo }))];
      const s = st.stile;
      if (s) {
        riga[0].appendChild(h("div", { class: "ss", text: [s.saluti && s.saluti.length ? "Saluti: " + s.saluti.join(", ") : null,
          s.chiusure && s.chiusure.length ? "Chiusure: " + s.chiusure.join(", ") : null, s.parole_medie ? "circa " + s.parole_medie + " parole" : null].filter(Boolean).join(" \u00B7 ") }));
      }
      corpo.appendChild(h("div", { class: "sw-row" }, riga));
      const impara = h("button", { class: "btn plain" }, st.stato === "finito" ? "Aggiorna" : "Impara ora");
      impara.disabled = st.stato === "in_corso";
      impara.addEventListener("click", () => {
        impara.disabled = true;
        this.call("stile_impara").then(() => ciclo(), (e) => { impara.disabled = false; this._toast(e.message); });
      });
      const bt = [impara];
      if (st.stato === "finito") {
        const azzera = h("button", { class: "btn plain" }, "Dimentica");
        azzera.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Dimenticare lo stile?", conferma: "Dimentica", pericolo: true, testo: "Cancello quello che ho imparato. Le bozze tornano al tono di base." });
          if (si) this._azione(azzera, () => this.call("stile_azzera", { conferma: true }), "Stile dimenticato.", ciclo);
        });
        bt.push(azzera);
      }
      corpo.appendChild(h("div", { class: "btn-row" }, bt));
    };
    const ciclo = async () => {
      if (gen !== this._gen) return;
      try {
        const st = await this.call("stile_stato");
        disegna(st);
        if (st && st.stato === "in_corso") setTimeout(ciclo, 4000);
      } catch (e) { clear(corpo); corpo.appendChild(this._msg(e.message, true)); }
    };
    ciclo();
  }

  /* Regole imparate dalle correzioni alle bozze (restano sul Raspberry). */
  /* Impostazioni > Soldi: salvadanai di Wallet e movimenti automatici, in sola lettura. */
  _sezioneSalvadanai(b) {
    const corpo = h("div", { class: "list" });
    corpo.hidden = true;
    const val = h("span", { class: "v", text: "" });
    const chev = h("span", { class: "chev", "aria-hidden": "true", text: "\u203A" });
    const testa = h("button", { class: "imp-row", "aria-expanded": "false", style: "border-radius:var(--r-ctl)" },
      h("span", { class: "nm", text: "Salvadanai in Wallet" }), val, chev);
    const sec = h("section", { class: "sec" }, h("div", { class: "list" }, testa), corpo,
      h("div", { class: "imp-foot", text: "Solo lettura: le regole si cambiano in Wallet." }));
    b.appendChild(sec);
    const eur = (v) => (typeof v === "number" ? v.toFixed(2).replace(".", ",").replace(/\B(?=(\d{3})+(?!\d))/g, ".") + " \u20AC" : "");
    const data = (iso) => { const p = String(iso || "").split("-"); return p.length === 3 ? parseInt(p[2], 10) + "/" + parseInt(p[1], 10) + "/" + p[0] : ""; };
    const riga = (t, s, extra) => h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: t }), s ? h("div", { class: "ss", text: s }) : null), extra || null);
    let caricato = false;
    const carica = () => {
      corpo.appendChild(this._msg("Leggo da Wallet\u2026"));
      this.call("wallet_regole").then((d) => {
        clear(corpo);
        const sv = (d || {}).salvadanai || [], gi = (d || {}).giroconti || [];
        val.textContent = sv.length ? String(sv.length) : "";
        if (!sv.length) corpo.appendChild(this._msg("Non trovo salvadanai in Wallet."));
        for (const c of sv) {
          corpo.appendChild(h("div", { class: "eyebrow", style: "padding:8px 14px 0", text: c.nome + (c.saldo != null ? " \u00B7 " + eur(c.saldo) : "") }));
          if (!c.movimenti.length) corpo.appendChild(riga("Nessun movimento automatico"));
          for (const m of c.movimenti) {
            const note = [m.prossima && !m.scaduta ? "prossimo " + data(m.prossima) : null, m.scaduta ? "scaduta, non parte pi\u00F9" : null,
              m.compensa ? "si compensano" : null].filter(Boolean).join(" \u00B7 ");
            corpo.appendChild(riga(m.nome, m.testo + (note ? " \u00B7 " + note : ""),
              h("span", { class: "badge " + (m.scaduta ? "warn" : "ok"), text: m.tipo === "entrata" ? "Entrata" : "Uscita" })));
          }
        }
        if (gi.length) {
          corpo.appendChild(h("div", { class: "eyebrow", style: "padding:8px 14px 0", text: "Giroconti" }));
          for (const g of gi) corpo.appendChild(riga(g.nome, g.testo));
        }
      }, (e) => { clear(corpo); corpo.appendChild(this._msg(e.message, true)); });
    };
    testa.addEventListener("click", () => {
      const apri = corpo.hidden;
      corpo.hidden = !apri;
      testa.setAttribute("aria-expanded", apri ? "true" : "false");
      chev.style.transform = apri ? "rotate(90deg)" : "";
      if (apri && !caricato) { caricato = true; carica(); }
    });
  }

  _sezioneCopie(b) {
    const sec = h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Copie di sicurezza e MEGA" }));
    const corpo = h("div", { class: "list" });
    sec.appendChild(corpo);
    b.appendChild(sec);
    const gen = this._gen;
    const riga = (t, s) => h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: t }), s ? h("div", { class: "ss", text: s }) : null));
    const disegna = (d) => {
      clear(corpo);
      d = d || {};
      corpo.appendChild(riga(d.n ? d.n + " copie sul Raspberry (" + d.peso_mb + " MB)" : "Ancora nessuna copia",
        (d.ultima ? "Ultima: " + dataBreve(d.ultima) + ". " : "") + "Ogni notte alle 3:30: 7 giornaliere, 4 settimanali, 6 mensili."));
      const u = d.ultimo_invio;
      corpo.appendChild(riga(!d.rclone ? "MEGA: rclone non installato" : (!d.mega_configurato ? "MEGA: da configurare in rclone" : "MEGA collegato"),
        u ? (u.ok ? "Ultimo invio: " : "Ultimo invio non riuscito: ") + dataBreve(u.quando) + (u.testo ? " \u00B7 " + u.testo : "") : (d.mega_configurato ? "Nessun invio ancora." : "Da configurare in rclone.")));
      const ora = h("button", { class: "btn plain" }, "Fai una copia adesso");
      ora.addEventListener("click", async () => {
        const si = await this._conferma({ titolo: "Fare una copia adesso?", conferma: "Fai la copia", testo: "Salvo il database dell'assistente (senza password o token)." + (d.mega_configurato ? " Poi la mando anche a MEGA." : "") });
        if (si) this._azione(ora, () => this.call("backup_ora", { conferma: true }), "Copia fatta.", carica);
      });
      const btns = [ora];
      if (d.mega_configurato) {
        const mg = h("button", { class: "btn plain" }, "Invia a MEGA");
        mg.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Inviare a MEGA?", conferma: "Invia", testo: "Mando le copie di sicurezza e l'archivio delle bollette. Su MEGA non cancello mai i documenti." });
          if (si) this._azione(mg, () => this.call("mega_invia", { conferma: true }), "Invio avviato.", () => setTimeout(carica, 4000));
        });
        btns.push(mg);
      }
      corpo.appendChild(h("div", { class: "btn-row" }, btns));
    };
    const carica = () => this.call("mega_stato").then((d) => { if (gen === this._gen) disegna(d); }, () => {});
    carica();
  }

  /* Cloud in sola lettura: stato di MEGA e Google Drive e cartelle che l'assistente puo' leggere (vuoto = niente). */
  _sezioneCloud(b) {
    const gen = this._gen;
    const stati = h("div", { class: "list" });
    const cons = h("div", { class: "list" });
    const nav = h("div", { class: "list" });
    b.appendChild(h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Cartelle che Lio può leggere" }), cons,
      h("div", { class: "imp-foot", text: "Leggo solo queste cartelle, in sola lettura (file fino a 2 MB). Prima dell'IA tolgo codici, IBAN e contatti. Se \u00E8 vuoto non leggo niente." })));
    b.appendChild(h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Aggiungi una cartella" }), nav));
    const riga = (t, s2, extra) => h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: t }), s2 ? h("div", { class: "ss", text: s2 }) : null), extra || null);
    const nomeRemoto = { mega: "MEGA", gdrive: "Google Drive" };
    const testoStato = { collegato: "Collegato", da_collegare: "Da collegare", rclone_assente: "rclone non installato" };
    let cartelle = [], remoti = [];
    const salva = async (nuove, msg) => {
      const si = await this._conferma({ titolo: "Cambiare le cartelle consentite?", conferma: "Salva", testo: "Da ora leggo solo queste cartelle:", dettagli: nuove.length ? nuove : ["(nessuna: non leggo niente)"] });
      if (!si) return;
      try { const r = await this.call("cloud_cartelle_salva", { cartelle: nuove, conferma: true }); cartelle = (r && r.cartelle) || nuove; this._toast(msg); disegnaCons(); }
      catch (e) { this._toast(e.message); }
    };
    const disegnaCons = () => {
      clear(cons);
      if (!cartelle.length) cons.appendChild(riga("Nessuna cartella consentita", "Non leggo niente dal cloud."));
      for (const c of cartelle) {
        const togli = h("button", { class: "btn plain", "aria-label": "Togli " + c }, "Togli");
        togli.addEventListener("click", () => salva(cartelle.filter((x) => x !== c), "Cartella tolta."));
        cons.appendChild(riga(c, "", togli));
      }
    };
    const sfoglia = async (remoto, percorso) => {
      clear(nav);
      nav.appendChild(this._spinner());
      let d;
      try { d = await this.call("cloud_stato", { remoto, percorso }); }
      catch (e) { clear(nav); nav.appendChild(this._msg(e.message, true)); return; }
      if (gen !== this._gen) return;
      clear(nav);
      const attuale = remoto + ":" + percorso;
      nav.appendChild(riga(nomeRemoto[remoto] + (percorso ? " / " + percorso.split("/").join(" / ") : ""), ""));
      const su = h("button", { class: "btn plain" }, percorso ? "Su" : "Cambia cloud");
      su.addEventListener("click", () => { if (percorso) sfoglia(remoto, percorso.split("/").slice(0, -1).join("/")); else scegli(); });
      const ok = h("button", { class: "btn primary" }, "Consenti questa cartella");
      ok.hidden = cartelle.includes(attuale);
      ok.addEventListener("click", () => salva(cartelle.concat([attuale]), "Cartella consentita."));
      nav.appendChild(h("div", { class: "btn-row" }, su, ok));
      for (const n of (d.sottocartelle || [])) {
        nav.appendChild(h("button", { class: "imp-row", onclick: () => sfoglia(remoto, percorso ? percorso + "/" + n : n) },
          h("span", { class: "nm", text: n }), h("span", { class: "chev", "aria-hidden": "true", text: "\u203A" })));
      }
      if (!(d.sottocartelle || []).length) nav.appendChild(riga("Nessuna sottocartella", ""));
    };
    const scegli = () => {
      clear(nav);
      for (const r of remoti) {
        const ok = r.stato === "collegato";
        const bt = h("button", { class: "btn plain" }, "Sfoglia");
        bt.disabled = !ok;
        bt.addEventListener("click", () => sfoglia(r.id, ""));
        nav.appendChild(riga(nomeRemoto[r.id] || r.nome, ok ? "" : "Prima collegalo: guida in docs/CLOUD.md", bt));
      }
    };
    this.call("cloud_stato").then((d) => {
      if (gen !== this._gen || !d) return;
      remoti = d.remoti || [];
      cartelle = d.cartelle || [];
      clear(stati);
      for (const r of remoti) {
        stati.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: nomeRemoto[r.id] || r.nome })),
          h("span", { class: "badge " + (r.stato === "collegato" ? "ok" : "warn"), text: testoStato[r.stato] || String(r.stato) })));
      }
      disegnaCons();
      scegli();
    }, (e) => { clear(stati); stati.appendChild(this._msg(e.message, true)); });
  }

  _sezioneMemorie(b) {
    const sec = h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Cosa ho imparato dalle tue correzioni" }));
    const corpo = h("div", { class: "list" });
    sec.appendChild(corpo);
    b.appendChild(sec);
    const gen = this._gen;
    const ambito = (m) => m.ambito === "globale" ? "Sempre" : (m.ambito === "dominio" ? "Per @" : "Per ") + (m.chiave || "");
    const disegna = (lista) => {
      clear(corpo);
      if (!Array.isArray(lista) || !lista.length) {
        corpo.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Ancora niente: quando correggi una bozza e la mandi, ricavo qui le regole." }))));
        return;
      }
      for (const m of lista) {
        const dim = h("button", { class: "btn plain", "aria-label": "Dimentica la regola: " + m.regola }, "Dimentica");
        dim.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Dimenticare questa regola?", conferma: "Dimentica", pericolo: true, testo: "\u00AB" + m.regola + "\u00BB: le prossime bozze non la seguiranno pi\u00F9." });
          if (si) this._azione(dim, () => this.call("memoria_elimina", { id: m.id, conferma: true }), "Regola dimenticata.", ciclo);
        });
        corpo.appendChild(h("div", { class: "sw-row" },
          h("div", { class: "m" }, h("div", { class: "tt", text: m.regola }), h("div", { class: "ss", text: ambito(m) })), dim));
      }
    };
    const ciclo = async () => {
      if (gen !== this._gen) return;
      try { disegna(await this.call("memorie")); }
      catch (e) { clear(corpo); corpo.appendChild(this._msg(e.message, true)); }
    };
    ciclo();
  }

  /* Analisi della posta passata: cerca cosa e' rimasto in sospeso. Non crea niente da sola. */
  _sezioneStorico(b) {
    const sec = h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Posta passata" }));
    const corpo = h("div", { class: "list" });
    sec.appendChild(corpo);
    b.appendChild(sec);
    let vivo = true;
    const disegna = (st) => {
      clear(corpo);
      const stato = st && st.stato;
      const riga = (...f) => corpo.appendChild(h("div", { class: "sw-row" }, ...f));
      const avvia = h("button", { class: "btn primary" }, stato === "finito" ? "Rianalizza" : "Analizza gli ultimi 6 mesi");
      avvia.addEventListener("click", () => this._azione(avvia, () => this.call("storico_avvia", { giorni: 180 }), "Ho iniziato: ci vuole qualche minuto.", () => ciclo()));
      if (stato === "in_corso") {
        riga(h("div", { class: "m" }, h("div", { class: "tt", text: "Sto leggendo la posta…" }), h("div", { class: "ss", text: (st.letti || 0) + " email lette finora. Puoi uscire da qui." })));
        return;
      }
      if (stato === "errore") riga(h("div", { class: "m" }, h("div", { class: "tt", text: "Non sono riuscito a leggere tutto." }), h("div", { class: "ss", text: "Riprova tra poco." })));
      if (stato === "finito") {
        const c = st.candidati || [];
        riga(h("div", { class: "m" }, h("div", { class: "tt", text: c.length ? "Forse hai in sospeso " + (st.totale || c.length) + " email" : "Non vedo niente in sospeso" }),
          h("div", { class: "ss", text: (st.letti || 0) + " email lette. Non ho creato né inviato niente." })));
        for (const x of c) {
          const agg = h("button", { class: "btn primary" }, "Aggiungi");
          const ign = h("button", { class: "btn plain" }, "Ignora");
          const r = h("div", { class: "sw-row", style: "flex-direction:column;align-items:stretch" },
            h("div", { class: "m" }, h("div", { class: "tt", text: x.titolo }),
              h("div", { class: "ss", text: x.mittente + " · " + x.ricevuta }), h("div", { class: "ss", text: x.motivo })),
            h("div", { class: "btn-row" }, agg, ign));
          agg.addEventListener("click", () => this._azione(agg, () => this.call("storico_aggiungi", { key: x.key }), "Aggiunta alle pratiche.", () => r.remove()));
          ign.addEventListener("click", () => this._azione(ign, () => this.call("storico_ignora", { key: x.key }), "Ok, la ignoro.", () => r.remove()));
          corpo.appendChild(r);
        }
      } else {
        riga(h("div", { class: "m" }, h("div", { class: "tt", text: "Cerca cosa è rimasto in sospeso" }),
          h("div", { class: "ss", text: "Leggo tutte le cartelle e la posta inviata, solo in locale. Non creo niente senza di te." })));
      }
      riga(avvia);
    };
    const ciclo = async () => {
      if (!vivo || !corpo.isConnected) return;
      try {
        const st = await this.call("storico_stato");
        disegna(st);
        if (st && st.stato === "in_corso") setTimeout(ciclo, 4000);
      } catch (e) { clear(corpo); corpo.appendChild(this._msg(e.message, true)); }
    };
    ciclo();
  }

  /* Impostazioni > Casa: cosa puo' comandare l'assistente. Vuoto = niente. Le cose delicate hanno il loro gruppo. */
  _sezioneCasa(b) {
    const sec = h("div", { class: "page", style: "padding:0" });
    b.appendChild(sec);
    this._carica(sec, () => this.call("casa_elenco"), (d, box) => {
      const ok = new Set((d && d.consentite) || []);
      const sens = new Set((d && d.sensibili) || []);
      const gruppi = (d && d.gruppi) || [];
      box.appendChild(h("div", { class: "note", text: "Scegli cosa posso comandare dalla chat. Se non accendi niente, non tocco niente." }));
      // nuovi dispositivi: li cerco ogni 6 ore e li propongo nel Centro; qui puoi farlo subito (non aggiungo mai niente da solo)
      const cerca = h("button", { class: "btn plain", type: "button", text: "Cerca nuovi dispositivi" });
      cerca.addEventListener("click", () => this._azione(cerca, async () => {
        const r = await this.call("casa_nuovi_cerca", {});
        this._toast(r && r.baseline ? "Ho memorizzato i dispositivi attuali: da ora ti propongo solo i nuovi." :
          (r && r.nuovi ? r.nuovi + (r.nuovi === 1 ? " dispositivo nuovo: lo trovi nel Centro." : " dispositivi nuovi: li trovi nel Centro.") : "Nessun dispositivo nuovo."));
      }, null));
      box.appendChild(cerca);
      if (!gruppi.length) { box.appendChild(this._msg("Non vedo entità di Home Assistant da mostrare.")); return; }
      // per argomento (luci, tapparelle, clima...), non per stanza; le cose delicate vanno a parte
      const perArg = new Map();
      const delicate = [];
      for (const g of gruppi) {
        for (const dom of g.domini) {
          for (const x of dom.entita) {
            const voce = Object.assign({}, x, { area: g.area, tipo: dom.etichetta });
            if (x.sensibile) { delicate.push(voce); continue; }
            if (!perArg.has(dom.etichetta)) perArg.set(dom.etichetta, []);
            perArg.get(dom.etichetta).push(voce);
          }
        }
      }
      const tutteNormali = [].concat(...Array.from(perArg.values()));
      const interruttori = new Map();   // id -> bottone, per aggiornarli in blocco
      const imposta = (sw, on) => sw.setAttribute("aria-checked", on ? "true" : "false");
      const salvaTutto = async (voci, nuovo, bottone) => {
        const prima = voci.map((x) => [x.id, ok.has(x.id)]);
        for (const x of voci) { if (nuovo) ok.add(x.id); else ok.delete(x.id); }
        if (bottone) bottone.disabled = true;
        try {
          await this.call("casa_salva", { entita: Array.from(ok), sensibili: Array.from(sens), conferma: true });
          for (const x of voci) { const sw = interruttori.get(x.id); if (sw) imposta(sw, nuovo); }
          aggiornaTutti();
        } catch (e) {
          for (const [id, era] of prima) { if (era) ok.add(id); else ok.delete(id); }
          this._toast(e.message);
        }
        if (bottone) bottone.disabled = false;
      };
      const salva = async (sw, id, delicata, nuovo) => {
        const set = delicata ? sens : ok;
        const prima = set.has(id);
        if (nuovo) set.add(id); else set.delete(id);
        sw.disabled = true;
        try { await this.call("casa_salva", { entita: Array.from(ok), sensibili: Array.from(sens), conferma: true }); imposta(sw, nuovo); aggiornaTutti(); }
        catch (e) { if (prima) set.add(id); else set.delete(id); this._toast(e.message); }
        sw.disabled = false;
      };
      const riga = (x) => {
        const delicata = !!x.sensibile;
        const sw = h("button", { class: "sw", role: "switch", "aria-checked": (delicata ? sens : ok).has(x.id) ? "true" : "false", "aria-label": x.nome });
        if (!delicata) interruttori.set(x.id, sw);
        sw.addEventListener("click", async () => {
          const nuovo = sw.getAttribute("aria-checked") !== "true";
          if (nuovo && delicata) {
            const si = await this._conferma({ titolo: "Consentire una cosa delicata?", pericolo: true, conferma: "Consenti",
              testo: "Con \u00AB" + x.nome + "\u00BB acceso potr\u00F2 aprirla, chiuderla o attivarla, ma solo dopo che mi scrivi di s\u00EC in chat, ogni volta." });
            if (!si) return;
          }
          salva(sw, x.id, delicata, nuovo);
        });
        return h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: x.nome }),
          h("div", { class: "ss", text: x.lettura ? "Solo da leggere" : (delicata ? "Delicata: chiedo conferma" : (x.area || "")) })), sw);
      };
      const aggiornatori = [];
      const aggiornaTutti = () => aggiornatori.forEach((f) => f());
      // interruttore generale
      const gen = h("button", { class: "sw", role: "switch", "aria-label": "Attiva tutte le entit\u00E0 non delicate" });
      const aggGen = () => imposta(gen, tutteNormali.length > 0 && tutteNormali.every((x) => ok.has(x.id)));
      aggiornatori.push(aggGen);
      gen.addEventListener("click", () => salvaTutto(tutteNormali, gen.getAttribute("aria-checked") !== "true", gen));
      if (tutteNormali.length) {
        box.appendChild(h("section", { class: "sec" }, h("div", { class: "list" },
          h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Attiva tutte" }),
            h("div", { class: "ss", text: tutteNormali.length + " entit\u00E0, escluse le cose delicate" })), gen)),
          h("div", { class: "imp-foot", text: "Accende o spegne tutto quello che non \u00E8 delicato." })));
      }
      for (const [tipo, voci] of perArg) {
        const lista = h("div", { class: "list" });
        const sg = h("button", { class: "sw", role: "switch", "aria-label": "Tutte: " + tipo });
        const aggSg = () => imposta(sg, voci.every((x) => ok.has(x.id)));
        aggiornatori.push(aggSg);
        sg.addEventListener("click", () => salvaTutto(voci, sg.getAttribute("aria-checked") !== "true", sg));
        lista.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Tutte (" + voci.length + ")" })), sg));
        for (const x of voci) lista.appendChild(riga(x));
        box.appendChild(h("section", { class: "sec" }, h("div", { class: "eyebrow", text: tipo }), lista));
      }
      aggiornaTutti();
      if (delicate.length) {
        const lista = h("div", { class: "list" });
        for (const x of delicate) lista.appendChild(riga(Object.assign({}, x, { nome: x.nome + " (" + x.tipo.toLowerCase() + ", " + (x.area || "").toLowerCase() + ")" })));
        box.appendChild(h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Cose delicate" }), lista,
          h("div", { class: "imp-foot", text: "Spente di default (serrature, allarme, garage, telecamere\u2026). Se le accendi, in chat chiedo conferma ogni volta." })));
      }
    });
  }

  /* -- Registro delle azioni (sola lettura) ------------------------------ */
  _viewRegistro() {
    const box = h("div", { class: "page" });
    this._content.appendChild(box);
    box.appendChild(h("button", { class: "back", "aria-label": "Torna alle impostazioni", onclick: () => { this._showRegistro = false; this._go(this._tab); } }, icon("indietro", 22), "Impostazioni"));
    box.appendChild(h("header", { class: "head" }, h("div", { class: "t" }, h("h1", { text: "Registro" }))));
    box.appendChild(h("div", { class: "note", text: "Cosa ha fatto Lio: ultime azioni, solo titoli, importi e numeri. Dopo uno spostamento o un cestino compare Annulla; qui puoi annullare l'ultimo spostamento per 10 minuti." }));
    const ann = h("button", { class: "btn plain" }, "Annulla l'ultimo spostamento");
    ann.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Annullare l'ultimo spostamento?", conferma: "Annulla spostamento", testo: "Rimetto la mail in Posta in arrivo e riapro la pratica. Si può fare solo entro 10 minuti." });
      if (si) this._azione(ann, () => this.call("annulla_ultimo", { conferma: true }), "Fatto.", () => this._go(this._tab));
    });
    box.appendChild(h("div", { class: "btn-row" }, ann));
    const filtri = h("div", { class: "btn-row", role: "group", "aria-label": "Filtra per tipo" });
    const lista = h("div", { class: "list" });
    const altre = h("button", { class: "btn plain" }, "Mostra altre");
    altre.hidden = true;
    box.appendChild(filtri); box.appendChild(lista); box.appendChild(altre);
    const gen = this._gen;
    let tipo = "";
    let offset = 0;
    const PAG = 100;
    const data = (q) => { const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(q || ""); return m ? m[3] + "/" + m[2] + "/" + m[1] + " " + m[4] : String(q || ""); };
    const carica = (reset) => {
      if (reset) { offset = 0; clear(lista); lista.appendChild(this._spinner()); }
      altre.disabled = true;
      return this.call("registro", { tipo: tipo || undefined, limit: PAG, offset }).then((r) => {
        if (gen !== this._gen) return;
        if (reset) clear(lista);
        r = r || {};
        if (reset) {
          clear(filtri);
          const voci = [["", "Tutto"]].concat((r.tipi || []).map((t) => [t, ETICHETTE_REGISTRO[t] || t.replace(/_/g, " ")]));
          for (const [v, nome] of voci) {
            const bt = h("button", { class: "btn " + (v === tipo ? "primary" : "plain"), "aria-pressed": v === tipo ? "true" : "false" }, nome);
            bt.addEventListener("click", () => { tipo = v; carica(true); });
            filtri.appendChild(bt);
          }
        }
        const righe = r.righe || [];
        if (reset && !righe.length) lista.appendChild(this._msg("Ancora niente nel registro."));
        for (const x of righe) {
          lista.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" },
            h("div", { class: "tt", text: x.dettaglio || "" }),
            h("div", { class: "ss", text: data(x.quando) + " \u00B7 " + (ETICHETTE_REGISTRO[x.tipo] || String(x.tipo || "").replace(/_/g, " ")) + (x.esito && x.esito !== "ok" ? " \u00B7 non riuscita" : "") }))));
        }
        offset += righe.length;
        altre.hidden = !r.altre;
        altre.disabled = false;
      }, (e) => { if (gen !== this._gen) return; clear(lista); lista.appendChild(this._msg(e.message, true)); });
    };
    altre.addEventListener("click", () => carica(false));
    carica(true);
  }

  _disegnaImpostazioni(s, serv, b) {
    const sez = this._impSez || null;
    const elenco = Array.isArray(serv) ? serv : [];
    const okServ = (x) => /^(ok|collegato|attivo|attiva|connesso)$/i.test(String(x.stato));
    const gruppo = (titolo, ...righe) => b.appendChild(h("section", { class: "sec" }, titolo ? h("div", { class: "eyebrow", text: titolo }) : null, h("div", { class: "list" }, righe)));
    const vai = (ico, colore, nome, chiave) => this._impRiga(ico, colore, nome, "", () => this._impVai(chiave));
    if (!sez) {
      /* Prima pagina corta: il resto sta dentro tre gruppi. */
      const daControllare = elenco.filter((x) => !okServ(x)).length;
      const rColl = vai("collega", "#2B7A9B", "Collegamenti", "g_collega");
      if (daControllare) rColl._v.textContent = daControllare + " da controllare";
      gruppo(null,
        vai("agenda", "#7E6AD8", "Intelligenza artificiale", "assistente"),
        vai("impara", "#7A4E8C", "Memoria", "appunti"),
        vai("notifiche", "#A52A1E", "Notifiche", "notifiche"),
        rColl,
        vai("privacy", "#4B5F7A", "Privacy e dati", "g_dati"),
        vai("lampo", "#B45309", "Avanzate", "g_avanzate"));
      if (this._ruoloMembro && this._esci) {   // persona con il suo Lio (codice personale): puo' uscire da questo telefono
        b.appendChild(h("div", { class: "btn-row" }, h("button", { class: "btn danger", onclick: async () => {
          const si = await this._conferma({ titolo: "Uscire da Lio?", conferma: "Esci", testo: "Per rientrare ti serve di nuovo il codice. I tuoi dati restano al sicuro nel tuo Lio." });
          if (si && this._esci) this._esci();
        } }, "Esci da Lio")));
      }
      let ver = "";
      try { ver = new URL(import.meta.url).searchParams.get("v") || ""; } catch (e) { ver = ""; }
      b.appendChild(h("div", { class: "imp-foot", style: "text-align:center", text: "Versione del pannello " + (ver || "sconosciuta") }));
      return;
    }
    if (sez === "g_collega") {
      const rSoldi = this._impRiga("wallet", "#B45309", "Soldi", String(s.soglia_risparmio === undefined ? 30 : s.soglia_risparmio).replace(".", ",") + " \u20AC", () => this._impVai("soldi"));
      this.call("wallet_regole").then((d) => { const n = ((d || {}).salvadanai || []).length; if (n) rSoldi._v.textContent = n + (n === 1 ? " salvadanaio" : " salvadanai"); }, () => {});
      gruppo(null, vai("collega", "#2B7A9B", "Integrazioni", "integrazioni"), vai("posta", "#0F6E64", "Posta", "posta"), rSoldi, vai("casa", "#A87B0B", "Casa", "casa"));
      return;
    }
    if (sez === "g_dati") {
      const rc = vai("nuvola", "#2B7A9B", "Copie e cloud", "copie");
      gruppo(null, vai("privacy", "#4B5F7A", "Privacy e IA", "privacy"), rc,
        this._impRiga("lista", "#77776F", "Registro: cosa ha fatto Lio", "", () => { this._showRegistro = true; this._go(this._tab); }));
      const gen = this._gen;
      this.call("mega_stato").then((d) => { if (gen === this._gen && d) rc._v.textContent = d.n ? d.n + (d.n === 1 ? " copia" : " copie") : "Nessuna"; }, () => {});
      return;
    }
    if (sez === "g_avanzate") {
      const rLio = this._impRiga("lampo", "var(--accent)", "Centro di Lio", "", () => this._apriCentro());
      { const gen0 = this._gen; LETTURA.then((L) => (L ? L.elencoProposte((c, a) => this.call(c, a)) : null)).then((r) => { if (r && gen0 === this._gen && r.voci.length) rLio._v.textContent = String(r.voci.length); }, () => {}); }
      gruppo(null, rLio, vai("lampo", "#B45309", "Giri automatici", "giri"), vai("lista", "#4F8F85", "Menu e sezioni", "menu"));
      // voci che compaiono solo se il loro modulo c'e': automazioni, persone con un codice personale, regole di Home Assistant
      const lista = h("div", { class: "list" });
      const sec = h("section", { class: "sec", style: "display:none" }, h("div", { class: "eyebrow", text: "Casa e persone" }), lista);
      b.appendChild(sec);
      const extra = (carica, nomeFn, css, ico, colore, nome, errore, dopo) => {
        if (!(EXTRA && carica)) return;
        carica.call(EXTRA).then((M) => {
          const fn = M && M[nomeFn];
          if (typeof fn !== "function") return;
          if (M.CSS && !this[css]) { this[css] = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
          const r = this._impRiga(ico, colore, nome, "", () => { Promise.resolve(fn(this, h)).catch(() => this._toast(errore)); });
          lista.appendChild(r);
          sec.style.display = "";
          if (dopo) dopo(r);
        }, () => {});
      };
      extra(EXTRA && EXTRA.caricaAutomazioni, "apriAutomazioni", "_cssAuto", "casa", "#A87B0B", "Automazioni della casa", "Non riesco ad aprire le automazioni adesso.");
      extra(EXTRA && EXTRA.caricaRegole, "apriRegole", "_cssRegole", "casa", "#A87B0B", "Regole di Home Assistant", "Non riesco ad aprire le regole adesso.");
      extra(EXTRA && EXTRA.caricaPersone, "apriPersone", "_cssPers", "persona", "#5E5CE6", "Persone con accesso a Lio", "Non riesco ad aprire le persone adesso.",
        (r) => this.call("persone_elenco").then((d) => { const n = ((d && d.persone) || []).filter((x) => !x.revocata).length; if (n) r._v.textContent = String(n); }, () => { r.hidden = true; }));
      b.appendChild(h("section", { class: "sec" }, h("div", { class: "eyebrow", text: "Zona delicata" }),
        h("div", { class: "list" }, this._impRiga("cestino", "#A52A1E", "Rimuovi la cartella Pratiche", "", () => this._rimuoviCartellaPratiche())),
        h("div", { class: "imp-foot", text: "Rimette in Posta in arrivo le mail della cartella Pratiche creata da Lio e poi la elimina. Chiede conferma." })));
      try {
        const sc = W.screen || {}, st = !!(W.navigator && W.navigator.standalone);
        b.appendChild(h("div", { class: "imp-foot", style: "text-align:center", text: "Schermo " + sc.width + "\u00D7" + sc.height + " \u00B7 finestra " + W.innerWidth + "\u00D7" + W.innerHeight + " \u00B7 app " + (st ? "installata" : "nel browser") }));
      } catch (e) { /* ok */ }
      return;
    }
    if (sez === "integrazioni" || sez === "menu") {
      this._museSezione(sez, b);
      return;
    }
    if (sez === "posta") {
      const att = h("div", { class: "imp-foot", role: "note", text: "Sposto da sola le mail delle pratiche chiuse. Le ritrovi sempre in Outlook." });
      att.hidden = !s.auto_move;
      this._gruppoInterruttori(b, s, [["auto_move", "Sposta da sola le pratiche chiuse"], ["bozze", "Proponi bozze di risposta"]],
        "Se \u00E8 spento ti chiedo conferma per ogni mail. Le bozze partono solo con il tuo tocco su Invia.", att);
      b.appendChild(att);
      const giorni = h("input", { class: "search", type: "number", min: "1", max: "30", step: "1", inputmode: "numeric",
        "aria-label": "Giorni prima del sollecito", style: "width:72px;text-align:center;min-height:44px", value: String(s.giorni_sollecito || 4) });
      giorni.value = String(s.giorni_sollecito || 4);
      giorni.addEventListener("change", async () => {
        const n = Math.round(Number(giorni.value));
        if (!(n >= 1 && n <= 30)) { this._toast("Scegli un numero di giorni da 1 a 30."); giorni.value = String(s.giorni_sollecito || 4); return; }
        try { const r = await this.call("settings_set", { key: "giorni_sollecito", value: n, conferma: true }); s.giorni_sollecito = (r && r.giorni_sollecito) || n; this._toast("Ok, ti avviso dopo " + n + " giorni."); }
        catch (e) { this._toast(e.message); giorni.value = String(s.giorni_sollecito || 4); }
      });
      b.appendChild(h("section", { class: "sec" },
        h("div", { class: "list" }, h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Sollecito dopo (giorni)" })), giorni)),
        h("div", { class: "imp-foot", text: "Se nessuno risponde a una tua mail, preparo una bozza di sollecito." })));
      this._gruppoInterruttori(b, s, [["archivia_allegati_auto", "Archivia gli allegati su MEGA"]],
        "Quando chiudi una pratica copio gli allegati nella cartella giusta. Non cancello niente; nei casi dubbi scegli tu.");
      const base = h("input", { class: "search", type: "text", "aria-label": "Cartella di ripiego degli allegati su MEGA",
        style: "width:100%;min-height:44px", value: s.mega_allegati_base || "" });
      base.value = s.mega_allegati_base || "";
      base.addEventListener("change", async () => {
        try { const r = await this.call("settings_set", { key: "mega_allegati_base", value: base.value, conferma: true }); s.mega_allegati_base = (r && r.mega_allegati_base) || ""; base.value = s.mega_allegati_base; this._toast("Cartella salvata."); }
        catch (e) { this._toast(e.message); base.value = s.mega_allegati_base || ""; }
      });
      b.appendChild(h("section", { class: "sec" },
        h("div", { class: "list" }, h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Cartella di ripiego su MEGA" })))),
        base, h("div", { class: "imp-foot", text: "La uso solo se non riesco a leggere le cartelle di MEGA." })));
      b.appendChild(h("div", { class: "imp-foot", text: "Le mail si spostano solo nelle cartelle che hai gi\u00E0 in Outlook. Per rimuovere la cartella Pratiche: Impostazioni \u203A Zona delicata." }));
      this._sezioneRegole(b);
      this._sezioneStorico(b);
      return;
    }
    if (sez === "notifiche") {
      if (EXTRA) EXTRA.impostazioniExtra(this, W, b, h);
      this._gruppoInterruttori(b, s, [["briefing", "Briefing del mattino"], ["riepilogo_sera", "Riepilogo serale (21:00)"], ["scadenze_auto", "Scadenze in calendario"], ["promemoria", "Promemoria pratiche aperte"], ["pratiche_proattive", "Lio chiude e propone sulle pratiche ferme"]],
        "Questi arrivano dall'app Home Assistant. Briefing: 7:30 (lun-gio), 8:30 (ven), 9:00 (weekend). Niente avvisi dalle 22 alle 7:30.");
      return;
    }
    if (sez === "giri") {
      const lista = h("div", { class: "list" });
      b.appendChild(h("section", { class: "sec" }, lista));
      b.appendChild(h("div", { class: "imp-foot", text: "Spento: il controllo automatico salta, ma non cancello nulla. Le azioni a mano restano." }));
      const cont = h("div", { class: "list" });
      b.appendChild(h("section", { class: "sec" }, cont));
      b.appendChild(h("div", { class: "imp-foot", text: "Chiamata continua (prova): il microfono resta aperto e Lio ha una voce vera di Home Assistant, così puoi interromperlo come al telefono. Serve Whisper e un motore vocale (meglio uno locale, come Piper). Il testo che Lio dice va solo al motore che scegli." }));
      this.call("voce_continua_stato").then((d) => {
        d = d || {};
        const sw = h("button", { class: "sw", role: "switch", "aria-checked": d.attiva ? "true" : "false", "aria-label": "Chiamata continua" });
        sw.addEventListener("click", () => {
          const nuovo = sw.getAttribute("aria-checked") !== "true";
          sw.setAttribute("aria-checked", nuovo ? "true" : "false");
          this._chiamataPronta = null; this.call("voce_continua_imposta", { attiva: nuovo }).catch(() => { sw.setAttribute("aria-checked", nuovo ? "false" : "true"); this._toast("Non sono riuscito a cambiarlo."); });
        });
        cont.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Chiamata continua (prova)" }), h("div", { class: "ss", text: "Spenta: la chiamata resta a turni" })), sw));
        const sel = h("select", { "aria-label": "Motore vocale" }, h("option", { value: "" }, "Scegli il motore vocale"),
          (d.motori || []).map((m) => h("option", { value: m }, m)));
        sel.value = d.tts || "";
        sel.addEventListener("change", () => {
          this._chiamataPronta = null; this.call("voce_continua_imposta", { tts: sel.value }).then(() => this._toast(sel.value ? "Motore vocale scelto." : "Motore vocale tolto."), (e) => this._toast((e && e.message) || "Motore non valido."));
        });
        cont.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Motore vocale" })), sel));
      }, () => {});
      this._gruppoInterruttori(b, s, [["router_intenti", "Capisci più richieste (prova)"]],
        "In prova, spento di default. Acceso, Lio capisce anche: «che tempo fa oggi?» (meteo di Home Assistant, da consentire in Impostazioni > Casa), «che ore sono», «cosa ho domani» e «cerca nella posta …». Sono solo letture.");
      this._gruppoInterruttori(b, s, [["agente_chat", "Chat a più passi (prova)"], ["cervello_unico", "Un solo cervello in chat (prova)"], ["capo_chat", "Orchestratore capo (prova)"], ["capo_riservati", "Il capo legge mail, documenti e salute"], ["lavori_chat", "Lavori dalla chat (prova)"]],
        "In prova, spento di default. Acceso, per domande che toccano più cose Lio legge più dati prima di rispondere (decisioni, pagamenti, movimenti, obiettivi…). Sono solo letture; usa più richieste all'IA. «Lavori dalla chat»: «fai una ricerca su…» avvia un lavoro in sottofondo e il risultato torna nella stessa chat; ciò che scrive o invia resta da approvare.");
      this._provaChat(b);
      this._gruppoInterruttori(b, s, [["memoria_cresce", "Memoria che cresce (prova)"]],
        "In prova, spento di default. Acceso, quando in chat dici una preferenza o un'abitudine Lio ti propone di ricordarla: si salva solo se tocchi Sì. Le cose salvate guidano idee e obiettivi, e puoi chiedere «perché me lo dici?».");
      this.call("giri_stato").then((d) => {
        for (const g of (d && d.giri) || []) {
          const sw = h("button", { class: "sw", role: "switch", "aria-checked": g.attivo ? "true" : "false", "aria-label": g.nome });
          sw.addEventListener("click", () => {
            const nuovo = sw.getAttribute("aria-checked") !== "true";
            sw.setAttribute("aria-checked", nuovo ? "true" : "false");
            this._giri = Object.assign({}, this._giri, { [g.id]: nuovo }); this._giriT = Date.now();
            this.call("giri_imposta", { id: g.id, attivo: nuovo }).catch(() => { sw.setAttribute("aria-checked", nuovo ? "false" : "true"); this._toast("Non sono riuscito a cambiarlo."); });
          });
          lista.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: g.nome }), h("div", { class: "ss", text: g.info })), sw));
        }
      }, () => { lista.appendChild(h("div", { class: "imp-foot", text: "Non riesco a leggerli ora." })); });
      return;
    }
    if (sez === "privacy") {
      this._gruppoInterruttori(b, s, [["usa_ia", "Usa l'IA per le bozze"], ["impara_inviata", "Impara dalla posta inviata"], ["ocr", "Leggi le bollette scansionate"]],
        "L'IA riceve il testo senza nomi, numeri e indirizzi. Imparare e leggere le scansioni (OCR) restano sul Raspberry. OCR: " +
        (() => {
          const o = s.ocr_stato || {};
          if (o.ocr_pronto || o.pdf_scansionati) return "pronto (foto e PDF scansionati).";
          if (o.ocr_foto) return "pronto per le foto dei documenti.";
          if (o.installazione === "installazione") return "lo sto installando sul Raspberry (qualche minuto).";
          if (o.installazione === "fallita") return "installazione non riuscita: riprovo al prossimo riavvio.";
          return "da installare" + (o.mancano && o.mancano.length ? " (manca " + o.mancano.join(", ") + ")." : ".");
        })());
      return;
    }
    if (sez === "soldi") {
      const fmt = (v) => String(v === undefined ? 30 : v).replace(".", ",");
      const soglia = h("input", { class: "search", type: "text", inputmode: "decimal", "aria-label": "Soglia di risparmio in euro l'anno",
        style: "width:84px;text-align:right;min-height:40px", value: fmt(s.soglia_risparmio) });
      soglia.addEventListener("change", () => {
        const n = parseFloat(String(soglia.value).replace(",", "."));
        if (!(n >= 0)) { this._toast("Scrivi un importo in euro."); soglia.value = fmt(s.soglia_risparmio); return; }
        this.call("settings_set", { key: "soglia_risparmio", value: n, conferma: true }).then(() => { s.soglia_risparmio = n; this._toast("Salvato."); }, (e) => this._toast(e.message));
      });
      b.appendChild(h("section", { class: "sec" },
        h("div", { class: "list" }, h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Offerte migliori" }), h("div", { class: "ss", text: "Avvisa se risparmi pi\u00F9 di (\u20AC l'anno)" })), soglia)),
        h("div", { class: "imp-foot", text: "Vale per luce, gas e altri contratti salvati." })));
      this._sezioneRegoleMovimenti(b);
      this._sezioneSalvadanai(b);
      return;
    }
    if (sez === "appunti" || sez === "impara") {
      const slotMem = h("div");
      b.appendChild(slotMem);
      const vecchia = () => this._sezioneAppunti(slotMem);
      if (EXTRA && EXTRA.caricaMemoria) {
        EXTRA.caricaMemoria().then((M) => {
          if (!M) { vecchia(); return; }
          if (!this._cssMemoria) { this._cssMemoria = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
          M.monta(this, h, slotMem, { chiedi: (t, d) => this._chiediTesto ? this._chiediTesto(t, d) : Promise.resolve(window.prompt(t, d)) });
          this._sezioneAppunti(slotMem, true);
        }, vecchia);
      } else vecchia();
      this._sezioneStile(b);
      this._sezioneMemorie(b);
      return;
    }
    if (sez === "assistente") {
      const boxAg = h("div", { class: "sec" });
      b.appendChild(boxAg);
      if (EXTRA && EXTRA.caricaAgente) EXTRA.caricaAgente().then((M) => {
        if (!M || typeof M.montaImpostazioni !== "function") return;
        if (M.CSS && !this._cssAgente) { this._cssAgente = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
        M.montaImpostazioni(this, h, boxAg);
      }, () => {});
      const boxCh = h("div", { class: "sec" });
      b.appendChild(boxCh);
      if (EXTRA && EXTRA.caricaChiamata) EXTRA.caricaChiamata().then((M) => {
        if (!M || typeof M.montaImpostazioni !== "function") return;
        if (M.CSS && !this._cssChiamata) { this._cssChiamata = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
        M.montaImpostazioni(this, h, boxCh);
      }, () => {});
      const boxBn = h("div", { class: "sec" });
      b.appendChild(boxBn);
      if (EXTRA && EXTRA.caricaSalute) EXTRA.caricaSalute().then((M) => {
        if (!M) return;
        if (M.CSS && !this._cssSalute) { this._cssSalute = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
        M.montaBenessere(this, h, boxBn);
        M.montaLuoghi(this, h, boxBn);
      }, () => {});
      return;
    }
    if (sez === "copie" || sez === "cloud") {
      this._sezioneCopie(b);
      // Archivio in rete (SMB): cartella condivisa del Raspberry, in sola lettura (modulo caricato solo qui)
      const boxSmb = h("div", { class: "sec" });
      b.appendChild(boxSmb);
      if (EXTRA && EXTRA.caricaSmb && !this._ruoloMembro) EXTRA.caricaSmb().then((M) => {
        if (!M || typeof M.montaSmb !== "function") return;
        if (M.CSS && !this._cssSmb) { this._cssSmb = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
        M.montaSmb(this, h, boxSmb);
      }, () => {});
      // Pagine condivise: schede con link a scadenza e revocabile (modulo caricato solo qui)
      const boxPagine = h("div", { class: "sec" });
      b.appendChild(boxPagine);
      if (EXTRA && EXTRA.caricaPagine && !this._ruoloMembro) EXTRA.caricaPagine().then((M) => {
        if (!M || typeof M.monta !== "function") return;
        if (M.CSS && !this._cssPagine) { this._cssPagine = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
        M.monta(this, h, boxPagine);
      }, () => {});
      // Google Drive, OneDrive e MEGA: stato, collegamento, spazio e risparmio (modulo caricato solo qui)
      const boxCloud = h("div", { class: "sec" });
      b.appendChild(boxCloud);
      if (EXTRA && EXTRA.caricaCloud) EXTRA.caricaCloud().then((M) => {
        if (!M || typeof M.montaCloud !== "function") return;
        if (M.CSS && !this._cssCloud) { this._cssCloud = true; const st = document.createElement("style"); st.textContent = M.CSS; this.shadowRoot.appendChild(st); }
        M.montaCloud(this, h, boxCloud);
      }, () => {});
      this._sezioneCloud(b);
      return;
    }
    if (sez === "casa") {
      this._sezioneCasa(b);
      return;
    }
    if (sez === "collegamenti") { this._museSezione("integrazioni", b); return; }  // vecchia schermata: ora tutto sta in Integrazioni
  }
}

if (!customElements.get("assistente-panel")) customElements.define("assistente-panel", AssistentePanel);
