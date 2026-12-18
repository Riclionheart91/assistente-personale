/* Lio: banner "Nuova versione disponibile" + impostazione "Dimensione testo". Modulo senza dipendenze, DOM-light. */

/* ---------- Dimensione testo ---------- */
export const CHIAVE_DIM_TESTO = "lio_dim_testo";
export const DIMENSIONI_TESTO = [
  { id: "auto", etichetta: "Automatica", ts: null },
  { id: "piccolo", etichetta: "Piccolo", ts: 0.9 },
  { id: "medio", etichetta: "Medio", ts: 1 },
  { id: "grande", etichetta: "Grande", ts: 1.2 },
  { id: "molto-grande", etichetta: "Molto grande", ts: 1.4 },
];
const stor = (s) => s || (typeof globalThis.localStorage !== "undefined" ? globalThis.localStorage : null);

export function leggiDimensioneTesto(storage) {
  try { const v = stor(storage).getItem(CHIAVE_DIM_TESTO); return DIMENSIONI_TESTO.some((d) => d.id === v) ? v : "auto"; } catch (e) { return "auto"; }
}
export function salvaDimensioneTesto(id, storage) {
  if (!DIMENSIONI_TESTO.some((d) => d.id === id)) id = "auto";
  try { stor(storage).setItem(CHIAVE_DIM_TESTO, id); } catch (e) { /* storage non disponibile */ }
  return id;
}
/* Imposta --ts su host (l'elemento del pannello). Per "auto" chiama autoFn (es. () => this._scalaTesto()) e non tocca --ts. Ritorna il valore o null. */
export function applicaDimensioneTesto(host, id, autoFn) {
  const d = DIMENSIONI_TESTO.find((x) => x.id === id) || DIMENSIONI_TESTO[0];
  if (d.ts == null) { try { if (autoFn) autoFn(); } catch (e) { /* ok */ } return null; }
  try { if (host && host.style && host.style.setProperty) host.style.setProperty("--ts", String(d.ts)); } catch (e) { /* ok */ }
  return d.ts;
}
/* Riga di impostazione: etichetta + 5 bottoni. onScelta(id) viene chiamata dopo salvataggio (e dopo applica, se host dato). */
export function creaSelettoreDimensioneTesto(doc, { host, autoFn, storage, onScelta } = {}) {
  const riga = doc.createElement("div"); riga.className = "dim-testo";
  const lbl = doc.createElement("div"); lbl.className = "lbl"; lbl.textContent = "Dimensione testo"; riga.appendChild(lbl);
  const gruppo = doc.createElement("div"); gruppo.setAttribute("role", "group"); gruppo.setAttribute("aria-label", "Dimensione testo"); riga.appendChild(gruppo);
  const bottoni = [];
  const segna = (id) => bottoni.forEach((b) => { const on = b._id === id; b.setAttribute("aria-pressed", on ? "true" : "false"); b.className = "chip" + (on ? " on" : ""); });
  DIMENSIONI_TESTO.forEach((d) => {
    const b = doc.createElement("button"); b.setAttribute("type", "button"); b._id = d.id; b.textContent = d.etichetta;
    b.addEventListener("click", () => { salvaDimensioneTesto(d.id, storage); applicaDimensioneTesto(host, d.id, autoFn); segna(d.id); if (onScelta) onScelta(d.id); });
    gruppo.appendChild(b); bottoni.push(b);
  });
  segna(leggiDimensioneTesto(storage));
  return riga;
}

/* ---------- Aggiornamento ---------- */
export const INTERVALLO_MS = 120000;
export const SECONDI_CONTO = 20;

export function versioneDa(dati) {
  if (dati == null) return null;
  if (typeof dati === "string" || typeof dati === "number") return String(dati);
  const v = dati.versione != null ? dati.versione : dati.version;
  return v == null ? null : String(v);
}
export const eNuova = (corrente, remota) => !!corrente && !!remota && corrente !== remota;
export const puoRicaricare = ({ online, inSospeso }) => online !== false && !inSospeso;

/* Legge versione.json (no-cache). Ritorna { versione } oppure { errore }. Mai eccezioni. */
export async function leggiVersione(fetchFn, url = "versione.json") {
  try {
    const r = await fetchFn(url + (url.includes("?") ? "&" : "?") + "t=" + Date.now(), { cache: "no-store" });
    if (!r || !r.ok) return { errore: "http" };
    const v = versioneDa(await r.json());
    return v ? { versione: v } : { errore: "vuota" };
  } catch (e) { return { errore: "rete" }; }
}

/* opzioni: doc, host (dove appendere il banner), fetchFn, url, versioneCorrente (se assente: la prima lettura fa da base),
   inSospeso() -> bool (invio in corso, bozze, upload...), online() -> bool, ricarica(), timer {setInterval, clearInterval},
   intervalloMs, secondi. */
export function creaAggiornatore(o = {}) {
  const doc = o.doc || globalThis.document;
  const fetchFn = o.fetchFn || ((...a) => globalThis.fetch(...a));
  const url = o.url || "versione.json";
  const online = o.online || (() => globalThis.navigator ? globalThis.navigator.onLine !== false : true);
  const inSospeso = o.inSospeso || (() => false);
  const ricarica = o.ricarica || (() => globalThis.location.reload());
  const T = o.timer || { setInterval: (f, ms) => setInterval(f, ms), clearInterval: (h) => clearInterval(h) };
  const secondiTot = o.secondi || SECONDI_CONTO;
  const st = { corrente: o.versioneCorrente || null, banner: null, testo: null, conto: null, restanti: 0, tick: null, poll: null, ricaricato: false };

  const chiudiConto = () => { if (st.conto != null) { T.clearInterval(st.conto); st.conto = null; } };
  const scrivi = () => {
    if (!st.testo) return;
    const ok = puoRicaricare({ online: online(), inSospeso: inSospeso() });
    st.testo.textContent = st.restanti > 0 ? "Aggiorno tra " + st.restanti + " s" : (ok ? "Aggiorno..." : "Aggiorno appena possibile");
  };
  const fai = () => {
    if (st.ricaricato || !puoRicaricare({ online: online(), inSospeso: inSospeso() })) { scrivi(); return false; }
    st.ricaricato = true; chiudiConto(); ricarica(); return true;
  };
  const mostra = () => {
    if (st.banner) return st.banner;
    const b = doc.createElement("div"); b.className = "banner-aggiorna"; b.setAttribute("role", "status");
    const t = doc.createElement("span"); t.className = "t"; t.textContent = "Nuova versione disponibile";
    const c = doc.createElement("span"); c.className = "conto";
    const btn = doc.createElement("button"); btn.setAttribute("type", "button"); btn.textContent = "Aggiorna ora";
    btn.addEventListener("click", () => { st.restanti = 0; if (!fai()) st.conto = st.conto != null ? st.conto : T.setInterval(tic, 1000); });
    b.appendChild(t); b.appendChild(c); b.appendChild(btn);
    st.banner = b; st.testo = c; st.restanti = secondiTot; scrivi();
    if (o.host) o.host.appendChild(b);
    st.conto = T.setInterval(tic, 1000);
    return b;
  };
  /* Ogni secondo: scala il conto; a zero ricarica solo se online e senza azioni in sospeso, altrimenti aspetta e riprova. */
  function tic() {
    if (st.restanti > 0) st.restanti -= 1;
    if (st.restanti <= 0) fai(); else scrivi();
  }
  const nascondi = () => { chiudiConto(); if (st.banner && st.banner.parentNode) st.banner.parentNode.removeChild(st.banner); st.banner = null; st.testo = null; };

  async function controlla() {
    if (st.ricaricato || st.banner || !online()) return { stato: st.banner ? "banner" : "offline" };
    const r = await leggiVersione(fetchFn, url);
    if (r.errore) return { stato: "errore" };
    if (!st.corrente) { st.corrente = r.versione; return { stato: "base", versione: r.versione }; }
    if (eNuova(st.corrente, r.versione)) { mostra(); return { stato: "nuova", versione: r.versione }; }
    return { stato: "uguale" };
  }
  return {
    controlla, mostra, nascondi, ora: fai, stato: st,
    avvia() { if (st.poll == null) { controlla(); st.poll = T.setInterval(controlla, o.intervalloMs || INTERVALLO_MS); } },
    ferma() { if (st.poll != null) T.clearInterval(st.poll); st.poll = null; chiudiConto(); },
  };
}
