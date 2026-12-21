/* Lio - layout condiviso: un solo set di spaziature, raggi e ombre per tutte le schermate. Solo stile (nessuna logica).
   Va caricato per ultimo: corregge le differenze lasciate dagli strati precedenti. Colori solo da variabili del tema. */
export const CSS = `
:host{--sp-1:4px;--sp-2:8px;--sp-3:12px;--sp-4:16px;--sp-5:24px;--sp-6:32px;
  --r-card:24px;--r-ctl:16px;--r-sheet:28px;--r-bolla:22px;--r-pill:999px;--tap:44px;
  --ombra:0 6px 22px var(--overlay);
  --fondo-barra:calc(70px + 15px + 28px);--barra-giu:15px}
/* ritmo verticale e margini laterali: gli stessi in tutte le schermate */
.page{gap:var(--sp-5);padding:var(--sp-3) var(--sp-4) calc(var(--fondo-barra) + var(--sp-4))}
.sec,.dec{gap:var(--sp-2)}
.list,.card,.adesso,.drow,.tabella,.avviso,.blocco-c{border-radius:var(--r-card)}
/* titoli: stessa gerarchia (34 schermate principali, 28 sottoschermate, 17 sezioni) */
.head{min-height:60px;align-items:flex-end;padding:var(--sp-2) 0 var(--sp-1)}
.head h1:not(.sm),.posta .head h1{font-size:calc(34px * var(--ts,1));line-height:41px;font-weight:800;letter-spacing:-.025em}
.page:has(> .navbar) .head h1:not(.sm),.page:has(> .back) .head h1:not(.sm),.page:has(> .navbar) h1.big-t{font-size:calc(28px * var(--ts,1));line-height:34px}
.page:has(> .navbar) .head h1:not(.sm),.page:has(> .back) .head h1:not(.sm){letter-spacing:-.02em}
.posta .kv,.kv{font-size:calc(13px * var(--ts,1));line-height:18px}
.eyebrow,.sec>.eyebrow,.sec-h .eyebrow,.sec-h h2{font-size:calc(13px * var(--ts,1));line-height:16px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--sub)}
/* righe: un solo filetto (prima c'erano bordo e riga sovrapposti), stessa tipografia in Posta e nelle altre liste */
.list>.row{border-bottom:0}
.list>.row:not(:last-child)::after{content:"";position:absolute;left:var(--sp-4);right:0;bottom:0;height:.5px;background:var(--sep)}
.row::after{position:absolute;left:var(--sp-4);right:0;bottom:0}
.list>.row:last-child::after{display:none}
.list>.imp-row{border-bottom:.5px solid var(--sep)}
.list>.imp-row:last-child{border-bottom:0}
.posta .row{padding:var(--sp-3) var(--sp-4);gap:var(--sp-3);min-height:var(--tap)}
.posta .row .tt{font-size:calc(16px * var(--ts,1));line-height:21px;font-weight:500}
.posta .row .ss{font-size:calc(13px * var(--ts,1));line-height:18px}
.row>.m{flex:1 1 0;min-width:0}
.row .chev{flex:none;width:20px;justify-content:flex-end;margin-left:auto}
.row .imp+.chev{margin-left:0}
/* Oggi: le righe "Poi" stanno in piu' contenitori; il filetto tra un gruppo e l'altro e' uno sfondo, non una pseudo-riga */
.sec>.list[data-pos="primo"] .row:last-child::after,.sec>.list[data-pos="mezzo"] .row:last-child::after{display:none}
.sec>.list[data-pos="primo"] .row:last-child,.sec>.list[data-pos="mezzo"] .row:last-child{background:linear-gradient(var(--sep),var(--sep)) var(--sp-4) 100%/calc(100% - var(--sp-4)) .5px no-repeat}
.sec>.list[data-pos="primo"] .row:has(.tile):last-child,.sec>.list[data-pos="mezzo"] .row:has(.tile):last-child{background-position:68px 100%;background-size:calc(100% - 68px) .5px}
/* barra delle schede: voce attiva con un solo accento, etichette leggibili */
.tab{font-size:calc(12px * var(--ts,1))}
.tab[aria-current="page"],.app>.tabbar .tab[aria-current="page"]{background:var(--tint-bg);color:var(--tint-fg);font-weight:600}
/* quattro voci: etichette corte, badge delle proposte aperte sulla voce Oggi */
.tab{position:relative;min-width:0}
.tab-badge{position:absolute;top:4px;left:calc(50% + 6px);min-width:16px;height:16px;padding:0 4px;box-sizing:border-box;border-radius:8px;background:var(--danger-fg);color:var(--bg);font-size:11px;line-height:16px;font-weight:700;text-align:center}
/* righe distruttive dei menu */
.row.danger .tt{color:var(--danger-fg)}
/* bersagli >= 44px: dove il disegno e' piu' piccolo si allarga l'area sensibile */
.row .btn,.drow .btn,.posta .pill,.chip-b{min-height:var(--tap)}
.clearx,.composer .icon-btn,.pillfield .send,.sheet.chatsheet .ch-h .icon-btn,.sheet.chatsheet .ch-h .link{position:relative}
.clearx::after,.composer .icon-btn::after,.pillfield .send::after,.sheet.chatsheet .ch-h .icon-btn::after,.sheet.chatsheet .ch-h .link::after{content:"";position:absolute;inset:-8px}
.toast-btn{min-height:var(--tap)}
/* azioni: la distruttiva sta staccata dalle normali, il primario e' sempre pieno */
.btn-row>.btn.danger:not(:first-child){margin-inline-start:var(--sp-3)}
.btn.primary{background:var(--accent);color:var(--on-accent)}
.btn.plain{background:var(--field);color:var(--accent)}
.btn.danger{background:var(--danger-bg);color:var(--danger-fg)}
/* barre fisse: restano dentro l'area che scorre */
.abar{box-shadow:var(--ombra)}
:host{height:var(--app-h,100dvh)}
.tabbar{box-shadow:var(--ombra)}
/* barra più in basso: appoggiata al bordo sicuro, più spazio ai contenuti sopra */
@media (max-width:899px){
/* pillola flottante sopra i contenuti: nessuno sfondo sotto, i contenuti scorrono fino al bordo */
.app>.tabbar,:host([data-pwa]) .app>.tabbar{position:absolute;left:0;right:0;top:var(--app-h,100%);bottom:auto;transform:translateY(calc(-100% - var(--barra-giu)));margin:0 auto;z-index:8}
/* barre d'azione e avvisi sopra la pillola, non sotto; fogli e conferme (z-index ≥10) coprono la pillola */
.app .selbar,.app .abar{bottom:calc(var(--fondo-barra) - 28px)}
.toast{bottom:calc(var(--fondo-barra) + 4px)}}
.abar button{font-size:calc(11px * var(--ts,1))}
/* blocchi a scomparsa (Strumenti, Altro da decidere): stessa scheda delle liste */
.page>.blocco>.blocco-h{background:var(--card);border-radius:var(--r-card);padding:var(--sp-2) var(--sp-4)}
.page>.blocco{gap:var(--sp-2)}
/* fogli: scorrono, non trascinano la pagina sotto, margine sicuro in basso */
.sheet{border-radius:var(--r-sheet) var(--r-sheet) 0 0;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;gap:var(--sp-3);padding:var(--sp-2) var(--sp-4) calc(var(--sp-4) + env(safe-area-inset-bottom,0px))}
.sheet h2{font-size:calc(17px * var(--ts,1));line-height:22px;font-weight:600;text-align:center}
/* stati vuoti e caricamento */
.msg{padding:var(--sp-6) var(--sp-4);font-size:calc(15px * var(--ts,1));line-height:21px}
.msg:not(.err){background:var(--card);border-radius:var(--r-card)}
.sheet .msg:not(.err){background:transparent}
.spin{padding:var(--sp-6)}
/* ===== UN SOLO PATTERN per tutte le schermate (uniformita') =====
   intestazione: indietro (.back) sopra, titolo a sinistra, al massimo 2 azioni a destra (.head-azioni) da 44px
   ricerca: .campox/.search · filtri: .seg (griglia, mai troncata) · elenco: .list/.row · barra di selezione: .selbar fissa in fondo
   pulsanti: .btn (plain) / .btn.primary / .btn.danger · stati: .spin / .msg / .msg.err
   I selettori partono da .app (o .page) per prevalere sugli stili che i moduli caricano dopo. */
.app .scroll{padding-bottom:0}
.head-azioni{display:flex;align-items:center;justify-content:flex-end;gap:var(--sp-1);flex:none}
.head-azioni .icon-btn,.head-azioni .link{min-width:var(--tap);min-height:var(--tap)}
.head-azioni .link{padding:0 var(--sp-2);white-space:nowrap;font-size:calc(17px * var(--ts,1));font-weight:600}
.riepilogo-riga{display:flex;align-items:center;justify-content:space-between;gap:var(--sp-3)}
.riepilogo-riga .kv{flex:1 1 0;min-width:0}
.riepilogo-riga .link{flex:none;white-space:nowrap}
/* ricerca */
.app .search,.app .campox .search{min-height:var(--tap);border-radius:var(--r-ctl);background:var(--card);font-size:max(16px,calc(16px * var(--ts,1)))}
/* pulsanti: stessa altezza, stesso raggio, stessi colori ovunque */
.app .btn,.app .row .btn,.app .drow .btn,.app .sheet .btn,.app .cs-btn{min-height:var(--tap);border-radius:var(--r-pill);padding:0 var(--sp-4);font-size:calc(15px * var(--ts,1));font-weight:600;line-height:20px}
.app .btn,.app .btn.plain{background:var(--field);color:var(--accent);border:0}
.app .btn.primary,.app .cs-btn{background:var(--accent);color:var(--on-accent)}
.app .btn.danger{background:var(--danger-bg);color:var(--danger-fg)}
.app .cs-btn.sec,.app .cs-btn-sec{background:var(--field);color:var(--accent)}
.app .btn[disabled]{opacity:.4}
.app .btn-row>.btn{flex:1 1 0;white-space:normal;text-align:center}
.app .btn-row>.btn.danger:not(:first-child){margin-inline-start:0}
/* filtri a segmenti: griglia a colonne uguali, le etichette vanno a capo invece di tagliarsi, voce attiva piena */
.app .page .seg{display:grid;grid-template-columns:repeat(auto-fit,minmax(calc(80px * var(--ts,1)),1fr));gap:2px;padding:2px;border-radius:var(--r-pill);background:var(--field);overflow:visible;align-self:stretch;max-width:100%}
.app .page .seg .pill{flex:none;min-width:0;min-height:var(--tap);padding:var(--sp-1) var(--sp-2);border-radius:var(--r-pill);background:transparent;color:var(--text);font-size:calc(14px * var(--ts,1));font-weight:500;line-height:1.15;white-space:normal;overflow:visible;text-overflow:clip;text-align:center;box-shadow:none;overflow-wrap:normal;word-break:normal}
.app .page .seg .pill[aria-pressed="true"]{background:var(--accent);color:var(--on-accent);font-weight:600;box-shadow:none}
/* elenco: gli angoli seguono la scheda anche quando la riga non e' una .row (interruttori, campi) */
.app .list>:first-child{border-top-left-radius:var(--r-card);border-top-right-radius:var(--r-card)}
.app .list>:last-child{border-bottom-left-radius:var(--r-card);border-bottom-right-radius:var(--r-card);border-bottom:0}
.app .list>.sw-row{border-bottom:.5px solid var(--sep);padding:var(--sp-2) var(--sp-4)}
.app .list>.sw-row:last-child{border-bottom:0}
.app .row[aria-checked="true"]{background:var(--tint-bg)}
.app .row .selc{margin:0}
/* barra azioni di selezione: fissa in fondo all'area che scorre (subito sopra la barra schede), larga quanto lo schermo; la pagina non lascia altro vuoto */
.app .selbar{position:sticky;bottom:0;z-index:5;display:flex;flex-direction:column;align-items:stretch;gap:var(--sp-2);width:calc(100% + 2 * var(--sp-4));max-width:none;margin:0 calc(-1 * var(--sp-4));padding:var(--sp-2) var(--sp-4) var(--sp-3);background:var(--card);border-top:.5px solid var(--sep);box-shadow:none}
.app .selbar[hidden]{display:none}
.app .selbar-info{display:flex;align-items:center;justify-content:space-between;gap:var(--sp-3);min-height:var(--tap)}
.app .selbar .n{flex:1 1 0;min-width:0;font-size:calc(15px * var(--ts,1));font-weight:600}
.app .selbar .link{flex:none;white-space:nowrap;font-weight:600}
.app .selbar .btn-row{padding:0;gap:var(--sp-2);flex-wrap:wrap}
.app .selbar .btn-row>.btn{flex:1 1 calc(96px * var(--ts,1));padding:0 var(--sp-2);overflow-wrap:normal;word-break:normal}
.app .page.con-selbar{padding-bottom:0}
.app .page.con-selbar .posta-lista{padding-bottom:var(--sp-3)}
/* stati: caricamento, vuoto ed errore uguali in tutte le schermate e nei moduli */
.app .msg,.app .cl-vuoto,.app .cs-msg,.app .cs-vuoto{background:var(--card);border-radius:var(--r-card);color:var(--sub);text-align:center}
.app .sheet .msg:not(.err){background:transparent}
.app .msg.err,.app .cs-err{background:var(--danger-bg);color:var(--danger-fg);border-radius:var(--r-card);font-weight:500}
.app .cl-lista,.app .cl-card{border-radius:var(--r-card)}
/* blocchi a scomparsa (Strumenti, ...): la scheda e' solo l'intestazione, il contenuto sta allineato alle altre liste */
.app .page>.blocco,.app .page>.blocco>.blocco-c{padding:0;background:transparent}
/* Casa: stesso margine laterale delle altre schermate e selettore stanze come i filtri */
.app .casa-corpo .cs{padding:0 0 var(--sp-6)}
.app .casa-corpo .cs-segwrap{margin:var(--sp-1) 0 var(--sp-2);padding:var(--sp-1) 0}
.app .cs-segwrap{-webkit-mask-image:linear-gradient(90deg,#000 calc(100% - 28px),transparent);mask-image:linear-gradient(90deg,#000 calc(100% - 28px),transparent)}
.app .cs-seg{height:var(--tap);border-radius:0;background:transparent;margin-right:28px}
.app .cs-segb{height:var(--tap);line-height:var(--tap);border-radius:var(--r-pill);background:var(--card)}
.app .cs-segb.on{background:var(--accent);color:var(--on-accent);box-shadow:none}
`;
