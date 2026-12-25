/* Lio - grafica "morbida" (scuro caldo, bordi molto arrotondati, spazi ariosi). Solo linguaggio di design generico: nessun marchio, logo o testo di altre app.
   Contiene: rifiniture della chat (avatar al centro con riga di stato, menu a sinistra, telefono e impostazioni a destra, campo a pillola con "+", microfono e invio),
   il Menu delle sezioni (riordinabili) e l'hub Integrazioni.
   Modulo facoltativo: ogni pezzo e' in try/catch, se qualcosa manca il pannello funziona lo stesso. Nessun segreto passa da qui: si leggono solo nomi e stati. */

const SFX = (() => { try { return new URL(import.meta.url).search || ""; } catch (e) { return ""; } })();
const prova = (f) => { try { return f(); } catch (e) { return undefined; } };
const NS = "http://www.w3.org/2000/svg";

/* ---- stile ------------------------------------------------------------ */
export const CSS = `
/* chat: intestazione */
.sheet.chatsheet.muse{border-radius:var(--r-sheet,28px) var(--r-sheet,28px) 0 0;background:var(--bg)}
.sheet.chatsheet.muse .grab{background:var(--tabsep)}
.sheet.chatsheet.muse .ch-h{display:grid;grid-template-columns:52px minmax(0,1fr) 52px;grid-template-areas:"gear av menu" ". tit ." ". stato ." "tools tools fine";
  align-items:center;row-gap:2px;padding:4px 12px 10px;border-bottom:none}
.sheet.chatsheet.muse .ch-h>.mu-destra{grid-area:menu;justify-self:end;display:flex;gap:2px;background:var(--card);border-radius:var(--r-pill,22px);align-self:start}
.sheet.chatsheet.muse .ch-h>.mu-destra .icon-btn{background:transparent}
.sheet.chatsheet.muse .ch-h>.mu-menu{grid-area:gear;justify-self:start}
.sheet.chatsheet.muse .ch-h>.mu-av{grid-area:av;justify-self:center;width:68px;height:68px;border-radius:50%;object-fit:cover;background:var(--card);
  box-shadow:0 0 0 3px var(--bg),0 0 0 5px var(--accent)}
.sheet.chatsheet.muse .ch-h>h2{grid-area:tit;text-align:center;font-size:calc(17px * var(--ts,1));font-weight:700;margin-top:6px}
.sheet.chatsheet.muse .ch-h>.mu-stato{grid-area:stato;text-align:center;font-size:calc(13px * var(--ts,1));color:var(--sub);min-height:18px;display:flex;align-items:center;justify-content:center;gap:6px}
.sheet.chatsheet.muse .ch-h>.mu-stato[hidden]{display:none}
.sheet.chatsheet.muse .ch-h>.mu-stato i{width:8px;height:8px;border-radius:50%;background:var(--accent);animation:muP 1.4s ease-in-out infinite}
@keyframes muP{50%{opacity:.25}}
@media (prefers-reduced-motion: reduce){.sheet.chatsheet.muse .ch-h>.mu-stato i{animation:none}}
.sheet.chatsheet.muse .ch-h>div:not(.mu-stato){grid-area:tools;justify-self:start;display:flex;gap:6px}
.sheet.chatsheet.muse .ch-h>.link{grid-area:fine;justify-self:end;min-width:44px;min-height:44px}
.sheet.chatsheet.muse .ch-h .icon-btn{width:44px;height:44px;background:var(--card);color:var(--sub);border-radius:var(--r-pill,22px)}
.sheet.chatsheet.muse .ch-h .icon-btn.mu-gear,.sheet.chatsheet.muse .ch-h .icon-btn.mu-tel,.sheet.chatsheet.muse .ch-h .icon-btn.mu-menu{color:var(--text)}
/* chat: messaggi e campo a pillola */
.sheet.chatsheet.muse .bubbles{gap:6px;padding:var(--sp-3,12px) var(--sp-4,16px)}
.sheet.chatsheet.muse .b{border-radius:var(--r-bolla,22px);padding:11px 16px;font-size:calc(16px * var(--ts,1));line-height:22px}
.sheet.chatsheet.muse .b.ai{background:var(--card)}
.sheet.chatsheet.muse .b.last::before,.sheet.chatsheet.muse .b.last::after{display:none}
.sheet.chatsheet.muse .sugg{background:transparent;padding:var(--sp-2,8px) var(--sp-4,16px)}
.sheet.chatsheet.muse .sugg .pill{background:var(--card);border-radius:var(--r-pill,999px);min-height:40px;padding:0 16px}
.sheet.chatsheet.muse .composer{background:transparent;padding:var(--sp-2,8px) var(--sp-3,12px) calc(var(--sp-3,12px) + env(safe-area-inset-bottom,0px))}
.sheet.chatsheet.muse .pillfield{background:var(--card);border:1px solid var(--sep);border-radius:var(--r-pill,999px);padding:4px 6px 4px 6px;gap:2px;align-items:center;min-height:56px}
.sheet.chatsheet.muse .pillfield .field{padding:8px 4px;min-height:40px}
.sheet.chatsheet.muse .pillfield .icon-btn{box-shadow:none;border:none;width:44px;height:44px;min-width:44px;min-height:44px;background:transparent;color:var(--sub);border-radius:50%;font-size:26px;line-height:1;flex:none}
.sheet.chatsheet.muse .pillfield .icon-btn[aria-pressed="true"]{background:var(--danger-fg);color:#fff}
.sheet.chatsheet.muse .pillfield .send{width:44px;height:44px;min-height:44px;border-radius:50%;background:var(--accent);color:var(--on-accent,#fff)}
.sheet.chatsheet.muse .pillfield .send[disabled]{background:var(--chip);color:var(--sub)}
.sheet.chatsheet.muse .ch-pill{border-radius:var(--r-pill,999px)}
/* spaziature piu' ariose */
.page{gap:var(--sp-4,16px)}

/* chat a tutto schermo (prima schermata): non e' piu' un foglio, sta al posto della pagina */
.scroll>.sheet.chatsheet.chatpage{flex:1 1 auto;min-height:0;height:auto;max-height:none;width:100%;max-width:720px;margin:0 auto;padding:0;border-radius:0;box-shadow:none;background:var(--bg);overflow:hidden;display:flex;flex-direction:column}
.sheet.chatsheet.chatpage.muse .ch-h{padding-top:calc(var(--sp-2,8px) + 2px);grid-template-columns:96px minmax(0,1fr) 96px;grid-template-areas:"gear av menu" "tools tit fine" ". stato ."}
.sheet.chatsheet.chatpage.muse .ch-h>h2{margin-top:0}
.sheet.chatsheet.chatpage.muse .chat{background:transparent}
.sheet.chatsheet.chatpage.muse .composer{padding-bottom:var(--sp-2,8px)}
.sheet.chatsheet.chatpage.muse .ct-ragiona{border-top:none;background:transparent;min-height:40px;padding:0 var(--sp-5,20px);font-size:calc(13px * var(--ts,1));color:var(--sub)}
.sheet.chatsheet.chatpage.muse .ct-ragiona .ss{display:none}
:host([data-kb]) .tabbar,:host([data-kb]) .sheet.chatsheet.chatpage .ct-ragiona{display:none}
:host([data-kb]) .sheet.chatsheet.chatpage .ch-hub,:host([data-kb]) .sheet.chatsheet.chatpage .ch-stato{display:none}
:host([data-kb]) .sheet.chatsheet.chatpage.muse .ch-h{grid-template-areas:"gear av menu" "tools stato fine";row-gap:0}
:host([data-kb]) .sheet.chatsheet.chatpage.muse .ch-h>h2{display:none}
:host([data-kb]) .sheet.chatsheet.chatpage.muse .ch-h>.mu-av{width:44px;height:44px}
/* schede Idee / Obiettivi nella chat */
.ch-hub{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:var(--sp-2,8px);margin:var(--sp-1,4px) 0}
.ch-sc{display:flex;flex-direction:column;align-items:flex-start;justify-content:flex-start;gap:6px;text-align:left;min-height:96px;min-width:0;padding:14px 16px;border:none;border-radius:var(--r-card,24px);background:var(--card);color:var(--text);font:inherit}
.ch-sct{display:flex;align-items:center;gap:6px;font-size:calc(12px * var(--ts,1));font-weight:650;letter-spacing:.06em;text-transform:uppercase;color:var(--sub)}
.ch-scr{font-size:calc(15px * var(--ts,1));line-height:20px;font-weight:600;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.ch-scr.vuoto{font-weight:500;color:var(--sub)}
.ch-sc{min-height:0}
.ch-hub{align-items:start}
/* prima schermata alleggerita: le tre icone (chat, voce, telefono) stanno nel Menu, "Ragiona su piu' aree" nel "+", una sola riga di suggerimenti */
.sheet.chatsheet.chatpage.muse .ch-h{grid-template-areas:"gear av menu" ". tit ." ". stato .";row-gap:0}
.sheet.chatsheet.chatpage.muse .ch-h>h2{margin-top:10px}
.sheet.chatsheet.chatpage.muse .ch-h>div:not(.mu-stato){display:none!important}
.sheet.chatsheet.chatpage .ragiona-slot{display:none}
.sheet.chatsheet.chatpage.muse .sugg{overflow-x:auto;overflow-y:hidden;-webkit-overflow-scrolling:touch;touch-action:pan-x;scrollbar-width:none;gap:var(--sp-2,8px);padding-top:var(--sp-1,4px);padding-bottom:var(--sp-1,4px)}
.sheet.chatsheet.chatpage.muse .sugg::-webkit-scrollbar{display:none}
.sheet.chatsheet.chatpage.muse .sugg .pill{min-width:0;flex:0 0 auto;white-space:nowrap}
/* Idee / Obiettivi: una riga, due pillole affiancate con un solo rigo di testo */
.ch-hub .ch-sc{position:relative;flex-direction:row;align-items:center;gap:8px;min-height:44px;padding:10px 14px;border-radius:var(--r-pill,999px)}
.ch-hub .ch-sct{flex:none;color:var(--accent)}
.ch-hub .ch-sct span{display:none}
.ch-hub .ch-scr{font-size:calc(14px * var(--ts,1));line-height:20px;font-weight:600;-webkit-line-clamp:1;white-space:nowrap;text-overflow:ellipsis;display:block;min-width:0;flex:1}
.ch-hub .ch-bar{position:absolute;left:36px;right:14px;bottom:5px;height:3px;margin:0}
.ch-stato-altro{align-self:flex-start;min-height:44px;padding:0 var(--sp-4,16px);border:none;border-radius:var(--r-pill,999px);background:var(--chip);color:var(--chip-fg,var(--text));font:inherit;font-size:calc(14px * var(--ts,1));font-weight:600}
/* stato nella chat (ex Oggi): avvisi, Adesso, proposte; compatte, nascoste se vuote */
.ch-stato{display:flex;flex-direction:column;gap:var(--sp-2,8px);margin:var(--sp-2,8px) 0 0}
.ch-stato:empty{display:none}
.ch-stato .adesso{padding:var(--sp-3,12px) var(--sp-4,16px);gap:4px}
.ch-stato .adesso .sintesi{margin:0;font-size:calc(16px * var(--ts,1));line-height:22px}
.ch-stato .adesso .btn-row{gap:var(--sp-2,8px);flex-wrap:wrap}
.ch-stato .adesso .btn{min-height:44px;padding:0 var(--sp-4,16px)}
.ch-stato .adesso .eb{line-height:16px}
.ch-stato .avviso{padding:var(--sp-2,8px) var(--sp-3,12px)}
.ch-stato .list .row{min-height:56px}
.ch-stato .avviso .btn{min-height:44px}
.ch-stato .sec,.ch-stato .list{margin:0}
.sheet.chatsheet.chatpage.muse .chat .log{padding-bottom:var(--sp-3,12px);-webkit-mask-image:linear-gradient(to bottom,#000 calc(100% - 20px),transparent);mask-image:linear-gradient(to bottom,#000 calc(100% - 20px),transparent)}
.tabbar .tab-badge{top:0;left:calc(50% + 12px)}
.ch-bar{align-self:stretch;height:6px;border-radius:3px;background:var(--chip);overflow:hidden;margin-top:auto}
.ch-bar i{display:block;height:100%;background:var(--accent);border-radius:3px}
/* barra in basso: 5 voci */
.tabbar .tab svg{display:block}
.mu-nm{display:flex;flex-direction:column;gap:2px;min-width:0;flex:1;overflow-wrap:normal;word-break:normal}
.mu-inbarra{font-size:calc(12px * var(--ts,1));font-weight:600;color:var(--accent);line-height:14px}
/* menu sezioni */
.mu-lista{display:flex;flex-direction:column;gap:var(--sp-2,8px)}
.mu-voce{display:flex;align-items:center;gap:var(--sp-1,4px);background:var(--bg);border-radius:var(--r-ctl,16px);padding:0 var(--sp-2,8px) 0 0;min-height:56px}
.mu-voce>.mu-apri{flex:1;min-width:0;display:flex;align-items:center;gap:var(--sp-3,12px);min-height:56px;padding:0 var(--sp-3,12px);background:none;border:none;color:var(--text);text-align:left;font-size:calc(16px * var(--ts,1));font-weight:600;overflow-wrap:normal;word-break:normal;border-radius:var(--r-ctl,16px)}
.mu-voce .mu-ic{flex:none;width:36px;height:36px;border-radius:50%;background:var(--tint-bg);color:var(--tint-fg);display:flex;align-items:center;justify-content:center}
.mu-voce .mu-ic svg{display:block}
.mu-voce>.mu-sg{flex:none;width:44px;height:44px;border:none;border-radius:50%;background:var(--card);color:var(--text);font-size:20px;line-height:1;display:flex;align-items:center;justify-content:center}
.mu-voce>.mu-sg[disabled]{opacity:.3}
.mu-voce.nascosta{opacity:.55}
.mu-voce .sw{margin:0 var(--sp-1,4px);flex:none}
.mu-voce .sw::before{content:"";position:absolute;inset:-8px -4px}
.mu-voce[data-mov="1"]{box-shadow:0 0 0 2px var(--accent)}
.mu-tit{margin:var(--sp-3,12px) 4px 0;font-size:calc(12px * var(--ts,1));font-weight:650;letter-spacing:.08em;text-transform:uppercase;color:var(--sub)}
.mu-nota{margin:0;padding:0 4px;font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub)}
.mu-azioni{display:flex;gap:var(--sp-2,8px);flex-wrap:wrap}
/* hub integrazioni */
.mu-hub{display:flex;flex-direction:column;gap:var(--sp-4,16px)}
.mu-cerca{width:100%;min-height:48px;border:1px solid var(--sep);border-radius:var(--r-pill,999px);background:var(--card);color:var(--text);padding:0 var(--sp-5,20px);font-size:max(16px,1em)}
.mu-filtri{display:flex;flex-wrap:wrap;gap:var(--sp-2,8px)}
.mu-filtri button{flex:none;min-height:44px;padding:0 var(--sp-4,16px);border:none;border-radius:var(--r-pill,999px);background:var(--chip);color:var(--chip-fg);font-weight:600;font-size:calc(14px * var(--ts,1))}
.mu-filtri button[aria-pressed="true"]{background:var(--accent);color:var(--on-accent,#fff)}
.mu-cat{display:flex;flex-direction:column;gap:var(--sp-2,8px)}
.mu-griglia{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:var(--sp-3,12px)}
.mu-tessera{display:flex;flex-direction:column;align-items:flex-start;gap:var(--sp-2,8px);text-align:left;min-height:116px;padding:var(--sp-4,16px);border:none;border-radius:var(--r-card,24px);background:var(--card);color:var(--text)}
.mu-tessera .mu-ic{width:44px;height:44px;border-radius:var(--r-ctl,16px);background:var(--tint-bg);color:var(--tint-fg);display:flex;align-items:center;justify-content:center}
.mu-tessera .mu-n{font-size:calc(16px * var(--ts,1));font-weight:650;line-height:20px;overflow-wrap:anywhere}
.mu-tessera .mu-i{font-size:calc(12.5px * var(--ts,1));color:var(--sub);line-height:16px}
.mu-stato-b{display:inline-block;font-size:calc(12px * var(--ts,1));font-weight:650;border-radius:var(--r-pill,999px);padding:4px 10px;background:var(--chip);color:var(--chip-fg)}
.mu-stato-b.collegato{background:var(--ok-bg);color:var(--ok-fg)}
.mu-stato-b.ricollegare{background:var(--warn-bg);color:var(--warn-fg)}
.mu-stato-b.configurare{background:var(--chip);color:var(--sub)}
.mu-vuoto{padding:var(--sp-5,24px) var(--sp-4,16px);text-align:center;color:var(--sub);background:var(--card);border-radius:var(--r-card,24px)}
.mu-agg{align-self:flex-start;min-height:44px;border:none;background:none;color:var(--accent);font-weight:600;padding:0 4px}

/* ---- Chat home, versione 2 (come il mockup): avatar grande, banner sottile, una sola card, chip uguali ---- */
.sheet.chatsheet.muse .ch-h>.mu-av{width:96px;height:96px;border-radius:50%;box-shadow:none;background:none;object-fit:initial}
.sheet.chatsheet.chatpage.muse .ch-h{grid-template-columns:92px minmax(0,1fr) 92px;grid-template-areas:"gear av menu" ". tit ." ". stato .";align-items:start;padding:var(--sp-2,8px) var(--sp-4,16px) var(--sp-2,8px)}
.sheet.chatsheet.chatpage.muse .ch-h>.mu-menu{align-self:start}
.sheet.chatsheet.chatpage.muse .composer button[aria-label^="Chiamata a voce continua"]{display:none}
.sheet.chatsheet.chatpage.muse .ch-h>h2{margin-top:6px;font-size:calc(20px * var(--ts,1));font-weight:600}
.sheet.chatsheet.chatpage.muse .ch-h>.mu-stato{font-size:calc(14px * var(--ts,1));margin-top:2px}
.sheet.chatsheet.chatpage.muse .ch-h>.mu-stato.pronto i{animation:none}
:host([data-kb]) .sheet.chatsheet.chatpage.muse .ch-h>.mu-av{width:44px;height:44px}
.ch-stato{display:contents}
.ch-stato>.avviso{order:-1}
.sheet.chatsheet.chatpage .bubbles{display:flex;flex-direction:column}
.sheet.chatsheet.chatpage .bubbles>.ch-stato-altro{align-self:center}
.ch-stato .avviso,.ch-stato>.avviso{display:flex;align-items:center;gap:var(--sp-3,12px);min-height:44px;padding:0 6px 0 var(--sp-4,16px);border-radius:var(--r-pill,999px);background:var(--avviso-bg,rgba(233,150,100,.14));color:var(--avviso-fg,#F0C4A8)}
.ch-stato .avviso::before{content:"";flex:none;width:18px;height:18px;margin-right:-2px;background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23E9A982' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M12 3 2 20h20L12 3z'/%3E%3Cpath d='M12 10v5M12 18h.01'/%3E%3C/svg%3E") center/contain no-repeat}
.ch-stato .avviso .m{display:flex;align-items:center}
.ch-stato .avviso .m b{display:inline;font-weight:500;font-size:calc(14px * var(--ts,1))}
.ch-stato .avviso .m span{display:none}
.ch-stato .avviso .btn{min-height:32px!important;height:32px!important;padding:0 14px;margin:0;align-self:center;border-radius:16px;font-size:calc(14px * var(--ts,1));font-weight:600;background:rgba(255,255,255,.08);color:inherit}
.ch-stato .adesso{padding:18px 18px 16px;border-radius:var(--r-card,24px);gap:0}
.ch-stato .adesso .eb{font-size:calc(12px * var(--ts,1));letter-spacing:.1em;color:var(--accent)}
.ch-stato .adesso .sintesi{margin:8px 0 0;font-size:calc(19px * var(--ts,1));line-height:25px;font-weight:600}
.ch-stato .adesso .sub{margin:4px 0 0}
.ch-stato .adesso .btn-row{margin-top:16px;gap:10px;flex-wrap:nowrap;padding:0}
.ch-stato .adesso .btn-row .btn{min-height:48px;border-radius:24px;font-size:calc(16px * var(--ts,1));font-weight:600}
.ch-stato .adesso .btn-row .btn.primary{flex:1}
.abar .emo{font-size:22px;line-height:22px;height:22px;display:block}
.ch-stato .adesso .btn-row .btn:not(.primary){flex:0 0 48px;padding:0;font-size:20px;display:inline-flex;align-items:center;justify-content:center}
.ch-stato .adesso .btn-row .btn.danger{flex:0 0 48px;padding:0;display:inline-flex;align-items:center;justify-content:center;color:var(--danger,#E5776B)}
.ch-stato .adesso .btn-row .btn{padding-left:14px;padding-right:14px}
.ch-stato .adesso .btn-row .btn.plain{padding:0 22px;font-weight:500}
.ch-stato-altro{min-height:36px;padding:0 14px;background:transparent;color:var(--sub);font-weight:500}
.sheet.chatsheet.chatpage.muse .sugg{padding:var(--sp-1,4px) var(--sp-4,16px)}
.sheet.chatsheet.chatpage.muse .sugg .pill{flex:none;min-height:40px;padding:0 16px;border:none;border-radius:var(--r-pill,999px);background:var(--card);color:var(--text);font-size:calc(14px * var(--ts,1));font-weight:500;white-space:nowrap}
.sheet.chatsheet.muse .pillfield{border:none}
.sheet.chatsheet.muse .mu-saluto{max-width:310px;border-radius:20px 20px 20px 6px}
`;

/* ---- icone nostre (tracciati semplici, 24x24) ------------------------- */
export const ICONE = {
  posta: ["M3 6h18v12H3z", "M3 7l9 6 9-6"],
  calendario: ["M5 4h14a2 2 0 012 2v14a2 2 0 01-2 2H5a2 2 0 01-2-2V6a2 2 0 012-2z", "M16 2v4M8 2v4M3 10h18"],
  nuvola: ["M18 10a6 6 0 00-11.7-1.5A4.5 4.5 0 007 18h11a4 4 0 000-8z"],
  disco: ["M4 7h16v10H4z", "M4 12h16", "M8 15h.01"],
  casa: ["M3 11l9-8 9 8", "M5 10v10h14V10", "M10 20v-6h4v6"],
  strumenti: ["M14.7 6.3a4 4 0 005 5L12 19a2.1 2.1 0 01-3-3z", "M9 5l2 2M5 9l2 2"],
  globo: ["M12 3a9 9 0 100 18 9 9 0 000-18z", "M3 12h18", "M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"],
  portafoglio: ["M3 7a2 2 0 012-2h13a1 1 0 011 1v2", "M3 7v11a2 2 0 002 2h14a1 1 0 001-1v-3", "M21 10h-5a2 2 0 000 4h5z"],
  scatola: ["M21 8l-9-5-9 5v8l9 5 9-5z", "M3 8l9 5 9-5", "M12 13v8"],
  chat: ["M21 12a8 8 0 01-11.6 7.1L4 20l1-4.6A8 8 0 1121 12z"],
  feed: ["M4 5h16M4 10h16M4 15h10M4 20h6"],
  idee: ["M12 2a7 7 0 00-4 12.7V17h8v-2.3A7 7 0 0012 2z", "M9 21h6"],
  obiettivi: ["M12 3a9 9 0 100 18 9 9 0 000-18z", "M12 8a4 4 0 100 8 4 4 0 000-8z", "M12 12h.01"],
  libreria: ["M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z"],
  integrazioni: ["M10 13a5 5 0 007 0l3-3a5 5 0 00-7-7l-1 1", "M14 11a5 5 0 00-7 0l-3 3a5 5 0 007 7l1-1"],
  telefono: ["M22 16.9v3a2 2 0 01-2.2 2 19.8 19.8 0 01-8.6-3.1 19.5 19.5 0 01-6-6A19.8 19.8 0 012.1 4.2 2 2 0 014.1 2h3a2 2 0 012 1.7c.1 1 .4 1.9.7 2.8a2 2 0 01-.5 2.1L8.1 9.9a16 16 0 006 6l1.3-1.3a2 2 0 012.1-.4c.9.3 1.8.6 2.8.7a2 2 0 011.7 2z"],
  ingranaggio: ["M12 9a3 3 0 100 6 3 3 0 000-6z", "M19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z"],
  menu: ["M4 7h16", "M4 12h16", "M4 17h16"],
  oggi: ["M12 8a4 4 0 100 8 4 4 0 000-8z", "M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"],
};
export function svg(nome, dim) {
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("aria-hidden", "true");
  s.setAttribute("width", String(dim || 22)); s.setAttribute("height", String(dim || 22));
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("fill", "none"); s.setAttribute("stroke", "currentColor");
  s.setAttribute("stroke-width", "1.8"); s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round");
  for (const d of ICONE[nome] || []) { const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); s.appendChild(p); }
  return s;
}

/* ---- sezioni del menu: ordine e visibilita' (localStorage, sempre con try/catch) ---- */
/* barra:true = voce che puo' stare nella barra in basso (max 5, nell'ordine scelto qui). Le altre si aprono dal Menu. */
export const SEZIONI = [
  { id: "chat", nome: "Chat", ico: "chat", barra: true },
  { id: "feed", nome: "Feed", ico: "feed", barra: true },
  { id: "wallet", nome: "Soldi", ico: "portafoglio", barra: true },
  { id: "obiettivi", nome: "Obiettivi", ico: "obiettivi" },   // fuori dalla barra: si apre dal pannello laterale
  { id: "libreria", nome: "Libreria", ico: "libreria" },
  { id: "idee", nome: "Idee", ico: "idee" },   // fuori dalla barra: scheda nella Chat e voce del Menu
  { id: "posta", nome: "Posta", ico: "posta" },
  { id: "casa", nome: "Casa", ico: "casa" },
  { id: "integrazioni", nome: "Integrazioni", ico: "integrazioni" },
];
/* Schermate che il pannello sa aprire con _go(): barra + schermate raggiungibili da menu, notifiche e collegamenti. */
export const TAB_VALIDI = ["chat", "feed", "idee", "obiettivi", "libreria", "posta", "agenda", "wallet", "casa"];
/* "Oggi" non e' piu' una schermata: stato, Adesso e proposte stanno nella Chat, "Da fare adesso" nel Feed. I vecchi collegamenti aprono la Chat. */
export const ALIAS_TAB = { oggi: "chat" };
export const tabDa = (id) => (Object.prototype.hasOwnProperty.call(ALIAS_TAB, id) ? ALIAS_TAB[id] : id);
/* Giri automatici (Impostazioni > Giri automatici): spento = la voce sparisce dalle schermate, senza cancellare nulla. Cache sul pannello. */
export async function leggiGiri(p, forza) {
  try {
    if (!forza && p._giri && Date.now() - (p._giriT || 0) < 60000) return p._giri;
    const d = await p.call("giri_stato");
    const g = {};
    for (const x of (d && d.giri) || []) g[x.id] = x.attivo !== false;
    p._giri = g; p._giriT = Date.now();
  } catch (e) { p._giri = p._giri || {}; }
  return p._giri;
}
export const giroSpento = (p, id) => !!(p && p._giri && p._giri[id] === false);
export const MAX_BARRA = 5;
export const CHIAVE_MENU = "lio_menu_sezioni";
const VERSIONE_MENU = 2;
const SEMPRE = ["chat"];   // la chat non si nasconde: il menu non resta mai vuoto

/* Da {ordine:[id], nascoste:[id]} (anche sporco) all'elenco completo e valido. Pura. */
export function sezioniOrdinate(salvato) {
  let s = salvato && typeof salvato === "object" ? salvato : {};
  if (s.v !== VERSIONE_MENU) s = { nascoste: s.nascoste };   // ordine salvato con la barra vecchia (Idee in barra, Soldi fuori): riparte dal nuovo
  const ids = SEZIONI.map((x) => x.id);
  const ordine = (Array.isArray(s.ordine) ? s.ordine : []).filter((id, i, a) => ids.includes(id) && a.indexOf(id) === i);
  for (const id of ids) if (!ordine.includes(id)) ordine.push(id);
  const nasc = (Array.isArray(s.nascoste) ? s.nascoste : []).filter((id) => ids.includes(id) && !SEMPRE.includes(id));
  return ordine.map((id) => Object.assign({}, SEZIONI.find((x) => x.id === id), { nascosta: nasc.includes(id) }));
}
export function leggiMenu(st) {
  let raw = null;
  try { raw = JSON.parse((st || globalThis.localStorage).getItem(CHIAVE_MENU) || "null"); } catch (e) { raw = null; }
  return sezioniOrdinate(raw);
}
export function salvaMenu(elenco, st) {
  try {
    (st || globalThis.localStorage).setItem(CHIAVE_MENU, JSON.stringify({ v: VERSIONE_MENU, ordine: elenco.map((x) => x.id), nascoste: elenco.filter((x) => x.nascosta).map((x) => x.id) }));
    return true;
  } catch (e) { return false; }
}
/* Sposta di una posizione (dir -1 su, +1 giu'). Ritorna un nuovo elenco. Pura. */
export function sposta(elenco, id, dir) {
  const a = elenco.slice(), i = a.findIndex((x) => x.id === id), j = i + dir;
  if (i < 0 || j < 0 || j >= a.length) return a;
  const t = a[i]; a[i] = a[j]; a[j] = t;
  return a;
}

/* Voci della barra in basso: le sezioni "da barra" visibili, nell'ordine scelto (max 5). Chat c'e' sempre. Pura. */
export function vociBarra(elenco) {
  const v = (elenco || sezioniOrdinate(null)).filter((x) => x.barra && !x.nascosta).slice(0, MAX_BARRA);
  if (!v.some((x) => x.id === "chat")) v.unshift(SEZIONI[0]);
  return v.slice(0, MAX_BARRA).map((x) => [x.id, x.nome, x.ico]);
}
/* Saluto di Lio nella chat: base ("Buongiorno, Riccardo") + una frase sulle scadenze, se i dati ci sono. Pura. */
export function fraseSaluto(base, t) {
  const b = String(base || "Ciao").trim();
  const sc = t && Array.isArray(t.scadenze) ? t.scadenze.length : 0;
  const ur = t && Array.isArray(t.urgenti) ? t.urgenti.length : 0;
  let f;
  if (t === undefined || t === null) f = "Come posso aiutarti?";
  else if (sc) f = "Oggi hai " + (sc === 1 ? "una scadenza" : sc + " scadenze") + (ur ? " e " + (ur === 1 ? "una cosa urgente" : ur + " cose urgenti") : "") + ". Da dove partiamo?";
  else if (ur) f = "Hai " + (ur === 1 ? "una cosa urgente" : ur + " cose urgenti") + ". Da dove partiamo?";
  else f = "Oggi non hai scadenze in vista. Cosa facciamo?";
  return b + ". " + f;
}
/* Riga della scheda Idee / Obiettivi nella chat. Pure. */
export function rigaIdea(r) { const i = r && Array.isArray(r.idee) ? r.idee[0] : null; return i && i.titolo ? testo(i.titolo, 80) : ""; }
export function rigaObiettivo(r) {
  const o = r && Array.isArray(r.voci) ? r.voci[0] : null;
  if (!o || !o.titolo) return null;
  const pct = o.pct_passi === null || o.pct_passi === undefined || isNaN(Number(o.pct_passi)) ? null : Math.max(0, Math.min(100, Math.round(Number(o.pct_passi))));
  return { testo: testo(o.titolo, 80), pct };
}

/* ---- integrazioni: stato normalizzato, voci, filtro (pure) ------------- */
export const STATI = { collegato: "Collegato", ricollegare: "Da ricollegare", configurare: "Da configurare" };
export function statoNorm(raw) {
  const t = String(raw === undefined || raw === null ? "" : raw).toLowerCase().replace(/_/g, " ").trim();
  if (/^(ok|collegato|collegata|attivo|attiva|connesso|connessa|raggiungibile)$/.test(t)) return "collegato";
  if (/ricollegare|scadut|non raggiungibile|errore|manca |solo lettura|da verificare/.test(t)) return "ricollegare";
  return "configurare";
}
export const CATEGORIE = [["posta", "Posta"], ["calendario", "Calendario"], ["cloud", "Cloud"], ["casa", "Casa"], ["strumenti", "Strumenti MCP"], ["browser", "Browser isolato"], ["soldi", "Wallet e inventario"]];
const testo = (v, max) => String(v === undefined || v === null ? "" : v).replace(/[\u0000-\u001f]/g, " ").slice(0, max || 60);

/* d = { servizi:[{nome,stato}], cloud:[{id,nome,stato}], mcp:[{nome,stato}]|null, browser:{configurato,acceso}|null, casa:{vuota}|null, smb:{configurato,raggiungibile}|null }
   Ogni voce: { id, cat, ico, nome, stato, info, apri:{tipo,...} }. Non legge ne' ritorna altro che nomi e stati. */
export function costruisciVoci(d) {
  d = d || {};
  const out = [];
  const serv = Array.isArray(d.servizi) ? d.servizi : [];
  const trova = (re) => serv.find((x) => re.test(String((x && x.nome) || "")));
  const o = trova(/^outlook$/i);
  out.push({ id: "outlook", cat: "posta", ico: "posta", nome: "Outlook", stato: statoNorm(o ? o.stato : "da_collegare"), info: "Posta e calendario di lavoro", apri: (o && statoNorm(o.stato) === "ricollegare") ? { tipo: "outlook" } : { tipo: "imp", sez: "collegamenti" } });
  const ic = trova(/icloud/i);
  out.push({ id: "icloud_cal", cat: "calendario", ico: "calendario", nome: "iCloud calendario", stato: statoNorm(ic ? ic.stato : "da_collegare"), info: "Eventi e promemoria", apri: { tipo: "imp", sez: "collegamenti" } });
  for (const c of Array.isArray(d.cloud) ? d.cloud : []) {
    const id = testo(c && c.id, 30);
    if (!id) continue;
    const ico = /^(google|onedrive)$/.test(id) ? "nuvola" : "disco";
    out.push({ id: "cloud_" + id, cat: "cloud", ico, nome: testo(c.nome || id, 40), stato: statoNorm(c.stato), info: "", apri: { tipo: "cloud" } });
  }
  if (d.smb) out.push({ id: "smb", cat: "cloud", ico: "disco", nome: "Archivio in rete", stato: statoNorm(d.smb.configurato ? (d.smb.raggiungibile ? "ok" : "non raggiungibile") : "da_configurare"), info: "Cartella condivisa, in sola lettura", apri: { tipo: "smb" } });
  if (d.casa) out.push({ id: "casa", cat: "casa", ico: "casa", nome: "Home Assistant", stato: d.casa.vuota ? "configurare" : "collegato", info: "Dispositivi e regole della casa", apri: { tipo: "imp", sez: "casa" } });
  if (d.mcp) {
    const att = d.mcp.filter((s) => /^attivo$/i.test(String(s.stato))).length;
    out.push({ id: "mcp", cat: "strumenti", ico: "strumenti", nome: "Strumenti MCP", stato: att ? "collegato" : (d.mcp.length ? "ricollegare" : "configurare"), info: d.mcp.length ? d.mcp.length + (d.mcp.length === 1 ? " server" : " server") : "Nessun server", apri: { tipo: "mcp" } });
  }
  if (d.browser) out.push({ id: "browser", cat: "browser", ico: "globo", nome: "Browser isolato", stato: d.browser.configurato && d.browser.acceso ? "collegato" : "configurare", info: "Legge le pagine per te, senza i tuoi account", apri: { tipo: "browser" } });
  const w = trova(/^wallet$/i); if (w) out.push({ id: "wallet", cat: "soldi", ico: "portafoglio", nome: "Wallet", stato: statoNorm(w.stato), info: "Conti e spese", apri: { tipo: "imp", sez: "collegamenti" } });
  const iv = trova(/^inventario$/i); if (iv) out.push({ id: "inventario", cat: "soldi", ico: "scatola", nome: "Inventario", stato: statoNorm(iv.stato), info: "Cosa manca in casa", apri: { tipo: "imp", sez: "collegamenti" } });
  return out;
}
/* f = { q: testo, stato: "" | collegato | ricollegare | configurare } */
export function filtra(voci, f) {
  const q = String((f && f.q) || "").trim().toLowerCase();
  const st = (f && f.stato) || "";
  return (voci || []).filter((v) => (!st || v.stato === st) && (!q || (v.nome + " " + v.info + " " + (CATEGORIE.find((c) => c[0] === v.cat) || ["", ""])[1]).toLowerCase().includes(q)));
}
export const ariaTessera = (v) => v.nome + ", " + STATI[v.stato] + ". Tocca per aprire.";

/* ---- chat -------------------------------------------------------------- */
export function urlAvatar() { return prova(() => new URL("icon-180.png", import.meta.url).href) || "icon-180.png"; }

/* Avatar di Lio (disegno originale): disco verde-acqua con anello, la "L" e un puntino. Colori dal tema, con valori di riserva. */
function avatarSvg(doc) {
  const el = (n, a) => { const e = doc.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); return e; };
  const s = el("svg", { class: "mu-av", viewBox: "0 0 96 96", width: "96", height: "96", role: "img", "aria-label": "Lio" });
  s.appendChild(el("circle", { cx: "48", cy: "48", r: "45", fill: "var(--av-bg,#143B38)", stroke: "var(--accent,#4FB8A8)", "stroke-width": "3" }));
  s.appendChild(el("circle", { cx: "48", cy: "48", r: "38", fill: "var(--av-mid,#2C6B64)" }));
  s.appendChild(el("path", { d: "M38 30v34h22", fill: "none", stroke: "#F4FBFA", "stroke-width": "7", "stroke-linecap": "round", "stroke-linejoin": "round" }));
  s.appendChild(el("circle", { cx: "63", cy: "33", r: "4", fill: "#F4FBFA" }));
  return s;
}

/* o: { foglio, campo, invia, mic, piu, chiudi, icon } — elementi gia' creati dal pannello. Ritorna { ferma() }. */
export function decoraChat(p, h, o) {
  const ch = o.foglio.querySelector ? o.foglio.querySelector(".ch-h") : null;
  if (!ch || String(o.foglio.className || "").includes("muse")) return { ferma() {} };
  o.foglio.className = o.foglio.className + " muse";
  const doc = document;
  /* ingranaggio (sinistra) e menu (destra) */
  const gear = h("button", { class: "icon-btn mu-gear", type: "button", "aria-label": "Impostazioni", onclick: () => { prova(o.chiudi); p._apriImpostazioni(); } });
  gear.appendChild(svg("ingranaggio", 22));
  const menu = h("button", { class: "icon-btn mu-menu", type: "button", "aria-label": "Menu delle sezioni", onclick: () => { prova(o.chiudi); p._apriMenu(); } });
  menu.appendChild(svg("menu", 22));
  const tel = h("button", { class: "icon-btn mu-tel", type: "button", "aria-label": "Chiama Lio", onclick: () => p._apriChiamata() });
  tel.appendChild(svg("telefono", 22));
  const destra = h("span", { class: "mu-destra" }, tel, gear);
  const av = avatarSvg(doc);
  const stato = h("div", { class: "mu-stato", role: "status", "aria-live": "polite", hidden: "" });
  ch.insertBefore(menu, ch.firstChild);   // a sinistra il pannello con le chat, a destra le impostazioni
  ch.appendChild(destra); ch.appendChild(av); ch.appendChild(stato);

  /* riga di stato: segue la pillola del lavoro (stesso dato, nessuna chiamata in piu'); senza lavoro attivo sparisce */
  let oss = null, fermo = false, ultima = null;
  const aggiorna = (pill) => {
    ultima = pill;
    const nascosta = !pill || pill.hasAttribute("hidden");
    let frase;
    if (nascosta) {
      const n = Number(p._nProposte) || 0;
      frase = "Pronto" + (n ? " \u00b7 " + n + (n === 1 ? " cosa da guardare" : " cose da guardare") : "");
    } else {
      const t = String(pill.textContent || "");
      frase = /aspetto il tuo ok/i.test(t) ? "Lio aspetta il tuo ok" : "Lio sta lavorando\u2026";
    }
    stato.className = "mu-stato" + (nascosta ? " pronto" : "");
    stato.textContent = ""; stato.appendChild(h("i", { "aria-hidden": "true" })); stato.appendChild(doc.createTextNode(frase));
    stato.removeAttribute("hidden");
  };
  p._aggStatoLio = () => { if (!fermo) aggiorna(ultima); };
  const collega = () => {
    const pill = o.foglio.querySelector(".ch-pill");
    if (!pill || typeof MutationObserver !== "function") return !!pill;
    aggiorna(pill);
    oss = new MutationObserver(() => { if (!fermo) aggiorna(pill); });
    oss.observe(pill, { attributes: true, attributeFilter: ["hidden"], childList: true, subtree: true, characterData: true });
    return true;
  };
  let tentativi = 0;
  const attendi = () => { if (fermo || collega() || ++tentativi > 20) return; setTimeout(attendi, 400); };   // la pillola la crea il modulo della chat, un attimo dopo
  aggiorna(null);
  attendi();

  /* "+", microfono e invio dentro il campo a pillola */
  const pf = o.foglio.querySelector(".pillfield");
  if (pf && o.campo) {
    if (o.piu) pf.insertBefore(o.piu, pf.firstChild);
    if (o.mic) pf.insertBefore(o.mic, o.invia || null);
  }
  return { ferma() { fermo = true; p._aggStatoLio = null; if (oss) oss.disconnect(); } };
}


/* Le schede Idee/Obiettivi non ci sono piu': Obiettivi e' nella barra, Idee e' un chip della riga di suggerimenti. Il riquadro resta nascosto (nome tenuto per compatibilita'). */
export function montaHubChat(p, h, box) {
  box.hidden = true;
  return {};
}

/* ---- menu sezioni ------------------------------------------------------ */
const NOMI = {};
SEZIONI.forEach((s) => { NOMI[s.id] = s; });

function rigaSezione(p, h, s, opz) {
  const ic = h("span", { class: "mu-ic", "aria-hidden": "true" }); ic.appendChild(svg(s.ico, 20));
  const voce = h("div", { class: "mu-voce" + (s.nascosta ? " nascosta" : "") });
  const apri = h("button", { class: "mu-apri", type: "button", "aria-label": "Apri " + s.nome, onclick: opz.apri }, ic, h("span", { text: s.nome }));
  voce.appendChild(apri);
  return { voce, apri };
}

/* Foglio "Menu": sezioni nell'ordine scelto (pressione lunga o pulsante "Riordina" per spostarle) e, sotto, le chat laterali. */
export function apriMenu(p, h, opz) {
  const st = (opz && opz.storage) || prova(() => localStorage);
  leggiGiri(p);
  p._foglio("Menu", (corpo, chiudi) => {
    let elenco = leggiMenu(st).filter((x) => !(x.id === "posta" && giroSpento(p, "posta")));
    let riordina = false;
    const lista = h("div", { class: "mu-lista", role: "list", "aria-label": "Sezioni" });
    const azioni = h("div", { class: "mu-azioni" });
    const chatBox = h("div", { class: "mu-lista" });
    /* strumenti della chat (tolti dall'intestazione per alleggerirla): compaiono se la chat e' la schermata aperta */
    const sr = p.shadowRoot;
    const leggiBtn = prova(() => sr && p._tab === "chat" ? sr.querySelector('.ch-h button[aria-label^="Leggi le risposte"]') : null);
    const telBtn = prova(() => sr && p._tab === "chat" ? sr.querySelector('.ch-h button[aria-label^="Parla con Lio"]') : null);
    const strum = [["Le tue chat e i lavori in corso", () => p._apriElencoChat()]];
    if (leggiBtn) strum.push(["Leggi le risposte ad alta voce", () => leggiBtn.click()]);
    if (telBtn) strum.push(["Parla con Lio a voce", () => telBtn.click()]);
    const chiBtn = prova(() => sr && p._tab === "chat" ? sr.querySelector('.composer button[aria-label^="Chiamata a voce continua"]') : null);
    if (chiBtn) strum.push(["Chiamata a voce continua", () => chiBtn.click()]);
    const strumBox = h("div", { class: "mu-lista", role: "list", "aria-label": "Strumenti della chat" });
    if (p._tab === "chat") {
      strumBox.appendChild(h("div", { class: "mu-tit", role: "presentation", text: "Strumenti della chat" }));
      for (const [nome, fn] of strum) {
        const ic = h("span", { class: "mu-ic", "aria-hidden": "true" }); ic.appendChild(svg("chat", 20));
        const v = h("div", { class: "mu-voce", role: "listitem" }, h("button", { class: "mu-apri", type: "button", "aria-label": nome, onclick: () => { chiudi(); fn(); } }, ic, h("span", { text: nome })));
        strumBox.appendChild(v);
      }
    }
    const tit = h("div", { class: "mu-tit", text: "Le tue chat" });
    tit.hidden = true;
    const titArch = h("button", { class: "btn plain", type: "button", "aria-expanded": "false" }, "Chat archiviate");
    const archBox = h("div", { class: "mu-lista" });
    titArch.hidden = true; archBox.hidden = true;
    titArch.addEventListener("click", () => { archBox.hidden = !archBox.hidden; titArch.setAttribute("aria-expanded", archBox.hidden ? "false" : "true"); });
    prova(() => { const m = corpo.parentNode.parentNode; m.className = "modal lato"; });
    corpo.appendChild(tit); corpo.appendChild(chatBox); corpo.appendChild(titArch); corpo.appendChild(archBox);
    corpo.appendChild(lista); corpo.appendChild(azioni); corpo.appendChild(strumBox);
    const ordinaBtn = h("button", { class: "btn plain", type: "button", "aria-pressed": "false" }, "Riordina");
    const impBtn = h("button", { class: "btn plain", type: "button", onclick: () => { chiudi(); p._impApri("menu"); } }, "Visibilit\u00e0 e impostazioni");
    azioni.appendChild(ordinaBtn); azioni.appendChild(impBtn);
    const disegna = () => {
      while (lista.firstChild) lista.removeChild(lista.firstChild);
      /* qui solo cio' che non sta gia' nella barra in basso; in riordino si vedono tutte */
      const visibili = elenco.filter((s) => !s.nascosta && (riordina || !s.barra));
      let altre = false;
      visibili.forEach((s, i) => {
        if (!altre) { altre = true; lista.appendChild(h("div", { class: "mu-tit", role: "presentation", text: "Altre schermate" })); }
        const { voce, apri } = rigaSezione(p, h, s, { apri: () => { if (riordina) return; chiudi(); p._vaiSezione(s.id); } });
        voce.setAttribute("role", "listitem");
        if (riordina) {
          const su = h("button", { class: "mu-sg", type: "button", "aria-label": "Sposta " + s.nome + " su", onclick: () => muovi(s.id, -1) }, "\u2191");
          const gi = h("button", { class: "mu-sg", type: "button", "aria-label": "Sposta " + s.nome + " gi\u00f9", onclick: () => muovi(s.id, 1) }, "\u2193");
          if (i === 0) su.disabled = true;
          if (i === visibili.length - 1) gi.disabled = true;
          voce.appendChild(su); voce.appendChild(gi);
        } else {
          /* pressione lunga = entra nel riordino */
          let t = null;
          const via = () => { t = setTimeout(() => { t = null; riordina = true; ordinaBtn.setAttribute("aria-pressed", "true"); ordinaBtn.textContent = "Fatto"; disegna(); }, 550); };
          const stop = () => { if (t) { clearTimeout(t); t = null; } };
          apri.addEventListener("pointerdown", via); apri.addEventListener("pointerup", stop); apri.addEventListener("pointerleave", stop); apri.addEventListener("pointercancel", stop);
        }
        lista.appendChild(voce);
      });
    };
    const muovi = (id, dir) => {
      /* si sposta fra le sezioni visibili: l'ordine delle nascoste non cambia */
      const vis = elenco.filter((s) => !s.nascosta).map((s) => s.id);
      const i = vis.indexOf(id), j = i + dir;
      if (i < 0 || j < 0 || j >= vis.length) return;
      const altro = vis[j];
      const a = elenco.slice(), x = a.findIndex((s) => s.id === id), y = a.findIndex((s) => s.id === altro);
      const t = a[x]; a[x] = a[y]; a[y] = t;
      elenco = a;
      if (!salvaMenu(elenco, st)) prova(() => p._toast("Non riesco a ricordare l'ordine su questo telefono."));
      prova(() => p._drawTabs());
      disegna();
    };
    ordinaBtn.addEventListener("click", () => {
      riordina = !riordina;
      ordinaBtn.setAttribute("aria-pressed", riordina ? "true" : "false");
      ordinaBtn.textContent = riordina ? "Fatto" : "Riordina";
      disegna();
    });
    disegna();
    /* chat laterali (se il modulo delle chat risponde) */
    const rigaChat = (c) => {
      const ic = h("span", { class: "mu-ic", "aria-hidden": "true" }); ic.appendChild(svg("chat", 18));
      const riga = h("div", { class: "mu-voce" }, h("button", { class: "mu-apri", type: "button", "aria-label": "Apri la chat " + testo(c.titolo || "senza titolo", 60),
        onclick: () => { chiudi(); p._cambiaChat(c.id); } }, ic, h("span", { text: testo(c.titolo || "Chat", 60) })));
      if (c.id !== "main") {
        const nome = c.archiviata ? "Riporta" : "Archivia";
        riga.appendChild(h("button", { class: "mu-arch", type: "button", style: "background:none;border:0;color:var(--ink-2,#999);font:inherit;font-size:13px;min-height:44px;padding:0 6px;flex:none", "aria-label": nome + " la chat " + testo(c.titolo || "senza titolo", 60),
          onclick: () => prova(() => p.call("thread_archivia", { id: c.id, archiviata: !c.archiviata }).then(mostraChat, (e) => p._toast(e.message))) }, nome));
      }
      return riga;
    };
    function mostraChat() {
      return prova(() => p.call("thread_elenco").then((r) => {
        const tutte = ((r && r.chat) || []).filter((c) => c && c.id);
        const attive = tutte.filter((c) => !c.archiviata).slice(0, 15), arch = tutte.filter((c) => c.archiviata);
        while (chatBox.firstChild) chatBox.removeChild(chatBox.firstChild);
        while (archBox.firstChild) archBox.removeChild(archBox.firstChild);
        tit.hidden = !attive.length;
        attive.forEach((c) => chatBox.appendChild(rigaChat(c)));
        titArch.hidden = !arch.length;
        titArch.textContent = "Chat archiviate \u00b7 " + arch.length;
        if (!arch.length) archBox.hidden = true;
        arch.forEach((c) => archBox.appendChild(rigaChat(c)));
      }, () => {}));
    }
    mostraChat();
  });
}

/* Impostazioni > Menu e sezioni: ordine con su/giu', visibilita' con interruttori, ripristino. */
export function montaOrdine(p, h, box, opz) {
  const st = (opz && opz.storage) || prova(() => localStorage);
  let elenco = leggiMenu(st);
  const lista = h("div", { class: "mu-lista", role: "list", "aria-label": "Sezioni del menu" });
  box.appendChild(lista);
  box.appendChild(h("p", { class: "mu-nota", text: "Scegli quali sezioni vedere nel menu e in che ordine. La barra in basso mostra, nell'ordine scelto qui, Chat, Feed e Soldi; le altre sezioni si aprono dal menu. Le scelte restano su questo telefono." }));
  const salva = () => { if (!salvaMenu(elenco, st)) prova(() => p._toast("Non riesco a ricordare le scelte su questo telefono.")); prova(() => p._drawTabs()); disegna(); };
  function disegna() {
    while (lista.firstChild) lista.removeChild(lista.firstChild);
    elenco.forEach((s, i) => {
      const ic = h("span", { class: "mu-ic", "aria-hidden": "true" }); ic.appendChild(svg(s.ico, 20));
      const fisso = SEMPRE.includes(s.id);
      const sw = h("button", { class: "sw", type: "button", role: "switch", "aria-label": "Mostra " + s.nome + " nel menu", "aria-checked": s.nascosta ? "false" : "true", disabled: fisso ? "" : null });
      sw.addEventListener("click", () => { if (fisso) return; s.nascosta = !s.nascosta; salva(); });
      const su = h("button", { class: "mu-sg", type: "button", "aria-label": "Sposta " + s.nome + " su", onclick: () => { elenco = sposta(elenco, s.id, -1); salva(); } }, "\u2191");
      const gi = h("button", { class: "mu-sg", type: "button", "aria-label": "Sposta " + s.nome + " gi\u00f9", onclick: () => { elenco = sposta(elenco, s.id, 1); salva(); } }, "\u2193");
      if (i === 0) su.disabled = true;
      if (i === elenco.length - 1) gi.disabled = true;
      lista.appendChild(h("div", { class: "mu-voce" + (s.nascosta ? " nascosta" : ""), role: "listitem" }, h("div", { class: "mu-apri", style: "cursor:default" }, ic, h("span", { class: "mu-nm" }, h("span", { text: s.nome }), s.barra && !s.nascosta ? h("span", { class: "mu-inbarra", text: "In barra" }) : null)), sw, su, gi));
    });
  }
  disegna();
  box.appendChild(h("div", { class: "mu-azioni" }, h("button", { class: "btn plain", type: "button", onclick: () => { elenco = sezioniOrdinate(null); salva(); } }, "Ripristina l'ordine iniziale")));
}

/* ---- hub integrazioni -------------------------------------------------- */
async function leggi(p, cmd, args) { try { return await p.call(cmd, args || {}); } catch (e) { return null; } }

/* Apre il foglio gia' esistente dell'integrazione: nessuna logica di collegamento qui. */
function apriVoce(p, h, v, opz) {
  const css = (M) => { if (M && M.CSS && p.shadowRoot) { const k = "_cssMu_" + v.apri.tipo; if (!p[k]) { p[k] = true; const s = document.createElement("style"); s.textContent = M.CSS; p.shadowRoot.appendChild(s); } } };
  const no = () => prova(() => p._toast("Questa parte non \u00e8 disponibile adesso."));
  const X = opz && opz.extra;
  const a = v.apri;
  if (a.tipo === "outlook") { p._ricollegaOutlook(); return; }
  if (a.tipo === "imp") { p._impVai(a.sez); return; }
  if (a.tipo === "cloud" && X && X.caricaCloud) { X.caricaCloud().then((M) => { if (!M || !M.apriCloud) return no(); css(M); M.apriCloud(p, h); }, no); return; }
  if (a.tipo === "smb" && X && X.caricaSmb) { X.caricaSmb().then((M) => { if (!M || !M.montaSmb) return no(); css(M); p._foglio("Archivio in rete", (cp) => M.montaSmb(p, h, cp)); }, no); return; }
  if (a.tipo === "mcp" && X && X.caricaMcp) { X.caricaMcp().then((M) => { if (!M || !M.montaMcp) return no(); css(M); p._foglio("Strumenti MCP", (cp) => M.montaMcp(p, h, cp)); }, no); return; }
  if (a.tipo === "browser") {
    const stili = X && X.caricaAgente ? X.caricaAgente().then((A) => css(A), () => {}) : Promise.resolve();
    stili.then(() => import("./lio_extra_browser.js" + SFX)).then((M) => { css(M); p._foglio("Browser isolato", (cp) => M.moduloBrowser(p, h, cp, { dire: (t) => prova(() => p._toast(t)) })); }, no);
    return;
  }
  no();
}

export function montaIntegrazioni(p, h, box, opz) {
  const X = opz && opz.extra;
  const radice = h("div", { class: "mu-hub" });
  box.appendChild(radice);
  const cerca = h("input", { class: "mu-cerca", type: "search", "aria-label": "Cerca un'integrazione", placeholder: "Cerca (posta, cloud, casa\u2026)", autocomplete: "off" });
  const filtri = h("div", { class: "mu-filtri", role: "group", "aria-label": "Filtra per stato" });
  const corpo = h("div", { class: "mu-hub" });
  radice.appendChild(cerca); radice.appendChild(filtri); radice.appendChild(corpo);
  radice.appendChild(h("p", { class: "mu-nota", text: "Qui vedi solo lo stato. Password e codici si inseriscono soltanto nelle schermate di collegamento." }));
  let voci = [], stato = "";
  const tiene = (id, nome) => {
    const b = h("button", { type: "button", "aria-pressed": stato === id ? "true" : "false", onclick: () => { stato = id; disegna(); } }, nome);
    return b;
  };
  function disegna() {
    while (filtri.firstChild) filtri.removeChild(filtri.firstChild);
    [["", "Tutte"], ["collegato", "Collegate"], ["ricollegare", "Da ricollegare"], ["configurare", "Da configurare"]].forEach(([id, n]) => filtri.appendChild(tiene(id, n)));
    while (corpo.firstChild) corpo.removeChild(corpo.firstChild);
    const vis = filtra(voci, { q: cerca.value, stato });
    if (!vis.length) { corpo.appendChild(h("div", { class: "mu-vuoto", role: "status", text: voci.length ? "Nessuna integrazione corrisponde." : "Controllo\u2026" })); return; }
    for (const [cat, nomeCat] of CATEGORIE) {
      const dentro = vis.filter((v) => v.cat === cat);
      if (!dentro.length) continue;
      const g = h("div", { class: "mu-griglia", role: "list" });
      for (const v of dentro) {
        const ic = h("span", { class: "mu-ic", "aria-hidden": "true" }); ic.appendChild(svg(v.ico, 24));
        g.appendChild(h("button", { class: "mu-tessera", type: "button", role: "listitem", "aria-label": ariaTessera(v), onclick: () => apriVoce(p, h, v, opz) },
          ic, h("span", { class: "mu-n", text: v.nome }), h("span", { class: "mu-stato-b " + v.stato, text: STATI[v.stato] }), v.info ? h("span", { class: "mu-i", text: v.info }) : null));
      }
      corpo.appendChild(h("section", { class: "mu-cat", "aria-label": nomeCat }, h("div", { class: "mu-tit", text: nomeCat }), g));
    }
  }
  cerca.addEventListener("input", disegna);
  const agg = h("button", { class: "mu-agg", type: "button", onclick: () => carica() }, "Aggiorna lo stato");
  radice.appendChild(agg);
  async function carica() {
    const [servizi, cloud, mcp, br, casa, smb] = await Promise.all([leggi(p, "servizio_stato"), leggi(p, "cloud_collega_stato"), leggi(p, "mcp_server_elenco"),
      leggi(p, "browser_stato"), leggi(p, "lio_casa_rapido"), leggi(p, "archivio_smb_stato")]);
    voci = costruisciVoci({
      servizi: Array.isArray(servizi) ? servizi : [],
      cloud: cloud && Array.isArray(cloud.provider) ? cloud.provider : [],
      mcp: mcp && Array.isArray(mcp.server) ? mcp.server : null,
      browser: br && typeof br === "object" ? br : null,
      casa: casa && typeof casa === "object" ? casa : null,
      smb: smb && typeof smb === "object" && smb.configurato ? smb : null,
    });
    disegna();
  }
  disegna();
  carica();
  return { filtra: () => filtra(voci, { q: cerca.value, stato }) };
}
