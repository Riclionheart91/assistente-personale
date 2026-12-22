/* Stato a livelli dei lavori: parte PURA (niente DOM, niente rete), speculare a appdaemon/apps/mail_assistant/stato_lavoro.py.
   Livello 1: emoji + 2-4 parole · livello 2: frase breve con progresso · livello 3: passi eseguiti / in corso (log mascherato).
   Stati: coda, lavoro, attesa, pausa, finito, errore. */

export const STATI = ["coda", "lavoro", "attesa", "pausa", "finito", "errore"];
const DA_LAVORO = { in_coda: "coda", in_corso: "lavoro", serve_te: "attesa", in_pausa: "pausa", finito: "finito", errore: "errore", annullato: "finito" };
export const EMOJI = { ricerca: "🔎", analisi: "📊", compito: "🧩", acquisto: "🛒", naviga: "🌐", spesa: "🛒" };
export const ETICHETTE = { coda: "In coda", lavoro: "Ci sto lavorando", attesa: "Aspetto te", pausa: "In pausa", finito: "Fatto", errore: "Qualcosa non va" };
export const MAX_FRASE = 80;
export const INTERVALLO = 2000;   // ms: al massimo un aggiornamento visibile ogni 2 s

const RE_URL = /(?:https?:\/\/|www\.)([^\s/?#]+)[^\s]*/gi;
const RE_EMAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g;
const RE_IBAN = /\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b/g;
const RE_NUM = /(?<![\w,.])\d(?:[\s-]?\d){8,}(?!\w)/g;
const RE_COD = /\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{24,}\b/g;
const RE_SEG = /\b(?:password|passwd|pwd|token|secret|chiave|otp|pin|cvv|codice)\s*[:=]\s*\S+/gi;

export function taglia(t, n) {
  t = String(t == null ? "" : t).trim();
  if (t.length <= n) return t;
  let c = t.slice(0, n - 1);
  if (c.includes(" ")) c = c.slice(0, c.lastIndexOf(" "));
  return c.replace(/[ ,;:.\-·]+$/, "") + "…";
}

/* niente dati sensibili nel log: URL ridotti al dominio, e-mail, IBAN, numeri lunghi, codici e segreti */
export function maschera(testo, limite = 120) {
  let t = String(testo == null ? "" : testo).split(/\s+/).filter(Boolean).join(" ");
  t = t.replace(RE_SEG, "[riservato]").replace(RE_URL, (m, d) => d.toLowerCase().split("@").pop().split(":")[0] + "/…")
    .replace(RE_EMAIL, "[e-mail]").replace(RE_IBAN, "[conto]").replace(RE_NUM, "[numero]").replace(RE_COD, "[codice]");
  return taglia(t, limite);
}

export function statoDi(job) {
  if (!job || typeof job !== "object") return null;
  return DA_LAVORO[job.stato] || (STATI.includes(job.stato) ? job.stato : null);
}

export function azioni(job, stato) {
  const st = stato || statoDi(job);
  const pausabile = job && job.tipo === "compito";
  if (st === "attesa") return [{ id: "apri", testo: "Apri e scegli" }, { id: "annulla", testo: "Annulla" }];
  if (st === "coda" || st === "lavoro") return (pausabile ? [{ id: "pausa", testo: "Pausa" }] : []).concat([{ id: "annulla", testo: "Annulla" }]);
  if (st === "pausa") return [{ id: "riprendi", testo: "Riprendi" }, { id: "annulla", testo: "Annulla" }];
  return [];
}

export function narra(job, evento, dati = {}) {
  job = job || {};
  const titolo = maschera(job.titolo, 50);
  if (evento === "inizio") {
    const f = { ricerca: "Mi metto a cercare: ", analisi: "Comincio ad analizzare: ", compito: "Parto con: ", acquisto: "Confronto i prezzi: " }[job.tipo];
    if (job.tipo === "naviga") return "Apro la pagina e la leggo";
    if (job.tipo === "spesa") return "Preparo la spesa";
    return taglia((f || "Ci sto lavorando: ") + titolo, MAX_FRASE);
  }
  if (evento === "avanzamento") {
    const passo = maschera(dati.passo || job.passo_corrente, 60);
    const pct = dati.pct !== undefined ? dati.pct : job.progresso;
    const sfx = Number.isInteger(pct) && pct > 0 && pct < 100 ? " · " + pct + "%" : "";
    return taglia((passo || "Vado avanti") + sfx, MAX_FRASE);
  }
  if (evento === "scelta") return taglia(maschera(dati.testo, 60) || "Mi serve una tua scelta per continuare", MAX_FRASE);
  if (evento === "pausa") return "Sono in pausa: riprendo quando vuoi";
  if (evento === "fine") return taglia(titolo ? "Fatto: " + titolo : "Ho finito", MAX_FRASE);
  if (evento === "errore") { const m = maschera(dati.motivo || job.errore, 55); return taglia(m ? "Non ci sono riuscito: " + m : "Non ci sono riuscito, riprova", MAX_FRASE); }
  return "";
}

/* i tre livelli: se il server li manda (job.stato_lavoro) li usa, ma li ri-maschera; altrimenti li calcola dal lavoro grezzo */
export function livelli(job) {
  const st = statoDi(job);
  if (!st) return null;
  const sl = job.stato_lavoro;
  if (sl && typeof sl === "object" && STATI.includes(sl.stato)) {
    return { stato: sl.stato, l1: maschera(sl.l1, 60), l2: maschera(sl.l2, MAX_FRASE), progresso: Number(sl.progresso) || 0,
      l3: (Array.isArray(sl.l3) ? sl.l3 : []).slice(-12).map((x) => ({ t: maschera(x && x.t, 70), s: ["fatto", "corso", "attesa", "errore"].includes(x && x.s) ? x.s : "fatto" })),
      azioni: Array.isArray(sl.azioni) ? sl.azioni.filter((a) => a && ["apri", "pausa", "riprendi", "annulla"].includes(a.id)).map((a) => ({ id: a.id, testo: String(a.testo || "").slice(0, 24) })) : azioni(job, sl.stato) };
  }
  const ic = EMOJI[job.tipo] || "✨";
  const passo = maschera(job.passo_corrente, 60);
  const pct = typeof job.progresso === "number" ? job.progresso : 0;
  const ann = job.stato === "annullato";
  let l1 = st === "lavoro" && passo ? passo.split(" ").slice(0, 4).join(" ") : (st === "finito" && ann ? "Fermato" : ETICHETTE[st]);
  l1 = ic + " " + l1.replace(/[.…]+$/, "");
  const fp = maschera(job.frase_progresso, MAX_FRASE);
  let l2;
  if (st === "lavoro") l2 = fp || narra(job, "avanzamento", { passo, pct: Math.trunc(pct) });
  else if (st === "attesa") l2 = fp || narra(job, "scelta");
  else if (st === "coda") l2 = job.titolo ? taglia("In coda: " + maschera(job.titolo, 50), MAX_FRASE) : "In coda: parto a breve";
  else if (st === "pausa") l2 = narra(job, "pausa");
  else if (st === "errore") l2 = narra(job, "errore");
  else l2 = ann ? "Lavoro fermato da te" : (fp || narra(job, "fine"));
  let l3 = (job.passi_fatti || []).map((x) => ({ t: maschera(x, 70), s: "fatto" }))
    .concat((job.narrazione || []).filter((x) => x && x.t).map((x) => ({ t: maschera(x.t, 70), s: "fatto" })));
  if (st === "lavoro" && passo && !(l3.length && l3[l3.length - 1].t === passo)) l3.push({ t: passo, s: "corso" });
  else if (l3.length && st === "lavoro") l3[l3.length - 1].s = "corso";
  if (st === "attesa") l3.push({ t: "Aspetto una tua scelta o conferma", s: "attesa" });
  else if (st === "pausa") l3.push({ t: "In pausa", s: "attesa" });
  else if (st === "coda") l3.push({ t: "In coda: parto a breve", s: "attesa" });
  else if (st === "errore") l3.push({ t: maschera(job.errore, 70) || "Non è riuscito", s: "errore" });
  else if (st === "finito") l3.push({ t: ann ? "Fermato" : "Finito", s: "fatto" });
  return { stato: st, l1, l2, l3: l3.slice(-12), azioni: azioni(job, st), progresso: Math.max(0, Math.min(100, Math.trunc(pct))) };
}

/* lavoro da mostrare: in corso, poi in attesa di te, poi in pausa, poi in coda; se non c'e' nulla di attivo, l'esito (finito/errore) degli ultimi 2 minuti */
export function sceglilavoro(lavori, ora = Date.now()) {
  const l = (lavori || []).filter((x) => x && typeof x === "object");
  const att = ["in_corso", "serve_te", "in_pausa", "in_coda"].map((s) => l.find((x) => x.stato === s)).find(Boolean);
  if (att) return att;
  const rec = l.filter((x) => (x.stato === "finito" || x.stato === "errore") && ora - Date.parse(x.aggiornato || "") < 120000)
    .sort((a, b) => Date.parse(b.aggiornato) - Date.parse(a.aggiornato));
  return rec[0] || null;
}

/* limita gli aggiornamenti visibili: al massimo uno ogni `ms`; i passi rapidi si accorpano (vale l'ultimo). orologio e timer sono iniettabili. */
export function creaLimitatore(applica, { ms = INTERVALLO, ora = () => Date.now(), setT = (f, d) => setTimeout(f, d), clearT = (t) => clearTimeout(t) } = {}) {
  let ultimo = -Infinity, pronto = null, timer = null, ultimoVal = null;
  const emetti = (v) => { ultimo = ora(); pronto = null; timer = null; ultimoVal = v; applica(v); };
  return {
    invia(v, urgente) {
      /* cambi di stato (attesa, finito, errore) passano subito: nessuno deve aspettare per sapere che serve lui */
      if (urgente || ora() - ultimo >= ms) { if (timer) clearT(timer); emetti(v); return true; }
      pronto = v;
      if (!timer) timer = setT(() => { if (pronto !== null) emetti(pronto); }, Math.max(0, ms - (ora() - ultimo)));
      return false;
    },
    ultimo: () => ultimoVal,
    annulla() { if (timer) clearT(timer); timer = null; pronto = null; },
  };
}

/* la sessione della spesa assistita (vista di acquisti_spesa_stato) come lavoro */
export function daSpesa(v) {
  if (!v || typeof v !== "object" || !v.stato) return null;
  const voci = (v.voci || []).filter((x) => x && typeof x === "object");
  const tot = voci.length, fatte = voci.filter((x) => x.stato !== "da_cercare").length;
  const car = v.carrello || {};
  const parz = car.pezzi && car.totale_txt ? car.totale_txt : "";
  let stato = { lista: "serve_te", lavoro: "in_corso", scelta: "serve_te", riepilogo: "finito" }[v.stato] || "in_corso";
  if (v.errore) stato = "errore";
  const fase = String(v.riga_stato || "").split(" · ")[0];
  let fr = "";
  if (stato === "in_corso" && tot) fr = "Controllo " + fatte + " " + (fatte === 1 ? "prodotto" : "prodotti") + " su " + tot + (parz ? " · totale parziale " + parz : "");
  else if (stato === "serve_te") fr = (v.stato === "scelta" && tot ? "Scegli tra le opzioni: " + tot + " prodotti" : "Controlla la lista e conferma") + (parz ? " · parziale " + parz : "");
  else if (stato === "finito") fr = "Carrello pronto" + (parz ? " · totale " + parz : "") + ": lo paghi tu";
  const FASI = ["Leggo l'inventario", "Cerco le offerte", "Confronto i prezzi", "Aggiungo al carrello", "Verifico il carrello"];
  const fn = Number(v.fase_n) || 0, ft = Number(v.fasi_tot) || 0;
  return { id: "spesa", tipo: "spesa", titolo: "Spesa assistita", stato, passo_corrente: stato === "in_corso" ? fase : "",
    progresso: ft && stato === "in_corso" ? Math.trunc(100 * fn / ft) : (stato === "finito" ? 100 : 0), frase_progresso: fr, errore: v.errore || "",
    passi_fatti: v.stato === "lavoro" ? FASI.slice(0, Math.max(0, fn - 1)) : (v.stato === "riepilogo" ? FASI : []) };
}
