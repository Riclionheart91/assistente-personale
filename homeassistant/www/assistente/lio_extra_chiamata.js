/* "Chiamata" a Lio: voce continua a turni (ascolto -> penso -> parlo). Schermata in stile Muse sopra la chat.
   Il riconoscimento e' quello del browser (webkitSpeechRecognition); a Lio arriva solo il testo. La logica e' in lio_extra_voce_core.js. */
import * as C from "./lio_extra_voce_core.js";

export const CSS = `
.cm{position:absolute;inset:0;z-index:14;display:flex;flex-direction:column;align-items:center;background:var(--bg);color:var(--text);padding:calc(env(safe-area-inset-top,0px) + 14px) 18px calc(env(safe-area-inset-bottom,0px) + 18px)}
.cm[hidden]{display:none}
.cm .scena{flex:1;width:100%;min-height:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;cursor:pointer}
.cm .av{width:132px;height:132px;border-radius:50%;object-fit:cover;background:var(--card);box-shadow:0 0 0 8px color-mix(in srgb,var(--accent) 18%,transparent);transition:box-shadow .2s,transform .3s}
.cm[data-s=ascolto] .av{animation:cm-resp 3s ease-in-out infinite}
.cm[data-s=penso] .av{animation:cm-pensa 1.6s ease-in-out infinite;box-shadow:0 0 0 8px color-mix(in srgb,var(--accent) 35%,transparent)}
.cm[data-s=parlo] .av{animation:cm-parla .9s ease-in-out infinite;box-shadow:0 0 0 14px color-mix(in srgb,var(--accent) 30%,transparent)}
.cm[data-s=fermo] .av{filter:grayscale(1);opacity:.65}
@keyframes cm-resp{50%{transform:scale(1.04)}}@keyframes cm-pensa{50%{opacity:.6}}@keyframes cm-parla{40%{transform:scale(1.07)}70%{transform:scale(.98)}}
@media (prefers-reduced-motion:reduce){.cm .av{animation:none!important;transition:none}}
.cm .nome{font-weight:700;font-size:calc(22px * var(--ts,1))}
.cm .stato{font-size:calc(18px * var(--ts,1));font-weight:650;text-align:center;min-height:26px}
.cm .mic{display:flex;align-items:center;gap:8px;font-size:calc(13px * var(--ts,1));color:var(--sub);min-height:20px}
.cm .mic i{width:10px;height:10px;border-radius:50%;background:#d64545;animation:cm-led 1.2s ease-in-out infinite}
.cm .mic.off i{background:var(--sub);animation:none;opacity:.5}
@keyframes cm-led{50%{opacity:.3}}
@media (prefers-reduced-motion:reduce){.cm .mic i{animation:none}}
.cm .testo{width:100%;max-width:420px;min-height:44px;text-align:center;color:var(--sub);font-size:calc(15px * var(--ts,1));line-height:1.35}
.cm .avviso{width:100%;max-width:420px;background:var(--card);border-radius:var(--r-card,20px);padding:12px 14px;display:flex;flex-direction:column;gap:8px;font-size:calc(14px * var(--ts,1));line-height:1.35}
.cm .avviso[hidden]{display:none}
.cm .barra{display:flex;gap:12px;align-items:center;justify-content:center;padding-top:10px;flex-wrap:wrap}
.cm .bt{min-width:56px;height:56px;border-radius:var(--r-pill,28px);border:none;background:var(--chip);color:var(--chip-fg);font-weight:700;padding:0 16px;font-size:calc(15px * var(--ts,1))}
.cm .bt.fine{background:#d64545;color:#fff}.cm .bt[aria-pressed=true]{background:var(--accent);color:var(--on-accent,#fff)}
.cm .imp{position:absolute;left:0;right:0;bottom:0;z-index:15;background:var(--card);border-radius:var(--r-sheet,28px) var(--r-sheet,28px) 0 0;padding:16px 18px calc(env(safe-area-inset-bottom,0px) + 16px);display:flex;flex-direction:column;gap:12px;box-shadow:0 -8px 30px rgba(0,0,0,.35)}
.cm-mini{position:absolute;left:50%;transform:translateX(-50%);top:calc(env(safe-area-inset-top,0px) + 8px);z-index:14;display:flex;align-items:center;gap:8px;border:none;border-radius:var(--r-pill,22px);padding:8px 14px;background:var(--accent);color:var(--on-accent,#fff);font-weight:700;box-shadow:0 6px 20px rgba(0,0,0,.35);max-width:calc(100% - 28px)}
.cm-mini[hidden]{display:none}
.cm-mini i{width:9px;height:9px;border-radius:50%;background:currentColor;flex:none}
.cm-imp-card{display:flex;flex-direction:column;gap:12px}
.cm-imp-card label{display:flex;align-items:center;justify-content:space-between;gap:10px}
.cm-imp-card select,.cm-imp-card input[type=range]{max-width:55%;background:var(--field);color:var(--text);border:none;border-radius:10px;padding:8px}
.cm-imp-card .nota{color:var(--sub);font-size:calc(13px * var(--ts,1));line-height:1.35}
`;

export const NOTA_PRIVACY = "Il riconoscimento vocale lo fa il browser del telefono (secondo le regole di Apple o Google). A Lio arriva solo il testo trascritto, mai l'audio. Password, codici, carte e IBAN non si dettano: non vengono inviati.";

const prova = (f) => { try { return f(); } catch (e) { return undefined; } };
const LS = (k) => prova(() => localStorage.getItem(k)) || null;

export function nomeAssistente(p) {
  let n = "";
  try { n = (p && p._personalizzazione && p._personalizzazione.nome) || LS("lio_nome") || ""; } catch (e) { n = ""; }
  n = String(n).replace(/[<>]/g, "").trim().slice(0, 24);
  return n || "Lio";
}
const urlAvatar = () => prova(() => new URL("icon-180.png", import.meta.url).href) || "icon-180.png";

/* Impostazioni della voce continua: velocita', voce, prova e nota sulla privacy. Usata in Impostazioni e dentro la chiamata. */
export function costruisciImpostazioni(h, contenitore, W) {
  const win = W || (typeof window !== "undefined" ? window : {});
  let imp = C.leggiImp();
  const ss = win.speechSynthesis;
  const voci = ((ss && ss.getVoices && ss.getVoices()) || []).filter((v) => /^it/i.test(v.lang || ""));
  const sel = h("select", { "aria-label": "Voce di Lio" }, h("option", { value: "" }, "Automatica (la migliore)"), voci.map((v) => h("option", { value: v.voiceURI }, v.name)));
  sel.value = imp.voce;
  const vel = h("input", { type: "range", min: "0.7", max: "1.5", step: "0.05", "aria-label": "Velocit\u00E0 della voce" }); vel.value = String(imp.vel);
  const salva = () => { imp = C.salvaImp({ vel: Number(vel.value), voce: sel.value }); };
  sel.addEventListener("change", salva);
  vel.addEventListener("input", salva);
  const testa = h("button", { class: "btn", type: "button" }, "Prova la voce");
  testa.addEventListener("click", () => {
    prova(() => {
      if (!ss || !win.SpeechSynthesisUtterance) return;
      ss.cancel();
      const u = new win.SpeechSynthesisUtterance("Ciao, sono Lio. Questa \u00E8 la mia voce.");
      u.lang = "it-IT"; u.rate = imp.vel;
      const v = C.scegliVoce(ss.getVoices() || [], imp.voce); if (v) u.voice = v;
      ss.speak(u);
    });
  });
  const card = h("div", { class: "cm-imp-card" },
    h("label", {}, h("span", { text: "Voce" }), sel),
    h("label", {}, h("span", { text: "Velocit\u00E0" }), vel),
    testa,
    h("div", { class: "nota", role: "note", text: NOTA_PRIVACY }));
  contenitore.appendChild(card);
  return card;
}

/* Riga in Impostazioni > Assistente */
export function montaImpostazioni(p, h, box) {
  box.appendChild(h("div", { class: "eyebrow", text: "Chiamata a voce continua" }));
  costruisciImpostazioni(h, box);
}

/* Apre la chiamata. p = pannello, h = costruttore DOM, o = { bus, call, toast, W }. Ritorna { chiudi, mostra, riduci } o null. */
export function apri(p, h, o) {
  const W = o.W || (typeof window !== "undefined" ? window : {});
  if (p._chiamata) { p._chiamata.mostra(); return p._chiamata; }
  const bus = o.bus;
  if (!bus || !bus.api) { if (o.toast) o.toast("Apri prima la chat per chiamare Lio."); return null; }
  if (p._voceSchermo) { if (o.toast) o.toast("Chiudi prima la conversazione a voce."); return null; }
  const doc = W.document || document;
  const SR = W.SpeechRecognition || W.webkitSpeechRecognition || null;
  const nome = nomeAssistente(p);
  let vivo = true, minimizzata = false, wake = null, tm = null, ultimoUtente = "";

  const root = h("div", { class: "cm", role: "dialog", "aria-modal": "true", "aria-label": "Chiamata con " + nome, "data-s": "fermo" });
  const av = h("img", { class: "av", alt: nome, src: urlAvatar(), width: "132", height: "132" });
  const stato = h("div", { class: "stato", role: "status", "aria-live": "polite" });
  const micInd = h("div", { class: "mic off", role: "status", "aria-live": "polite" }, h("i", { "aria-hidden": "true" }), h("span", { text: "Microfono spento" }));
  const testo = h("div", { class: "testo", "aria-live": "polite" });
  const avviso = h("div", { class: "avviso", role: "alert", hidden: "" });
  const scena = h("div", { class: "scena", "aria-label": "Tocca per interrompermi" }, av, h("div", { class: "nome", text: nome }), stato, micInd, testo);
  const bMuto = h("button", { class: "bt", type: "button", "aria-pressed": "false", "aria-label": "Muto microfono" }, "Muto");
  const bRiduci = h("button", { class: "bt", type: "button", "aria-label": "Riduci e torna alla chat" }, "Riduci");
  const bVoce = h("button", { class: "bt", type: "button", "aria-label": "Impostazioni della voce" }, "Voce");
  const bFine = h("button", { class: "bt fine", type: "button", "aria-label": "Termina la chiamata" }, "Termina");
  root.appendChild(scena);
  root.appendChild(avviso);
  root.appendChild(h("div", { class: "barra" }, bMuto, bRiduci, bVoce, bFine));
  const mini = h("button", { class: "cm-mini", type: "button", hidden: "", "aria-label": "Torna alla chiamata con " + nome }, h("i", { "aria-hidden": "true" }), h("span", { class: "mt", text: "In chiamata" }));
  const host = p.shadowRoot || doc.body;
  if (p.shadowRoot && !p._cssChiamata) { p._cssChiamata = true; const st = doc.createElement("style"); st.textContent = CSS; p.shadowRoot.appendChild(st); }
  host.appendChild(root); host.appendChild(mini);

  const svuota = (n) => { while (n.firstChild) n.removeChild(n.firstChild); };

  const base = {
    manda: (t) => { if (!bus.api || !bus.api.manda) throw new Error("chat chiusa"); ultimoUtente = t; return bus.api.manda(t); },
    onTesto: (t) => { testo.textContent = t; },
    onCambio: (s) => disegna(s),
  };
  /* chiamata continua (prova): se e' pronta la sessione e' quella con microfono sempre aperto, altrimenti la solita a turni */
  const sess = (typeof o.continua === "function" && prova(() => o.continua(base))) || C.creaSessione({
    SR, ss: W.speechSynthesis, Utt: W.SpeechSynthesisUtterance,
    pausaMic: /iP(hone|ad|od)/.test((W.navigator && W.navigator.userAgent) || "") || (/Macintosh/.test((W.navigator && W.navigator.userAgent) || "") && (W.navigator.maxTouchPoints || 0) > 1),
    manda: (t) => { if (!bus.api || !bus.api.manda) throw new Error("chat chiusa"); ultimoUtente = t; return bus.api.manda(t); },
    imp: () => C.leggiImp(),
    onTesto: (t) => { testo.textContent = t; },
    onCambio: (s) => disegna(s),
  });

  function disegna(s) {
    if (!vivo) return;
    root.setAttribute("data-s", s.stato);
    const etichetta = C.testoStato(s.stato, { muto: s.muto || (s.stato === "ascolto" && !s.micAcceso), fase: s.stato === "ascolto" && s.micAcceso ? s.fase : "" });
    stato.textContent = etichetta;
    micInd.className = "mic" + (s.micAcceso ? "" : " off");
    micInd.lastChild.textContent = s.micAcceso ? "Microfono acceso" : "Microfono spento";
    if (s.stato === "penso") testo.textContent = ultimoUtente ? "\u201C" + ultimoUtente + "\u201D" : "";
    else if (s.stato === "parlo") testo.textContent = "";
    else if (!s.interim && s.stato === "ascolto" && !s.fase) testo.textContent = "";
    bMuto.setAttribute("aria-pressed", s.muto ? "true" : "false");
    mini.lastChild.textContent = "In chiamata \u00B7 " + etichetta;
    svuota(avviso);
    if (s.messaggio) {
      avviso.hidden = false; avviso.removeAttribute("hidden");
      avviso.appendChild(h("div", { text: s.messaggio }));
      if (s.attiva && !s.micAcceso && !s.muto && SR) avviso.appendChild(h("button", { class: "btn primary", type: "button", onclick: () => sess.riprendi() }, "Riprendi il microfono"));
      if (!SR) avviso.appendChild(h("button", { class: "btn", type: "button", onclick: () => chiudi() }, "Torna alla chat"));
    } else { avviso.hidden = true; avviso.setAttribute("hidden", ""); }
  }

  /* risposte di Lio dalla chat: il pannello le legge gia' per la chat normale, qui le leggo io (il pannello tace durante la chiamata) */
  const vecchio = bus.fn;
  bus.fn = (e) => {
    if (e && e.t === "lio") sess.risposta(e);
    else if (e && e.t === "utente" && e.testo && !ultimoUtente) ultimoUtente = e.testo;
  };

  /* lavori in background: la fase sotto l'avatar e l'annuncio quando cambiano */
  const sonda = async () => {
    if (!vivo) return;
    try { const r = await o.call("agente_lavori", {}); sess.lavori((r && (r.lavori || r.items)) || []); } catch (e) { /* senza elenco lavori la chiamata funziona uguale */ }
    if (vivo) tm = setTimeout(sonda, 3000);
  };

  /* schermo bloccato o app in secondo piano: microfono spento, si riprende solo con un tocco */
  const vis = () => { if (doc.hidden) sess.sfondo(); else tieniAcceso(); };
  const tieniAcceso = async () => { try { if (W.navigator && W.navigator.wakeLock && !doc.hidden) wake = await W.navigator.wakeLock.request("screen"); } catch (e) { wake = null; } };
  if (doc.addEventListener) doc.addEventListener("visibilitychange", vis);

  function riduci() { minimizzata = true; root.hidden = true; root.setAttribute("hidden", ""); mini.hidden = false; mini.removeAttribute("hidden"); }
  function mostra() { minimizzata = false; root.hidden = false; root.removeAttribute("hidden"); mini.hidden = true; mini.setAttribute("hidden", ""); }
  function chiudi() {
    if (!vivo) return;
    vivo = false; clearTimeout(tm);
    sess.termina();
    if (bus.fn) bus.fn = vecchio || null;
    if (doc.removeEventListener) doc.removeEventListener("visibilitychange", vis);
    try { if (wake && wake.release) wake.release(); } catch (e) { /* ok */ }
    prova(() => root.remove()); prova(() => mini.remove());
    p._chiamata = null;
  }

  scena.addEventListener("click", () => { sess.interrompi(); });
  bMuto.addEventListener("click", () => { const s = sess.stato(); if (s.attiva && !s.micAcceso && !s.muto) sess.riprendi(); else sess.muto(!s.muto); });
  bRiduci.addEventListener("click", riduci);
  mini.addEventListener("click", mostra);
  bFine.addEventListener("click", chiudi);
  bVoce.addEventListener("click", () => {
    const aperto = prova(() => root.querySelector(".imp"));
    if (aperto) { aperto.remove(); return; }
    const foglio = h("div", { class: "imp" });
    costruisciImpostazioni(h, foglio, W);
    foglio.appendChild(h("button", { class: "btn primary", type: "button", onclick: () => foglio.remove() }, "Fatto"));
    root.appendChild(foglio);
  });

  p._chiamata = { chiudi, mostra, riduci, sess, minimizzata: () => minimizzata, root, mini };
  /* il tocco che ha aperto la chiamata e' l'unico consenso: il microfono parte qui e mai da solo */
  sess.avvia();
  disegna(sess.stato());
  tieniAcceso();
  tm = setTimeout(sonda, 400);
  return p._chiamata;
}
