/* Voce continua ("Chiamata"): logica pura, senza DOM. Testabile con SpeechRecognition e speechSynthesis finti.
   A turni, come un walkie-talkie continuo: ascolto -> penso -> parlo -> ascolto. Non e' full-duplex.
   Nessun audio lascia il telefono verso Lio: il riconoscimento e' quello del browser, a Lio arriva solo il testo. */

/* ---------- testi ---------- */
export const MSG = {
  sensibile: "Questo non lo scrivo in chat: usa la finestra protetta.",
  nonSupportato: "Qui il riconoscimento vocale non \u00E8 disponibile. Puoi dettare con il microfono della tastiera di iPhone, oppure aprire Lio in Safari.",
  negato: "Il microfono non \u00E8 consentito. Abilitalo nelle impostazioni del telefono, poi tocca il microfono per riprovare.",
  nessunMic: "Non trovo nessun microfono.",
  rete: "Il riconoscimento vocale non risponde. Controlla la connessione e riprova.",
  instabile: "Il microfono si ferma di continuo. Tocca per riprovare.",
  silenzio: "Microfono spento dopo 2 minuti di silenzio. Tocca per riprendere.",
  sfondo: "In pausa. Tocca il microfono per riprendere.",
};

export const STATI = { fermo: "Microfono spento", ascolto: "Ascolto", penso: "Penso", parlo: "Parlo" };

/* Testo della riga di stato sotto l'avatar. Con un lavoro in corso, e senza altro da dire, mostra la fase del lavoro. */
export function testoStato(stato, opz) {
  const o = opz || {};
  if (stato === "ascolto" && o.muto) return STATI.fermo;
  if (stato === "ascolto" && o.fase) return "Lavoro: " + o.fase;
  return STATI[stato] || STATI.fermo;
}

/* ---------- macchina a stati ---------- */
/* Ritorna il nuovo stato. Eventi: avvia, frase, risposta, fineParlato, interrompi, ferma, termina. Stato sconosciuto => fermo. */
export function transizione(stato, evento) {
  const s = STATI[stato] ? stato : "fermo";
  switch (evento) {
    case "avvia": return s === "fermo" ? "ascolto" : s;
    case "frase": return s === "fermo" ? "fermo" : "penso";
    case "risposta": return s === "fermo" ? "fermo" : "parlo";
    case "fineParlato": return s === "parlo" ? "ascolto" : s;
    case "interrompi": return s === "parlo" ? "ascolto" : s;
    case "senzaRisposta": return s === "penso" ? "ascolto" : s;
    case "ferma": case "termina": return "fermo";
    default: return s;
  }
}

/* ---------- pulizia del testo da leggere ---------- */
const RE_EMOJI = /[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{FE0F}\u{200D}\u{20E3}\u{2190}-\u{21FF}\u{2300}-\u{23FF}]/gu;

export function pulisciPerVoce(t) {
  let s = String(t == null ? "" : t);
  s = s.replace(/```[\s\S]*?```/g, " ");                       // blocchi di codice
  s = s.replace(/`([^`]*)`/g, "$1");
  s = s.replace(/!\[[^\]]*\]\([^)]*\)/g, " ");                 // immagini
  s = s.replace(/\[([^\]]+)\]\((?:[^)]*)\)/g, "$1");           // [testo](url) -> testo
  s = s.replace(/\b(?:https?:\/\/|www\.)\S+/gi, "un link a schermo");
  s = s.replace(/\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b/g, "un indirizzo a schermo");
  s = s.replace(/^\s{0,3}#{1,6}\s+/gm, "");                    // titoli
  s = s.replace(/^\s*(?:[-*+\u2022]|\d+[.)])\s+/gm, "");       // elenchi
  s = s.replace(/^\s*>\s?/gm, "");
  s = s.replace(/^\s*\|?[\s:|-]{3,}\|?\s*$/gm, " ");           // righe di tabella ---
  s = s.replace(/\|/g, ", ");
  s = s.replace(/(\*\*|__)(.*?)\1/g, "$2").replace(/(\*|_)([^*_\n]+)\1/g, "$2").replace(/~~(.*?)~~/g, "$1");
  s = s.replace(/[*_~#>]+/g, " ");
  s = s.replace(RE_EMOJI, "");
  /* dati che non si leggono a voce alta */
  s = s.replace(/\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{2,4}){4,8}\b/g, "un IBAN che trovi a schermo");
  s = s.replace(/\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b/gi, "un codice fiscale che trovi a schermo");
  s = s.replace(/\b(?:\d[ -]?){12,19}\b/g, "un numero che trovi a schermo");
  s = s.replace(/\d{6,}/g, "un numero che trovi a schermo");
  s = s.replace(/[ \t]+/g, " ").replace(/\s*\n\s*/g, "\n").replace(/\n{2,}/g, "\n").trim();
  return s;
}

/* Divide in frasi da dire una alla volta (la prima parte subito, il resto in coda). Frasi lunghe spezzate alle virgole. */
export function segmentaFrasi(testo, max) {
  const lim = max || 220;
  const t = String(testo == null ? "" : testo).replace(/\r/g, "").trim();
  if (!t) return [];
  const grezze = [];
  t.split(/\n+/).forEach((riga) => {
    const pezzi = riga.match(/[^.!?\u2026]+(?:[.!?\u2026]+(?=\s|$)|$)/g) || [riga];
    pezzi.forEach((x) => { const y = x.trim(); if (y) grezze.push(y); });
  });
  /* unisce i pezzi troppo corti ("Ok." "Sì.") a quello dopo; spezza i troppo lunghi */
  const out = [];
  let acc = "";
  const spingi = (x) => {
    if (x.length <= lim) { out.push(x); return; }
    let resto = x;
    while (resto.length > lim) {
      let i = resto.lastIndexOf(",", lim); if (i < lim / 3) i = resto.lastIndexOf(" ", lim); if (i < 1) i = lim;
      out.push(resto.slice(0, i + 1).trim()); resto = resto.slice(i + 1).trim();
    }
    if (resto) out.push(resto);
  };
  grezze.forEach((g) => {
    const cand = acc ? acc + " " + g : g;
    if (cand.length < 18 && g !== grezze[grezze.length - 1]) { acc = cand; return; }
    acc = ""; spingi(cand);
  });
  if (acc) spingi(acc);
  return out.filter((x) => /[\p{L}\p{N}]/u.test(x));
}

/* ---------- dati sensibili ---------- */
const RE_PAROLE = /\b(password|passcode|parola\s+d.ordine|\bpin\b|cvv2?|cvc2?|iban|codice\s+di\s+sicurezza|codice\s+segreto|numero\s+(?:della\s+|di\s+)?carta|carta\s+di\s+credito|scadenza\s+della\s+carta|otp)\b/i;

/* La risposta di Lio chiede un codice (SMS, verifica, due passaggi)? Serve a capire che il prossimo numero e' un codice. */
export function richiedeCodice(testoLio) {
  return /\b(codice|otp|pin|verifica in due passaggi|autenticazione|2fa)\b/i.test(String(testoLio || "")) && /\b(inserisci|dammi|dimmi|scrivi|mandami|inviami|serve|ti\s+(?:ho\s+)?mand|ricevut|arrivat|sms|inviato)\b/i.test(String(testoLio || ""));
}

/* Cifre dette a voce: "123456", "123 456", "1 2 3 4 5 6", "uno due tre ..." (le parole-cifra sono contate). */
const CIFRE_PAROLE = { zero: 0, uno: 1, una: 1, due: 2, tre: 3, quattro: 4, cinque: 5, sei: 6, sette: 7, otto: 8, nove: 9 };
export function contaCifre(t) {
  let n = 0, max = 0;
  String(t || "").toLowerCase().replace(/[,.;:\-]/g, " ").split(/\s+/).forEach((w) => {
    if (/^\d+$/.test(w)) { n += w.length; }
    else if (w in CIFRE_PAROLE) { n += 1; }
    else { n = 0; }
    if (n > max) max = n;
  });
  return max;
}

/* Ritorna { blocca, motivo }. ctx.chiestoCodice: l'ultima risposta di Lio chiedeva un codice. */
export function filtraSensibile(testo, ctx) {
  const t = String(testo || "");
  const c = ctx || {};
  if (RE_PAROLE.test(t)) return { blocca: true, motivo: "parola" };
  if (/\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{2,4}){4,8}\b/i.test(t) && /\d{2}\s?[A-Z0-9]{4}/i.test(t) && contaCifre(t) >= 8) return { blocca: true, motivo: "iban" };
  const cifre = contaCifre(t);
  if (cifre >= 12) return { blocca: true, motivo: "carta" };
  if (c.chiestoCodice && cifre >= 4 && cifre <= 8) return { blocca: true, motivo: "codice" };
  if (cifre === 6 && /^\D*\d(?:[\s-]?\d){5}\D*$/.test(t.trim()) && !/\b(euro|minut|ore|giorni|%|\u20AC)\b/i.test(t)) return { blocca: true, motivo: "codice" };
  return { blocca: false, motivo: "" };
}

/* ---------- eco: la mia voce captata dal microfono ---------- */
const parole = (s) => String(s || "").toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter((w) => w.length > 1);
/* true se quasi tutto quello che il microfono ha sentito e' gia' nel testo che sto dicendo */
export function eEco(parlato, sentito) {
  const a = parole(sentito);
  if (!a.length) return true;
  const set = new Set(parole(parlato));
  if (!set.size) return false;
  const dentro = a.filter((w) => set.has(w)).length;
  return dentro / a.length >= 0.7;
}
/* una voce vera per interrompere: almeno due parole (o una lunga) e non e' eco */
export function interrompeLio(parlato, sentito) {
  const a = parole(sentito);
  if (!a.length) return false;
  if (a.length < 2 && a[0].length < 5) return false;
  return !eEco(parlato, sentito);
}

/* ---------- lavori in background ---------- */
const ATTIVI = ["in_corso", "in_coda", "serve_te"];
const ETICHETTE = { ricerca: "sto cercando", analisi: "sto analizzando", compito: "sto lavorando", acquisto: "confronto i prezzi" };
const togliEmoji = (s) => String(s || "").replace(RE_EMOJI, "").replace(/\s+/g, " ").trim();

/* fase da mostrare: prima il lavoro in corso, poi quello che aspetta te, poi in coda */
export function faseLavoro(lavori) {
  const l = (Array.isArray(lavori) ? lavori : []).filter((x) => x && ATTIVI.includes(x.stato));
  const j = l.find((x) => x.stato === "in_corso") || l.find((x) => x.stato === "serve_te") || l[0];
  if (!j) return "";
  if (j.stato === "serve_te") return "aspetto la tua scelta";
  const passo = togliEmoji(j.passo_corrente);
  return (passo || ETICHETTE[j.tipo] || "ci sto lavorando").slice(0, 50);
}

/* Cosa dire quando un lavoro cambia stato tra due letture. prima/dopo: elenchi di lavori. Ritorna una frase breve o "". */
export function annunciaLavori(prima, dopo) {
  if (!Array.isArray(prima)) return "";
  const vecchio = new Map(prima.filter(Boolean).map((j) => [j.id, j]));
  for (const j of (Array.isArray(dopo) ? dopo : [])) {
    if (!j || !vecchio.has(j.id)) continue;
    const v = vecchio.get(j.id);
    if (v.stato === j.stato) continue;
    if (j.stato === "serve_te") return "Mi serve una tua scelta: guarda lo schermo.";
    if (j.stato === "finito" && ATTIVI.includes(v.stato)) {
      if (j.tipo === "acquisto") return "Ho trovato delle opzioni: guarda lo schermo.";
      if (j.tipo === "ricerca") return "Ho finito la ricerca: guarda lo schermo.";
      if (j.tipo === "analisi") return "Ho finito l'analisi: guarda lo schermo.";
      return "Ho finito: guarda lo schermo.";
    }
    if (j.stato === "errore" && ATTIVI.includes(v.stato)) return "Un lavoro si \u00E8 fermato: guarda lo schermo.";
  }
  return "";
}

/* dopo la risposta: se c'e' da scegliere o confermare, lo dico */
export function codaRisposta(r) {
  if (r && r.tocco) return "Serve il tuo tocco per confermare.";
  if (r && Array.isArray(r.scelte) && r.scelte.length) return "Guarda lo schermo per scegliere.";
  return "";
}

/* ---------- impostazioni ---------- */
export const IMP_DEFAULT = { vel: 1.0, voce: "" };
export function pulisciImp(x) {
  const o = Object.assign({}, IMP_DEFAULT, x && typeof x === "object" ? x : {});
  let v = Number(o.vel); if (!isFinite(v)) v = IMP_DEFAULT.vel;
  o.vel = Math.min(1.5, Math.max(0.7, v));
  o.voce = typeof o.voce === "string" ? o.voce.slice(0, 200) : "";
  return { vel: o.vel, voce: o.voce };
}
export function leggiImp(st) {
  let x = null;
  try { x = JSON.parse((st || globalThis.localStorage).getItem("lio_chiamata_imp") || "null"); } catch (e) { x = null; }
  return pulisciImp(x);
}
export function salvaImp(x, st) {
  const o = pulisciImp(x);
  try { (st || globalThis.localStorage).setItem("lio_chiamata_imp", JSON.stringify(o)); } catch (e) { /* storage non disponibile */ }
  return o;
}

/* La voce italiana piu' naturale: prima le "Premium"/"Migliorate", mai le compatte. */
export function scegliVoce(voci, preferita) {
  const it = (voci || []).filter((x) => /^it/i.test(x.lang || ""));
  if (preferita) { const v = (voci || []).find((x) => x.voiceURI === preferita); if (v) return v; }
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
}

/* ---------- ascolto continuo (SpeechRecognition) ---------- */
/* o: { SR, lang, pausaMs, silenzioMs, onFrase(t), onInterim(t), onAttivo(bool), onErrore(codice), setT, clearT, now }
   start() va chiamato da un tocco dell'utente. Ritorna { start, stop, attivo }. */
export function creaAscolto(o) {
  const setT = o.setT || ((f, ms) => setTimeout(f, ms)), clearT = o.clearT || ((t) => clearTimeout(t)), now = o.now || (() => Date.now());
  const pausaMs = o.pausaMs == null ? 1200 : o.pausaMs, silenzioMs = o.silenzioMs == null ? 120000 : o.silenzioMs;
  let rec = null, attivo = false, buffer = "", interim = "", tPausa = null, tSil = null, tRiavvio = null, riavvii = [], erroriRete = 0;

  const azzeraSil = () => { clearT(tSil); tSil = silenzioMs > 0 ? setT(() => { chiudi("silenzio"); }, silenzioMs) : null; };
  const svuota = (abortisci) => {
    clearT(tPausa); tPausa = null;
    const t = (buffer + " " + interim).replace(/\s+/g, " ").trim();
    const eraInterim = !!interim.trim();
    buffer = ""; interim = "";
    if (eraInterim && abortisci && rec) { try { rec.abort(); } catch (e) { /* gia' fermo */ } }   // niente doppioni: il finale tardivo si butta
    if (t) { try { o.onFrase(t); } catch (e) { /* il chiamante non deve fermare l'ascolto */ } }
  };
  const chiudi = (motivo) => {
    const eraAttivo = attivo;
    attivo = false; clearT(tPausa); clearT(tSil); clearT(tRiavvio); buffer = ""; interim = "";
    const r = rec; rec = null;
    if (r) { r.onresult = r.onend = r.onerror = null; try { r.abort(); } catch (e) { /* ok */ } }
    if (eraAttivo && o.onAttivo) o.onAttivo(false);
    if (motivo && o.onErrore) o.onErrore(motivo);
  };
  const crea = () => {
    const r = new o.SR();
    r.lang = o.lang || "it-IT"; r.continuous = true; r.interimResults = true; r.maxAlternatives = 1;
    r.onresult = (ev) => {
      if (r !== rec) return;
      erroriRete = 0;
      let haFinale = false;
      interim = "";
      for (let i = ev.resultIndex; i < ev.results.length; i += 1) {
        const x = ev.results[i];
        const tr = x && x[0] ? x[0].transcript : "";
        if (x.isFinal) { buffer += (buffer ? " " : "") + tr.trim(); haFinale = true; } else interim += tr;
      }
      azzeraSil();
      const tot = (buffer + " " + interim).replace(/\s+/g, " ").trim();
      if (tot && o.onInterim) o.onInterim(tot);
      clearT(tPausa);
      if (tot) tPausa = setT(() => svuota(true), haFinale && !interim ? Math.min(pausaMs, 700) : pausaMs);
    };
    r.onerror = (ev) => {
      if (r !== rec) return;
      const e = ev && ev.error;
      if (e === "not-allowed" || e === "service-not-allowed") chiudi("negato");
      else if (e === "audio-capture") chiudi("nessunMic");
      else if (e === "network") { erroriRete += 1; if (erroriRete >= 3) chiudi("rete"); }
      /* no-speech / aborted: normale, riparte da onend */
    };
    r.onend = () => {
      if (r !== rec || !attivo) return;
      svuota(false);                       // quel che c'era si manda, poi si riparte
      const t = now();
      riavvii = riavvii.filter((x) => t - x < 10000); riavvii.push(t);
      if (riavvii.length > 6) { chiudi("instabile"); return; }
      clearT(tRiavvio);
      tRiavvio = setT(() => { if (attivo) avviaRec(); }, 250);
    };
    return r;
  };
  const avviaRec = () => {
    rec = crea();
    try { rec.start(); } catch (e) {
      /* "already started" o simili: un solo nuovo tentativo, poi errore */
      rec = null; chiudi("instabile");
    }
  };
  return {
    start() {
      if (!o.SR) { if (o.onErrore) o.onErrore("nonSupportato"); return false; }
      if (attivo) return true;
      attivo = true; riavvii = []; erroriRete = 0; buffer = ""; interim = "";
      azzeraSil(); avviaRec();
      if (attivo && o.onAttivo) o.onAttivo(true);
      return attivo;
    },
    stop() { chiudi(null); },
    attivo: () => attivo,
  };
}

/* ---------- lettura a voce (speechSynthesis) con coda ---------- */
/* o: { ss, Utt, imp(), setT, clearT, onInizio(), onVuota() } */
export function creaParlato(o) {
  const setT = o.setT || ((f, ms) => setTimeout(f, ms)), clearT = o.clearT || ((t) => clearTimeout(t));
  const coda = []; let inCorso = false, corrente = "", gen = 0, wd = null;
  const prossima = () => {
    if (inCorso) return;
    const t = coda.shift();
    if (t === undefined) { corrente = ""; if (o.onVuota) o.onVuota(); return; }
    const mia = gen;
    inCorso = true; corrente = t;
    if (o.onInizio) o.onInizio(t);
    const fine = () => { if (mia !== gen || !inCorso) return; clearT(wd); inCorso = false; prossima(); };
    try {
      const imp = (o.imp && o.imp()) || {};
      const u = new o.Utt(t);
      u.lang = "it-IT"; u.rate = imp.vel || 1; u.pitch = 1;
      const v = scegliVoce((o.ss.getVoices && o.ss.getVoices()) || [], imp.voce);
      if (v) u.voice = v;
      u.onend = u.onerror = fine;
      wd = setT(fine, 4000 + t.length * 90);   // la voce di sistema a volte non chiama mai onend
      o.ss.speak(u);
    } catch (e) { fine(); }
  };
  return {
    /* accoda un testo gia' pulito o grezzo: lo pulisce e lo divide in frasi */
    accoda(testo, grezzo) {
      const frasi = segmentaFrasi(grezzo === false ? testo : pulisciPerVoce(testo));
      if (!o.ss || !o.Utt) { return 0; }
      frasi.forEach((f) => coda.push(f));
      prossima();
      return frasi.length;
    },
    /* ferma subito: svuota la coda e taglia la frase in corso */
    ferma() {
      gen += 1; coda.length = 0; clearT(wd); const era = inCorso; inCorso = false; corrente = "";
      try { if (o.ss && o.ss.cancel) o.ss.cancel(); } catch (e) { /* ok */ }
      return era;
    },
    inCorso: () => inCorso || coda.length > 0,
    testo: () => (corrente + " " + coda.join(" ")).trim(),
  };
}

/* ---------- sessione: mette insieme ascolto, filtro, invio e voce ---------- */
/* o: { SR, ss, Utt, manda(testo)->Promise, onCambio(snap), onTesto(t) (interim), onMessaggio(msg), imp(), setT, clearT, now,
        silenzioMs, pausaMs } */
export function creaSessione(o) {
  const setT = o.setT || ((f, ms) => setTimeout(f, ms)), clearT = o.clearT || ((t) => clearTimeout(t)), now = o.now || (() => Date.now());
  const s = { stato: "fermo", muto: false, fase: "", attiva: false, micAcceso: false, messaggio: "", interim: "" };
  let chiestoCodice = false, fineParlato = 0, ultimoParlato = "", prima = null;
  let micSospeso = false;   // iPhone: con il microfono acceso la voce di sistema non si sente, quindi lo spengo mentre Lio parla e lo riaccendo dopo
  const cambia = () => { if (o.onCambio) o.onCambio(Object.assign({}, s)); };
  const imposta = (ev) => { const n = transizione(s.stato, ev); if (n !== s.stato) { s.stato = n; } cambia(); };
  const msg = (m) => { s.messaggio = m || ""; if (m && o.onMessaggio) o.onMessaggio(m); };

  const parlato = creaParlato({
    ss: o.ss, Utt: o.Utt, imp: o.imp, setT, clearT,
    onInizio: (t) => { if (o.pausaMic && !micSospeso && s.micAcceso) { micSospeso = true; ascolto.stop(); s.micAcceso = false; } ultimoParlato = (ultimoParlato + " " + t).slice(-600); if (s.attiva && s.stato !== "penso" && s.stato !== "parlo") { s.stato = "parlo"; cambia(); } },
    onVuota: () => { fineParlato = now(); if (micSospeso) { micSospeso = false; if (!s.muto && s.attiva) ascolto.start(); } if (s.stato === "parlo") { s.stato = s.micAcceso ? "ascolto" : "fermo"; } cambia(); },
  });

  const ascolto = creaAscolto({
    SR: o.SR, setT, clearT, now, silenzioMs: o.silenzioMs, pausaMs: o.pausaMs,
    onAttivo: (v) => { s.micAcceso = v; cambia(); },
    onInterim: (t) => {
      s.interim = t; s.messaggio = "";
      if (parlato.inCorso() && interrompeLio(parlato.testo() + " " + ultimoParlato, t)) { parlato.ferma(); ultimoParlato = ""; s.stato = transizione(s.stato, "interrompi"); }
      if (o.onTesto) o.onTesto(t);
      cambia();
    },
    onFrase: (t) => {
      s.interim = "";
      if (parlato.inCorso() && eEco(parlato.testo() + " " + ultimoParlato, t)) { cambia(); return; }
      if (now() - fineParlato < 1500 && ultimoParlato && eEco(ultimoParlato, t)) { cambia(); return; }
      if (s.muto) return;
      const f = filtraSensibile(t, { chiestoCodice });
      if (f.blocca) {
        parlato.ferma();
        msg(MSG.sensibile);
        parlato.accoda(MSG.sensibile);
        cambia();
        return;
      }
      parlato.ferma(); ultimoParlato = "";
      s.stato = transizione(s.stato, "frase"); cambia();
      let inv; try { inv = Promise.resolve(o.manda(t)); } catch (e) { inv = Promise.reject(e); }
      inv.then(() => {
        /* se la risposta non e' arrivata (errore), torno ad ascoltare */
        if (s.stato === "penso") { s.stato = transizione(s.stato, "senzaRisposta"); cambia(); }
      }, () => { if (s.stato === "penso") { s.stato = "ascolto"; cambia(); } });
    },
    onErrore: (c) => {
      s.micAcceso = false;
      if (s.stato !== "parlo") s.stato = "fermo";
      if (c === "silenzio") msg(MSG.silenzio);
      else if (c === "nonSupportato") msg(MSG.nonSupportato);
      else msg(MSG[c] || MSG.instabile);
      cambia();
    },
  });

  const riavviaAscolto = () => {
    if (s.muto || !s.attiva) return false;
    return ascolto.start();
  };
  return {
    stato: () => Object.assign({}, s),
    /* da un tocco dell'utente: apre la chiamata e accende il microfono */
    avvia() {
      s.attiva = true; s.messaggio = "";
      /* iOS: la sintesi vocale si "sblocca" solo dentro un gesto dell'utente */
      try { if (o.ss && o.Utt) { const u = new o.Utt(" "); u.volume = 0; o.ss.speak(u); } } catch (e) { /* ok */ }
      if (!o.SR) { s.stato = "fermo"; msg(MSG.nonSupportato); cambia(); return false; }
      s.stato = "ascolto";
      const ok = ascolto.start();
      if (!ok) s.stato = "fermo";
      cambia();
      return ok;
    },
    /* tocco sul microfono quando e' spento (silenzio, permessi, sfondo): riprende */
    riprendi() { s.muto = false; s.messaggio = ""; if (s.stato === "fermo") s.stato = "ascolto"; const ok = riavviaAscolto(); if (!ok) s.stato = "fermo"; cambia(); return ok; },
    muto(on) {
      s.muto = !!on;
      if (s.muto) { ascolto.stop(); s.micAcceso = false; parlato.ferma(); }
      else { s.messaggio = ""; if (s.attiva) { s.stato = "ascolto"; if (!ascolto.start()) s.stato = "fermo"; } }
      cambia();
    },
    interrompi() { if (micSospeso) { micSospeso = false; if (!s.muto && s.attiva) ascolto.start(); } const era = parlato.ferma(); ultimoParlato = ""; s.stato = transizione(s.stato, "interrompi"); cambia(); return era; },
    /* risposta di Lio arrivata in chat */
    risposta(r) {
      if (!s.attiva) return;
      const testo = (r && r.testo) || "";
      chiestoCodice = richiedeCodice(testo);
      if (s.attiva) s.stato = "parlo";
      const n = parlato.accoda(testo);
      const coda = codaRisposta(r);
      if (coda) parlato.accoda(coda);
      if (!n && !coda) s.stato = s.micAcceso ? "ascolto" : "fermo";
      cambia();
    },
    /* frase breve mentre si aspetta la risposta (lio_extra_flusso.js): non si mette in coda dietro ad altre */
    avanzamento(frase) { if (s.attiva && s.stato === "penso" && !parlato.inCorso()) parlato.accoda(frase); },
    /* lista lavori letta dal server: aggiorna la fase e annuncia i cambi */
    lavori(lista) {
      const l = Array.isArray(lista) ? lista : [];
      s.fase = faseLavoro(l);
      const frase = annunciaLavori(prima, l);
      prima = l.map((j) => ({ id: j.id, stato: j.stato, tipo: j.tipo }));
      if (frase && s.attiva && s.stato !== "fermo") { parlato.accoda(frase, false); }
      cambia();
    },
    /* schermo bloccato / app in secondo piano: tutto si spegne, riparte solo col tocco */
    sfondo() { ascolto.stop(); parlato.ferma(); s.micAcceso = false; s.stato = "fermo"; msg(MSG.sfondo); cambia(); },
    termina() { ascolto.stop(); parlato.ferma(); s.attiva = false; s.micAcceso = false; s.stato = "fermo"; s.messaggio = ""; cambia(); },
  };
}
