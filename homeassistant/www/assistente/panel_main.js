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
  nuvola: ["M18 10a6 6 0 00-11.7-1.5A4.5 4.5 0 007 18h11a4 4 0 000-8z"],
  lista: ["M8 6h13", "M8 12h13", "M8 18h13", "M3 6h.01", "M3 12h.01", "M3 18h.01"],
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

/* ---- Stili ------------------------------------------------------------ */
const CSS = `
:host{display:block;height:100vh;height:100dvh;overflow:hidden;
  --bg:#F2F2F7;--card:#FFFFFF;--text:#1C1C1E;--sub:#6C6C70;--accent:#0A60D6;--sep:#E5E5EA;
  --tint-bg:#E6EFFC;--tint-fg:#0A4FAE;--warn-bg:#FFF0DC;--warn-fg:#9A4400;
  --danger-bg:#FBE9E7;--danger-fg:#A52A1E;--ok-bg:#E3F3E7;--ok-fg:#1B6B34;
  --chip:#E9E9EE;--chip-fg:#3C3C43;--field:#EEF0F5;--overlay:rgba(0,0,0,.4);--tabbar:#FFFFFF;--tabsep:#D1D1D6;
  font-family:-apple-system,"SF Pro Text",Inter,system-ui,sans-serif;color:var(--text)}
@media (prefers-color-scheme: dark){:host{
  --bg:#000000;--card:#1C1C1E;--text:#F2F2F7;--sub:#A1A1A6;--accent:#4C9AFF;--sep:#38383A;
  --tint-bg:#162A47;--tint-fg:#8CBBFF;--warn-bg:#3A2A12;--warn-fg:#FFB866;
  --danger-bg:#3B1F1C;--danger-fg:#FF8A7D;--ok-bg:#16301F;--ok-fg:#7BD99A;
  --chip:#2C2C2E;--chip-fg:#D1D1D6;--field:#2C2C2E;--overlay:rgba(0,0,0,.6);--tabbar:#1C1C1E;--tabsep:#38383A}}
@media (max-width:870px){:host{position:fixed;inset:0;height:auto}}
*{box-sizing:border-box}
button,input,textarea{font-family:inherit;font-size:inherit;color:inherit}
button{cursor:pointer}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px;border-radius:8px}
.app{width:100%;max-width:100vw;box-sizing:border-box;overflow-x:hidden;height:100%;padding-top:env(safe-area-inset-top,0px);display:flex;flex-direction:column;background:var(--bg);overflow:hidden}
.scroll{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;max-width:100%;-webkit-overflow-scrolling:touch;display:flex;flex-direction:column}
.scroll>*{flex:none}
.page{width:100%;min-width:0;box-sizing:border-box;max-width:720px;margin:0 auto;padding:20px 16px 24px;display:flex;flex-direction:column;gap:18px}
.narrow .page{padding-top:12px}
.head{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;position:sticky;top:0;z-index:3;background:var(--bg);padding:8px 0}
.head .t{flex:1}
.head .t{display:flex;flex-direction:column;gap:2px;min-width:0}
.eyebrow{font-size:13px;font-weight:600;letter-spacing:.04em;color:var(--sub);text-transform:uppercase}
h1{margin:0;font-size:30px;line-height:36px;font-weight:700;letter-spacing:-.01em}
h2{margin:0;font-size:20px;font-weight:700}
.icon-btn{width:44px;height:44px;border:none;background:var(--card);color:var(--accent);border-radius:22px;
  display:flex;align-items:center;justify-content:center;flex:none;padding:0}
.back{display:flex;align-items:center;gap:2px;min-height:44px;border:none;background:none;color:var(--accent);
  font-size:17px;padding:0 4px 0 0;align-self:flex-start}
.card{background:var(--card);border-radius:16px;padding:14px 16px;display:flex;flex-direction:column;gap:8px}
.card .lbl{font-size:13px;font-weight:600;color:var(--accent)}
.card p{margin:0;font-size:15px;line-height:22px;white-space:pre-wrap;overflow-wrap:anywhere}
.sec{display:flex;flex-direction:column;gap:8px}
.sec-h{display:flex;justify-content:space-between;align-items:baseline;padding:0 4px}
.link{border:none;background:none;color:var(--accent);font-size:15px;min-height:44px;padding:0 4px}
.list{background:var(--card);border-radius:16px;display:flex;flex-direction:column;overflow:hidden}
.row{min-width:0;max-width:100%;box-sizing:border-box;display:flex;align-items:center;gap:12px;padding:12px 16px;min-height:56px;border:none;border-bottom:1px solid var(--sep);
  background:transparent;text-align:left;width:100%}
.row:last-child{border-bottom:none}
.dot{width:12px;height:12px;border-radius:6px;background:var(--sub);flex:none}
.dot.alta{background:#E5484D}.dot.media{background:#F5A524}.dot.bassa{background:#34C759}
.row .m{flex:1;min-width:0;display:flex;flex-direction:column;gap:1px}
.row .tt{font-size:16px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row .ss{font-size:13px;color:var(--sub);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.emo{flex:none;width:28px;text-align:center;font-size:20px;line-height:1}
.row.rimbalzo{box-shadow:inset 4px 0 0 var(--danger-fg)}
.badge{font-size:12px;font-weight:600;border-radius:8px;padding:4px 8px;background:var(--chip);color:var(--chip-fg);white-space:nowrap}
.badge.warn{background:var(--warn-bg);color:var(--warn-fg)}
.badge.danger{background:var(--danger-bg);color:var(--danger-fg)}
.badge.ok{background:var(--ok-bg);color:var(--ok-fg)}
.badge.tint{background:var(--tint-bg);color:var(--tint-fg)}
.chips{display:flex;flex-wrap:wrap;gap:6px}
select{width:100%;box-sizing:border-box;padding:12px;border-radius:12px;border:none;background:var(--field);color:var(--text);font-size:16px}
.bar{height:6px;border-radius:3px;background:var(--field);overflow:hidden;margin-top:4px}
.bar>i{display:block;height:100%;background:var(--accent);border-radius:3px}
.big{font-size:30px;font-weight:700;letter-spacing:-.5px}
.seg{display:flex;flex-wrap:wrap;gap:6px;max-width:100%}
.briefing{gap:4px}
.navbar{display:flex;align-items:center;justify-content:space-between;padding:0 12px}
.navbar .icon-btn{font-size:26px;line-height:1}
.navbar .icon-btn:disabled{opacity:.3}
.briefing .link{min-height:32px;align-self:flex-start}
p.brief{font-size:14px;line-height:20px}
p.brief.clamp{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.imp-row{display:flex;align-items:center;gap:12px;padding:9px 16px;min-height:48px;border:none;border-bottom:1px solid var(--sep);background:transparent;text-align:left;width:100%;box-sizing:border-box}
.imp-row:last-child{border-bottom:none}
.imp-ico{flex:none;width:30px;height:30px;border-radius:7px;display:flex;align-items:center;justify-content:center;color:#fff}
.imp-row .nm{flex:1;min-width:0;font-size:16px}
.imp-row .v{color:var(--sub);font-size:15px;white-space:nowrap}
.imp-row .v:empty{display:none}
.imp-row .chev{color:var(--sub);opacity:.6;font-size:22px;line-height:1}
.imp-foot{font-size:13px;line-height:18px;color:var(--sub);padding:0 16px}
h1.big-t{font-size:34px;line-height:40px}
.posta .seg{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;gap:6px}
.posta .seg::-webkit-scrollbar{display:none}
.posta .pill{min-height:34px;padding:0 12px;flex:none;font-size:13px}
.posta .search{min-height:38px;font-size:15px}
.posta h1{font-size:24px;line-height:28px}
.posta .kv{font-size:12px;margin-top:-4px}
.posta .row{padding:7px 12px;min-height:44px;gap:8px}
.posta .row .tt{font-size:14px;font-weight:600}
.posta .row .ss{font-size:12px}
.posta .row .emo{width:18px;font-size:14px}
.posta .badge{font-size:11px;padding:2px 6px}
.posta .eyebrow{font-size:11px}
.posta.page,.posta{gap:8px}
.pill{min-height:44px;padding:0 14px;flex:1 1 auto;border:none;border-radius:22px;background:var(--chip);color:var(--chip-fg);font-size:14px;font-weight:600;white-space:nowrap}
.pill[aria-pressed="true"]{background:var(--accent);color:#fff}
.search{min-height:44px;border:none;border-radius:12px;background:var(--card);padding:0 14px;font-size:16px;width:100%}
.btns{display:flex;flex-direction:column;gap:8px}
.btn-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px}
.btn{min-height:44px;border:none;border-radius:12px;padding:0 14px;font-size:15px;font-weight:600;background:var(--tint-bg);color:var(--tint-fg)}
.btn.primary{background:var(--accent);color:#fff}
.btn.danger{background:var(--danger-bg);color:var(--danger-fg)}
.btn.plain{background:transparent;border:1.5px solid var(--tabsep);color:var(--text)}
.btn[disabled]{opacity:.5;cursor:default}
.note{font-size:13px;color:var(--sub);line-height:18px}
.msg{font-size:15px;color:var(--sub);text-align:center;padding:24px 8px;line-height:22px}
.msg.err{color:var(--danger-fg)}
.spin{display:flex;justify-content:center;padding:24px}
.spin i{width:24px;height:24px;border-radius:50%;border:3px solid var(--sep);border-top-color:var(--accent);animation:r 1s linear infinite}
@keyframes r{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion: reduce){.spin i{animation:none}}
.body{margin:0;font:14px/21px inherit;white-space:pre-wrap;overflow-wrap:anywhere;max-height:300px;overflow:auto;color:var(--text)}
.kv{font-size:13px;color:var(--sub);overflow-wrap:anywhere}
.field{width:100%;min-height:44px;border:none;border-radius:12px;background:var(--field);padding:10px 12px;font-size:16px;resize:vertical}
.tabbar{flex:none;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px;background:var(--tabbar);
  border-top:1px solid var(--tabsep);padding:8px 8px calc(8px + env(safe-area-inset-bottom,0px))}
.tab{min-height:44px;border:none;background:none;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;
  font-size:11px;font-weight:500;color:var(--sub)}
.tab[aria-current="page"]{color:var(--accent);font-weight:600}
.day{display:flex;flex-direction:column;gap:6px}
.day h3{margin:0;font-size:15px;font-weight:700;padding:0 4px}
.ev{display:flex;gap:10px;padding:10px 16px;border-bottom:1px solid var(--sep);align-items:flex-start}
.ev:last-child{border-bottom:none}
.ev .h{width:52px;flex:none;font-size:13px;color:var(--sub);padding-top:2px}
.ev .m{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;overflow-wrap:anywhere}
.scroll>.chat,.sheet.chatsheet>.chat{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;overflow:hidden}
.sheet.chatsheet{height:88%;max-width:640px;padding:10px 0 0;gap:0;overflow:hidden}
.sheet.chatsheet .grab{width:40px;height:5px;border-radius:3px;background:var(--tabsep);margin:0 auto 6px}
.sheet.chatsheet .ch-h{display:flex;align-items:center;justify-content:space-between;padding:0 16px 4px}
.cmdbar{flex:none;margin:0 12px 8px;min-height:48px;border-radius:24px;background:var(--card);border:1px solid var(--tabsep);display:flex;align-items:center;gap:10px;padding:0 8px 0 16px;color:var(--sub);font-size:15px;text-align:left;width:calc(100% - 24px)}
.cmdbar .go{margin-left:auto;width:36px;height:36px;border-radius:18px;background:var(--accent);color:#fff;display:flex;align-items:center;justify-content:center;flex:none}
.sugg{display:flex;gap:6px;padding:0 16px 8px;flex-wrap:wrap}
.sugg .pill{min-height:36px;font-size:13px;flex:none}
.dec{display:flex;flex-direction:column;gap:12px}
.dec .q{font-size:14px;line-height:20px;background:var(--bg);border-radius:10px;padding:8px 10px;overflow-wrap:anywhere}
@media (min-width:1000px){
  .app{display:grid;grid-template-columns:220px minmax(0,1fr);grid-template-rows:minmax(0,1fr) auto;grid-template-areas:"nav main" "nav cmd"}
  .app>.scroll{grid-area:main}.app>.cmdbar{grid-area:cmd;max-width:720px;justify-self:center}
  .app>.tabbar{grid-area:nav;display:flex;flex-direction:column;justify-content:flex-start;gap:4px;border-top:none;border-right:1px solid var(--tabsep);padding:18px 12px}
  .app>.tabbar .tab{flex-direction:row;justify-content:flex-start;gap:12px;padding:0 12px;font-size:15px;border-radius:10px}
  .app>.tabbar .tab[aria-current="page"]{background:var(--tint-bg);color:var(--tint-fg)}
  .page{max-width:880px}
}
.chat .log{flex:1;min-height:0;overflow-y:auto}
.bubbles{max-width:720px;margin:0 auto;padding:16px;display:flex;flex-direction:column;gap:8px}
.b{max-width:82%;padding:10px 14px;border-radius:18px;font-size:16px;line-height:22px;white-space:pre-wrap;overflow-wrap:anywhere}
.b.me{align-self:flex-end;background:var(--accent);color:#fff;border-bottom-right-radius:6px}
.b.ai{align-self:flex-start;background:var(--card);border-bottom-left-radius:6px}
.composer{flex:none;max-width:720px;width:100%;margin:0 auto;display:flex;gap:8px;padding:8px 16px 12px;background:var(--bg)}
.btn-row{position:sticky;bottom:0;background:var(--card);padding:8px 0;z-index:2}
.btns{position:sticky;bottom:0;background:var(--bg);padding:8px 0;z-index:2}
.composer .field{flex:1;min-height:44px;resize:none}
.sw-row{display:flex;align-items:center;gap:12px;padding:12px 16px;min-height:56px;border-bottom:1px solid var(--sep)}
.sw-row:last-child{border-bottom:none}
.sw-row .m{flex:1;min-width:0}
.sw-row .tt{font-size:16px;font-weight:500}
.sw-row .ss{font-size:13px;line-height:18px;color:var(--sub)}
.sw{width:51px;height:31px;border-radius:16px;border:none;background:#D1D1D6;position:relative;flex:none;padding:0}
.sw::after{content:"";position:absolute;top:2px;left:2px;width:27px;height:27px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.3);transition:left .15s}
.sw[aria-checked="true"]{background:#34C759}
.sw[aria-checked="true"]::after{left:22px}
.sw[disabled]{opacity:.5}
.modal{position:absolute;inset:0;background:var(--overlay);display:flex;align-items:flex-end;justify-content:center;z-index:10}
.sheet{background:var(--card);width:100%;max-width:520px;border-radius:20px 20px 0 0;padding:20px 16px calc(16px + env(safe-area-inset-bottom,0px));
  display:flex;flex-direction:column;gap:12px}
@media (min-width:700px){.modal{align-items:center}.sheet{border-radius:20px}}
.sheet h2{font-size:19px}
.sheet p{margin:0;font-size:15px;line-height:22px;color:var(--text)}
.toast{position:absolute;left:50%;bottom:100px;transform:translateX(-50%);background:#1C1C1E;color:#fff;border-radius:14px;
  padding:10px 16px;font-size:14px;max-width:90%;z-index:20;text-align:center}
`;

/* ---- Pannello --------------------------------------------------------- */
const TIPI_RISPOSTA = { conferma: "Conferma", rifiuto: "Rifiuto", richiesta_informazioni: "Richiesta informazioni",
  ringraziamento: "Ringraziamento", sollecito: "Sollecito", risposta_informativa: "Risposta informativa" };
const ETICHETTE_REGISTRO = { risposta_inviata: "Risposta inviata", mail_inviata: "Mail inviata", bozza_scartata: "Bozza scartata",
  pratica_chiusa: "Pratica chiusa", mail_spostata: "Mail spostata", mail_cestinata: "Mail nel cestino", wallet_approvate: "Spese approvate",
  wallet_categorie: "Categorie Wallet", backup: "Copia di sicurezza", mega_invio: "Invio a MEGA", sparite_chiuse: "Pratiche chiuse (mail tolte da Outlook)", sparite_ignorate: "Sparite lasciate aperte", bolletta_archiviata: "Bolletta archiviata", stile_impara: "Stile imparato", stile_azzera: "Stile azzerato",
  memoria_eliminata: "Memoria eliminata" };

class AssistentePanel extends HTMLElement {
  constructor() {
    super();
    this._hass = null;
    this._narrow = false;
    this._tab = "oggi";
    this._filtro = "vedere";
    this._q = "";
    this._detailId = null;
    this._showSettings = false;
    this._showRegistro = false;
    this._pending = new Map();
    this._subscribing = null;
    this._reqSeq = 0;
    this._chat = [];
    this._chatId = null;
    this._gen = 0; // evita aggiornamenti di schermate ormai chiuse
    this._built = false;
    this.attachShadow({ mode: "open" });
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

  disconnectedCallback() {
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
      p.reject(new Error(typeof d.error === "string" && d.error ? d.error : "Qualcosa non ha funzionato."));
    } else {
      p.resolve(d.data !== undefined ? d.data : d.result !== undefined ? d.result : {});
    }
  }

  call(cmd, args) {
    return this._ensureSub().then(() => new Promise((resolve, reject) => {
      this._reqSeq += 1;
      const req_id = "p" + Date.now().toString(36) + this._reqSeq + Math.random().toString(36).slice(2, 6);
      const timer = setTimeout(() => {
        this._pending.delete(req_id);
        reject(new Error("L'assistente non risponde. Controlla che AppDaemon sia acceso e riprova."));
      }, CONFIG.TIMEOUT_MS);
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
    const style = document.createElement("style");
    style.textContent = CSS;
    this._content = h("div", { class: "scroll", role: "main" });
    this._tabbar = h("nav", { class: "tabbar", "aria-label": "Schede" });
    this._overlay = h("div");
    this._cmdbar = h("button", { class: "cmdbar", "aria-label": "Chiedi all'assistente", onclick: () => this._apriChiedi() },
      h("span", { text: "Chiedi o scrivi\u2026" }), h("span", { class: "go", "aria-hidden": "true" }, icon("chat", 18)));
    this._app = h("div", { class: "app" + (this._narrow ? " narrow" : "") }, this._content, this._cmdbar, this._tabbar, this._overlay);
    root.appendChild(style);
    root.appendChild(this._app);
    this._drawTabs();
  }

  _drawTabs() {
    clear(this._tabbar);
    const voci = [["oggi", "Oggi"], ["posta", "Posta"], ["wallet", "Soldi"], ["agenda", "Agenda"]];
    for (const [id, nome] of voci) {
      const attivo = !this._showSettings && !this._detailId && this._tab === id;
      this._tabbar.appendChild(h("button", {
        class: "tab", "aria-label": nome, "aria-current": attivo ? "page" : null,
        onclick: () => { this._showSettings = false; this._detailId = null; this._go(id); },
      }, icon(id), nome));
    }
  }

  _go(tab) {
    if (tab === "chat") { this._apriChiedi(); return; }
    this._tab = tab;
    this._gen += 1;
    this._drawTabs();
    clear(this._content);
    this._content.scrollTop = 0;
    if (this._showSettings && this._showRegistro) return this._viewRegistro();
    if (this._showSettings) return this._viewImpostazioni();
    if (this._detailId === "bollette") return this._viewBollette();
    if (this._detailId !== null) this._installaSwipe();
    if (typeof this._detailId === "string" && this._detailId.startsWith("m:")) return this._viewMail(this._detailId.slice(2));
    if (this._detailId !== null) return this._viewDettaglio(this._detailId);
    if (tab === "oggi") this._viewOggi();
    else if (tab === "posta") this._viewPosta();
    else if (tab === "agenda") this._viewAgenda();
    else if (tab === "wallet") this._viewWallet();
    else this._viewOggi();
  }

  _apriDettaglio(id, lista) {
    const sid = String(id);
    if (Array.isArray(lista) && lista.map(String).indexOf(sid) >= 0) this._nav = lista.map(String);
    else if (!this._nav || this._nav.indexOf(sid) < 0) this._nav = [sid];
    this._detailId = id; this._showSettings = false; this._go(this._tab);
  }
  _chiudiDettaglio() { this._detailId = null; this._go(this._tab); }
  /* Mail precedente / successiva dell'elenco da cui hai aperto (d = -1 o +1). */
  _vaiNav(d) {
    const l = this._nav || [];
    const j = l.indexOf(String(this._detailId)) + d;
    if (j < 0 || j >= l.length || !l.length) return false;
    this._detailId = l[j];
    this._go(this._tab);
    return true;
  }
  _barraNav() {
    const l = this._nav || [];
    const i = l.indexOf(String(this._detailId));
    if (l.length < 2 || i < 0) return null;
    return h("div", { class: "navbar", role: "group", "aria-label": "Naviga tra le mail" },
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
  _apriImpostazioni() { this._showSettings = true; this._showRegistro = false; this._impSez = null; this._detailId = null; this._go(this._tab); }

  /* -- pezzi comuni ----------------------------------------------------- */
  _head(eyebrow, titolo, conImpostazioni) {
    return h("header", { class: "head" },
      h("div", { class: "t" }, eyebrow ? h("div", { class: "eyebrow", text: eyebrow }) : null, h("h1", { text: titolo })),
      conImpostazioni ? h("button", { class: "icon-btn", "aria-label": "Impostazioni", onclick: () => this._apriImpostazioni() }, icon("impostazioni", 22)) : null);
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
    clear(box);
    if (vecchio && vecchio.d !== undefined) disegna(vecchio.d, box);
    else box.appendChild(this._spinner());
    const testoVecchio = vecchio ? JSON.stringify(vecchio.d) : null;
    return fn().then((dati) => {
      if (gen !== this._gen) return;
      if (chiave) { try { localStorage.setItem(chiave, JSON.stringify({ t: Date.now(), d: dati })); } catch (e) { /* ignora */ } }
      if (testoVecchio !== null && testoVecchio === JSON.stringify(dati)) return;  // niente da cambiare
      clear(box);
      disegna(dati, box);
    }, (e) => {
      if (gen !== this._gen) return;
      if (vecchio) return;  // resta quello che si vede
      clear(box);
      box.appendChild(this._msg(e.message, true));
      box.appendChild(h("button", { class: "btn plain", onclick: () => this._carica(box, fn, disegna, cacheKey) }, "Riprova"));
    });
  }

  _toast(testo) {
    const t = h("div", { class: "toast", role: "status", text: testo });
    this._overlay.appendChild(t);
    setTimeout(() => { if (t.parentNode) t.parentNode.removeChild(t); }, 3200);
  }

  /* Conferma esplicita: nessuna azione parte senza un tocco su "Conferma". */
  _conferma({ titolo, testo, dettagli, conferma, pericolo }) {
    const text = testo;
    return new Promise((resolve) => {
      const chiudi = (v) => { clear(this._overlay); resolve(v); };
      const annulla = h("button", { class: "btn plain", onclick: () => chiudi(false) }, "Annulla");
      const ok = h("button", { class: "btn " + (pericolo ? "danger" : "primary"), onclick: () => chiudi(true) }, conferma);
      const sheet = h("div", { class: "sheet", role: "alertdialog", "aria-modal": "true", "aria-label": titolo },
        h("h2", { text: titolo }), h("p", { text }),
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
        h("h2", { text: titolo }), testo ? h("p", { text: testo }) : null,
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
    return h("button", { class: "row", "aria-label": "Apri la pratica " + (card.titolo || ""), onclick: onApri },
      h("span", { class: "dot " + (card.priorita || ""), "aria-hidden": "true" }),
      h("span", { class: "m" }, h("span", { class: "tt", text: card.titolo || "(senza titolo)" }), h("span", { class: "ss", text: sotto })),
      card.invio_fallito ? h("span", { class: "badge danger", text: "Invio fallito" }) : null,
      card.ha_bozza ? h("span", { class: "badge tint", text: "Bozza" }) : null,
      badge);
  }

  /* -- Oggi ------------------------------------------------------------- */
  _viewOggi() {
    const box = h("div", { class: "page" });
    this._content.appendChild(box);
    this._carica(box,
      () => this.call("home"),
      (home, b) => {
        const t = (home && home.today) || {};
        const st = (home && home.status) || null;
        b.appendChild(this._head(dataLunga(t.data), (t.saluto_ora || "Ciao") + (t.nome ? ", " + t.nome : ""), true));
        if (st && st.outlook_collegato === false) {
          b.appendChild(h("div", { class: "card", role: "status" }, h("div", { class: "lbl", text: "Outlook non collegato" }),
            h("p", { text: "Finché non lo colleghi non leggo la posta. Controlla la notifica con il codice sull'iPhone." })));
        }
        const inBrief = new Set();
        if (t.briefing && (t.briefing.text || t.briefing.title)) {
          const righe = (t.briefing.text || "").split("\n").map((x) => x.trim()).filter(Boolean).filter((x) => !/^buongiorno/i.test(x));
          const voci = [], libere = [];
          let sez = "";
          for (const r of righe) {
            const m = /^[-\u2022]\s*(.*?)\s*\(#(\d+)\)\s*(.*)$/.exec(r);
            if (m) voci.push({ sez, id: m[2], titolo: m[1] + (m[3] ? " " + m[3] : "") });
            else if (/:$/.test(r) && r.length < 40) sez = r.replace(/:$/, "");
            else libere.push(r);
          }
          const card = h("section", { class: "card briefing" }, h("div", { class: "lbl", text: t.briefing.title || "Briefing" }));
          if (!voci.length) {
            const p = h("p", { class: "brief clamp", text: righe.join("\n") });
            const tg = h("button", { class: "link", "aria-expanded": "false" }, "Leggi tutto");
            tg.addEventListener("click", () => { const c = p.classList.toggle("clamp"); tg.textContent = c ? "Leggi tutto" : "Riduci"; tg.setAttribute("aria-expanded", c ? "false" : "true"); });
            card.appendChild(p); if (righe.length > 3) card.appendChild(tg);
          } else {
            const ids = voci.map((x) => x.id);
            for (const v of voci) inBrief.add(v.id);
            for (const r of libere) card.appendChild(h("p", { class: "brief", text: r }));
            const lista = h("div", { class: "list" });
            const disegna = (tutte) => {
              clear(lista);
              for (const v of (tutte ? voci : voci.slice(0, 4))) {
                const chiudi = h("button", { class: "btn plain", "aria-label": "Chiudi la pratica " + v.titolo }, "Fatto");
                chiudi.addEventListener("click", async (ev) => {
                  ev.stopPropagation();
                  const si = await this._conferma({ titolo: "Chiudere la pratica?", conferma: "Chiudi", testo: "La segno come fatta: non te la ripropongo.", dettagli: [v.titolo] });
                  if (si) this._azione(chiudi, () => this.call("chiudi", { id: Number(v.id) }), "Pratica chiusa.", () => { voci.splice(voci.indexOf(v), 1); disegna(tutte); });
                });
                lista.appendChild(h("div", { class: "row" },
                  h("button", { class: "m", style: "background:none;border:none;text-align:left;padding:0;color:inherit", "aria-label": "Apri " + v.titolo, onclick: () => this._apriDettaglio(v.id, ids) },
                    h("span", { class: "tt", text: v.titolo }), v.sez ? h("span", { class: "ss", text: v.sez }) : null),
                  chiudi));
              }
              if (!tutte && voci.length > 4) lista.appendChild(h("button", { class: "link", onclick: () => disegna(true) }, "Mostra tutte (" + voci.length + ")"));
            };
            disegna(false);
            card.appendChild(lista);
          }
          b.appendChild(card);
        }
        const coda = h("div", { class: "dec" });
        b.appendChild(coda);
        this._decisioni(coda);
        const urgenti = (t.urgenti || []).filter((c) => !inBrief.has(String(c.id)));
        const scadenze = (t.scadenze || []).filter((c) => !inBrief.has(String(c.id)));
        const tuttiUrg = (t.urgenti || []).map((c) => c.id).concat((t.scadenze || []).map((c) => c.id));
        b.appendChild(h("section", { class: "sec" },
          h("div", { class: "sec-h" }, h("h2", { text: "Da fare" }), h("button", { class: "link", onclick: () => this._go("posta") }, "Tutte")),
          urgenti.length ? h("div", { class: "list" }, urgenti.map((c) => this._riga(c, () => this._apriDettaglio(c.id, tuttiUrg)))) : (inBrief.size ? null : this._msg("Niente di urgente oggi."))));
        if (scadenze.length) {
          b.appendChild(h("section", { class: "sec" }, h("div", { class: "sec-h" }, h("h2", { text: "Scadenze" })),
            h("div", { class: "list" }, scadenze.map((c) => this._riga(c, () => this._apriDettaglio(c.id, tuttiUrg))))));
        }
      }, "oggi");
  }

  /* Tutto cio' che aspetta una tua decisione, con il tocco giusto su ogni voce. */
  _decisioni(box) {
    const gen = this._gen;
    this.call("decisioni").then((d) => {
      if (gen !== this._gen || !d) return;
      clear(box);
      const voci = [];
      for (const bz of (d.bozze || [])) {
        const invia = h("button", { class: "btn primary" }, "Invia");
        invia.addEventListener("click", async () => {
          const si = await this._conferma({ titolo: "Inviare la risposta?", conferma: "Invia", testo: "La mando cos\u00EC com'\u00E8.", dettagli: [bz.titolo, bz.anteprima] });
          if (si) this._azione(invia, () => this.call("bozza", { id: bz.id, azione: "send" }), "Risposta inviata.", () => this._go(this._tab));
        });
        voci.push(h("section", { class: "card" }, h("div", { class: "lbl", text: "Bozza pronta" + (bz.tipo ? " \u00B7 " + bz.tipo : "") }),
          h("div", { class: "tt", text: bz.titolo || "Risposta" }), h("div", { class: "q", text: bz.anteprima }),
          h("div", { class: "btn-row" }, invia, h("button", { class: "btn plain", onclick: () => this._apriDettaglio(bz.pratica_id) }, "Cambia"))));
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
        voci.push(h("section", { class: "card" }, h("div", { class: "lbl", text: "Sparite da Outlook \u00B7 " + sp.length }),
          h("div", { class: "kv", text: "Le hai tolte dalla Posta in arrivo o eliminate. Le pratiche sono ancora aperte." }),
          h("div", { class: "list" }, sp.slice(0, 5).map((x) => h("button", { class: "row", "aria-label": "Apri " + x.titolo, onclick: () => this._apriDettaglio(x.id, sp.map((y) => y.id)) },
            h("span", { class: "m" }, h("span", { class: "tt", text: x.titolo || "(senza titolo)" }), h("span", { class: "ss", text: (x.mittente || "") + (x.dove === "altrove" ? " \u00B7 spostata" : " \u00B7 eliminata") }))))),
          h("div", { class: "btn-row" }, h("button", { class: "btn primary", onclick: lavora(false) }, "Chiudi tutte"), h("button", { class: "btn plain", onclick: lavora(true) }, "Lascia aperte"))));
      }
      if (d.spese && d.spese.n) {
        const prime = (d.spese.prime || []).map((x) => (x.desc || "Spesa") + " " + euro(x.importo));
        voci.push(h("section", { class: "card" }, h("div", { class: "lbl", text: "Wallet \u00B7 " + d.spese.n + (d.spese.n === 1 ? " spesa da verificare" : " spese da verificare") }),
          prime.length ? h("div", { class: "tt", text: prime.join(" \u00B7 ") }) : null,
          h("div", { class: "btn-row" }, h("button", { class: "btn primary", onclick: () => this._go("wallet") }, "Controlla"))));
      }
      for (const bo of (d.bollette || [])) {
        voci.push(h("section", { class: "card" }, h("div", { class: "lbl", text: "Bolletta" }), h("div", { class: "tt", text: bo.titolo }),
          h("div", { class: "kv", text: bo.testo }),
          h("div", { class: "btn-row" }, h("button", { class: "btn primary", onclick: () => this._apriDettaglio("bollette") }, "Vedi"))));
      }
      for (const rb of (d.rimbalzi || [])) {
        voci.push(h("section", { class: "card" }, h("div", { class: "lbl", text: "Mail non consegnata" }),
          h("div", { class: "tt", text: rb.destinatario ? "A " + rb.destinatario : "Una mail" }), h("div", { class: "kv", text: rb.motivo }),
          h("div", { class: "btn-row" }, h("button", { class: "btn plain", onclick: () => { this._filtro = "vedere"; this._go("posta"); } }, "Apri la Posta"))));
      }
      if (!voci.length) return;
      box.appendChild(h("div", { class: "sec-h" }, h("h2", { text: "Da decidere" }), h("span", { class: "badge tint", text: String(voci.length) })));
      for (const v of voci) box.appendChild(v);
    }).catch(() => {});
  }

  /* -- Posta ------------------------------------------------------------ */
  _viewPosta() {
    const page = h("div", { class: "page posta" });
    const lista = h("div");
    const filtri = [["vedere", "\u{1F534} Da vedere"], ["leggere", "\u{1F7E1} Leggere"], ["scartare", "\u{1F4E2} Scartare"],
      ["chiuse", "\u2705 Chiuse"], ["tutte", "Tutte"]];
    const seg = h("div", { class: "seg", role: "group", "aria-label": "Filtro mail" });
    const riepilogo = h("div", { class: "kv", "aria-live": "polite" });
    const disegnaSeg = () => {
      clear(seg);
      for (const [id, nome] of filtri) {
        seg.appendChild(h("button", { class: "pill", "aria-pressed": this._filtro === id ? "true" : "false",
          onclick: () => { this._filtro = id; disegnaSeg(); carica(); } }, nome));
      }
    };
    const SEM = [["rimbalzo", "Non consegnate"], ["rosso", "\u{1F534}"], ["arancio", "\u{1F7E0}"], ["attesa", "\u23F3"], ["leggere", "\u{1F7E1}"],
      ["pub", "\u{1F4E2}"], ["auto", "\u2699\uFE0F"], ["spam", "\u{1F6AB}"]];
    const rigaMail = (x) => {
      const sotto = [x.etichetta, x.mittente, x.ricevuta ? dataBreve(x.ricevuta) : null,
        x.importo !== null && x.importo !== undefined && x.importo !== "" ? euro(x.importo) : null].filter(Boolean).join(" \u00B7 ");
      const idx = x.pratica_id ? x.pratica_id : "m:" + x.key;
      const apri = () => this._apriDettaglio(idx, this._ordineLista);
      const rb = x.rimbalzo || null;
      return h("button", { class: "row" + (rb ? " rimbalzo" : ""), "aria-label": x.etichetta + ": " + x.titolo, onclick: apri },
        x.emoji ? h("span", { class: "emo", "aria-hidden": "true", text: x.emoji }) : null,
        h("span", { class: "m" }, h("span", { class: "tt", text: x.titolo }),
          h("span", { class: "ss", text: rb ? (rb.destinatario ? "A " + rb.destinatario + ": " : "") + (rb.motivo || "") : sotto })),
        rb ? h("span", { class: "badge danger", text: "Non consegnata" }) : null,
        x.scadenza ? h("span", { class: "badge", text: dataBreve(x.scadenza) }) : null);
    };
    const carica = () => this._carica(lista,
      () => this.call("mail", { filtro: this._filtro, q: this._q, limit: 100 }),
      (r, b) => {
        const c = (r && r.conteggi) || {};
        riepilogo.textContent = SEM.filter(([k]) => c[k]).map(([k, e]) => e + " " + c[k]).join("   ");
        const el = (r && r.mail) || [];
        const _id = (x) => x.pratica_id ? x.pratica_id : "m:" + x.key;
        this._ordineLista = (this._filtro === "vedere")
          ? [(x) => x.semaforo !== "attesa" && !x.rimbalzo, (x) => x.semaforo === "attesa" && !x.rimbalzo, (x) => !!x.rimbalzo].reduce((a, f) => a.concat(el.filter(f).map(_id)), [])
          : el.map(_id);
        if (!el.length) { b.appendChild(this._msg(this._q ? "Nessuna mail corrisponde alla ricerca." : "Niente qui. Bene così.")); return; }
        if (this._filtro === "scartare") {
          const tutte = h("button", { class: "btn danger" }, "Cestina tutte (" + el.length + ")");
          tutte.addEventListener("click", async () => {
            const si = await this._conferma({ titolo: "Cestinare " + el.length + " mail?", pericolo: true, conferma: "Sposta nel cestino",
              testo: "Pubblicità, notifiche automatiche e spam che vedi qui vanno in «Posta eliminata» di Outlook. Non vengono cancellate per sempre: le puoi recuperare da Outlook.",
              dettagli: el.slice(0, 8).map((x) => x.emoji + " " + x.titolo).concat(el.length > 8 ? ["… e altre " + (el.length - 8)] : []) });
            if (si) this._azione(tutte, () => this.call("mail_cestina", { keys: el.map((x) => x.key), conferma: true }), "Mail nel cestino.", carica);
          });
          b.appendChild(h("div", { class: "btn-row" }, tutte));
        }
        if (this._filtro === "vedere") {
          const gruppi = [["Tocca a te", (x) => x.semaforo !== "attesa" && !x.rimbalzo], ["Aspetti una risposta", (x) => x.semaforo === "attesa" && !x.rimbalzo], ["Non consegnate", (x) => !!x.rimbalzo]];
          for (const [titolo, f] of gruppi) {
            const g = el.filter(f);
            if (g.length) b.appendChild(h("section", { class: "sec" }, h("div", { class: "eyebrow", text: titolo }), h("div", { class: "list" }, g.map(rigaMail))));
          }
          return;
        }
        b.appendChild(h("div", { class: "list" }, el.map(rigaMail)));
      }, this._q ? null : "posta_" + this._filtro);
    let timer = null;
    const cerca = h("input", { class: "search", type: "search", placeholder: "Cerca nelle mail", "aria-label": "Cerca nelle mail", value: this._q });
    cerca.value = this._q;
    cerca.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => { this._q = cerca.value.trim(); carica(); }, 300);
    });
    disegnaSeg();
    page.appendChild(this._head(null, "Posta", true));
    page.appendChild(cerca);
    page.appendChild(seg);
    page.appendChild(riepilogo);
    page.appendChild(lista);
    this._content.appendChild(page);
    carica();
  }

  /* -- Wallet ----------------------------------------------------------- */
  _viewWallet() {
    const page = h("div", { class: "page" });
    const corpo = h("div", { class: "sec" });
    const prop = h("div", { class: "sec" });
    const seg = h("div", { class: "seg", role: "group", "aria-label": "Mese" });
    this._wmese = this._wmese || "";
    const mesi = [["", "Periodo in corso"], ["scorso", "Precedente"]];
    const disegnaSeg = () => {
      clear(seg);
      for (const [id, nome] of mesi) {
        seg.appendChild(h("button", { class: "pill", "aria-pressed": this._wmese === id ? "true" : "false",
          onclick: () => { this._wmese = id; disegnaSeg(); carica(); } }, nome));
      }
    };
    const ver = h("div", { class: "sec" });
    const caricaVerifica = () => this._carica(ver, () => this.call("wallet_verifica"), (el, b) => {
      el = Array.isArray(el) ? el : [];
      if (!el.length) return;
      const vai = async (voci, titolo) => {
        const si = await this._conferma({ titolo, conferma: "Approva",
          testo: "Le segno come verificate: non te le chiedo più. Non cambio nulla su Wallet. Per cambiare la categoria tocca la spesa.",
          dettagli: voci.slice(0, 8).map((x) => (x.desc || "?") + " \u00B7 " + euro(x.importo)).concat(voci.length > 8 ? ["\u2026 e altre " + (voci.length - 8)] : []) });
        if (si) this._azione(document.createElement("button"), () => this.call("wallet_approva", { conferma: true, items: voci.map((x) => ({ id: x.id })) }),
          "Spese approvate.", () => carica());
      };
      b.appendChild(h("div", { class: "sec-h" }, h("span", { class: "lbl", text: "Da verificare (" + el.length + ")" })));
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
        h("div", { class: "row" },
          h("button", { class: "m", style: "background:none;border:none;text-align:left;padding:0;color:inherit", "aria-label": "Cambia categoria di " + (x.desc || "questa spesa"), onclick: () => cambia(x) },
            h("span", { class: "tt", text: x.desc || "(senza descrizione)" }),
            h("span", { class: "ss", text: dataBreve(x.data) + " \u00B7 " + euro(x.importo) + " \u00B7 " + (x.cat_nome || "senza categoria") + " \u203A" })),
          h("button", { class: "btn plain", "aria-label": "Approva " + (x.desc || ""), onclick: () => vai([x], "Approvare questa spesa?") }, "Approva")))));
      b.appendChild(h("div", { class: "btn-row" }, h("button", { class: "btn primary", onclick: () => vai(el, "Approvare " + el.length + " spese?") }, "Approva tutte (" + el.length + ")")));
    });
    const giornoMese = (iso) => {
      const d = parseData(iso);
      return d ? d.toLocaleDateString("it-IT", { day: "numeric", month: "short" }) : iso;
    };
    const carica = () => {
      caricaVerifica();
      return this._carica(corpo, () => this.call("wallet_scheda", { mese: this._wmese }), (w, b) => {
        const sp = w.spese;
        if (sp) {
          const max = Math.max.apply(null, [1].concat((sp.categorie || []).map((c) => c.importo)));
          const prec = w.precedente && w.precedente.totale ? w.precedente : null;
          let conf = "";
          if (prec) {
            const diff = sp.totale - prec.totale;
            conf = (diff > 0 ? "+" : "") + euro(diff) + (prec.alla_stessa_data ? " rispetto allo stesso punto del periodo precedente" : " rispetto al periodo precedente");
          }
          b.appendChild(h("div", { class: "card" },
            h("div", { class: "lbl", text: "Spese dal " + giornoMese(sp.dal) + " al " + giornoMese(sp.al) }),
            h("div", { class: "big", text: euro(sp.totale) }),
            h("div", { class: "kv", text: sp.n + " movimenti" + (conf ? " \u00B7 " + conf : "") })));
          if ((sp.categorie || []).length) {
            b.appendChild(h("div", { class: "list" }, sp.categorie.slice(0, 12).map((c) =>
              h("div", { class: "row" },
                h("span", { class: "m" },
                  h("span", { class: "tt", text: c.nome }),
                  h("span", { class: "bar" }, (() => { const i = h("i"); i.style.width = Math.max(3, Math.round(c.importo / max * 100)) + "%"; return i; })())),
                h("span", { class: "badge", text: euro(c.importo) })))));
          }
        }
        const co = w.condominio;
        if (co && co.accantonato !== undefined) {
          const righe = ["Accantonato: " + euro(co.accantonato)];
          if (co.versamento_mensile) righe.push("Versamento mensile: " + euro(co.versamento_mensile));
          if (co.ultimo_rilascio) righe.push("Ultima rata rilasciata: " + euro(co.ultimo_rilascio.importo) + " il " + dataBreve(co.ultimo_rilascio.data));
          for (const x of co.da_rilasciare || []) righe.push("Da rilasciare: " + euro(x.importo) + " pagati il " + dataBreve(x.data));
          b.appendChild(h("div", { class: "card" }, h("div", { class: "lbl", text: "Condominio" }),
            righe.map((t) => h("p", { text: t }))));
        }
        const sw = w.splitwise;
        if (sw && sw.saldo !== undefined && sw.saldo !== null) {
          b.appendChild(h("div", { class: "card" }, h("div", { class: "lbl", text: "Splitwise" }),
            h("p", { text: "Saldo nel conto Wallet: " + euro(sw.saldo) }),
            (sw.ultimi || []).slice(0, 3).map((u) => h("div", { class: "kv", text: dataBreve(u.data) + " \u00B7 " + euro(u.importo) + (u.nota ? " \u00B7 " + u.nota : "") }))));
        }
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
          h("div", { class: "row" },
            h("span", { class: "m" },
              h("span", { class: "tt", text: x.desc || "(senza descrizione)" }),
              h("span", { class: "ss", text: dataBreve(x.data) + " \u00B7 " + euro(x.importo) + " \u2192 " + (x.cat_nome || "da scegliere tu") }))))));
        if (pronte.length) {
          const ap = h("button", { class: "btn primary" }, "Applica " + pronte.length + " categorie");
          ap.addEventListener("click", async () => {
            const si = await this._conferma({ titolo: "Cambiare " + pronte.length + " categorie in Wallet?", conferma: "Applica",
              testo: "Scrivo la categoria proposta su questi movimenti. Gli altri restano come sono.",
              dettagli: pronte.slice(0, 8).map((x) => (x.desc || "?") + " \u2192 " + x.cat_nome).concat(pronte.length > 8 ? ["\u2026 e altri " + (pronte.length - 8)] : []) });
            if (si) this._azione(ap, () => this.call("wallet_categorie_applica", { conferma: true }), "Categorie aggiornate.", () => { clear(prop); carica(); });
          });
          prop.appendChild(h("div", { class: "btn-row" }, ap));
        }
      }, (e) => { clear(prop); prop.appendChild(this._msg(e.message, true)); });
    });
    const trova = h("div", { class: "sec" });
    const q = h("input", { class: "search", type: "search", placeholder: "Cerca spese (es. Esselunga) e cambia categoria", "aria-label": "Cerca spese da ricategorizzare" });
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
      esito.appendChild(h("div", { class: "list" }, el.map((x) => h("button", { class: "row", "aria-label": "Cambia categoria di " + x.desc, onclick: () => rec([x], "Categoria della spesa") },
        h("span", { class: "m" }, h("span", { class: "tt", text: x.desc || "(senza descrizione)" }),
          h("span", { class: "ss", text: dataBreve(x.data) + " \u00B7 " + euro(x.importo) + " \u00B7 " + (x.cat_nome || "senza categoria") }))))));
      esito.appendChild(h("div", { class: "btn-row" }, h("button", { class: "btn primary", onclick: () => rec(el, "Cambiare " + el.length + " spese?") }, "Cambia tutte (" + el.length + ")")));
    };
    let tq = null;
    q.addEventListener("input", () => {
      clearTimeout(tq);
      const v = q.value.trim();
      if (v.length < 2) { clear(esito); return; }
      tq = setTimeout(() => { this.call("wallet_cerca", { q: v }).then(disegnaTrovate, (e) => { clear(esito); esito.appendChild(this._msg(e.message, true)); }); }, 500);
    });
    trova.appendChild(q);
    trova.appendChild(esito);
    disegnaSeg();
    page.appendChild(this._head(null, "Wallet", true));
    page.appendChild(h("div", { class: "list" }, h("button", { class: "row", "aria-label": "Apri le bollette", onclick: () => this._apriDettaglio("bollette") },
      h("span", { class: "emo", "aria-hidden": "true", text: "\u{1F9FE}" }),
      h("span", { class: "m" }, h("span", { class: "tt", text: "Bollette" }), h("span", { class: "ss", text: "Da pagare, scadenze, costi e confronto offerte" })))));
    page.appendChild(seg);
    page.appendChild(ver);
    page.appendChild(corpo);
    page.appendChild(h("div", { class: "btn-row" }, cerca));
    page.appendChild(prop);
    page.appendChild(trova);
    this._content.appendChild(page);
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
        h("div", { class: "kv", text: (r.n_da_pagare || 0) + " bollette" + (r.scadute ? " \u00B7 " + r.scadute + " gi\u00E0 scadute" : "") })));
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
      b.appendChild(h("div", { class: "btn-row" }, cerca));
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
          h("span", { class: "emo", "aria-hidden": "true", text: EMO[x.tipo] || "\u{1F9FE}" }),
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
      this._confrontoOfferta(b, ricarica);
    });
    ricarica();
  }

  _sheetBolletta(x, ricarica) {
    const chiudi = () => clear(this._overlay);
    const vai = (fn, ok) => { chiudi(); this._azione(document.createElement("button"), fn, ok, ricarica); };
    const bt = [];
    if (x.stato !== "pagata") bt.push(h("button", { class: "btn primary", onclick: () => vai(() => this.call("bolletta_stato", { id: x.id, stato: "pagata" }), "Segnata come pagata.") }, "Segna come pagata"));
    else bt.push(h("button", { class: "btn plain", onclick: () => vai(() => this.call("bolletta_stato", { id: x.id, stato: "da_pagare" }), "Rimessa da pagare.") }, "Rimetti da pagare"));
    bt.push(h("button", { class: "btn plain", onclick: async () => {
      chiudi();
      const si = await this._conferma({ titolo: "Salvare gli allegati?", conferma: "Salva",
        testo: "Salvo una copia degli allegati sul Raspberry, in ordine per anno e tipo. La mail resta dov'\u00E8.", dettagli: [x.fornitore + " \u00B7 " + (x.oggetto || "")] });
      if (si) this._azione(document.createElement("button"), () => this.call("bolletta_archivia", { id: x.id, conferma: true }), "Allegati salvati.", ricarica);
    } }, x.archiviata ? "Salva di nuovo gli allegati" : "Salva gli allegati"));
    bt.push(h("button", { class: "btn plain", onclick: () => vai(() => this.call("bolletta_stato", { id: x.id, stato: "ignorata" }), "Bolletta nascosta.") }, "Non \u00E8 una bolletta"));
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
      prepara.addEventListener("click", () => {
        prepara.disabled = true;
        this.call("bolletta_reclamo", { id: x.id }).then((r) => { prepara.disabled = false; x.reclamo = r.testo; mostraReclamo(r.testo); },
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
    const tipo = h("select", { "aria-label": "Fornitura del contratto" }, h("option", { value: "luce" }, "Luce"), h("option", { value: "gas" }, "Gas"));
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
    const salva = h("button", { class: "btn plain" }, "Salva il contratto");
    salva.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Salvare i dati del contratto?", conferma: "Salva", testo: "Li uso solo per dirti se e quando conviene cambiare fornitore.",
        dettagli: [tipo.value + (fine.value ? " \u00B7 fino al " + fine.value : "") + (penale.value ? " \u00B7 penale " + penale.value + " \u20AC" : "")] });
      if (si) this._azione(salva, () => this.call("contratto_salva", { tipo: tipo.value, fine: fine.value || null, penale: num(penale.value || "0") || 0, preavviso: parseInt(preavviso.value || "30", 10) || 30, bloccato: bloccato.checked, conferma: true }), "Contratto salvato.", ricarica);
    });
    b.appendChild(h("section", { class: "card", "aria-label": "Il mio contratto" }, h("div", { class: "lbl", text: "Il mio contratto" }),
      h("div", { class: "kv", text: "Scadenza e penale mi servono per dirti se conviene cambiare adesso o aspettare, e entro quando muoverti." }),
      tipo, fine, penale, preavviso, h("label", { class: "kv" }, bloccato, " Prezzo bloccato fino alla scadenza"), h("div", { class: "btn-row" }, salva)));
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

  /* -- Dettaglio pratica ------------------------------------------------ */
  _viewDettaglio(id) {
    const box = h("div", { class: "page" });
    const nb = this._barraNav(); if (nb) this._content.appendChild(nb);
    this._content.appendChild(box);
    const ricarica = () => this._carica(box, () => this.call("pratica", { id }), (p, b) => this._disegnaPratica(p || {}, b, id, ricarica));
    ricarica();
  }

  /* -- Dettaglio di una mail che non e' una pratica ------------------------ */
  _viewMail(key) {
    const box = h("div", { class: "page" });
    const nb = this._barraNav(); if (nb) this._content.appendChild(nb);
    this._content.appendChild(box);
    this._carica(box, () => this.call("mail_dettaglio", { key }), (m, b) => {
      m = m || {};
      b.appendChild(h("button", { class: "back", "aria-label": "Torna all'elenco", onclick: () => this._chiudiDettaglio() }, icon("indietro", 22), "Indietro"));
      b.appendChild(h("h1", { text: m.oggetto || "(senza oggetto)" }));
      b.appendChild(h("div", { class: "chips" }, m.rimbalzo
        ? h("span", { class: "badge danger", text: "Non consegnata" })
        : h("span", { class: "badge tint", text: ((m.emoji || "") + " " + (m.etichetta || "")).trim() })));
      if (m.rimbalzo) b.appendChild(h("div", { class: "note", role: "note", text: (m.rimbalzo.destinatario ? "A " + m.rimbalzo.destinatario + ": " : "") + (m.rimbalzo.motivo || "") + (m.rimbalzo.codice ? " (codice " + m.rimbalzo.codice + ")" : "") }));
      b.appendChild(h("section", { class: "card", "aria-label": "Email" },
        h("div", { class: "kv", text: "Da: " + (m.da || "") + (m.da_addr ? " <" + m.da_addr + ">" : "") }),
        m.ricevuta ? h("div", { class: "kv", text: "Ricevuta: " + dataBreve(m.ricevuta) }) : null,
        h("pre", { class: "body", text: m.corpo || "(testo non disponibile)" })));
      const cestina = h("button", { class: "btn danger" }, "Sposta nel cestino");
      cestina.addEventListener("click", async () => {
        const si = await this._conferma({ titolo: "Spostare nel cestino?", pericolo: true, conferma: "Sposta nel cestino",
          testo: "L'email va in «Posta eliminata» di Outlook. Non viene cancellata per sempre: la puoi recuperare da Outlook.",
          dettagli: ["Da: " + (m.da || ""), "Oggetto: " + (m.oggetto || "")] });
        if (si) this._azione(cestina, () => this.call("mail_cestina", { keys: [key], conferma: true }), "Email nel cestino.", () => this._chiudiDettaglio());
      });
      b.appendChild(h("div", { class: "btns" }, h("div", { class: "btn-row" }, cestina)));
    });
  }

  _azione(btn, fn, okMsg, dopo) {
    btn.disabled = true;
    return fn().then(() => { if (okMsg) this._toast(okMsg); if (dopo) dopo(); },
      (e) => { btn.disabled = false; this._toast(e.message); });
  }

  _disegnaPratica(p, b, id, ricarica) {
    const c = p.card || {};
    const m = p.messaggio || {};
    b.appendChild(h("button", { class: "back", "aria-label": "Torna all'elenco", onclick: () => this._chiudiDettaglio() }, icon("indietro", 22), "Indietro"));
    b.appendChild(h("header", { class: "head" }, h("div", { class: "t" }, h("div", { class: "eyebrow", text: c.stato ? c.stato.replace("_", " ") : "Pratica" }), h("h1", { text: c.titolo || "(senza titolo)" }))));
    const chips = h("div", { class: "chips" });
    if (c.scadenza) chips.appendChild(h("span", { class: "badge warn", text: "Scadenza " + dataBreve(c.scadenza) }));
    if (c.importo !== null && c.importo !== undefined && c.importo !== "") chips.appendChild(h("span", { class: "badge", text: euro(c.importo) }));
    if (c.priorita) chips.appendChild(h("span", { class: "badge", text: "Priorità " + c.priorita }));
    if (c.richiede_risposta) chips.appendChild(h("span", { class: "badge tint", text: "Chiede una risposta" }));
    for (const rg of (c.regole || [])) chips.appendChild(h("span", { class: "badge tint", text: rg }));
    if (c.invio_fallito) chips.appendChild(h("span", { class: "badge danger", text: "Invio fallito" }));
    else if (c.attesa_fino) chips.appendChild(h("span", { class: "badge", text: "Aspetto risposta fino al " + dataBreve(c.attesa_fino) }));
    if (chips.firstChild) b.appendChild(chips);
    if (c.invio_fallito && c.motivo_rimbalzo) b.appendChild(h("div", { class: "note", role: "note", text: "La mail non \u00E8 arrivata: " + c.motivo_rimbalzo }));
    if (c.azione) b.appendChild(h("div", { class: "card" }, h("div", { class: "lbl", text: "Cosa serve" }), h("p", { text: c.azione })));

    const rs = h("section", { class: "card", "aria-label": "Riassunto" },
      h("div", { class: "lbl", text: "Riassunto" }));
    const rsTesto = h("p", { text: "Preparo il riassunto…" });
    rs.appendChild(rsTesto);
    b.appendChild(rs);
    this.call("riassunto", { id }).then((r) => {
      if (!rs.isConnected) return;
      rsTesto.textContent = (r && r.testo) || "Non disponibile.";
      const letti = ((r && r.allegati) || []).filter((a) => a.letto).map((a) => a.nome);
      const no = ((r && r.allegati) || []).filter((a) => !a.letto).map((a) => a.nome);
      if (letti.length) rs.appendChild(h("div", { class: "kv", text: "Allegati letti: " + letti.join(", ") }));
      if (no.length) rs.appendChild(h("div", { class: "kv", text: "Non letti: " + no.join(", ") }));
      if (r && r.ia === false) rs.appendChild(h("div", { class: "kv", text: "IA non disponibile: è solo l'inizio della mail." }));
    }).catch(() => { rsTesto.textContent = "Riassunto non disponibile."; });

    b.appendChild(h("section", { class: "card", "aria-label": "Email originale" },
      h("div", { class: "lbl", text: "Email originale" }),
      h("div", { class: "kv", text: "Da: " + (m.da || "") + (m.da_addr ? " <" + m.da_addr + ">" : "") }),
      h("div", { class: "kv", text: "Oggetto: " + (m.oggetto || "") }),
      m.ricevuto ? h("div", { class: "kv", text: "Ricevuta: " + dataBreve(m.ricevuto) }) : null,
      h("pre", { class: "body", text: m.corpo || "(corpo non disponibile)" })));

    const pronte = (p.bozze || []).filter((x) => x.stato === "pronta" || x.stato === "notificata");
    for (const bz of pronte) b.appendChild(this._cardBozza(bz, m, id, ricarica));

    const az = h("div", { class: "btns" });
    const ev = p.evento;
    const evStato = ev && typeof ev === "object" ? ev.stato : ev;
    if (c.scadenza && (evStato === undefined || evStato === null || evStato === 0 || evStato === 1)) {
      const aggiungi = h("button", { class: "btn" }, "Aggiungi al calendario");
      const ignora = h("button", { class: "btn plain" }, "Ignora la scadenza");
      aggiungi.addEventListener("click", () => this._azione(aggiungi, () => this.call("evento", { id, azione: "add" }), "Aggiunta al calendario.", ricarica));
      ignora.addEventListener("click", () => this._azione(ignora, () => this.call("evento", { id, azione: "ignore" }), "Ok, niente evento.", ricarica));
      az.appendChild(h("div", { class: "btn-row" }, aggiungi, ignora));
    }
    const sposta = h("button", { class: "btn" }, p.cartella_proposta ? "Sposta in " + p.cartella_proposta : "Proponi una cartella");
    sposta.addEventListener("click", async () => {
      let cartella = p.cartella_proposta;
      if (!cartella) {
        sposta.disabled = true;
        try {
          const r = await this.call("sposta_proponi", { id });
          cartella = r && (r.cartella || r.cartella_proposta);
        } catch (e) { sposta.disabled = false; this._toast(e.message); return; }
        sposta.disabled = false;
        if (!cartella) { this._toast("Non ho una cartella da proporre per questa pratica."); return; }
      }
      const si = await this._conferma({ titolo: "Spostare l'email?", pericolo: false, conferma: "Sposta",
        testo: "L'email e le risposte collegate vanno nella cartella «" + cartella + "» di Outlook. Si può recuperare da Outlook in qualsiasi momento.",
        dettagli: ["Pratica: " + (c.titolo || ""), "Cartella: " + cartella] });
      if (si) this._azione(sposta, () => this.call("sposta", { id, cartella, conferma: true }), "Email spostata.", ricarica);
    });
    const cestina = h("button", { class: "btn danger" }, "Sposta nel cestino");
    cestina.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Spostare nel cestino?", pericolo: true, conferma: "Sposta nel cestino",
        testo: "L'email va in «Posta eliminata» di Outlook. Non viene cancellata per sempre: la puoi recuperare da Outlook.",
        dettagli: ["Pratica: " + (c.titolo || ""), "Da: " + (m.da || "")] });
      if (si) this._azione(cestina, () => this.call("cestina", { id, conferma: true }), "Email nel cestino.", () => this._chiudiDettaglio());
    });
    az.appendChild(h("div", { class: "btn-row" }, sposta, cestina));
    if (c.stato !== "chiusa") {
      const chiudi = h("button", { class: "btn plain" }, "Chiudi la pratica");
      chiudi.addEventListener("click", () => this._azione(chiudi, () => this.call("chiudi", { id }), "Pratica chiusa.", () => this._chiudiDettaglio()));
      az.appendChild(chiudi);
    }
    b.appendChild(az);
  }

  _cardBozza(bz, m, id, ricarica) {
    const istr = h("textarea", { class: "field", rows: "2", placeholder: "Cosa vuoi cambiare? Es. più breve, dai del lei", "aria-label": "Istruzione per modificare la bozza" });
    const invia = h("button", { class: "btn primary" }, "Invia");
    const modifica = h("button", { class: "btn" }, "Modifica");
    const scarta = h("button", { class: "btn danger" }, "Scarta");
    invia.addEventListener("click", async () => {
      const si = await this._conferma({ titolo: "Inviare la risposta?", pericolo: false, conferma: "Invia",
        testo: "La risposta parte da Outlook a " + (m.da_addr || m.da || "il mittente") + ". Non si può annullare.", dettagli: [bz.testo || ""] });
      if (si) this._azione(invia, () => this.call("bozza", { id: bz.id, azione: "send" }), "Risposta inviata.", ricarica);
    });
    modifica.addEventListener("click", () => {
      const t = istr.value.trim();
      if (!t) { this._toast("Scrivimi cosa cambiare."); istr.focus(); return; }
      this._azione(modifica, () => this.call("bozza", { id: bz.id, azione: "edit", istruzione: t }), "Ho rifatto la bozza.", ricarica);
    });
    scarta.addEventListener("click", () => this._azione(scarta, () => this.call("bozza", { id: bz.id, azione: "discard" }), "Bozza scartata.", ricarica));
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
    box.appendChild(this._head(null, "Agenda", true));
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
    b.appendChild(h("div", { class: "note", text: "I calendari degli altri sono solo in lettura e servono a segnalare conflitti." }));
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
      b.appendChild(h("section", { class: "day" }, h("h3", { text: dataLunga(k) }), h("div", { class: "list" }, righe)));
    }
  }

  /* -- Chat ------------------------------------------------------------- */
  _apriChiedi() {
    const chiudi = () => { vivo = false; clear(this._overlay); };
    let vivo = true;
    const log = h("div", { class: "log", role: "log", "aria-live": "polite" });
    const bolle = h("div", { class: "bubbles" });
    log.appendChild(bolle);
    const campo = h("textarea", { class: "field", rows: "1", placeholder: "Scrivi all'assistente", "aria-label": "Messaggio per l'assistente" });
    const invia = h("button", { class: "btn primary", "aria-label": "Invia il messaggio" }, icon("invia", 20));
    invia.style.width = "52px";
    const disegna = () => {
      if (!vivo) return;
      clear(bolle);
      if (!this._chat.length) bolle.appendChild(this._msg("Chiedimi cosa hai in sospeso, cosa ti ha scritto qualcuno, di spostare un appuntamento o di ricordarti qualcosa. Per scrivere e inviare chiedo sempre conferma."));
      for (const m of this._chat) bolle.appendChild(h("div", { class: "b " + (m.da === "io" ? "me" : "ai"), text: m.testo, role: m.errore ? "alert" : null }));
      if (this._scrivendo) bolle.appendChild(h("div", { class: "b ai", role: "status", text: "Sta scrivendo\u2026" }));
      log.scrollTop = log.scrollHeight;
    };
    const manda = async (testo) => {
      const t = (testo || campo.value).trim();
      if (!t || this._scrivendo) return;
      campo.value = "";
      this._chat.push({ da: "io", testo: t });
      this._scrivendo = true;
      invia.disabled = true;
      disegna();
      try {
        const r = await this.call("chat", { text: t });
        this._chat.push({ da: "ai", testo: (r && r.testo) || "Non ho una risposta per questo." });
      } catch (e) {
        this._chat.push({ da: "ai", errore: true, testo: "Non riesco a rispondere adesso. Riprova tra un attimo." });
      }
      this._scrivendo = false;
      invia.disabled = false;
      disegna();
    };
    invia.addEventListener("click", () => manda());
    campo.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); manda(); } });
    const sugg = h("div", { class: "sugg" }, ["Cosa ho in sospeso", "Spese del mese", "Bollette da pagare", "Cosa c'\u00E8 domani"].map((t) =>
      h("button", { class: "pill", onclick: () => manda(t) }, t)));
    const foglio = h("div", { class: "sheet chatsheet", role: "dialog", "aria-modal": "true", "aria-label": "Chiedi all'assistente" },
      h("div", { class: "grab", "aria-hidden": "true" }),
      h("div", { class: "ch-h" }, h("h2", { text: "Chiedi" }), h("button", { class: "icon-btn", "aria-label": "Chiudi", onclick: chiudi }, icon("chiudi", 20))),
      h("div", { class: "chat" }, log, sugg, h("div", { class: "composer" }, campo, invia)));
    clear(this._overlay);
    this._overlay.appendChild(h("div", { class: "modal", onclick: (ev) => { if (ev.target === ev.currentTarget) chiudi(); } }, foglio));
    disegna();
  }

  /* -- Impostazioni ----------------------------------------------------- */
  _impVai(sez) { this._impSez = sez; this._go(this._tab); }

  _viewImpostazioni() {
    const box = h("div", { class: "page" });
    this._content.appendChild(box);
    const sez = this._impSez || null;
    const titoli = { posta: "Posta", notifiche: "Notifiche", privacy: "Privacy e IA", soldi: "Soldi", impara: "Cosa ho imparato", copie: "Copie e MEGA", collegamenti: "Collegamenti" };
    if (sez) box.appendChild(h("button", { class: "back", "aria-label": "Torna alle impostazioni", onclick: () => this._impVai(null) }, icon("indietro", 22), "Impostazioni"));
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
      h("span", { class: "imp-ico", style: "background:" + colore }, icon(ico, 18)),
      h("span", { class: "nm", text: nome }), v, h("span", { class: "chev", "aria-hidden": "true", text: "\u203A" }));
    r._v = v;
    return r;
  }

  /* Gruppo di interruttori; la descrizione sta sotto, piccola, come nelle Impostazioni di iPhone. */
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
          await this.call("settings_set", { key: chiave, value: nuovo });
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
    sec.appendChild(h("div", { class: "note", text: "Una regola cambia priorità, categoria o scadenza e ti propone la cartella. Non invia e non cancella mai niente. Sposta da sola solo se accendi Automatica." }));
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
        (d.ultima ? "Ultima: " + dataBreve(d.ultima) + ". " : "") + "Ogni notte alle 3:30. Tengo 7 giornaliere, 4 settimanali, 6 mensili."));
      const u = d.ultimo_invio;
      corpo.appendChild(riga(!d.rclone ? "MEGA: rclone non installato" : (!d.mega_configurato ? "MEGA: da configurare in rclone" : "MEGA collegato"),
        u ? (u.ok ? "Ultimo invio: " : "Ultimo invio non riuscito: ") + dataBreve(u.quando) + (u.testo ? " \u00B7 " + u.testo : "") : (d.mega_configurato ? "Nessun invio ancora." : "Quando lo configuri, mando copie e archivio bollette.")));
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
        riga(h("div", { class: "m" }, h("div", { class: "tt", text: "Sto leggendo la posta…" }), h("div", { class: "ss", text: (st.letti || 0) + " email lette finora, in tutte le cartelle e nella posta inviata. Puoi uscire da qui." })));
        return;
      }
      if (stato === "errore") riga(h("div", { class: "m" }, h("div", { class: "tt", text: "Non sono riuscito a leggere tutto." }), h("div", { class: "ss", text: "Riprova tra poco." })));
      if (stato === "finito") {
        const c = st.candidati || [];
        riga(h("div", { class: "m" }, h("div", { class: "tt", text: c.length ? "Forse hai in sospeso " + (st.totale || c.length) + " email" : "Non vedo niente in sospeso" }),
          h("div", { class: "ss", text: (st.letti || 0) + " email lette in " + (st.cartelle || 0) + " cartelle, più " + (st.inviate || 0) + " inviate. Non ho creato né inviato niente." })));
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
          h("div", { class: "ss", text: "Leggo tutte le cartelle, sottocartelle comprese, e la posta inviata, solo in locale. Segnalo anche le mail in cui aspetti una risposta. Non risponde, non sposta e non crea niente senza di te." })));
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

  /* -- Registro delle azioni (sola lettura) ------------------------------ */
  _viewRegistro() {
    const box = h("div", { class: "page" });
    this._content.appendChild(box);
    box.appendChild(h("button", { class: "back", "aria-label": "Torna alle impostazioni", onclick: () => { this._showRegistro = false; this._go(this._tab); } }, icon("indietro", 22), "Impostazioni"));
    box.appendChild(h("header", { class: "head" }, h("div", { class: "t" }, h("h1", { text: "Registro" }))));
    box.appendChild(h("div", { class: "note", text: "Le ultime azioni fatte dall'assistente. Niente testi di mail: solo titoli, importi e numeri." }));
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
    const okServ = (x) => /^(ok|collegato|attivo|connesso)$/i.test(String(x.stato));
    if (!sez) {
      const daControllare = elenco.filter((x) => !okServ(x)).length;
      const g = (...righe) => b.appendChild(h("div", { class: "list" }, righe));
      g(this._impRiga("collega", "#007AFF", "Collegamenti", !elenco.length ? "" : (daControllare ? daControllare + " da controllare" : "Tutto ok"), () => this._impVai("collegamenti")));
      g(this._impRiga("posta", "#34C759", "Posta", "", () => this._impVai("posta")),
        this._impRiga("notifiche", "#FF3B30", "Notifiche", "", () => this._impVai("notifiche")),
        this._impRiga("privacy", "#5856D6", "Privacy e IA", "", () => this._impVai("privacy")),
        this._impRiga("wallet", "#FF9500", "Soldi", String(s.soglia_risparmio === undefined ? 30 : s.soglia_risparmio).replace(".", ",") + " \u20AC", () => this._impVai("soldi")));
      const rc = this._impRiga("nuvola", "#8E8E93", "Copie e MEGA", "", () => this._impVai("copie"));
      g(this._impRiga("impara", "#AF52DE", "Cosa ho imparato", "", () => this._impVai("impara")), rc,
        this._impRiga("lista", "#8E8E93", "Registro delle azioni", "", () => { this._showRegistro = true; this._go(this._tab); }));
      let ver = "";
      try { ver = new URL(import.meta.url).searchParams.get("v") || ""; } catch (e) { ver = ""; }
      b.appendChild(h("div", { class: "imp-foot", style: "text-align:center", text: "Versione del pannello " + (ver || "sconosciuta") }));
      const gen = this._gen;
      this.call("mega_stato").then((d) => { if (gen === this._gen && d) rc._v.textContent = d.n ? d.n + (d.n === 1 ? " copia" : " copie") : "Nessuna"; }, () => {});
      return;
    }
    if (sez === "posta") {
      const att = h("div", { class: "imp-foot", role: "note", text: "Attenzione: ora sposto da sola le email delle pratiche chiuse. Ti lascio un riepilogo nel briefing e puoi sempre recuperarle da Outlook." });
      att.hidden = !s.auto_move;
      this._gruppoInterruttori(b, s, [["auto_move", "Sposta da sola le pratiche chiuse"], ["bozze", "Proponi bozze di risposta"]],
        "Se lo spostamento automatico \u00E8 spento ti chiedo conferma per ogni mail. Le bozze partono solo dopo il tuo tocco su Invia.", att);
      b.appendChild(att);
      const giorni = h("input", { class: "search", type: "number", min: "1", max: "30", step: "1", inputmode: "numeric",
        "aria-label": "Giorni prima del sollecito", style: "width:72px;text-align:center;min-height:44px", value: String(s.giorni_sollecito || 4) });
      giorni.value = String(s.giorni_sollecito || 4);
      giorni.addEventListener("change", async () => {
        const n = Math.round(Number(giorni.value));
        if (!(n >= 1 && n <= 30)) { this._toast("Scegli un numero di giorni da 1 a 30."); giorni.value = String(s.giorni_sollecito || 4); return; }
        try { const r = await this.call("settings_set", { key: "giorni_sollecito", value: n }); s.giorni_sollecito = (r && r.giorni_sollecito) || n; this._toast("Ok, ti avviso dopo " + n + " giorni."); }
        catch (e) { this._toast(e.message); giorni.value = String(s.giorni_sollecito || 4); }
      });
      b.appendChild(h("section", { class: "sec" },
        h("div", { class: "list" }, h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Sollecito dopo (giorni)" })), giorni)),
        h("div", { class: "imp-foot", text: "Se nessuno risponde a una mail che hai inviato, ti preparo una bozza di sollecito da approvare." })));
      this._sezioneRegole(b);
      this._sezioneStorico(b);
      return;
    }
    if (sez === "notifiche") {
      this._gruppoInterruttori(b, s, [["briefing", "Briefing del mattino"], ["promemoria", "Promemoria sulle pratiche aperte"]],
        "Briefing: 7:30 da luned\u00EC a gioved\u00EC, 8:30 il venerd\u00EC, 9:00 nel fine settimana. I promemoria hanno intervalli crescenti e non arrivano mai dalle 22 alle 7:30.");
      return;
    }
    if (sez === "privacy") {
      this._gruppoInterruttori(b, s, [["usa_ia", "Usa l'IA per le bozze"], ["impara_inviata", "Impara dalla posta inviata"]],
        "Con l'IA il testo esce ripulito da nomi, numeri e indirizzi. L'apprendimento dalla posta inviata resta in locale sul Raspberry, senza IA esterna.");
      return;
    }
    if (sez === "soldi") {
      const soglia = h("input", { class: "search", type: "text", inputmode: "decimal", "aria-label": "Soglia di risparmio in euro l'anno",
        style: "width:96px;text-align:right;min-height:44px", value: String(s.soglia_risparmio === undefined ? 30 : s.soglia_risparmio).replace(".", ",") });
      soglia.addEventListener("change", () => {
        const n = parseFloat(String(soglia.value).replace(",", "."));
        if (!(n >= 0)) { this._toast("Scrivi un importo in euro."); soglia.value = String(s.soglia_risparmio === undefined ? 30 : s.soglia_risparmio).replace(".", ","); return; }
        this.call("settings_set", { key: "soglia_risparmio", value: n }).then(() => { s.soglia_risparmio = n; this._toast("Soglia salvata."); }, (e) => this._toast(e.message));
      });
      b.appendChild(h("section", { class: "sec" },
        h("div", { class: "list" }, h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: "Soglia di risparmio (\u20AC l'anno)" })), soglia)),
        h("div", { class: "imp-foot", text: "Ti avviso di un'offerta salvata solo se fa risparmiare pi\u00F9 di questa cifra." })));
      return;
    }
    if (sez === "impara") {
      this._sezioneStile(b);
      this._sezioneMemorie(b);
      return;
    }
    if (sez === "copie") {
      this._sezioneCopie(b);
      return;
    }
    if (sez === "collegamenti") {
      const coll = h("div", { class: "list" });
      if (!elenco.length) coll.appendChild(this._msg("Stato dei collegamenti non disponibile."));
      for (const x of elenco) {
        coll.appendChild(h("div", { class: "sw-row" }, h("div", { class: "m" }, h("div", { class: "tt", text: x.nome })),
          h("span", { class: "badge " + (okServ(x) ? "ok" : "warn"), text: String(x.stato) })));
      }
      b.appendChild(h("section", { class: "sec" }, coll,
        h("div", { class: "imp-foot", text: "Password e chiavi non si inseriscono qui. Restano nel file dei segreti di Home Assistant, che modifichi solo tu." })));
    }
  }
}

if (!customElements.get("assistente-panel")) customElements.define("assistente-panel", AssistentePanel);
