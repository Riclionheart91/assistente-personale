/* Conversazione a voce a tutto schermo. Non ha un motore suo: ascolta gli eventi del motore vocale gia' presente nella chat
   (registrazione -> Whisper in casa -> risposta -> voce del telefono) e li mostra. L'audio non viene salvato e non va mai
   agli altoparlanti di casa. Funzioni pure in alto (testabili senza browser), schermata in fondo. */

const LS = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { /* storage non disponibile */ } return null; };

export const STATI = {
  fermo: "Premi il microfono per parlare",
  attesa: "Ti ascolto",
  registra: "Ti sento\u2026",
  pensa: "Sto pensando\u2026",
  cerca: "Sto cercando\u2026",
  risponde: "Ti rispondo",
  muto: "Microfono spento",
};

/* testo di stato: lavori in corso => "sto cercando", muto prevale sull'ascolto */
export function testoStato(stato, opz) {
  const o = opz || {};
  if (o.muto && (stato === "attesa" || stato === "registra" || stato === "fermo")) return STATI.muto;
  if (stato === "pensa" && o.lavori > 0) return STATI.cerca;
  return STATI[stato] || STATI.fermo;
}

/* Prima di leggere a voce alta: numeri lunghi (IBAN, carte, codici fiscali, telefoni) si omettono. */
export function mascheraParlato(t) {
  let s = String(t == null ? "" : t);
  s = s.replace(/\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{2,4}){4,8}\b/g, "un IBAN che trovi a schermo");
  s = s.replace(/\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b/gi, "un codice fiscale che trovi a schermo");
  s = s.replace(/\b(?:\d[ -]?){12,19}\b/g, "un numero che trovi a schermo");
  s = s.replace(/\d{6,}/g, "un numero che trovi a schermo");
  return s;
}

/* "sì"/"no" detto a voce (o scritto). Ritorna "si", "no" o null. Frasi ambigue => null. */
export function rilevaSiNo(t) {
  const s = String(t || "").toLowerCase().replace(/[.,!?;:]/g, " ").replace(/\s+/g, " ").trim();
  if (!s || s.split(" ").length > 6) return null;
  const si = /^(s[i\u00EC]|certo|ok|va bene|confermo|conferma|procedi|vai|esatto|d'accordo)(?![a-z\u00E0-\u00F9])/.test(s);
  const no = /^(no|annulla|stop|ferma|lascia stare|non farlo|niente)(?![a-z\u00E0-\u00F9])/.test(s);
  if (si && no) return null;
  return si ? "si" : no ? "no" : null;
}

/* Mai confermare a voce: se la risposta chiede un tocco (scrivere, inviare, soldi, serrature) serve la conferma a schermo. */
export function serveConfermaASchermo(r) {
  return !!(r && r.tocco);
}

/* La risposta finisce con una domanda a cui si risponde sì/no? */
export function chiedeSiNo(t) {
  const s = String(t || "").trim();
  return /\?\s*$/.test(s) && s.length < 220;
}

export const IMPOSTAZIONI_DEFAULT = { voce: "", vel: 1.02, suoni: true, vibra: true, maschera: true, eco: true };
export function pulisciImpostazioni(x) {
  const o = Object.assign({}, IMPOSTAZIONI_DEFAULT, x && typeof x === "object" ? x : {});
  let v = Number(o.vel); if (!isFinite(v)) v = IMPOSTAZIONI_DEFAULT.vel;
  o.vel = Math.min(1.5, Math.max(0.7, v));
  o.voce = typeof o.voce === "string" ? o.voce.slice(0, 200) : "";
  ["suoni", "vibra", "maschera", "eco"].forEach((k) => { o[k] = !!o[k]; });
  return o;
}
export function leggiImpostazioni() {
  let x = null;
  try { x = JSON.parse(LS("lio_voce_imp") || "null"); } catch (e) { x = null; }
  return pulisciImpostazioni(x);
}
export function salvaImpostazioni(x) { const o = pulisciImpostazioni(x); LS("lio_voce_imp", JSON.stringify(o)); return o; }

/* Nome dell'assistente: dalle personalizzazioni se ci sono, altrimenti "Lio". Mai dipendere da altri moduli. */
export function nomeAssistente(p) {
  let n = "";
  try { n = (p && p._personalizzazione && p._personalizzazione.nome) || LS("lio_nome") || ""; } catch (e) { n = ""; }
  n = String(n).replace(/[<>]/g, "").trim().slice(0, 24);
  return n || "Lio";
}

export const CSS = `
.vz{position:absolute;inset:0;z-index:12;display:flex;flex-direction:column;align-items:center;background:var(--bg);color:var(--text);padding:calc(env(safe-area-inset-top,0px) + 14px) 18px calc(env(safe-area-inset-bottom,0px) + 18px)}
.vz .top{width:100%;display:flex;align-items:center;justify-content:space-between;gap:8px}
.vz .nome{font-weight:700;font-size:calc(17px * var(--ts,1))}
.vz .lavoro{min-height:30px;border-radius:var(--r-pill);padding:4px 12px;background:var(--chip);color:var(--chip-fg);font-size:calc(13px * var(--ts,1));font-weight:600}
.vz .scena{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;width:100%;min-height:0}
.vz .orb{width:150px;height:150px;border-radius:50%;border:none;padding:0;cursor:pointer;background:radial-gradient(circle at 35% 30%,color-mix(in srgb,var(--accent) 55%,#fff),var(--accent) 60%,color-mix(in srgb,var(--accent) 60%,#000));box-shadow:0 0 0 calc(10px + var(--lv,0) * 60px) color-mix(in srgb,var(--accent) 22%,transparent);transition:box-shadow .12s,transform .3s}
.vz[data-s=attesa] .orb{animation:vz-resp 3s ease-in-out infinite}
.vz[data-s=registra] .orb{transform:scale(calc(1 + var(--lv,0) * .5))}
.vz[data-s=pensa] .orb{animation:vz-gira 1.6s linear infinite;border-radius:42% 58% 55% 45%}
.vz[data-s=risponde] .orb{animation:vz-parla .9s ease-in-out infinite}
.vz[data-m=muto] .orb{filter:grayscale(1);opacity:.6;animation:none}
@keyframes vz-resp{50%{transform:scale(1.06)}}@keyframes vz-gira{to{transform:rotate(360deg)}}@keyframes vz-parla{40%{transform:scale(1.1)}70%{transform:scale(.97)}}
@media (prefers-reduced-motion:reduce){.vz .orb{animation:none!important;transition:none}}
.vz .stato{font-size:calc(20px * var(--ts,1));font-weight:650;text-align:center}
.vz .sub{color:var(--sub);font-size:calc(14px * var(--ts,1));text-align:center;min-height:20px}
.vz .trascr{width:100%;max-height:30vh;overflow:auto;display:flex;flex-direction:column;gap:6px}
.vz .trascr div{border-radius:var(--r-ctl);padding:8px 12px;max-width:88%;font-size:calc(15px * var(--ts,1));line-height:1.35}
.vz .trascr .u{align-self:flex-end;background:var(--chip);color:var(--chip-fg)}.vz .trascr .l{align-self:flex-start;background:var(--card)}
.vz .conf{width:100%;background:var(--card);border-radius:var(--r-card);padding:12px;display:flex;flex-direction:column;gap:8px}
.vz .conf .r{display:flex;gap:8px}.vz .conf button{flex:1}
.vz .barra{display:flex;gap:14px;align-items:center;justify-content:center;padding-top:10px}
.vz .bt{min-width:56px;height:56px;border-radius:var(--r-pill);border:none;background:var(--chip);color:var(--chip-fg);font-weight:700;padding:0 16px;font-size:calc(15px * var(--ts,1))}
.vz .bt.fine{background:#d64545;color:#fff}.vz .bt[aria-pressed=true]{background:var(--accent);color:var(--on-accent,#fff)}
.vz .imp{position:absolute;left:0;right:0;bottom:0;background:var(--card);border-radius:var(--r-sheet) var(--r-sheet) 0 0;padding:16px 18px calc(env(safe-area-inset-bottom,0px) + 16px);display:flex;flex-direction:column;gap:12px;z-index:13;box-shadow:0 -8px 30px rgba(0,0,0,.35)}
.vz .imp label{display:flex;align-items:center;justify-content:space-between;gap:10px}.vz .imp select,.vz .imp input[type=range]{max-width:55%;background:var(--field);color:var(--text);border:none;border-radius:10px;padding:8px}
.vz .imp input[type=checkbox]{width:24px;height:24px;accent-color:var(--accent)}
`;

/* segnali leggeri per chi non guarda lo schermo */
function segnale(imp, tipo) {
  try {
    if (imp.vibra && navigator.vibrate) navigator.vibrate(tipo === "fine" ? [60, 40, 60] : 40);
    if (imp.suoni) {
      const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return;
      const ac = new AC(), o = ac.createOscillator(), g = ac.createGain();
      o.frequency.value = tipo === "fine" ? 880 : 520; g.gain.value = 0.04;
      o.connect(g); g.connect(ac.destination); o.start(); o.stop(ac.currentTime + 0.12);
      setTimeout(() => { try { ac.close(); } catch (e) { /* ok */ } }, 400);
    }
  } catch (e) { /* segnale facoltativo */ }
}

/* Apre la schermata. p = pannello, h = costruttore DOM, o = { bus, call, toast }. Ritorna { chiudi }. */
export function apri(p, h, o) {
  const bus = o.bus, api = bus && bus.api;
  if (!bus || !api || p._voceSchermo) return null;
  const imp = leggiImpostazioni();
  const st = { stato: api.attiva() ? "attesa" : "fermo", muto: false, lavori: 0, lavoriPrima: null, parlando: false, tocco: null, scelte: [], siNo: false };
  const nome = nomeAssistente(p);
  const root = h("div", { class: "vz", role: "dialog", "aria-modal": "true", "aria-label": "Conversazione a voce con " + nome });
  const orb = h("button", { class: "orb", "aria-label": "Tocca per interrompere la mia voce" });
  const stato = h("div", { class: "stato", role: "status", "aria-live": "polite" });
  const sub = h("div", { class: "sub" });
  const lavoro = h("div", { class: "lavoro", role: "status", "aria-live": "polite", style: "display:none" });
  const trascr = h("div", { class: "trascr", "aria-live": "polite" });
  const zonaConf = h("div");
  const bMuto = h("button", { class: "bt", "aria-pressed": "false" }, "Muto");
  const bImp = h("button", { class: "bt", "aria-label": "Impostazioni voce" }, "Voce");
  const bScrivi = h("button", { class: "bt" }, "Scrivi");
  const bFine = h("button", { class: "bt fine", "aria-label": "Termina la conversazione" }, "Fine");
  root.appendChild(h("div", { class: "top" }, h("div", { class: "nome" }, nome), lavoro));
  root.appendChild(h("div", { class: "scena" }, orb, stato, sub, trascr, zonaConf));
  root.appendChild(h("div", { class: "barra" }, bMuto, bImp, bScrivi, bFine));
  const host = p.shadowRoot || document.body;
  host.appendChild(root);
  p._voceSchermo = root;
  if (!p._cssVoce && p.shadowRoot) { p._cssVoce = true; const s = document.createElement("style"); s.textContent = CSS; p.shadowRoot.appendChild(s); }

  const ridisegna = () => {
    root.setAttribute("data-s", st.stato); root.setAttribute("data-m", st.muto ? "muto" : "");
    stato.textContent = testoStato(st.stato, { muto: st.muto, lavori: st.lavori });
    sub.textContent = st.tocco ? "Serve il tuo tocco qui sotto" : st.parlando ? "Tocca la sfera per farmi tacere" : "";
    if (st.lavori > 0) { lavoro.style.display = ""; lavoro.textContent = st.lavori === 1 ? "1 lavoro in corso" : st.lavori + " lavori in corso"; } else lavoro.style.display = "none";
    while (zonaConf.firstChild) zonaConf.removeChild(zonaConf.firstChild);
    if (st.tocco) {
      zonaConf.appendChild(h("div", { class: "conf" }, h("div", { text: "Conferma: " + (st.tocco.etichetta || "azione") }),
        h("div", { class: "r" },
          h("button", { class: "btn primary", onclick: () => { st.tocco = null; ridisegna(); api.manda("s\u00EC, conferma"); } }, "Conferma"),
          h("button", { class: "btn", onclick: () => { st.tocco = null; ridisegna(); api.manda("no, annulla"); } }, "Annulla"))));
    } else if (st.siNo || st.scelte.length) {
      const r = h("div", { class: "conf" }, h("div", { class: "r" }));
      const riga = r.firstChild;
      if (st.siNo) { riga.appendChild(h("button", { class: "btn", onclick: () => { st.siNo = false; api.manda("s\u00EC"); } }, "S\u00EC")); riga.appendChild(h("button", { class: "btn", onclick: () => { st.siNo = false; api.manda("no"); } }, "No")); }
      st.scelte.forEach((x) => riga.appendChild(h("button", { class: "btn", onclick: () => { st.scelte = []; api.manda(x.invia || x.testo || String(x)); } }, x.testo || String(x))));
      zonaConf.appendChild(r);
    }
  };
  const riga = (cl, t) => { trascr.appendChild(h("div", { class: cl, text: t })); trascr.scrollTop = trascr.scrollHeight; };

  bus.fn = (e) => {
    if (e.t === "stato") { st.stato = e.v; if (e.v === "fermo" || e.v === "attesa") st.parlando = false; ridisegna(); }
    else if (e.t === "livello") root.style.setProperty("--lv", String(Math.min(1, e.v * 8)));
    else if (e.t === "utente") { riga("u", e.testo); st.siNo = false; }
    else if (e.t === "lio") {
      riga("l", imp.maschera ? mascheraParlato(e.testo) : e.testo);
      st.tocco = serveConfermaASchermo(e) ? e.tocco : null;
      st.scelte = Array.isArray(e.scelte) ? e.scelte : [];
      st.siNo = !st.tocco && !st.scelte.length && chiedeSiNo(e.testo);
      ridisegna();
    } else if (e.t === "parla") { st.parlando = !!e.v; ridisegna(); }
  };

  /* lavori in corso: stesso elenco della chat; segnale leggero quando uno parte o finisce */
  let vivo = true;
  const sonda = async () => {
    if (!vivo) return;
    try {
      const r = await o.call("agente_lavori", {});
      const lista = (r && (r.lavori || r.items)) || [];
      const n = lista.filter((x) => x && (x.stato === "in_corso" || x.stato === "in_coda")).length;
      if (st.lavoriPrima !== null && n !== st.lavori) segnale(imp, n > st.lavori ? "inizio" : "fine");
      st.lavoriPrima = n; st.lavori = n; ridisegna();
    } catch (e) { /* senza elenco lavori la schermata funziona uguale */ }
    if (vivo) tm = setTimeout(sonda, 3000);
  };
  let tm = setTimeout(sonda, 500);

  let wake = null;
  const tieniAcceso = async () => { try { if (navigator.wakeLock) wake = await navigator.wakeLock.request("screen"); } catch (e) { wake = null; } };
  tieniAcceso();
  /* iOS: in una PWA l'audio si ferma con lo schermo spento / app in secondo piano. Lo dico, non lo fingo. */
  const vis = () => {
    if (document.hidden) { api.fine(); sub.textContent = "In pausa: tocca il microfono per riprendere"; st.stato = "fermo"; ridisegna(); }
    else tieniAcceso();
  };
  document.addEventListener("visibilitychange", vis);

  const chiudi = () => {
    vivo = false; clearTimeout(tm); bus.fn = null;
    document.removeEventListener("visibilitychange", vis);
    try { if (wake) wake.release(); } catch (e) { /* ok */ }
    api.interrompi(); api.fine(); api.muto(false);
    try { root.remove(); } catch (e) { /* gia' via */ }
    p._voceSchermo = null;
  };
  orb.addEventListener("click", () => { if (st.parlando) api.interrompi(); else if (!api.attiva()) api.avvia(); });
  bMuto.addEventListener("click", () => { st.muto = !st.muto; api.muto(st.muto); bMuto.setAttribute("aria-pressed", String(st.muto)); ridisegna(); });
  bFine.addEventListener("click", chiudi);
  bScrivi.addEventListener("click", chiudi);   // si torna alla chat scritta, che e' sotto
  bImp.addEventListener("click", () => {
    if (root.querySelector(".imp")) { root.querySelector(".imp").remove(); return; }
    const voci = ((window.speechSynthesis && window.speechSynthesis.getVoices()) || []).filter((v) => /^it/i.test(v.lang || ""));
    const sel = h("select", { "aria-label": "Voce" }, h("option", { value: "" }, "Automatica (la migliore)"), voci.map((v) => h("option", { value: v.voiceURI }, v.name)));
    sel.value = imp.voce;
    const vel = h("input", { type: "range", min: "0.7", max: "1.5", step: "0.05", "aria-label": "Velocit\u00E0" }); vel.value = String(imp.vel);
    const chk = (k, t) => { const c = h("input", { type: "checkbox" }); c.checked = !!imp[k]; c.addEventListener("change", () => { imp[k] = c.checked; salvaImpostazioni(imp); }); return h("label", {}, h("span", { text: t }), c); };
    const prova = h("button", { class: "btn", onclick: () => { try { const s = window.speechSynthesis; s.cancel(); const u = new SpeechSynthesisUtterance("Ciao, sono " + nome + ". Questa \u00E8 la mia voce."); u.lang = "it-IT"; const v = voci.find((x) => x.voiceURI === sel.value); if (v) u.voice = v; u.rate = imp.vel; s.speak(u); } catch (e) { /* ok */ } } }, "Prova la voce");
    sel.addEventListener("change", () => { imp.voce = sel.value; salvaImpostazioni(imp); });
    vel.addEventListener("input", () => { imp.vel = Number(vel.value); salvaImpostazioni(imp); });
    root.appendChild(h("div", { class: "imp" }, h("label", {}, h("span", { text: "Voce" }), sel), h("label", {}, h("span", { text: "Velocit\u00E0" }), vel),
      chk("suoni", "Suono quando un lavoro parte o finisce"), chk("vibra", "Vibrazione"), chk("maschera", "Non leggere numeri lunghi a voce"), prova,
      h("button", { class: "btn primary", onclick: () => root.querySelector(".imp").remove() }, "Fatto")));
  });

  ridisegna();
  if (!api.attiva()) api.avvia();
  return { chiudi };
}
