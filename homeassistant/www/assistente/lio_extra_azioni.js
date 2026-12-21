/* Lio extra: foglio azioni FAB, "Da valutare", Impostazioni stile Volley, onboarding.
 * Modulo senza dipendenze: tutto il testo passa da textContent. Riceve `doc` (document). */

export const CSS_EXTRA = `
.xs-ov{position:fixed;inset:0;background:var(--overlay);z-index:60;display:flex;align-items:flex-end;justify-content:center}
.xs-sheet{background:var(--card);width:100%;max-width:640px;border-radius:var(--r-sheet) var(--r-sheet) 0 0;padding:8px 16px calc(20px + env(safe-area-inset-bottom));display:flex;flex-direction:column;gap:10px;transition:transform .2s;touch-action:none}
.xs-grab{width:40px;height:5px;border-radius:var(--r-pill);background:var(--tabsep);margin:0 auto 4px}
.xs-sheet h2{margin:2px 4px 4px;font-size:calc(20px * var(--ts,1))}
.xs-ico{flex:none;width:36px;height:36px;border-radius:var(--r-pill);display:inline-flex;align-items:center;justify-content:center;font-size:calc(18px * var(--ts,1));background:var(--tint-bg);color:var(--tint-fg)}
.xs-chev{flex:none;color:var(--sub);font-size:calc(18px * var(--ts,1))}
.xs-set{display:flex;flex-direction:column;gap:14px;padding:8px 0 24px}
.xs-big{font-size:calc(34px * var(--ts,1));font-weight:800;margin:4px 4px 0}
.xs-prof{flex-direction:row;align-items:center;gap:14px}
.xs-mono{flex:none;width:56px;height:56px;border-radius:var(--r-pill);background:var(--accent);color:var(--on-accent);display:flex;align-items:center;justify-content:center;font-size:calc(22px * var(--ts,1));font-weight:700}
.xs-gl{margin:0 4px -6px;font-size:calc(12px * var(--ts,1));font-weight:650;letter-spacing:.06em;text-transform:uppercase;color:var(--sub)}
.xs-badge{flex:none;border-radius:var(--r-pill);padding:2px 8px;font-size:calc(12px * var(--ts,1));font-weight:650;background:var(--warn-bg);color:var(--warn-fg)}
.xs-badge.rosso{background:var(--danger-bg);color:var(--danger-fg)}
.xs-dots{display:flex;gap:6px;justify-content:center}
.xs-dots i{width:8px;height:8px;border-radius:4px;background:var(--tabsep)}.xs-dots i.on{background:var(--accent)}
`;

export const AZIONI_FAB = [
  { id: "spesa", icona: "€", titolo: "Soldi", desc: "Controlla e approva le spese" },
  { id: "nota", icona: "✎", titolo: "Nota", desc: "Appunta un pensiero o un'idea" },
  { id: "attivita", icona: "✓", titolo: "Attività", desc: "Aggiungi qualcosa da fare" },
  { id: "scansiona", icona: "⎙", titolo: "Scansiona documento", desc: "Fotografa e archivia un documento" },
  { id: "chiedi", icona: "✦", titolo: "Chiedi a Lio", desc: "Fai una domanda o dai un comando" },
];

function el(doc, tag, cls, text) {
  const n = doc.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = String(text);
  return n;
}
function rigaIcona(doc, { icona, titolo, desc, colore, onClick, freccia = true, badge }) {
  const r = el(doc, "button", "row");
  r.setAttribute("type", "button");
  const i = el(doc, "span", "xs-ico", icona);
  if (colore) { i.style.background = colore; i.style.color = "#fff"; }
  r.appendChild(i);
  const m = el(doc, "span", "m");
  m.appendChild(el(doc, "span", "tt", titolo));
  if (desc) m.appendChild(el(doc, "span", "ss", desc));
  r.appendChild(m);
  if (badge) r.appendChild(el(doc, "span", "xs-badge" + (badge.rosso ? " rosso" : ""), badge.testo));
  if (freccia) r.appendChild(el(doc, "span", "xs-chev", "›"));
  if (onClick) r.addEventListener("click", onClick);
  return r;
}

/* (1) Foglio azioni FAB. Ritorna {el, close}. Trascinando in basso oltre `soglia` px si chiude. */
export function fabSheet(doc, { azioni = AZIONI_FAB, onAzione, onChiudi, soglia = 80 } = {}) {
  const ov = el(doc, "div", "xs-ov");
  ov.setAttribute("role", "dialog");
  ov.setAttribute("aria-modal", "true");
  const sh = el(doc, "div", "xs-sheet");
  let chiuso = false;
  const close = () => { if (chiuso) return; chiuso = true; if (ov.parentNode) ov.parentNode.removeChild(ov); if (onChiudi) onChiudi(); };
  sh.appendChild(el(doc, "div", "xs-grab"));
  sh.appendChild(el(doc, "h2", "", "Cosa vuoi fare?"));
  const lista = el(doc, "div", "list");
  for (const a of azioni) lista.appendChild(rigaIcona(doc, { ...a, freccia: false, onClick: () => { close(); if (onAzione) onAzione(a.id); } }));
  sh.appendChild(lista);
  let y0 = null, dy = 0;
  sh.addEventListener("pointerdown", (e) => { y0 = e.clientY; dy = 0; });
  sh.addEventListener("pointermove", (e) => {
    if (y0 == null) return;
    dy = Math.max(0, e.clientY - y0);
    sh.style.transform = "translateY(" + dy + "px)";
  });
  const fine = () => { if (y0 == null) return; const d = dy; y0 = null; dy = 0; if (d >= soglia) close(); else sh.style.transform = ""; };
  sh.addEventListener("pointerup", fine);
  sh.addEventListener("pointercancel", fine);
  ov.addEventListener("click", (e) => { if (e.target === ov) close(); });
  ov.appendChild(sh);
  return { el: ov, close };
}

/* (2) Da valutare. Dati puri in ingresso, nessun accesso a rete. */
const GIORNO = 86400000;
export function costruisciDaValutare({ scadenze = [], mail = [], budget = [], now = Date.now(), giorniScadenza = 7, giorniMail = 3 } = {}) {
  const out = [];
  for (const s of scadenze) {
    const g = Math.ceil((new Date(s.data).getTime() - now) / GIORNO);
    if (Number.isFinite(g) && g <= giorniScadenza) out.push({ tipo: "scadenza", id: s.id, titolo: s.titolo, sotto: g < 0 ? "Scaduta da " + (-g) + " g" : g === 0 ? "Scade oggi" : "Scade tra " + g + " g", rosso: g <= 0, peso: g });
  }
  for (const m of mail) {
    const g = Math.floor((now - new Date(m.data).getTime()) / GIORNO);
    if (!m.risposto && g >= giorniMail) out.push({ tipo: "mail", id: m.id, titolo: m.oggetto, sotto: (m.da || "") + " · senza risposta da " + g + " g", rosso: g >= giorniMail * 2, peso: 100 - g });
  }
  for (const b of budget) {
    if (b.speso > b.limite) out.push({ tipo: "budget", id: b.id, titolo: b.nome, sotto: "Sforato di " + Math.round(b.speso - b.limite) + " €", rosso: true, peso: -1000 });
  }
  return out.sort((a, b) => a.peso - b.peso);
}
export const CADENZE = { off: 0, ogni_giorno: 1, ogni_3_giorni: 3, ogni_settimana: 7 };
export function daValutareDovuto(cadenza, ultimaVista, now = Date.now()) {
  const g = CADENZE[cadenza] ?? 1;
  if (!g) return false;
  return !ultimaVista || now - ultimaVista >= g * GIORNO;
}
const ICONE_TIPO = { scadenza: ["⏰", "#D9822B"], mail: ["✉", "#0F6E64"], budget: ["€", "#C4372C"] };
export function renderDaValutare(doc, voci, { onApri, max = 5 } = {}) {
  if (!voci.length) return null;
  const sec = el(doc, "div", "sec");
  const h = el(doc, "div", "sec-h");
  h.appendChild(el(doc, "span", "eyebrow", "Da valutare"));
  h.appendChild(el(doc, "span", "eyebrow", voci.length));
  sec.appendChild(h);
  const l = el(doc, "div", "list");
  for (const v of voci.slice(0, max)) {
    const [icona, colore] = ICONE_TIPO[v.tipo] || ["•", "#566662"];
    l.appendChild(rigaIcona(doc, { icona, colore, titolo: v.titolo, desc: v.sotto, onClick: () => onApri && onApri(v) }));
  }
  sec.appendChild(l);
  return sec;
}

/* (3) Impostazioni. gruppi: [{titolo, voci:[{id, icona, colore, titolo, desc?, valore?}]}] */
export function monogramma(nome) {
  const p = String(nome || "").trim().split(/\s+/).filter(Boolean);
  return ((p[0] || "L")[0] + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase();
}
export function impostazioni(doc, { profilo = {}, gruppi = [], onVoce, onIndietro, onProfilo } = {}) {
  const root = el(doc, "div", "xs-set");
  if (onIndietro) { const b = el(doc, "button", "back", "‹ Indietro"); b.setAttribute("type", "button"); b.addEventListener("click", onIndietro); root.appendChild(b); }
  root.appendChild(el(doc, "h1", "xs-big", "Impostazioni"));
  const card = el(doc, "button", "card xs-prof");
  card.setAttribute("type", "button");
  card.appendChild(el(doc, "span", "xs-mono", monogramma(profilo.nome)));
  const m = el(doc, "span", "m");
  m.appendChild(el(doc, "span", "tt", profilo.nome || "Il tuo profilo"));
  if (profilo.email) m.appendChild(el(doc, "span", "ss", profilo.email));
  card.appendChild(m);
  card.appendChild(el(doc, "span", "xs-chev", "›"));
  if (onProfilo) card.addEventListener("click", onProfilo);
  root.appendChild(card);
  for (const g of gruppi) {
    root.appendChild(el(doc, "div", "xs-gl", g.titolo));
    const l = el(doc, "div", "list");
    for (const v of g.voci) l.appendChild(rigaIcona(doc, { ...v, desc: v.valore || v.desc, onClick: () => onVoce && onVoce(v.id) }));
    root.appendChild(l);
  }
  return root;
}

/* (4) Onboarding primo avvio. */
export const PASSI_ONBOARDING = [
  { id: "posta", icona: "✉", titolo: "Collega la posta", desc: "Lio legge le mail e ti avvisa di quelle senza risposta", azione: "Collega" },
  { id: "conti", icona: "€", titolo: "Collega i conti", desc: "Spese e budget sempre aggiornati", azione: "Collega" },
  { id: "notifiche", icona: "🔔", titolo: "Attiva le notifiche", desc: "Scadenze e promemoria al momento giusto", azione: "Attiva" },
];
const CHIAVE = "lio_onboarding_v1";
export function onboardingDaFare(storage) { try { return !storage.getItem(CHIAVE); } catch (e) { return false; } }
export function onboardingFatto(storage) { try { storage.setItem(CHIAVE, "1"); } catch (e) { /* ignora */ } }
export function onboarding(doc, { passi = PASSI_ONBOARDING, onPasso, onFine } = {}) {
  const ov = el(doc, "div", "xs-ov");
  ov.setAttribute("role", "dialog");
  const sh = el(doc, "div", "xs-sheet");
  const fatti = new Set();
  const fine = () => { if (ov.parentNode) ov.parentNode.removeChild(ov); if (onFine) onFine([...fatti]); };
  sh.appendChild(el(doc, "h2", "", "Benvenuto in Lio"));
  sh.appendChild(el(doc, "p", "ss", "Tre passaggi, tutti facoltativi."));
  const l = el(doc, "div", "list");
  for (const p of passi) {
    const r = rigaIcona(doc, { ...p, freccia: false, badge: { testo: p.azione } });
    r.addEventListener("click", () => { fatti.add(p.id); r.setAttribute("aria-checked", "true"); if (onPasso) onPasso(p.id); });
    l.appendChild(r);
  }
  sh.appendChild(l);
  const b = el(doc, "button", "link", "Inizia");
  b.setAttribute("type", "button");
  b.addEventListener("click", fine);
  sh.appendChild(b);
  ov.appendChild(sh);
  return { el: ov, close: fine, fatti };
}
