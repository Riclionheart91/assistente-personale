/* Avatar di Lio: parti pure (nessun DOM, nessun timer) — stati, pose, easing, ampiezza -> bocca, ammiccamento.
   Il disegno e' in lio_extra_avatar.js; qui c'e' tutto cio' che si puo' provare con node. Design originale di Lio:
   disco con anello (come il logo "L"), occhi e bocca in tinta "on-accent", satellite che richiama il puntino del logo. */

export const STATI = ["inattivo", "ascolto", "penso", "parlo", "lavoro", "errore", "contento"];
export const MODI = ["solo-voce", "accanto", "schermo-intero"];
export const MODO_PREDEFINITO = "accanto";
export const CHIAVE_MODO = "lio_avatar_modo";
export const FRASI = {
  inattivo: "Lio è a riposo", ascolto: "Lio sta ascoltando", penso: "Lio sta pensando", parlo: "Lio sta parlando",
  lavoro: "Lio sta lavorando", errore: "Lio ha avuto un problema", contento: "Lio è contento",
};
/* stati momentanei: tornano da soli a "inattivo" (ms) */
export const DURATA_TRANSITORIO = { contento: 2600, errore: 3200 };
/* da quale stato si puo' passare a quale: tutto tra stati noti, tranne errore<->contento diretti (si passa da uno stato neutro) */
export const TRANSIZIONI = Object.fromEntries(STATI.map((a) => [a, STATI.filter((b) => b !== a && !((a === "errore" && b === "contento") || (a === "contento" && b === "errore")))]));
export const transizioneValida = (da, a) => !!(TRANSIZIONI[da] && TRANSIZIONI[da].includes(a));

/* pose: occhi 0..1.15 (apertura), sguX/sguY -1..1, sopY alzata sopracciglia, sopInc inclinazione (+ = preoccupato), bocca 0..1,
   sorriso -1..1, guance 0..1, inclina gradi, tasti 0..1 (puntini di attivita'), dotVel gradi/s del satellite, dotPulse 0..1 */
const BASE = { occhi: 1, sguX: 0, sguY: 0, sopY: 0, sopInc: 0, bocca: 0, sorriso: 0.25, guance: 0, inclina: 0, tasti: 0, dotVel: 0, dotPulse: 0 };
export const POSE = {
  inattivo: { ...BASE },
  ascolto: { ...BASE, occhi: 1.12, sopY: 0.5, sorriso: 0.12, inclina: 4, dotPulse: 1 },
  penso: { ...BASE, sguX: 0.6, sguY: -0.85, sopY: 0.45, sopInc: 0.2, sorriso: -0.05, inclina: -5, dotVel: 70 },
  parlo: { ...BASE, sorriso: 0.2, sopY: 0.1 },
  lavoro: { ...BASE, occhi: 0.9, sguY: 0.7, sopY: -0.2, sorriso: 0, tasti: 1, dotVel: 220 },
  errore: { ...BASE, occhi: 0.85, sguX: -0.3, sguY: 0.4, sopY: 0.3, sopInc: 1, sorriso: -0.75, inclina: -3 },
  contento: { ...BASE, occhi: 0.38, sopY: 0.5, sorriso: 1, guance: 1, dotPulse: 0.6 },
};
/* velocita' di easing (1/s): piu' alto = piu' pronto */
const VEL = { occhi: 14, sguX: 9, sguY: 9, sopY: 10, sopInc: 8, bocca: 22, sorriso: 8, guance: 6, inclina: 5, tasti: 6, dotVel: 4, dotPulse: 6, testaX: 6, testaY: 6, scala: 5, emoji: 8 };
const CHIAVI = Object.keys(VEL);

export const limita = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : (x === x ? x : a));
/* ampiezza 0..1 -> apertura bocca 0..1: soglia contro il fruscio, curva che amplifica i valori bassi */
export function aperturaBocca(ampiezza) {
  const a = limita(Number(ampiezza) || 0);
  if (a < 0.04) return 0;
  return limita(Math.pow((a - 0.04) / 0.96, 0.65));
}
/* campioni time-domain di un AnalyserNode (Uint8Array centrato su 128) -> ampiezza 0..1 (RMS scalata) */
export function ampiezzaDaCampioni(buf) {
  if (!buf || !buf.length) return 0;
  let s = 0;
  for (let i = 0; i < buf.length; i++) { const v = (buf[i] - 128) / 128; s += v * v; }
  return limita(Math.sqrt(s / buf.length) * 3.2);
}
/* ritmo sintetico (sillabe ~5 Hz con respiro lento): usato solo se non c'e' nessuna misura */
export const ritmoSintetico = (ms) => limita(0.18 + 0.55 * Math.abs(Math.sin(ms * 0.0155)) * (0.55 + 0.45 * Math.sin(ms * 0.0043 + 1)));

/* forma della bocca: ritorna il path SVG (viewBox 200). apertura 0..1, sorriso -1..1 */
export function percorsoBocca(apertura, sorriso) {
  const o = limita(apertura), s = limita(sorriso, -1, 1), cy = 133;
  const hw = 15 + 6 * Math.max(0, s) - 3 * o, yc = cy - s * 5, ys = cy + s * 9;
  const f = (n) => Math.round(n * 10) / 10;
  if (o < 0.04) return "M" + f(100 - hw) + " " + f(yc) + "Q100 " + f(ys) + " " + f(100 + hw) + " " + f(yc);
  return "M" + f(100 - hw) + " " + f(yc) + "Q100 " + f(ys - 3 * o) + " " + f(100 + hw) + " " + f(yc) + "Q100 " + f(ys + o * 30 + 2) + " " + f(100 - hw) + " " + f(yc) + "Z";
}

/* preferenza del modo di visualizzazione (storage opzionale, sempre in try/catch) */
export const modoValido = (m) => (MODI.includes(m) ? m : MODO_PREDEFINITO);
export function leggiModo(storage) { try { return modoValido(storage && storage.getItem(CHIAVE_MODO)); } catch (e) { return MODO_PREDEFINITO; } }
export function salvaModo(modo, storage) { try { if (!storage || !MODI.includes(modo)) return false; storage.setItem(CHIAVE_MODO, modo); return true; } catch (e) { return false; } }

/* il motore: tutto e' funzione del tempo `ora` (ms) passato dal chiamante */
export function creaMotore(opz) {
  const o = opz || {};
  const rnd = o.rnd || Math.random;
  let ridotto = !!o.ridotto;
  let stato = "inattivo", t0 = 0, ultimo = null, vistoOra = 0;
  const p = { ...POSE.inattivo, bocca: 0, testaX: 0, testaY: 0, scala: 1, emoji: 0 };
  let dotAng = -45, emoji = "";
  let ampVal = 0, ampT = -1e9, impT = -1e9, impForza = 0, analyser = null, fonte = "nessuna";
  let prossimoBattito = 1500 + rnd() * 2500, battitoT = -1e9, prossimoSguardo = 1200 + rnd() * 1800, sguardoX = 0, sguardoY = 0;
  let cambio = typeof o.onCambio === "function" ? o.onCambio : null;
  const fr = { stato, occhi: 1, sguX: 0, sguY: 0, sopY: 0, sopInc: 0, bocca: 0, sorriso: 0, guance: 0, inclina: 0, testaX: 0, testaY: 0, scala: 1, tasti: 0, fase: 0, dotAng: -45, dotPulse: 0, tremore: 0, emoji: 0, fonte };

  function entra(nuovo, ora) {
    stato = nuovo; t0 = ora != null ? ora : vistoOra;
    if (nuovo !== "parlo") { ampVal = 0; }
    if (cambio) cambio(nuovo);
  }
  function setStato(nuovo, ora) {
    if (nuovo === stato || !transizioneValida(stato, nuovo)) return false;
    entra(nuovo, ora); return true;
  }
  /* ampiezza misurata dal chiamante (0..1) */
  function setAmpiezza(a, ora) { ampVal = limita(Number(a) || 0); ampT = ora != null ? ora : vistoOra; }
  /* confine di parola della sintesi vocale: un colpo di bocca che poi decade */
  function impulso(ora, forza) { impT = ora != null ? ora : vistoOra; impForza = limita(forza == null ? 0.8 : forza); }
  function setAnalyser(fn) { analyser = typeof fn === "function" ? fn : null; }
  function setEmoji(e) { emoji = e ? String(e).slice(0, 8) : ""; }
  function setRidotto(v) { ridotto = !!v; }

  function ampiezzaAttuale(ora) {
    if (analyser) { let v = null; try { v = analyser(); } catch (e) { v = null; } if (v != null && v === v) { fonte = "analyser"; return limita(v); } }
    if (ora - ampT < 300) { fonte = "esterna"; return ampVal; }
    if (ora - impT < 700) { fonte = "boundary"; return impForza * Math.exp(-(ora - impT) / 140); }
    fonte = "sintetico"; return ritmoSintetico(ora);
  }

  function passo(ora) {
    vistoOra = ora;
    let dt = ultimo == null ? 0.016 : (ora - ultimo) / 1000;
    ultimo = ora; dt = limita(dt, 0, 0.1);
    if (DURATA_TRANSITORIO[stato] && ora - t0 > DURATA_TRANSITORIO[stato]) entra("inattivo", ora);
    const pose = POSE[stato], tg = { ...pose, bocca: 0, testaX: 0, testaY: 0, scala: 1, emoji: emoji ? 1 : 0 };
    let tremore = 0, battito = 1;
    if (stato === "parlo") tg.bocca = ridotto ? 0.35 : aperturaBocca(ampiezzaAttuale(ora));
    if (ridotto) {
      fonte = stato === "parlo" ? "fissa" : "nessuna";
    } else {
      const sec = ora / 1000, respiro = stato === "inattivo" ? 0.014 : 0.007;
      tg.scala = 1 + respiro * Math.sin(sec * 2 * Math.PI / 4.6);
      tg.testaY = 1.4 * Math.sin(sec * 2 * Math.PI / 4.6 + 0.6) * (stato === "inattivo" ? 1 : 0.5);
      tg.testaX = 2.2 * Math.sin(sec * 0.55) + 1.2 * Math.sin(sec * 0.93 + 1.3);
      tg.inclina += 1.6 * Math.sin(sec * 0.43 + 2) + 0.9 * Math.sin(sec * 0.81);
      if (ora >= prossimoSguardo) {   // piccoli movimenti d'occhi
        sguardoX = (rnd() - 0.5) * 0.7; sguardoY = (rnd() - 0.5) * 0.4; prossimoSguardo = ora + 1100 + rnd() * 2600;
      }
      const w = stato === "inattivo" ? 1 : stato === "parlo" || stato === "ascolto" ? 0.35 : 0;
      tg.sguX += sguardoX * w; tg.sguY += sguardoY * w;
      if (stato === "parlo") { tg.sguY += 0; tg.inclina += (p.bocca - 0.3) * 2; tg.testaY -= p.bocca * 1.6; }
      if (stato === "contento") tg.testaY -= 2.5 * Math.abs(Math.sin(sec * 5)) * Math.max(0, 1 - (ora - t0) / 1200);
      if (stato === "errore") tremore = 3 * Math.exp(-(ora - t0) / 450) * Math.sin((ora - t0) * 0.045);
      if (ora >= prossimoBattito) { battitoT = ora; prossimoBattito = ora + (stato === "contento" ? 5000 : 2200 + rnd() * 3800); if (rnd() < 0.12) prossimoBattito = ora + 260; }   // ogni tanto doppio
      const b = (ora - battitoT) / 150;
      if (b >= 0 && b < 1 && stato !== "contento") battito = 1 - Math.sin(b * Math.PI) * 0.96;
      fonte = stato === "parlo" ? fonte : "nessuna";
    }
    for (const k of CHIAVI) {
      if (ridotto) { p[k] = tg[k]; continue; }
      const v = k === "bocca" ? (tg.bocca > p.bocca ? 38 : 16) : VEL[k];
      p[k] += (tg[k] - p[k]) * (1 - Math.exp(-v * dt));
    }
    /* satellite: gira con la velocita' dello stato, a riposo torna all'angolo del logo */
    if (ridotto) dotAng = -45;
    else if (p.dotVel > 3) dotAng += p.dotVel * dt;
    else { const d = ((((-45 - dotAng) % 360) + 540) % 360) - 180; dotAng += d * (1 - Math.exp(-3 * dt)); }
    fr.stato = stato; fr.occhi = p.occhi * battito; fr.sguX = p.sguX; fr.sguY = p.sguY; fr.sopY = p.sopY; fr.sopInc = p.sopInc;
    fr.bocca = p.bocca; fr.sorriso = p.sorriso; fr.guance = p.guance; fr.inclina = p.inclina;
    fr.testaX = p.testaX + tremore; fr.testaY = p.testaY; fr.scala = p.scala; fr.tasti = p.tasti; fr.fase = ora / 1000;
    fr.dotAng = dotAng; fr.dotPulse = ridotto ? p.dotPulse * 0.5 : p.dotPulse * (0.5 + 0.5 * Math.sin(ora / 1000 * 5)); fr.tremore = tremore; fr.emoji = p.emoji; fr.fonte = fonte;
    return fr;
  }
  /* true se, in modalita' ridotta, non c'e' piu' nulla da animare: il disegno puo' fermare il ciclo */
  const inQuiete = () => ridotto && !DURATA_TRANSITORIO[stato] && ultimo != null;
  return { passo, setStato, setAmpiezza, impulso, setAnalyser, setEmoji, setRidotto, inQuiete, get stato() { return stato; }, get ridotto() { return ridotto; }, set onCambio(f) { cambio = f; } };
}
