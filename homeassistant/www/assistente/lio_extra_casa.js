/* Lio - schermata Casa (modulo ES, nessuna dipendenza). Stile "app Casa": tessere 2 colonne per stanza,
   selettore stanze come controllo segmentato iOS, foglio con slider, conferma per le entita' sensibili.
   Uso: disegnaCasa(h, contenitore, call, { onImpostazioni }) -> { ricarica(), chiudiFoglio() }. CSS: CSS_CASA. */

const NS = "http://www.w3.org/2000/svg";
/* Una tapparella a questa posizione o meno (es. 10% «per la notte») e' CHIUSA: non va mostrata come «Aperta». */
export const SOGLIA_CHIUSA = 15;
let NOTTE = false;   // segnale notte, se Lio lo espone (dati.notte o attributo notte/notte_tapparelle/dormendo): «Chiusa per la notte»
const vero = (v) => v === true || /^(on|true|si|sì|1)$/i.test(String(v === null || v === undefined ? "" : v));
const notteDi = (e) => NOTTE || vero(att(e).notte) || vero(att(e).notte_tapparelle) || vero(att(e).dormendo);
const ICONE = {
  luce: ["M9 18h6", "M10 21h4", "M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"],
  presa: ["M8 3v4", "M16 3v4", "M6 7h12v4a6 6 0 0 1-12 0z", "M12 17v4"],
  tapparella: ["M4 3h16", "M5 7h14", "M5 11h14", "M5 15h14", "M12 15v6"],
  clima: ["M10 14.8V5a2 2 0 0 1 4 0v9.8a4 4 0 1 1-4 0z", "M12 9v7"],
  media: ["M4 5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z", "M8 21h8", "M12 17v4"],
  ventilatore: ["M12 12c0-5 1-8 4-8 2 0 2 3-1 5l-3 3z", "M12 12c5 0 8 1 8 4 0 2-3 2-5-1l-3-3z", "M12 12c0 5-1 8-4 8-2 0-2-3 1-5l3-3z", "M12 12c-5 0-8-1-8-4 0-2 3-2 5 1l3 3z"],
  serratura: ["M6 11h12v10H6z", "M8 11V7a4 4 0 0 1 8 0v4"],
  porta: ["M6 3h12v18H6z", "M14.5 12h.01"],
  finestra: ["M4 4h16v16H4z", "M12 4v16", "M4 12h16"],
  garage: ["M3 21V9l9-6 9 6v12", "M7 21v-8h10v8", "M7 16h10"],
  allarme: ["M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"],
  sensore: ["M3 12h4l2-5 4 10 2-5h6"],
  telecamera: ["M3 7h13a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1H3z", "M17 10l4-2v8l-4-2"],
  rete: ["M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z", "M3 12h18", "M12 3c3 3 3 15 0 18", "M12 3c-3 3-3 15 0 18"],
  elettrodomestico: ["M5 3h14a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z", "M4 8h16", "M9 15a3 3 0 1 0 6 0a3 3 0 1 0-6 0"],
  frigo: ["M7 3h10a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z", "M6 10h12", "M9 6v2", "M9 13v3"],
  boiler: ["M8 3h8a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z", "M12 8v5", "M10 16h4"],
  aspirapolvere: ["M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16z", "M12 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4z"],
  meteo: ["M7 18a4 4 0 0 1-.5-8A5.5 5.5 0 0 1 17 8.5 4.5 4.5 0 0 1 17 18z"],
  musica: ["M9 18V6l11-2v12", "M9 18a3 3 0 1 1-6 0a3 3 0 0 1 6 0z", "M20 16a3 3 0 1 1-6 0a3 3 0 0 1 6 0z"],
  modo: ["M12 3v18", "M4.5 7.5l15 9", "M19.5 7.5l-15 9"],
  flusso: ["M3 8h11a3 3 0 1 0-3-3", "M3 12h16a3 3 0 1 1-3 3", "M3 16h8"],
  precedente: ["M6 5v14", "M19 5L9 12l10 7z"],
  successivo: ["M18 5v14", "M5 5l10 7-10 7z"],
  play: ["M7 4l13 8-13 8z"],
  pausa: ["M8 5v14", "M16 5v14"],
};
const NOMI_TIPO = { luce: "Luce", presa: "Presa", tapparella: "Tapparella", clima: "Clima", media: "Media", ventilatore: "Ventilatore", serratura: "Serratura", porta: "Porta", finestra: "Finestra", garage: "Garage", allarme: "Allarme", sensore: "Sensore" };

function icona(tipo, px) {
  const s = document.createElementNS(NS, "svg");
  const att = { viewBox: "0 0 24 24", width: String(px || 28), height: String(px || 28), fill: "none", stroke: "currentColor", "stroke-width": "1.7", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false" };
  for (const k of Object.keys(att)) s.setAttribute(k, att[k]);
  for (const d of ICONE[tipo] || ICONE.sensore) { const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); s.appendChild(p); }
  return s;
}

/* ---- Interpretazione dell'entita' ---------------------------------------------------------- */
const num = (v) => { if (v === null || v === undefined || v === "") return null; const n = typeof v === "number" ? v : parseFloat(String(v).replace(",", ".")); return Number.isFinite(n) ? n : null; };
const primo = (a, ...chiavi) => { for (const k of chiavi) { const n = num(a && a[k]); if (n !== null) return n; } return null; };
const fmt = (n) => (Math.round(n * 10) / 10).toString().replace(".", ",");
const st = (e) => String(e.stato === null || e.stato === undefined ? "" : e.stato).toLowerCase();
const att = (e) => e.attrs || {};

export function tipoDi(e) {
  const d = String(e.dominio || "").toLowerCase(), c = String(att(e).classe || att(e).device_class || "").toLowerCase();
  if (d === "light") return "luce";
  if (d === "switch" || d === "input_boolean") return "presa";
  if (d === "cover") return /garage|gate|cancello/.test(c) ? "garage" : "tapparella";
  if (d === "climate") return "clima";
  if (d === "water_heater") return "acqua";
  if (d === "vacuum") return "aspirapolvere";
  if (d === "media_player") return "media";
  if (d === "fan") return "ventilatore";
  if (d === "lock") return "serratura";
  if (d === "alarm_control_panel" || d === "alarm") return "allarme";
  if (d === "binary_sensor") return /window|finestra/.test(c) ? "finestra" : /door|opening|porta/.test(c) ? "porta" : "sensore";
  return "sensore";
}
export const soloLettura = (e) => e.lettura === true || e.dominio === "sensor" || e.dominio === "binary_sensor";
const luminosita = (e) => { const a = att(e); const p = primo(a, "luminosita"); if (p !== null) return p; const b = primo(a, "brightness"); return b === null ? null : Math.round(b / 2.55); };
const posizione = (e) => primo(att(e), "posizione", "current_position");
const volume = (e) => { const a = att(e); const p = primo(a, "volume"); if (p !== null) return p; const v = primo(a, "volume_level"); return v === null ? null : Math.round(v * 100); };
const velocita = (e) => primo(att(e), "percentuale", "percentage");
const tempAttuale = (e) => primo(att(e), "temperatura", "current_temperature");
const tempImposta = (e) => primo(att(e), "imposta", "temperature");

export function attiva(e) {
  const t = tipoDi(e), s = st(e);
  if (/^(unavailable|unknown|non disponibile)$/.test(s)) return false;
  if (t === "tapparella" || t === "garage") {
    if (/^(closed|closing|chiusa|chiuso)$/.test(s)) return false;
    const p = posizione(e);
    if (t === "tapparella" && p !== null) return p > SOGLIA_CHIUSA;      // posizione nota: vince sullo stato (10% = chiusa)
    if (p !== null && !/^(open|opening|aperta|aperto)$/.test(s)) return p > 0;
    return /^(open|opening|aperta|aperto)$/.test(s) || (p !== null && p > 0);
  }
  if (t === "aspirapolvere") return /^(cleaning|returning|segment_cleaning|zoned_cleaning|spot_cleaning|emptying|washing|drying|in pulizia)/.test(s);
  if (t === "serratura") return /^(unlocked|unlocking|open|sbloccata|aperta)$/.test(s);
  if (t === "allarme") return /^(armed|arming|triggered|pending|attivo)/.test(s);
  if (t === "clima") return !/^(off|spento|)$/.test(s);
  if (t === "media") return !/^(off|spento|standby|idle|)$/.test(s);
  if (t === "porta" || t === "finestra") return /^(on|open|aperta)$/.test(s);
  return /^(on|acceso|playing)$/.test(s);
}

export function testoStato(e) {
  const t = tipoDi(e), s = st(e), on = attiva(e);
  if (/^(unavailable|unknown)$/.test(s) || s === "non disponibile") return "Non disponibile";
  if (t === "luce") { const l = luminosita(e); return on ? (l !== null && l > 0 && l < 100 ? "Acceso " + Math.round(l) + "%" : "Acceso") : "Spento"; }
  if (t === "presa") return on ? "Accesa" : "Spenta";
  if (t === "ventilatore") { const v = velocita(e); return on ? (v !== null && v > 0 && v < 100 ? "Acceso " + Math.round(v) + "%" : "Acceso") : "Spento"; }
  if (t === "tapparella") {
    const p = posizione(e);
    if (!on) return notteDi(e) ? "Chiusa per la notte" : (p !== null && p > 0 ? "Chiusa (" + Math.round(p) + "%)" : "Chiusa");
    return p !== null && p > 0 && p < 100 ? "Aperta " + Math.round(p) + "%" : "Aperta";
  }
  if (t === "garage") return on ? "Aperto" : "Chiuso";
  if (t === "serratura") return on ? "Sbloccata" : "Bloccata";
  if (t === "allarme") return s === "triggered" ? "Scattato" : on ? "Attivo" : "Disattivato";
  if (t === "clima") { const a = tempAttuale(e); if (!on) return "Spento"; return a !== null ? fmt(a) + " °C" : (tempImposta(e) !== null ? "Imposta " + fmt(tempImposta(e)) + " °C" : "Acceso"); }
  if (t === "media") { if (s === "playing") return "In riproduzione"; if (s === "paused") return "In pausa"; if (s === "idle") return "Inattivo"; return on ? "Acceso" : "Spento"; }
  if (t === "porta") return on ? "Aperta" : "Chiusa";
  if (t === "finestra") return on ? "Aperta" : "Chiusa";
  /* sensore */
  const n = num(e.stato), u = att(e).unita || att(e).unit_of_measurement || "";
  if (n !== null) return fmt(n) + (u ? (u === "%" ? "%" : " " + u) : "");
  if (s === "on") return "Rilevato"; if (s === "off") return "Nessun rilevamento";
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : "—";
}

/* Cosa si puo' regolare con lo slider: {etichetta, min, max, passo, valore, testo(v)} oppure null. */
export function regolazione(e) {
  if (soloLettura(e) || e.sensibile) return null;
  const t = tipoDi(e), pc = (v) => Math.round(v) + "%";
  if (t === "luce") return { etichetta: "Luminosità", min: 0, max: 100, passo: 1, valore: luminosita(e) !== null ? luminosita(e) : (attiva(e) ? 100 : 0), testo: pc };
  if (t === "tapparella") return { etichetta: "Posizione", min: 0, max: 100, passo: 1, valore: posizione(e) !== null ? posizione(e) : (attiva(e) ? 100 : 0), testo: pc };
  if (t === "ventilatore") return { etichetta: "Velocità", min: 0, max: 100, passo: 1, valore: velocita(e) !== null ? velocita(e) : (attiva(e) ? 100 : 0), testo: pc };
  if (t === "media") return { etichetta: "Volume", min: 0, max: 100, passo: 1, valore: volume(e) !== null ? volume(e) : 0, testo: pc };
  if (t === "clima") { const a = att(e), mn = primo(a, "min_temp"), mx = primo(a, "max_temp"), ps = primo(a, "target_temp_step"); return { etichetta: "Temperatura impostata", min: mn !== null ? mn : 10, max: mx !== null ? mx : 30, passo: ps || 0.5, valore: tempImposta(e) !== null ? tempImposta(e) : 20, testo: (v) => fmt(v) + " °C" }; }
  if (t === "acqua") { const a = att(e), mn = primo(a, "min_temp"), mx = primo(a, "max_temp"); return { etichetta: "Temperatura impostata", min: mn !== null ? mn : 35, max: mx !== null ? mx : 80, passo: 1, valore: tempImposta(e) !== null ? tempImposta(e) : 50, testo: (v) => fmt(v) + " °C" }; }
  return null;
}

/* Comando di tocco: null se non c'e' nulla da fare (sola lettura, clima). */
export function comandoTocco(e) {
  if (soloLettura(e)) return null;
  const t = tipoDi(e), on = attiva(e);
  if (t === "clima" || t === "aspirapolvere") return null;
  if (t === "tapparella" || t === "garage" || t === "serratura") return on ? "chiudi" : "apri";
  return on ? "spegni" : "accendi";
}

/* Effetto atteso (aggiornamento ottimistico). */
const CHIAVE_SCELTA = { fan: "fan_mode", swing: "swing_mode", swingh: "swing_horizontal_mode", preset: "preset_mode", modo: "operation_mode" };
function effetto(e, cmd, valore) {
  const t = tipoDi(e), a = {};
  let stato = e.stato;
  if (cmd === "accendi") stato = t === "allarme" ? "armed_away" : "on";
  else if (cmd === "spegni") stato = t === "allarme" ? "disarmed" : "off";
  else if (cmd === "apri") { stato = t === "serratura" ? "unlocked" : "open"; if (t === "tapparella") a.posizione = 100; }
  else if (cmd === "chiudi") { stato = t === "serratura" ? "locked" : "closed"; if (t === "tapparella") a.posizione = 0; }
  else if (cmd === "imposta" && typeof valore === "string" && /^(hvac|fan|swing|swingh|preset|modo|opt|azione):/.test(valore)) {
    const k = valore.split(":")[0], v = valore.slice(k.length + 1);
    if (k === "hvac") stato = v; else if (k === "fan" && t === "aspirapolvere") a.fan_speed = v; else if (k === "opt") stato = v; else if (k === "azione") { stato = { start: "cleaning", pause: "paused", stop: "idle", base: "returning" }[v] || stato; } else if (CHIAVE_SCELTA[k]) a[CHIAVE_SCELTA[k]] = v;
  } else if (cmd === "imposta" && num(valore) !== null) {
    const v = num(valore);
    if (t === "luce") { a.luminosita = v; stato = v > 0 ? "on" : "off"; }
    else if (t === "tapparella") { a.posizione = v; stato = v > SOGLIA_CHIUSA ? "open" : "closed"; }
    else if (t === "ventilatore") { a.percentuale = v; stato = v > 0 ? "on" : "off"; }
    else if (t === "media") a.volume = v;
    else if (t === "clima" || t === "acqua") { a.imposta = v; a.temperature = v; }
  }
  return { stato, attrs: a };
}

const VERBI = { apri: "aprire", chiudi: "chiudere", accendi: "attivare", spegni: "disattivare", imposta: "modificare" };
const ETICHETTE_CMD = { apri: "Apri", chiudi: "Chiudi", accendi: "Accendi", spegni: "Spegni" };

/* ---- Dispositivi (Casa v3) ------------------------------------------------------------------
   Il backend manda stanze[].dispositivi e gruppi[].dispositivi: D = {id, nome, tipo, principale, controlli, misure}.
   Una TESSERA per dispositivo (non per entita'); il foglio del dispositivo ha il controllo principale, i «Controlli»
   (interruttori secondari) e i «Dati» (misure di sola lettura). Il vecchio formato (stanze[].entita) e' ancora letto:
   normalizza() lo porta allo stesso modello. */
export const SISTEMA = "__sistema";
const COMMUTABILI = ["switch", "input_boolean", "light", "fan"];
/* Interruttore secondario comandabile (gli altri controlli — select, number… — si vedono come dati). */
export const commutabile = (e) => !!e && !e.lettura && COMMUTABILI.includes(String(e.dominio || "").toLowerCase());
const ICONE_D = { luce: "luce", tapparella: "tapparella", clima: "clima", media: "media", elettrodomestico: "elettrodomestico", presa: "presa", aspirapolvere: "aspirapolvere",
  sicurezza: "allarme", telecamera: "telecamera", rete: "rete", altro: "sensore", ventilatore: "ventilatore", meteo: "meteo" };
/* Chiave dell'icona di un dispositivo: il tipo, affinato dal nome (frigo, scaldabagno, lavatrice…). */
export function iconaDi(d) {
  const n = String(d.nome || "").toLowerCase();
  if (/frigo|freezer|congelator/.test(n)) return "frigo";
  if (/scaldabagno|boiler/.test(n)) return "boiler";
  if (/lavatrice|asciugatrice|asciugabiancheria|lavastoviglie/.test(n)) return "elettrodomestico";
  const t = d.tipo || (d.principale ? tipoDi(d.principale) : "altro");
  if (t === "altro" && !d.principale) { const m = (d.misure || [])[0]; if (m && (tipoDi(m) === "finestra" || tipoDi(m) === "porta") && ICONE[tipoDi(m)]) return tipoDi(m); }
  return ICONE_D[t] || (ICONE[t] ? t : "sensore");
}
const ICONA_GRUPPO = { adguard: "rete", frigate: "telecamera", media: "media", meteo: "meteo", altro: "sensore" };
export const iconaGruppo = (g) => (g.tipo === "media" ? "musica" : ICONE[g.icona] ? g.icona : ICONA_GRUPPO[g.tipo] || "sensore");

const testoPosizione = (e, v) => (v <= 0 ? "Chiusa" : v <= SOGLIA_CHIUSA ? (notteDi(e) ? "Chiusa per la notte" : "Chiusa (" + Math.round(v) + "%)") : v >= 100 ? "Aperta" : "Aperta " + Math.round(v) + "%");
const ETICHETTA_FOGLIO = { media: { accendi: "Riproduci", spegni: "Pausa" } };

export function disegnaCasa(h, contenitore, call, opz) {
  opz = opz || {};
  let dati = null, filtro = null, errore = "", foglio = null; // foglio: {tipo:"dettagli"|"gruppo"|"conferma"|"massa"|"menu"|"misure"|"vista", id?, cmd?, stanza?}
  const occupati = new Set();
  const espansi = new Set();          // righe aperte nel foglio di un gruppo
  const svuota = (n) => { while (n.firstChild) n.removeChild(n.firstChild); };
  const stanzeDati = () => (dati && dati.stanze) || [];
  const gruppiDati = () => (dati && dati.gruppi) || [];
  const dispDi = (s) => s.dispositivi || [];
  const tuttiD = () => { const o = []; for (const s of stanzeDati()) o.push(...dispDi(s)); for (const g of gruppiDati()) o.push(...(g.dispositivi || [])); return o; };
  const entitaDi = (d) => [d.principale].concat(d.controlli || [], d.misure || []).filter(Boolean);
  const trova = (id) => { for (const d of tuttiD()) for (const e of entitaDi(d)) if (e.id === id) return e; return null; };
  const trovaD = (id) => tuttiD().find((d) => d.id === id) || null;
  const stanzaDiD = (id) => stanzeDati().find((s) => dispDi(s).some((d) => d.id === id)) || null;

  const radice = h("div", { class: "cs" });
  // dentro il pannello il titolo lo disegna l'intestazione standard (opz.senzaTitolo); da solo il modulo mostra il suo
  const testa = opz.senzaTitolo ? null : h("h1", { class: "cs-titolo", text: "Casa" });
  const pille = h("div", { class: "cs-pille", role: "group", "aria-label": "Riepilogo della casa" });
  const piu = h("button", { type: "button", class: "cs-piu", "aria-label": "Azioni rapide", text: "⋯", onclick: () => { foglio = { tipo: "menu" }; disegnaFoglio(); } });
  const barra = h("div", { class: "cs-barra", hidden: true });   // pillole e «⋯» ci entrano solo con dati (disegnaBarra)
  const avviso = h("div", { class: "cs-err", role: "alert", hidden: true });
  const apBox = h("div", { class: "cs-ap-box", hidden: true });           // «Porte e finestre»: una riga sotto le pillole
  const aggiornato = h("div", { class: "cs-agg", role: "status", hidden: true });
  const incompleto = h("div", { class: "cs-incompleto", role: "status", hidden: true });   // dati vuoti o parziali: messaggio chiaro, mai una schermata rotta
  const ndBox = h("div", { class: "cs-nd-box", hidden: true });                         // «N non disponibili» (discreto, in fondo)
  const guardaBox = h("div", { class: "cs-guarda" });
  const navBox = h("div", { class: "cs-segwrap" });
  const corpo = h("div", { class: "cs-corpo" });
  const livello = h("div", { class: "cs-livello" });
  svuota(contenitore);
  [testa, barra, apBox, avviso, incompleto, guardaBox, navBox, corpo, ndBox, aggiornato, livello].forEach((n) => { if (n) radice.appendChild(n); });
  contenitore.appendChild(radice);

  /* Contenitore che scorre (il pannello): serve a non perdere la posizione quando ridisegno e a non ridisegnare mentre il dito scorre. */
  const scorrevole = () => {
    if (typeof getComputedStyle !== "function") return null;
    for (let n = radice.parentNode; n && n.nodeType === 1; n = n.parentNode) { try { const o = getComputedStyle(n).overflowY; if ((o === "auto" || o === "scroll") && n.scrollHeight > 0) return n; } catch (e) { return null; } }
    return null;
  };
  /* I fogli stanno SOPRA la barra delle schede (fuori dal contenitore che scorre): niente tagli, niente pulsanti coperti. */
  const portale = () => {
    const app = radice.closest ? radice.closest(".app") : null;
    if (app && livello.parentNode !== app) app.appendChild(livello);
    else if (!app && livello.parentNode !== radice) radice.appendChild(livello);
  };
  function mostraErrore(m) { errore = m || ""; avviso.hidden = !errore; avviso.textContent = errore; }

  /* Selettore stanze: chip bassi, scorrevoli (+ «Sistema» se ci sono gruppi). */
  let bottoniNav = [];
  function costruisciNav() {
    svuota(navBox); bottoniNav = [];
    const stanze = stanzeDati(), conSistema = gruppiDati().length > 0;
    if (stanze.length + (conSistema ? 1 : 0) < 2) { navBox.hidden = true; return; }
    navBox.hidden = false;
    const striscia = h("div", { class: "cs-seg", role: "tablist", "aria-label": "Stanze" });
    const voci = [{ nome: "Tutte", k: null }].concat(stanze.map((s) => ({ nome: s.nome, k: s.nome })), conSistema ? [{ nome: "Sistema", k: SISTEMA }] : []);
    for (const v of voci) {
      const b = h("button", { type: "button", class: "cs-segb", role: "tab", text: v.nome, "aria-label": v.k === null ? "Tutte le stanze" : v.k === SISTEMA ? "Sistema" : "Stanza " + v.nome,
        onclick: () => { filtro = v.k; aggiornaNav(); render(); } });
      b.__k = v.k; bottoniNav.push(b); striscia.appendChild(b);
    }
    navBox.appendChild(striscia); aggiornaNav();
  }
  function aggiornaNav() {
    if (filtro !== null && filtro !== SISTEMA && !stanzeDati().some((s) => s.nome === filtro)) filtro = null;
    if (filtro === SISTEMA && !gruppiDati().length) filtro = null;
    for (const b of bottoniNav) { const on = b.__k === filtro; b.classList.toggle("on", on); b.setAttribute("aria-selected", on ? "true" : "false"); }
  }

  function descrizione(e, nome) {
    const t = tipoDi(e), s = testoStato(e), c = comandoTocco(e), n = nome || e.nome;
    let a = NOMI_TIPO[t] + " " + n + ", " + s + ".";
    if (e.sensibile && c) a += " Richiede conferma: " + ETICHETTE_CMD[c].toLowerCase() + ".";
    else if (c) a += " Tocca per " + ETICHETTE_CMD[c].toLowerCase() + ".";
    else if (t === "clima") a += " Tocca per regolare.";
    if (regolazione(e)) a += " Tieni premuto per regolare.";
    return a;
  }
  const timerStep = new Map();        // id -> timer del +/- del clima (invio dopo una breve pausa)
  const valStep = new Map();          // id -> valore in attesa
  const plurale = (n, uno, molti) => n + " " + (n === 1 ? uno : molti);

  /* ---- Sensori = DATI, mai pulsanti ---- */
  const PAROLE_VUOTE = new Set(["sensore", "sensori", "temperatura", "umidita", "batteria", "consumo", "consumi", "potenza", "energia", "finestra", "porta", "contatto", "stato", "livello", "della", "dello", "delle", "del", "nel", "nella"]);
  const parole = (t) => String(t || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").split(/[^a-z0-9]+/).filter((w) => (w.length >= 3 || w === "tv") && !PAROLE_VUOTE.has(w));
  const unitaDi = (e) => String(att(e).unita || att(e).unit_of_measurement || "");
  const classeDi = (e) => String(att(e).classe || att(e).device_class || "").toLowerCase();
  function genereDato(e) {
    const t = tipoDi(e), u = unitaDi(e), c = classeDi(e), n = String(e.nome || "").toLowerCase();
    if (t === "finestra") return "finestra";
    if (t === "porta") return "porta";
    if (c === "battery" || /batteria/.test(n)) return "batteria";
    if (c === "temperature" || /°c|celsius/i.test(u) || /temperatura/.test(n)) return "temperatura";
    if (c === "humidity" || /umidit/.test(n)) return "umidita";
    if (c === "power" || c === "energy" || /^(w|kw|kwh|wh)$/i.test(u) || /consum|potenza|energia/.test(n)) return "consumo";
    return "altro";
  }
  const ETICHETTA_DATO = { finestra: "Finestra", porta: "Porta", batteria: "Batteria", temperatura: "Temperatura", umidita: "Umidità", consumo: "Consumo" };
  const etichettaDato = (e, stanza, sulDispositivo) => {
    const g = genereDato(e);
    if (g === "temperatura") { const b = ((e.id || "") + " " + (e.nome || "")).toLowerCase(); return /esterna|outside|outdoor|exterior/.test(b) ? "Temperatura esterna" : /stanza|room|inside|interna|indoor/.test(b) ? "Temperatura stanza" : "Temperatura"; }
    if (g === "umidita") return ETICHETTA_DATO[g];
    if (g === "finestra" || g === "porta") return parole(e.nome).filter((w) => !parole(stanza).includes(w)).length ? e.nome : ETICHETTA_DATO[g];
    return sulDispositivo && ETICHETTA_DATO[g] ? ETICHETTA_DATO[g] : e.nome;
  };
  /* Vecchio formato: divide le entita' di una stanza in dispositivi (con le loro misure), misure di stanza e misure senza padrone. */
  function misureDi(s) {
    const ent = s.entita || [], dispositivi = ent.filter((e) => !soloLettura(e)), misure = ent.filter(soloLettura);
    const perDisp = new Map(), stanza = [], libere = [];
    const nomiStanza = parole(s.nome);
    const aggiungi = (d, m) => { if (!perDisp.has(d.id)) perDisp.set(d.id, []); perDisp.get(d.id).push(m); };
    const tapp = dispositivi.filter((e) => tipoDi(e) === "tapparella"), clima = dispositivi.filter((e) => tipoDi(e) === "clima");
    for (const m of misure) {
      const g = genereDato(m);
      if (g === "temperatura" || g === "umidita") { stanza.push(m); if (clima.length === 1) aggiungi(clima[0], m); continue; }
      const pm = parole(m.nome).filter((w) => !nomiStanza.includes(w));
      let best = null, bs = 0;
      for (const d of dispositivi) { const c = parole(d.nome).filter((w) => pm.includes(w)).length; if (c > bs) { bs = c; best = d; } }
      if (best) { aggiungi(best, m); continue; }
      if ((g === "finestra" || g === "porta") && tapp.length === 1) { aggiungi(tapp[0], m); continue; }
      libere.push(m);
    }
    return { perDisp, stanza, libere };
  }
  /* Porta i dati (nuovo o vecchio formato) allo stesso modello: ogni stanza ha dispositivi, temp, umidita, libere. */
  function normalizza(dd) {
    if (!Array.isArray(dd.stanze)) dd.stanze = [];
    if (!Array.isArray(dd.gruppi)) dd.gruppi = [];
    for (const s of dd.stanze) {
      if (Array.isArray(s.dispositivi)) { s.libere = s.libere || []; continue; }
      const md = misureDi(s);
      s.dispositivi = (s.entita || []).filter((e) => !soloLettura(e)).map((e) => ({ id: e.id, nome: e.nome, tipo: tipoDi(e), principale: e, controlli: [], misure: md.perDisp.get(e.id) || [] }));
      s.libere = md.libere;
      const t = md.stanza.find((m) => genereDato(m) === "temperatura"), u = md.stanza.find((m) => genereDato(m) === "umidita");
      s.temp = t ? num(t.stato) : null; s.umidita = u ? num(u.stato) : null;
    }
    for (const x of dd.stanze.concat(dd.gruppi)) for (const d of x.dispositivi || []) { d.controlli = d.controlli || []; d.misure = d.misure || []; d.principale = d.principale || null; }
    /* Difesa (il backend lo fa già): niente «non disponibile» nelle liste, solo un conteggio; un solo dispositivo per nome. */
    const nd = (e) => !!e && /^(unavailable|unknown)$/i.test(String(e.stato));
    const chiaveNome = (n) => String(n || "").toLowerCase().replace(/\s+/g, " ").replace(/(\s*\d+)+\s*$/, "").trim();
    for (const x of dd.stanze.concat(dd.gruppi)) {
      if (!Array.isArray(x.dispositivi)) continue;
      let scartati = 0; const per = new Map();
      for (const d of x.dispositivi) {
        if (nd(d.principale)) { scartati++; continue; }
        d.controlli = d.controlli.filter((e) => !nd(e)); d.misure = d.misure.filter((e) => !nd(e));
        if (!d.principale && !d.controlli.length && !d.misure.length) { scartati++; continue; }
        const k = chiaveNome(d.nome), peso = d.controlli.length + d.misure.length + (d.principale ? 1 : 0), x0 = per.get(k);
        if (!x0 || peso > x0.peso) per.set(k, { d, peso });
      }
      const tenuti = new Set(Array.from(per.values()).map((v) => v.d));
      x.dispositivi = x.dispositivi.filter((d) => tenuti.has(d));
      if (x.tipo) x.non_disponibili = (Number(x.non_disponibili) || 0) + scartati;
    }
    if (!Array.isArray(dd.non_disponibili)) dd.non_disponibili = [];
    return dd;
  }
  const haContenuto = (dd) => !!dd && ((dd.stanze || []).some((s) => (s.dispositivi || s.entita || []).length || (s.libere || []).length) || (dd.gruppi || []).some((g) => (g.dispositivi || []).length));

  /* «24,6° · 52%» per l'intestazione della stanza (temperatura del sensore, altrimenti quella del clima) */
  function metaStanza(s) {
    let tv = num(s.temp);
    if (tv === null) { const c = dispDi(s).map((d) => d.principale).find((e) => e && tipoDi(e) === "clima" && tempAttuale(e) !== null); if (c) tv = tempAttuale(c); }
    const uv = num(s.umidita);
    const p = []; if (tv !== null) p.push(fmt(tv) + "°"); if (uv !== null) p.push(Math.round(uv) + "%");
    return { tv, testo: p.join(" · "), aria: (tv !== null ? "Temperatura " + fmt(tv) + " gradi" : "") + (tv !== null && uv !== null ? ", " : "") + (uv !== null ? "umidità " + Math.round(uv) + "%" : "") };
  }
  const rigaDato = (m, stanzaNome, sulDispositivo) => {
    const l = etichettaDato(m, stanzaNome, sulDispositivo), v = testoStato(m), g = genereDato(m);
    const aperto = (g === "finestra" || g === "porta") && attiva(m);
    return h("div", { class: "cs-dato" + (aperto ? " att" : ""), role: "group", "aria-label": l + ": " + v }, h("span", { class: "cs-d-l", text: l }), h("span", { class: "cs-d-v", text: v }));
  };

  /* ---- Timer di fine ciclo: «Finisce alle 21:40 · tra 35 min», conto alla rovescia locale (il backend corregge ogni refresh) ---- */
  const oraRoma = (iso) => { try { return new Date(iso).toLocaleTimeString("it-IT", { timeZone: "Europe/Rome", hour: "2-digit", minute: "2-digit", hour12: false }); } catch (e) { return ""; } };
  const durata = (sec) => { const m = Math.max(1, Math.ceil(sec / 60)); return m < 60 ? m + " min" : Math.floor(m / 60) + " h " + String(m % 60).padStart(2, "0"); };
  function fineInfo(d, breve) {
    if (!d || !d.fine_ciclo) return null;
    const t = Date.parse(d.fine_ciclo); if (!isFinite(t)) return null;
    const resta = Math.round((t - Date.now()) / 1000), boiler = d.fine_tipo === "riscaldamento";
    if (resta > 30) {
      const ora = oraRoma(d.fine_ciclo);
      return { testo: breve ? (boiler ? "Pronta " : "Fine ") + ora + " · " + durata(resta) : (boiler ? "Acqua calda alle " : "Finisce alle ") + ora + " · tra " + durata(resta), resta, perc: typeof d.avanzamento === "number" ? d.avanzamento : null };
    }
    if (d.terminato_da_s !== undefined && d.terminato_da_s !== null) { const ago = Math.max(0, -resta); if (ago < 3600) return { testo: "Ciclo terminato" + (ago >= 120 ? " " + durata(ago).replace("min", "min fa") : ""), resta: 0, perc: 100, fine: true }; return null; }
    return { testo: boiler ? "Quasi pronta" : "In conclusione", resta: 0, perc: 99 };
  }
  function nodoFine(d, breve) {
    const f = fineInfo(d, breve); if (!f) return null;
    return h("span", { class: "cs-fine" + (f.fine ? " ok" : ""), "data-fine": d.fine_ciclo, "data-breve": breve ? "1" : "0", "data-tipo": d.fine_tipo || "ciclo", text: f.testo });
  }
  function tickFine() {
    if (!radice || !radice.querySelectorAll) return;
    const els = radice.querySelectorAll("[data-fine]");
    for (let i = 0; i < els.length; i++) {
      const el = els[i], iso = el.getAttribute("data-fine");
      const f = fineInfo({ fine_ciclo: iso, fine_tipo: el.getAttribute("data-tipo") }, el.getAttribute("data-breve") === "1");
      if (f && f.testo !== el.textContent && !f.fine) el.textContent = f.testo;
    }
  }

  /* ---- Stato breve di un dispositivo e di un gruppo ---- */
  const tempTesto = (m) => { const n = num(m.stato); return n !== null && !unitaDi(m) ? fmt(n) + " °C" : testoStato(m); };
  const apertoDi = (d) => (d.misure || []).filter((m) => (tipoDi(m) === "finestra" || tipoDi(m) === "porta") && attiva(m));
  function statoD(d) {
    const p = d.principale;
    if (d.sintesi && d.sintesi.testo) return String(d.sintesi.testo);        // il backend sa già dire «Porta chiusa · 4,2° / -18°»
    if (p && !soloLettura(p)) {
      const x = testoStato(p), tm = (d.misure || []).find((m) => genereDato(m) === "temperatura");
      return tipoDi(p) === "clima" && x === "Acceso" && tm ? tempTesto(tm) : x;
    }
    const ap = apertoDi(d); if (ap.length) return tipoDi(ap[0]) === "porta" ? "Porta aperta" : "Aperta";
    const t = (d.misure || []).find((m) => genereDato(m) === "temperatura"); if (t) return tempTesto(t);
    const cs = (d.controlli || []).filter(commutabile); if (cs.length) return cs.filter(attiva).length + "/" + cs.length + " attivi";
    const m0 = (d.misure || [])[0]; if (m0) return testoStato(m0);
    return p ? testoStato(p) : "—";
  }
  const avvisoD = (d) => !!((d.sintesi && d.sintesi.avviso) || (d.apertura && d.apertura.stato === "aperta" && !(d.principale && tipoDi(d.principale) === "tapparella")));
  const attivoD = (d) => (typeof d.attivo === "boolean" ? d.attivo : d.principale && !soloLettura(d.principale) ? attiva(d.principale) : (d.controlli || []).some((c) => commutabile(c) && attiva(c)) || apertoDi(d).length > 0);
  const controlliDi = (g) => { const o = []; for (const d of g.dispositivi || []) { if (commutabile(d.principale)) o.push(d.principale); o.push(...(d.controlli || []).filter(commutabile)); } return o; };
  function statoGruppo(g) {
    const ds = g.dispositivi || [], cs = controlliDi(g);
    if (g.tipo === "adguard") { const pr = cs.find((c) => /protezione/i.test(c.nome) || /protezione|protection/i.test(c.id)); if (pr) return attiva(pr) ? "Protezione attiva" : "Protezione spenta"; }
    if (g.tipo === "frigate") { const dt = cs.filter((c) => /detect/i.test(c.nome) || /detect/i.test(c.id)); if (dt.length) return "Detect " + dt.filter(attiva).length + "/" + dt.length + " attivi"; }
    if (g.tipo === "media") { const pl = ds.filter((d) => d.principale && st(d.principale) === "playing").length; return pl ? plurale(pl, "in riproduzione", "in riproduzione") : "Niente in riproduzione"; }
    if (g.tipo === "meteo") { for (const d of ds) { const t = (d.misure || []).find((m) => genereDato(m) === "temperatura"); if (t) return tempTesto(t); } }
    return plurale(ds.length, "dispositivo", "dispositivi");
  }
  function attivoGruppo(g) {
    const cs = controlliDi(g);
    if (g.tipo === "adguard") { const pr = cs.find((c) => /protezione|protection/i.test(c.nome + " " + c.id)); return pr ? attiva(pr) : cs.some(attiva); }
    if (g.tipo === "media") return (g.dispositivi || []).some((d) => d.principale && attiva(d.principale));
    if (g.tipo === "meteo") return false;
    return cs.some(attiva);
  }

  /* ---- Intestazione: UNA riga di pillole ---- */
  function riepilogoCasa() {
    const ds = []; for (const s of stanzeDati()) ds.push(...dispDi(s));
    const luci = ds.map((d) => d.principale).filter((e) => e && tipoDi(e) === "luce" && !soloLettura(e)), lAcc = luci.filter(attiva).length;
    const fin = ds.reduce((n, d) => n + (d.misure || []).filter((m) => tipoDi(m) === "finestra" && attiva(m)).length, 0)
      + stanzeDati().reduce((n, s) => n + (s.libere || []).filter((m) => tipoDi(m) === "finestra" && attiva(m)).length, 0);
    const temps = stanzeDati().map((s) => metaStanza(s).tv).filter((v) => v !== null);
    const voci = [];
    if (luci.length) voci.push({ t: lAcc ? plurale(lAcc, "luce accesa", "luci accese") : "luci spente", on: lAcc > 0 });
    if (fin) voci.push({ t: plurale(fin, "finestra aperta", "finestre aperte"), warn: true });
    if (temps.length) voci.push({ t: fmt(temps.reduce((x, y) => x + y, 0) / temps.length) + "°" });
    const chi = dati && Array.isArray(dati.in_casa) ? dati.in_casa : null;
    if (chi) voci.push({ t: chi.length ? chi.slice(0, 2).join(", ") + (chi.length > 2 ? "…" : "") + " in casa" : "nessuno in casa", on: chi.length > 0 });
    return voci;
  }
  const bersagli = (tipo, cmd) => {
    const out = []; for (const s of stanzeDati()) for (const d of dispDi(s)) { const e = d.principale;
      if (!e || tipoDi(e) !== tipo || soloLettura(e) || e.sensibile) continue;
      if ((cmd === "spegni" || cmd === "chiudi") && attiva(e)) out.push(e.id);
    }
    return out;
  };
  /* ---- Porte e finestre: l'elenco arriva dal backend (dati.aperture); col vecchio formato lo ricavo dai sensori ---- */
  function apertureDi() {
    if (Array.isArray(dati && dati.aperture)) return dati.aperture;
    const o = [], vistiId = new Set();
    const aggiungi = (m, stanza) => { const g = genereDato(m); if ((g !== "finestra" && g !== "porta") || vistiId.has(m.id)) return; vistiId.add(m.id);
      o.push({ id: m.id, nome: m.nome, stanza: stanza || "", tipo: g, stato: attiva(m) ? "aperta" : "chiusa", cambiato: m.cambiato || "" }); };
    for (const s of stanzeDati()) { for (const d of dispDi(s)) for (const m of d.misure || []) aggiungi(m, s.nome); for (const m of s.libere || []) aggiungi(m, s.nome); }
    return o.sort((a, b) => (a.stato === "aperta" ? 0 : 1) - (b.stato === "aperta" ? 0 : 1));
  }
  const minutiDa = (iso) => { const t = Date.parse(iso || ""); if (!isFinite(t)) return null; return Math.max(0, Math.round((Date.now() - t) / 60000)); };
  const testoDa = (iso) => { const m = minutiDa(iso); if (m === null) return ""; if (m < 1) return "ora"; if (m < 60) return "da " + m + " min"; if (m < 1440) return "da " + Math.floor(m / 60) + " h"; return "da " + Math.floor(m / 1440) + " g"; };
  const nomeAp = (a) => (a.stanza && a.nome.toLowerCase().indexOf(a.stanza.toLowerCase()) < 0 ? a.nome + " · " + a.stanza : a.nome);
  function disegnaAperture() {
    svuota(apBox);
    const ap = dati && haContenuto(dati) ? apertureDi().filter((a) => a.stato !== "non disponibile") : [];
    if (!ap.length) { apBox.hidden = true; return; }
    const aperte = ap.filter((a) => a.stato === "aperta");
    if (!aperte.length) { apBox.hidden = true; return; }                 // tutte chiuse: niente banner
    const testo = aperte.length ? (aperte.length === 1 ? aperte[0].nome + " aperta" : aperte.length + " aperte") : "Tutte chiuse";
    apBox.hidden = false;
    apBox.appendChild(h("button", { type: "button", class: "cs-ap" + (aperte.length ? " warn" : " ok"), "aria-label": "Porte e finestre: " + testo + ". Tocca per il dettaglio.",
      onclick: () => { foglio = { tipo: "aperture" }; disegnaFoglio(); } },
      h("span", { class: "cs-ap-t", text: "Porte e finestre" }), h("span", { class: "cs-ap-v", text: testo }), h("span", { class: "cs-ap-chev", "aria-hidden": "true", text: "›" })));
  }
  function disegnaFoglioAperture() {
    const ap = apertureDi(), aperte = ap.filter((a) => a.stato === "aperta").length;
    const righe = ap.map((a) => h("div", { class: "cs-ap-riga" + (a.stato === "aperta" ? " warn" : ""), role: "group", "aria-label": nomeAp(a) + ": " + a.stato },
      h("span", { class: "cs-ap-nome", text: nomeAp(a) }),
      h("span", { class: "cs-ap-stato", text: a.stato === "aperta" ? "Aperta" : a.stato === "chiusa" ? "Chiusa" : "Non disponibile" }),
      a.cambiato && a.stato !== "non disponibile" ? h("span", { class: "cs-ap-da", text: testoDa(a.cambiato) }) : null));
    montaFoglio([intestazioneF(icona("finestra"), aperte > 0, "Porte e finestre", aperte ? plurale(aperte, "aperta", "aperte") : "Tutte chiuse"),
      h("div", { class: "cs-ap-lista" }, ...righe), h("button", { type: "button", class: "cs-btn sec", text: "Chiudi", onclick: chiudiFoglio })], "Porte e finestre", null);
  }
  function disegnaBarra() {
    svuota(pille); svuota(barra);
    disegnaAperture();
    if (!dati || !haContenuto(dati)) { barra.hidden = true; return; }
    const rr = riepilogoCasa();
    for (const x of rr) pille.appendChild(h("span", { class: "cs-pill" + (x.on ? " on" : "") + (x.warn ? " warn" : ""), text: x.t }));
    barra.classList.toggle("senza-pille", !rr.length);
    if (rr.length) barra.appendChild(pille);
    barra.appendChild(piu);
  }

  /* ---- Tessera di un dispositivo ---- */
  const haDettagli = (d) => { const p = d.principale; if (p && p.sensibile) return false; return !!((p && regolazione(p)) || (d.controlli || []).length || (d.misure || []).length); };
  function tessera(d) {
    const p = d.principale, e = p, stato = statoD(d);
    const sola = !!p && soloLettura(p) && !haDettagli(d) || (!p && !haDettagli(d));
    const on = attivoD(d), occ = !!(p && occupati.has(p.id));
    const cls = "cs-tess" + (on ? " on" : "") + (avvisoD(d) ? " avviso" : "") + (sola ? " lettura" : "") + (occ ? " occ" : "");
    const apertaF = apertoDi(d).length > 0;
    const pos = p ? posizione(p) : null;
    const fill = p && tipoDi(p) === "tapparella" && !sola ? h("span", { class: "cs-fill", "aria-hidden": "true", style: "height:" + Math.max(0, Math.min(100, pos !== null ? pos : (on ? 100 : 0))) + "%" }) : null;
    const avv = avvisoD(d), finAp = d.apertura && d.apertura.stato === "aperta";
    const dot = apertaF || avv || finAp ? h("span", { class: "cs-dot", role: "img", "aria-label": "Finestra aperta" }) : null;
    const ico = h("span", { class: "cs-t-ico" }, icona(iconaDi(d)));
    const tapp = p && tipoDi(p) === "tapparella" && d.apertura;
    const testi = h("span", { class: "cs-t-testi" }, h("span", { class: "cs-nome", text: d.nome }), h("span", { class: "cs-stato" + (avv ? " avv" : ""), text: stato }),
      tapp ? h("span", { class: "cs-finestra" + (finAp ? " avv" : ""), text: finAp ? "Finestra aperta" : "Finestra chiusa" }) : null, nodoFine(d, true));
    const nomeTipo = p ? NOMI_TIPO[tipoDi(p)] : "Dispositivo";
    if (sola) return h("div", { class: cls, role: "group", "aria-label": nomeTipo + " " + d.nome + ", " + stato }, h("span", { class: "cs-t-main" }, ico, testi));
    const cmd = p && !soloLettura(p) ? comandoTocco(p) : null, det = haDettagli(d);
    const azione = () => {
      const x = p ? trova(p.id) : null;
      if (x && cmd && !occupati.has(x.id)) { if (x.sensibile) apriConferma(x.id, comandoTocco(x)); else esegui(x.id, comandoTocco(x)); return; }
      if (det) apriDettagli(d.id);
    };
    const etichetta = (e && cmd ? descrizione(e, d.nome) : nomeTipo + " " + d.nome + ", " + stato + ". Tocca per aprire.") + (tapp ? " " + (finAp ? "Finestra aperta." : "Finestra chiusa.") : "");
    const main = h("button", { type: "button", class: "cs-t-main", "aria-label": etichetta, "aria-pressed": cmd ? (on ? "true" : "false") : null }, ico, testi);
    let tm = null, lungo = false;
    const ferma = () => { if (tm) { clearTimeout(tm); tm = null; } };
    main.addEventListener("pointerdown", () => { lungo = false; ferma(); if (det && cmd) tm = setTimeout(() => { tm = null; lungo = true; apriDettagli(d.id); }, 500); });
    ["pointerup", "pointercancel", "pointerleave"].forEach((n) => main.addEventListener(n, ferma));
    main.addEventListener("contextmenu", (ev) => { if (ev && ev.preventDefault) ev.preventDefault(); });
    main.addEventListener("click", () => { if (lungo) { lungo = false; return; } azione(); });
    const freccia = det ? h("button", { type: "button", class: "cs-t-piu", "aria-label": "Dettagli di " + d.nome, text: "›", onclick: () => apriDettagli(d.id) }) : null;
    return h("div", { class: cls }, fill, main, dot, freccia);
  }
  /* Tessera di un gruppo del «Sistema» (AdGuard, Telecamere, Sonos…): il tocco apre il foglio con tutti i suoi dispositivi. */
  function tesseraGruppo(g) {
    const stato = statoGruppo(g), on = attivoGruppo(g);
    const main = h("button", { type: "button", class: "cs-t-main", "aria-label": "Gruppo " + g.nome + ", " + stato + ". Tocca per aprire.",
      onclick: () => { espansi.clear(); if ((g.dispositivi || []).length === 1) espansi.add(g.dispositivi[0].id); foglio = { tipo: "gruppo", id: g.id }; disegnaFoglio(); } },
    h("span", { class: "cs-t-ico" }, icona(iconaGruppo(g))), h("span", { class: "cs-t-testi" }, h("span", { class: "cs-nome", text: g.nome }), h("span", { class: "cs-stato", text: stato })));
    return h("div", { class: "cs-tess cs-grp" + (on ? " on" : "") }, main, h("span", { class: "cs-t-piu cs-t-chev", "aria-hidden": "true", text: "›" }));
  }

  function render(senzaFoglio) {
    const sc = scorrevole(), y0 = sc ? sc.scrollTop : 0;
    disegnaCorpo(senzaFoglio);
    if (sc && sc.scrollTop !== y0) sc.scrollTop = y0;                 // il ridisegno non riporta mai in cima
  }
  function disegnaCorpo(senzaFoglio) {
    svuota(corpo);
    const stanze = stanzeDati().filter((s) => (dispDi(s).length || (s.libere || []).length) && (filtro === null || s.nome === filtro));
    for (const s of stanze) {
      const meta = metaStanza(s), disp = dispDi(s), libere = s.libere || [];
      const testaS = h("div", { class: "cs-sez-testa" }, h("h2", { class: "cs-stanza", text: s.nome }),
        meta.testo ? h("span", { class: "cs-meta", role: "group", "aria-label": meta.aria, text: meta.testo }) : null,
        libere.length ? h("button", { type: "button", class: "cs-sez-piu", "aria-label": "Misure di " + s.nome + " (" + libere.length + ")", text: "⋯", onclick: () => { foglio = { tipo: "misure", stanza: s.nome }; disegnaFoglio(); } }) : null);
      corpo.appendChild(h("section", { class: "cs-sez", "aria-label": s.nome }, testaS,
        disp.length ? h("div", { class: "cs-griglia" }, ...disp.map(tessera)) : null));
    }
    const gr = gruppiDati().filter((g) => (g.dispositivi || []).length);
    if (gr.length && (filtro === null || filtro === SISTEMA)) {
      corpo.appendChild(h("section", { class: "cs-sez cs-sistema", "aria-label": "Sistema" },
        h("div", { class: "cs-sez-testa" }, h("h2", { class: "cs-stanza", text: "Sistema" })),
        h("div", { class: "cs-griglia" }, ...gr.map(tesseraGruppo))));
    }
    disegnaBarra(); disegnaNd(); disegnaIncompleto(); if (!senzaFoglio) disegnaFoglio();
  }

  /* «N non disponibili» in fondo: apre un elenco di sola lettura (con «Nascondi per sempre» per ciascuno). */
  const nDisp = () => ((dati && dati.non_disponibili) || []).length;
  function disegnaNd() {
    svuota(ndBox);
    const n = nDisp(); ndBox.hidden = !n; if (!n) return;
    ndBox.appendChild(h("button", { type: "button", class: "cs-nd-b", "aria-label": plurale(n, "non disponibile", "non disponibili") + ": apri l’elenco", text: plurale(n, "non disponibile", "non disponibili") + " ›",
      onclick: () => { foglio = { tipo: "nd" }; disegnaFoglio(); } }));
  }
  function disegnaFoglioNd() {
    const l = (dati && dati.non_disponibili) || [];
    const righe = l.map((x) => h("div", { class: "cs-nd-riga" }, h("div", { class: "cs-nd-t" }, h("div", { class: "cs-nd-n", text: nomePulito(x.nome) }), h("div", { class: "cs-nd-s", text: [x.stanza, x.cambiato ? testoDa(x.cambiato) : ""].filter(Boolean).join(" · ") })),
      h("button", { type: "button", class: "cs-nd-x", "aria-label": "Nascondi per sempre " + x.nome, text: "Nascondi", onclick: async () => { await impostaVista(x.id, false); if (foglio && foglio.tipo === "nd") disegnaFoglio(); } })));
    montaFoglio([h("div", { class: "cs-f-testa" }, h("div", { class: "cs-f-tt" }, h("div", { class: "cs-f-nome", text: "Non disponibili" }), h("div", { class: "cs-f-stato", text: "Spenti o non raggiungibili da Home Assistant" })), chiudi()),
      h("div", { class: "cs-dati-lista" }, ...(righe.length ? righe : [h("p", { class: "cs-msg", role: "status", text: "Niente da mostrare." })])), h("button", { type: "button", class: "cs-btn sec", text: "Chiudi", onclick: chiudiFoglio })], "Non disponibili", null);
  }
  /* Dati vuoti o incompleti (Home Assistant non ha detto le stanze): lo dico, non mostro una schermata rotta. */
  function disegnaIncompleto() {
    svuota(incompleto);
    const ns = Number(dati && dati.n_stanze), conStanze = stanzeDati().filter((x) => x.nome !== "Altro" && dispDi(x).length).length;
    const manca = dati && (dati.meta_ok === false || (conStanze === 0 && tuttiD().length > 3) || (Number.isFinite(ns) && ns === 0 && tuttiD().length > 3));
    incompleto.hidden = !manca; if (!manca) return;
    incompleto.appendChild(h("span", { text: "Non riesco a leggere le stanze da Home Assistant: vedi i dispositivi ma non divisi per stanza." }));
    incompleto.appendChild(h("button", { type: "button", class: "cs-btn sec cs-btn-sm", text: "Riprova", onclick: () => { ricarica(); } }));
  }

  function vuoto() {
    svuota(corpo); navBox.hidden = true; svuota(barra); barra.hidden = true; ndBox.hidden = true; incompleto.hidden = true;
    corpo.appendChild(h("div", { class: "cs-vuoto", role: "status" },
      h("div", { class: "cs-vuoto-ico" }, icona("luce")),
      h("p", { class: "cs-vuoto-t", text: "Nessun dispositivo in Casa" }),
      h("p", { class: "cs-vuoto-s", text: "Abilita le entità da mostrare in Impostazioni › Casa, poi riprova." }),
      h("button", { type: "button", class: "cs-btn", text: "Riprova", onclick: () => { dati = null; ricarica(); } })));
  }

  /* ---- Da guardare: proposte dei controlli (regole, frigo, clima). Le approvi o le ignori tu, con la stessa conferma del Centro di Lio. ---- */
  async function caricaGuarda() {
    let voci = [];
    try { const r = await call("controlli_elenco"); voci = (r && Array.isArray(r.voci)) ? r.voci : []; } catch (e) { voci = []; }
    svuota(guardaBox);
    if (!voci.length) { guardaBox.hidden = true; return; }
    guardaBox.hidden = false;
    guardaBox.appendChild(h("h2", { class: "cs-stanza", text: "Da guardare" }));
    /* Il Centro di Lio e' l'unico posto dove si approva: qui solo il contatore, che lo apre. */
    if (opz && opz.apriCentro) {
      guardaBox.appendChild(h("div", { class: "cs-guarda-c" },
        h("div", { class: "cs-guarda-t", text: voci.length + (voci.length === 1 ? " proposta per la casa" : " proposte per la casa") }),
        h("div", { class: "cs-guarda-s", text: voci[0].titolo + (voci.length > 1 ? " e altre" : "") }),
        h("div", { class: "cs-guarda-b" },
          h("button", { type: "button", class: "cs-btn", text: "Apri il Centro di Lio", onclick: () => opz.apriCentro() }))));
      return;
    }
    for (const v of voci) {
      const decidi = async (cmd, btn) => {
        if (opz && opz.approva && opz.ignora) { await (cmd === "controlli_approva" ? opz.approva(v, cmd, btn, caricaGuarda) : opz.ignora(v, cmd, btn, caricaGuarda)); return; }
        try { await call(cmd, { id: v.id, conferma: true }); } catch (e) { mostraErrore("Non riesco adesso."); } caricaGuarda();
      };
      guardaBox.appendChild(h("div", { class: "cs-guarda-c" },
        h("div", { class: "cs-guarda-t", text: v.titolo }),
        h("div", { class: "cs-guarda-s", text: v.motivo + (v.nota ? " Suggerimento: " + v.nota + "." : "") }),
        h("div", { class: "cs-guarda-b" },
          h("button", { type: "button", class: "cs-btn", text: "Approva", onclick: (ev) => decidi("controlli_approva", ev.currentTarget) }),
          h("button", { type: "button", class: "cs-btn cs-btn-sec", text: "Ignora", onclick: (ev) => decidi("controlli_rifiuta", ev.currentTarget) }))));
    }
  }

  /* ---- Comandi con aggiornamento ottimistico ---- */
  async function esegui(id, cmd, valore, conferma) {
    const e = trova(id); if (!e || occupati.has(id)) return;
    const prima = { stato: e.stato, attrs: Object.assign({}, e.attrs || {}) };
    const o = effetto(e, cmd, valore);
    e.stato = o.stato; e.attrs = Object.assign({}, prima.attrs, o.attrs);
    occupati.add(id); mostraErrore(""); render();
    try {
      const args = { id, comando: cmd };
      if (valore !== undefined) args.valore = valore;
      if (conferma) args.conferma = true;
      const r = await call("casa_comando", args);
      if (r && (r.ok === false || r.errore)) throw new Error(String(r.errore || r.testo || "Comando non riuscito"));
      if (r && typeof r === "object") {
        if (r.stato !== undefined && r.stato !== null) e.stato = r.stato;
        if (r.attrs && typeof r.attrs === "object") e.attrs = Object.assign({}, prima.attrs, r.attrs);
      }
    } catch (err) {
      e.stato = prima.stato; e.attrs = prima.attrs;
      mostraErrore("Non riuscito: " + e.nome + (err && err.message ? " — " + err.message : "."));
    }
    occupati.delete(id); render();
    if (vivo) { setTimeout(aggiorna, 800); setTimeout(aggiorna, 2500); setTimeout(aggiorna, 6000); }   // il dispositivo ci mette un attimo: rileggo lo stato vero subito, poi di nuovo
  }

  /* ---- Fogli dal basso ---- */
  function chiudiFoglio() { foglio = null; disegnaFoglio(); }
  function apriDettagli(id) { foglio = { id, tipo: "dettagli" }; disegnaFoglio(); }
  function apriConferma(id, cmd) { foglio = { id, tipo: "conferma", cmd }; disegnaFoglio(); }

  const pintaRange = (inp, reg) => { if (inp.style && inp.style.setProperty) { const p = reg.max > reg.min ? ((num(inp.value) - reg.min) / (reg.max - reg.min)) * 100 : 0; inp.style.setProperty("--p", Math.max(0, Math.min(100, p)) + "%"); } };
  const chiudi = () => h("button", { type: "button", class: "cs-f-x", "aria-label": "Chiudi", text: "✕", onclick: chiudiFoglio });
  const montaFoglio = (corpoF, etichetta, primo) => {
    const f = h("div", { class: "cs-foglio", role: "dialog", "aria-modal": "true", "aria-label": etichetta }, h("div", { class: "cs-maniglia" }), ...corpoF);
    livello.appendChild(h("div", { class: "cs-vela", onclick: chiudiFoglio })); livello.appendChild(f);
    if (primo && primo.focus) primo.focus();
  };
  const intestazioneF = (ico, on, nome, stato) => h("div", { class: "cs-f-testa" },
    h("span", { class: "cs-f-ico" + (on ? " on" : "") }, ico), h("div", { class: "cs-f-tt" }, h("div", { class: "cs-f-nome", text: nome }), stato ? h("div", { class: "cs-f-stato", text: stato }) : null), chiudi());

  /* Interruttore secondario di un dispositivo: riga con etichetta e toggle (le entita' sensibili chiedono conferma). */
  const TRAD_CTL = { detect: "Rilevamento", motion: "Movimento", recordings: "Registrazioni", snapshots: "Istantanee", review_alerts: "Avvisi", review_detections: "Rilevamenti", loudness: "Loudness",
    touch_controls: "Controlli a sfioramento", night_sound: "Suono notturno", speech_enhancement: "Miglioramento del parlato", status_light: "Spia di stato", surround_enabled: "Surround",
    tv_autoplay: "TV autoplay", crossfade: "Dissolvenza incrociata", ungroup_on_autoplay: "Separa su autoplay" };
  /* «Sonos Beam Loudness» sul dispositivo «Sonos Beam» -> «Loudness»; «soggiorno_detect» -> «Rilevamento» */
  function etichettaCtl(e, d) {
    let n = String(e.nome || ""), base = String((d && d.nome) || "");
    const coda = String(e.id || "").split(".").slice(1).join(".").toLowerCase();
    for (const k of Object.keys(TRAD_CTL)) if (coda.endsWith("_" + k) || coda === k) return TRAD_CTL[k];
    if (base && n.toLowerCase().startsWith(base.toLowerCase() + " ")) n = n.slice(base.length + 1);
    return n ? n.charAt(0).toUpperCase() + n.slice(1) : String(e.nome || "");
  }
  function rigaControllo(e, d) {
    if (!commutabile(e)) return rigaDato(e, "", true);
    const on = attiva(e);
    const inp = h("input", { type: "checkbox", class: "cs-sw", "aria-label": e.nome + (e.sensibile ? " (richiede conferma)" : "") });
    inp.checked = on;
    inp.addEventListener("change", () => {
      const cmd = inp.checked ? "accendi" : "spegni";
      if (e.sensibile) { inp.checked = on; apriConferma(e.id, cmd); } else esegui(e.id, cmd);
    });
    return h("label", { class: "cs-ctl-riga" + (occupati.has(e.id) ? " occ" : "") }, h("span", { class: "cs-ctl-l", text: d ? etichettaCtl(e, d) : e.nome }), inp);
  }

  /* ---- Scelte (modalita', ventola, oscillazione, preset): chip da 44px, la corrente evidenziata ---- */
  const TRAD_SCELTA = { off: "Spento", auto: "Auto", cool: "Freddo", heat: "Caldo", dry: "Deumidifica", fan_only: "Solo ventola", heat_cool: "Auto", silent: "Silenzioso", quiet: "Silenzioso",
    low: "Bassa", medium: "Media", high: "Alta", vertical: "Oscillazione", horizontal: "Orizzontale", comfort: "Comfort", both: "Entrambe", "3d": "3D", on: "Sì", eco: "Eco", away: "Assenza", boost: "Potente",
    comfort: "Comfort", sleep: "Notte", none: "Nessuno", home: "Casa", activity: "Attività", program: "Programma", green: "Eco", fast: "Rapido", imemory: "Memoria", manual: "Manuale", night: "Notte" };
  const NOMI_HVAC = { cool: "Raffreddamento", auto: "Auto", heat_cool: "Auto", heat: "Riscaldamento", fan_only: "Ventilazione", dry: "Deumidificazione", off: "Spento" };
  function nomeScelta(v, k) {
    const x = String(v).toLowerCase();
    if (k === "hvac" && NOMI_HVAC[x]) return NOMI_HVAC[x];
    if (k === "fan" && (x === "quiet" || x === "silent")) return "Silenzioso unità interna";
    if ((k === "swing" || k === "swingh") && (x === "off" || x === "on" || x === "vertical" || x === "horizontal" || x === "3d" || x === "comfort")) return { off: "Oscillazione off", on: "Oscillazione", vertical: "Oscillazione", horizontal: "Oscillazione orizzontale", "3d": "Flusso comfort", comfort: "Flusso comfort" }[x];
    if (k === "preset" && x === "eco") return "Econo";
    if (k === "modo" && x === "boost") return "Potenziato";
    if (k === "fan" && /^\d+$/.test(x)) return "Livello " + x;
    if (TRAD_SCELTA[x]) return TRAD_SCELTA[x];
    const t = String(v).replace(/_/g, " ").trim(); return t ? t.charAt(0).toUpperCase() + t.slice(1).toLowerCase() : "";
  }
  function bloccoScelta(e, d, k, titolo, lista, corrente) {
    const ops = (Array.isArray(lista) ? lista : []).map(String).filter((x) => x);
    if (ops.length < 2) return [];
    const bottoni = ops.map((o) => h("button", { type: "button", class: "cs-chip" + (String(corrente).toLowerCase() === o.toLowerCase() ? " on" : ""), text: nomeScelta(o, k),
      "aria-pressed": String(corrente).toLowerCase() === o.toLowerCase() ? "true" : "false", "aria-label": titolo + ": " + nomeScelta(o, k) + " — " + d.nome, onclick: () => esegui(e.id, "imposta", k + ":" + o) }));
    return [h("div", { class: "cs-f-riga" }, h("span", { class: "cs-f-et", text: titolo })), h("div", { class: "cs-chips", role: "group", "aria-label": titolo + " " + d.nome }, ...bottoni)];
  }
  function bloccoAcqua(w, d) {
    const nodi = [], a = att(w), cur = primo(a, "current_temperature"), reg = regolazione(w);
    if (cur !== null) nodi.push(h("div", { class: "cs-dati-lista", role: "group", "aria-label": "Acqua " + fmt(cur) + " gradi" }, h("div", { class: "cs-dato" }, h("span", { class: "cs-d-l", text: "Acqua adesso" }), h("span", { class: "cs-d-v", text: fmt(cur) + " °C" }))));
    const corr = () => (valStep.has(w.id) ? valStep.get(w.id) : reg.valore);
    const val = h("span", { class: "cs-step-v", text: reg.testo(corr()) });
    const cambia = (dl) => {
      const nv = Math.min(reg.max, Math.max(reg.min, Math.round((corr() + dl) / reg.passo) * reg.passo));
      valStep.set(w.id, nv); val.textContent = reg.testo(nv);
      if (timerStep.has(w.id)) clearTimeout(timerStep.get(w.id));
      timerStep.set(w.id, setTimeout(() => { timerStep.delete(w.id); const v = valStep.get(w.id); valStep.delete(w.id); if (v !== undefined) esegui(w.id, "imposta", v); }, 700));
    };
    nodi.push(h("div", { class: "cs-f-riga" }, h("span", { class: "cs-f-et", text: "Imposta" })),
      h("div", { class: "cs-step", role: "group", "aria-label": "Temperatura impostata " + d.nome },
        h("button", { type: "button", class: "cs-preset cs-step-b", text: "−", "aria-label": "Diminuisci la temperatura dell'acqua", onclick: () => cambia(-reg.passo) }), val,
        h("button", { type: "button", class: "cs-preset cs-step-b", text: "+", "aria-label": "Aumenta la temperatura dell'acqua", onclick: () => cambia(reg.passo) })));
    const ops = (Array.isArray(a.operation_list) ? a.operation_list : []).filter((o) => String(o).toLowerCase() !== "off");
    nodi.push(...bloccoScelta(w, d, "modo", "Modalità", ops, a.operation_mode || ""));
    return nodi;
  }

  /* ---- Condizionatore (stile app Onecta): accensione, righe a due livelli che aprono un mini-foglio, interruttori Potente/Econo ---- */
  const FAN_MANUALE = ["1", "2", "3", "4", "5"];
  const rigaImp = (ico, et, val, aria, fn) => h("button", { type: "button", class: "cs-imp", "aria-label": et + ": " + val + " — " + aria, onclick: fn },
    h("span", { class: "cs-imp-i" }, icona(ico, 22)), h("span", { class: "cs-imp-t" }, h("span", { class: "cs-imp-e", text: et }), h("span", { class: "cs-imp-v", text: val })), h("span", { class: "cs-imp-f", text: "›" }));
  function bloccoClima(e, d) {
    const a = att(e), nodi = [], acceso = st(e) !== "off";
    nodi.push(h("button", { type: "button", class: "cs-btn sec", text: acceso ? "Spegni" : "Accendi", "aria-label": (acceso ? "Spegni " : "Accendi ") + d.nome, onclick: () => esegui(e.id, acceso ? "spegni" : "accendi") }));
    const lista = (k) => (Array.isArray(a[k]) ? a[k].map(String) : []);
    const modi = lista("hvac_modes").filter((x) => x !== "off");
    const apri = (chiave) => { foglio = { id: d.id, tipo: "scelta", chiave }; disegnaFoglio(); };
    if (modi.length > 1) nodi.push(rigaImp("modo", "Modalità", acceso ? nomeScelta(st(e), "hvac") : "Spento", "scegli la modalità", () => apri("hvac")));
    const fm = lista("fan_modes");
    if (fm.length > 1) { const c = String(a.fan_mode || ""); nodi.push(rigaImp("ventilatore", "Velocità ventola", nomeScelta(c, "fan") + (FAN_MANUALE.includes(c) ? " (manuale)" : ""), "scegli la velocità", () => apri("fan"))); }
    if (lista("swing_horizontal_modes").length > 1) nodi.push(rigaImp("flusso", "Direzione flusso orizzontale", nomeScelta(a.swing_horizontal_mode || "off", "swingh"), "scegli il flusso", () => apri("swingh")));
    if (lista("swing_modes").length > 1) nodi.push(rigaImp("flusso", "Direzione flusso verticale", nomeScelta(a.swing_mode || "off", "swing"), "scegli il flusso", () => apri("swing")));
    const pr = lista("preset_modes"), cur = String(a.preset_mode || "none");
    const tg = (x, nome) => pr.includes(x) ? h("label", { class: "cs-ctl-riga" + (occupati.has(e.id) ? " occ" : "") }, h("span", { class: "cs-ctl-l", text: nome }),
      (() => { const i = h("input", { type: "checkbox", class: "cs-sw", "aria-label": nome + " " + d.nome }); i.checked = cur === x; i.addEventListener("change", () => esegui(e.id, "imposta", "preset:" + (i.checked ? x : "none"))); return i; })()) : null;
    const tt = [tg("boost", "Potente"), tg("eco", "Econo")].filter(Boolean);
    if (tt.length) nodi.push(h("div", { class: "cs-ctl-lista", role: "group", "aria-label": "Funzioni di " + d.nome }, ...tt));
    return nodi;
  }
  function disegnaFoglioScelta() {
    const d = trovaD(foglio.did || foglio.id), e = d && d.principale; if (!e) { foglio = null; disegnaFoglio(); return; }
    const k = foglio.chiave, a = att(e), tit = { hvac: "Modalità", fan: "Velocità ventola", swing: "Direzione flusso verticale", swingh: "Direzione flusso orizzontale" }[k] || "Scegli";
    const chiave = { hvac: "hvac_modes", fan: "fan_modes", swing: "swing_modes", swingh: "swing_horizontal_modes" }[k];
    const tutte = (Array.isArray(a[chiave]) ? a[chiave] : []).map(String);
    const corr = k === "hvac" ? st(e) : String(a[{ fan: "fan_mode", swing: "swing_mode", swingh: "swing_horizontal_mode" }[k]] || "");
    const nodi = [h("div", { class: "cs-f-testa" }, h("button", { type: "button", class: "cs-f-x", "aria-label": "Indietro", text: "‹", onclick: () => { foglio = { id: d.id, tipo: "dettagli" }; disegnaFoglio(); } }), h("div", { class: "cs-f-tt" }, h("div", { class: "cs-f-nome", text: tit }), h("div", { class: "cs-f-stato", text: d.nome })), chiudi())];
    let ops = tutte.filter((x) => !(k === "hvac" && x === "off"));
    if (k === "fan") ops = ops.filter((x) => !FAN_MANUALE.includes(x)).concat(tutte.some((x) => FAN_MANUALE.includes(x)) ? ["manuale"] : []);
    const attivo = (o) => (k === "fan" && o === "manuale" ? FAN_MANUALE.includes(corr) : corr.toLowerCase() === o.toLowerCase());
    nodi.push(h("div", { class: "cs-chips", role: "group", "aria-label": tit }, ...ops.map((o) => h("button", { type: "button", class: "cs-chip" + (attivo(o) ? " on" : ""), text: o === "manuale" ? "Manuale" : nomeScelta(o, k),
      "aria-pressed": attivo(o) ? "true" : "false", onclick: () => esegui(e.id, "imposta", k + ":" + (o === "manuale" ? (tutte.includes("3") ? "3" : tutte.find((x) => FAN_MANUALE.includes(x))) : o)) }))));
    if (k === "fan" && FAN_MANUALE.includes(corr)) {
      const liv = tutte.filter((x) => FAN_MANUALE.includes(x)), i = liv.indexOf(corr);
      const vai = (dl) => { const n = liv[Math.min(liv.length - 1, Math.max(0, i + dl))]; if (n !== corr) esegui(e.id, "imposta", "fan:" + n); };
      nodi.push(h("div", { class: "cs-f-riga" }, h("span", { class: "cs-f-et", text: "Livello" }), h("span", { class: "cs-f-val", text: corr })),
        h("div", { class: "cs-step", role: "group", "aria-label": "Livello ventola" }, h("button", { type: "button", class: "cs-preset cs-step-b", text: "−", "aria-label": "Diminuisci il livello", onclick: () => vai(-1) }),
          h("span", { class: "cs-barre", "aria-hidden": "true" }, ...liv.map((x, j) => h("i", { class: j <= i ? "on" : "", style: "height:" + (10 + j * 6) + "px" }))),
          h("button", { type: "button", class: "cs-preset cs-step-b", text: "+", "aria-label": "Aumenta il livello", onclick: () => vai(1) })));
    }
    montaFoglio(nodi, tit, null);
  }

  /* ---- Robot aspirapolvere (stile app Roborock): stato, dati, avvisi, comandi, scelte, routine, consumabili, impostazioni ---- */
  const NOMI_OPZ = { quiet: "Silenziosa", balanced: "Bilanciata", turbo: "Turbo", max: "Max", max_plus: "Max+", gentle: "Delicata", custom: "Personalizza", off: "Spento", low: "Bassa", mild: "Leggera",
    medium: "Media", moderate: "Moderata", high: "Alta", intense: "Intensa", standard: "Standard", deep: "Profondo", deep_plus: "Profondo+", fast: "Veloce", vacuum: "Aspira", mop: "Lava",
    vacuum_and_mop: "Aspira e lava", vac_and_mop: "Aspira e lava", custom_water_flow: "Personalizza", smart_mode: "Intelligente" };
  const nomeOpz = (o) => NOMI_OPZ[String(o).toLowerCase()] || (String(o).replace(/_/g, " ").trim().replace(/^./, (c) => c.toUpperCase()));
  const NOMI_ROUTINE = { "after meals": "Dopo i pasti", "vac followed by mop": "Aspira e poi lava" };
  const idFin = (m, re) => re.test(String(m.id || "").toLowerCase());
  function bloccoRobot(d) {
    const p = d.principale, ctl = d.controlli || [], ms = d.misure || [], nodi = [];
    const mis = (re) => ms.find((m) => idFin(m, re));
    const bat = mis(/_(batteria|battery)$/), area = mis(/area_di_pulizia$|cleaning_area$/), dur = mis(/tempo_di_pulizie$|cleaning_time$/);
    const pill = (et, v) => h("span", { class: "cs-pill on", text: et + " " + v });
    const dati = [];
    if (bat && num(bat.stato) !== null) dati.push(pill("Batteria", Math.round(num(bat.stato)) + "%"));
    if (area && num(area.stato) !== null) dati.push(pill("Area", fmt(num(area.stato)) + " m²"));
    if (dur && num(dur.stato) !== null) { const sec = num(dur.stato), u = String(unitaDi(dur)); dati.push(pill("Durata", (u === "min" ? Math.round(sec) : Math.round(sec / 60)) + " min")); }
    if (dati.length) nodi.push(h("div", { class: "cs-robot-dati", role: "group", "aria-label": "Dati dell'ultima pulizia" }, ...dati));
    const avvisi = [];
    const acqua = mis(/mancanza_d_acqua$|water_shortage$/); if (acqua && st(acqua) === "on") avvisi.push("Serbatoio acqua vuoto");
    const err = mis(/errore_aspirapolvere$|vacuum_error$/); if (err && !/^(none|no_error|unknown|unavailable|ok|)$/.test(st(err))) avvisi.push("Errore: " + String(err.stato).replace(/_/g, " "));
    const CONS = [[/spazzola_principale|main_brush/, "Spazzola principale"], [/spazzola_laterale|side_brush/, "Spazzola laterale"], [/filtraggio|filter/, "Filtro"], [/sensore|sensor_time/, "Sensori"]];
    const cons = ms.filter((m) => /tempo_residuo|time_left|tempo_di_filtraggio_rimanente/.test(String(m.id || "")));
    for (const m of cons) { const n = num(m.stato); if (n !== null && n <= 0) { const c = CONS.find((x) => x[0].test(m.id)); avvisi.push("Da sostituire: " + (c ? c[1].toLowerCase() : m.nome)); } }
    for (const a of avvisi) nodi.push(h("div", { class: "cs-avviso", role: "status", text: "⚠ " + a }));
    const az = (et, v, aria) => h("button", { type: "button", class: "cs-chip", text: et, "aria-label": aria + " " + d.nome, onclick: () => esegui(p.id, "imposta", "azione:" + v) });
    nodi.push(h("div", { class: "cs-chips", role: "group", "aria-label": "Comandi del robot" }, az("Avvia", "start", "Avvia la pulizia di"), az("Pausa", "pause", "Metti in pausa"), az("Stop", "stop", "Ferma"),
      az("Torna alla base", "base", "Manda alla base"), az("Trova il robot", "trova", "Fai suonare")));
    const apri = (eid) => { foglio = { id: d.id, tipo: "scelta", eid }; disegnaFoglio(); };
    const sel = (re) => ctl.find((c) => c.dominio === "select" && idFin(c, re));
    const righe = [[sel(/cleaning_mode$|modalita_di_pulizia$/), "Modalità di pulizia"], [p && Array.isArray(att(p).fan_speed_list) && att(p).fan_speed_list.length > 1 ? p : null, "Potenza aspirazione"],
      [sel(/flusso_acqua|mop_intensity|intensita/), "Intensità lavaggio"], [sel(/modalita_panno|mop_mode/), "Percorso"], [sel(/mappa_selezionata|selected_map/), "Mappa"]];
    for (const [x, et] of righe) {
      if (!x) continue;
      const v = x.dominio === "vacuum" ? att(x).fan_speed : x.stato;
      nodi.push(rigaImp("modo", et, nomeOpz(v || "—"), "scegli", () => apri(x.id)));
    }
    const rout = ctl.filter((c) => c.dominio === "button" && st(c) !== "unavailable");
    if (rout.length) nodi.push(h("div", { class: "cs-f-sez", text: "Routine" }), h("div", { class: "cs-chips", role: "group", "aria-label": "Routine di pulizia" },
      ...rout.map((c) => { const n = String(c.nome || "").replace(new RegExp("^" + String(d.nome).replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s+", "i"), ""); const t = NOMI_ROUTINE[n.toLowerCase()] || n;
        return h("button", { type: "button", class: "cs-chip", text: t, "aria-label": "Avvia la routine " + t + " di " + d.nome, onclick: () => esegui(c.id, "accendi") }); })));
    if (cons.length) nodi.push(h("div", { class: "cs-f-sez", text: "Consumabili" }), h("div", { class: "cs-dati-lista", role: "group", "aria-label": "Consumabili" },
      ...cons.map((m) => { const c = CONS.find((x) => x[0].test(m.id)); const u = unitaDi(m); return h("div", { class: "cs-dato" }, h("span", { class: "cs-d-l", text: c ? c[1] : m.nome }), h("span", { class: "cs-d-v", text: testoStato(m) + (num(m.stato) !== null && !u ? " h" : "") })); })));
    const imp = ctl.filter(commutabile), chiave = "imp:" + d.id, aperto = espansi.has(chiave);
    if (imp.length) {
      nodi.push(h("button", { type: "button", class: "cs-btn sec", text: "Impostazioni (" + imp.length + ") " + (aperto ? "▴" : "▾"), "aria-expanded": aperto ? "true" : "false", onclick: () => { if (espansi.has(chiave)) espansi.delete(chiave); else espansi.add(chiave); render(); } }));
      if (aperto) nodi.push(h("div", { class: "cs-ctl-lista", role: "group", "aria-label": "Impostazioni di " + d.nome }, ...imp.map((c) => rigaControllo(c, d))));
    }
    return nodi;
  }
  /* Mini-foglio con le opzioni vere di un select o della potenza del robot */
  function disegnaFoglioOpz() {
    const d = trovaD(foglio.id), x = trova(foglio.eid); if (!d || !x) { foglio = null; disegnaFoglio(); return; }
    const vac = x.dominio === "vacuum", opz = (vac ? att(x).fan_speed_list : att(x).options) || [], corr = String(vac ? att(x).fan_speed : x.stato);
    const tit = vac ? "Potenza aspirazione" : /cleaning_mode|modalita_di_pulizia/.test(x.id) ? "Modalità di pulizia" : /flusso_acqua|mop_intensity/.test(x.id) ? "Intensità lavaggio" : /modalita_panno|mop_mode/.test(x.id) ? "Percorso" : "Mappa";
    const testa = h("div", { class: "cs-f-testa" }, h("button", { type: "button", class: "cs-f-x", "aria-label": "Indietro", text: "‹", onclick: () => { foglio = { id: d.id, tipo: "dettagli" }; disegnaFoglio(); } }),
      h("div", { class: "cs-f-tt" }, h("div", { class: "cs-f-nome", text: tit }), h("div", { class: "cs-f-stato", text: d.nome })), chiudi());
    const bott = opz.map(String).map((o) => h("button", { type: "button", class: "cs-chip" + (o === corr ? " on" : ""), text: nomeOpz(o), "aria-pressed": o === corr ? "true" : "false", onclick: () => esegui(x.id, "imposta", (vac ? "fan:" : "opt:") + o) }));
    montaFoglio([testa, h("div", { class: "cs-chips", role: "group", "aria-label": tit }, ...bott)], tit, null);
  }

  /* Corpo del foglio di un dispositivo (usato anche nelle righe espanse di un gruppo): controllo principale,
     «Controlli» (interruttori), «Dati» (misure). Ritorna {nodi, primo}. */
  function corpoD(d, nomeStanza) {
    const p = d.principale, nodi = []; let primo = null;
    const fi = fineInfo(d, false);
    if (fi) {
      const perc = fi.perc !== null && fi.perc !== undefined ? Math.max(0, Math.min(100, fi.perc)) : null;
      nodi.push(h("div", { class: "cs-timer", role: "group", "aria-label": fi.testo },
        nodoFine(d, false),
        perc !== null ? h("div", { class: "cs-barra", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(perc) }, h("span", { style: "width:" + perc + "%" })) : null));
    }
    if (p && !p.sensibile) {
      const e = p, t = tipoDi(e), stato = testoStato(e), reg = regolazione(e), cmd = soloLettura(e) ? null : comandoTocco(e);
      if (t === "aspirapolvere") nodi.push(...bloccoRobot(d));
      else if (t === "tapparella" && reg) {
        const lab = h("span", { class: "cs-f-val", text: stato });
        const inp = h("input", { type: "range", class: "cs-range cs-range-grande", min: reg.min, max: reg.max, step: reg.passo, "aria-label": "Posizione " + d.nome });
        inp.value = String(reg.valore); pintaRange(inp, reg);
        inp.addEventListener("input", () => { const v = num(inp.value); if (v !== null) { lab.textContent = testoPosizione(e, v); pintaRange(inp, reg); } });
        inp.addEventListener("change", () => { const v = num(inp.value); if (v !== null) esegui(e.id, "imposta", v); });   // si invia al rilascio, non a ogni pixel
        const pre = (testo, aria, fn) => h("button", { type: "button", class: "cs-preset", text: testo, "aria-label": aria, onclick: fn });
        nodi.push(h("div", { class: "cs-f-riga" }, h("span", { class: "cs-f-et", text: "Altezza" }), lab), inp,
          h("div", { class: "cs-presets" }, pre("Chiusa", "Chiudi " + d.nome + " del tutto", () => esegui(e.id, "chiudi")), pre("50%", "Porta " + d.nome + " al 50%", () => esegui(e.id, "imposta", 50)), pre("Aperta", "Apri " + d.nome + " del tutto", () => esegui(e.id, "apri"))));
        primo = inp;
      } else if (t === "clima" && reg) {
        const cur = () => (valStep.has(e.id) ? valStep.get(e.id) : reg.valore);
        const val = h("span", { class: "cs-step-v", text: reg.testo(cur()) });
        const cambia = (dl) => {
          const nv = Math.min(reg.max, Math.max(reg.min, Math.round((cur() + dl) / reg.passo) * reg.passo));
          valStep.set(e.id, nv); val.textContent = reg.testo(nv);
          if (timerStep.has(e.id)) clearTimeout(timerStep.get(e.id));
          timerStep.set(e.id, setTimeout(() => { timerStep.delete(e.id); const v = valStep.get(e.id); valStep.delete(e.id); if (v !== undefined) esegui(e.id, "imposta", v); }, 700));
        };
        const meno = h("button", { type: "button", class: "cs-preset cs-step-b", text: "−", "aria-label": "Diminuisci la temperatura di " + d.nome, onclick: () => cambia(-reg.passo) });
        nodi.push(h("div", { class: "cs-f-riga" }, h("span", { class: "cs-f-et", text: "Temperatura impostata" })),
          h("div", { class: "cs-step", role: "group", "aria-label": "Temperatura impostata " + d.nome }, meno, val, h("button", { type: "button", class: "cs-preset cs-step-b", text: "+", "aria-label": "Aumenta la temperatura di " + d.nome, onclick: () => cambia(reg.passo) })));
        primo = meno;
      } else if (reg) {
        const lab = h("span", { class: "cs-f-val", text: reg.testo(reg.valore) });
        const inp = h("input", { type: "range", class: "cs-range cs-range-grande", min: reg.min, max: reg.max, step: reg.passo, "aria-label": reg.etichetta + (t === "media" ? " di " + d.nome : "") });
        inp.value = String(reg.valore); pintaRange(inp, reg);
        inp.addEventListener("input", () => { const v = num(inp.value); if (v !== null) { lab.textContent = reg.testo(v); pintaRange(inp, reg); } });
        inp.addEventListener("change", () => { const v = num(inp.value); if (v !== null) esegui(e.id, "imposta", v); });
        nodi.push(h("div", { class: "cs-f-riga" }, h("span", { class: "cs-f-et", text: reg.etichetta }), lab), inp);
        primo = inp;
      }
      if (t === "clima") nodi.push(...bloccoClima(e, d));
      if (cmd && t !== "tapparella") {
        const et = (ETICHETTA_FOGLIO[t] && ETICHETTA_FOGLIO[t][cmd]) || ETICHETTE_CMD[cmd];
        nodi.push(h("button", { type: "button", class: "cs-btn sec", text: et, "aria-label": et + " " + d.nome, onclick: () => esegui(e.id, cmd) }));
      }
    }
    const wh = (d.controlli || []).find((x) => x.dominio === "water_heater");
    if (wh) nodi.push(...bloccoAcqua(wh, d));
    const robot = !!(p && tipoDi(p) === "aspirapolvere");
    const cs = robot ? [] : (d.controlli || []).filter((x) => x.dominio !== "water_heater");
    if (cs.length) nodi.push(h("div", { class: "cs-f-sez", text: "Controlli" }), h("div", { class: "cs-ctl-lista", role: "group", "aria-label": "Controlli di " + d.nome }, ...cs.map((c) => rigaControllo(c, d))));
    const ms = robot ? [] : (d.misure || []).filter((m) => !(wh && /proc_req_temp/.test(String(m.id || ""))));   // «richiesta del processo» (16°) non e' la temperatura dell'acqua
    if (ms.length) nodi.push(h("div", { class: "cs-f-sez", text: "Dati" }), h("div", { class: "cs-dati-lista", role: "group", "aria-label": "Misure di " + d.nome }, ...ms.map((m) => rigaDato(m, nomeStanza || "", true))));
    return { nodi, primo };
  }

  function disegnaFoglio() {
    svuota(livello);
    if (!foglio) return;
    portale();
    if (foglio.tipo === "nd") { disegnaFoglioNd(); return; }
    if (foglio.tipo === "massa") { disegnaFoglioMassa(); return; }
    if (foglio.tipo === "menu") { disegnaFoglioMenu(); return; }
    if (foglio.tipo === "misure") { disegnaFoglioMisure(); return; }
    if (foglio.tipo === "aperture") { disegnaFoglioAperture(); return; }
    if (foglio.tipo === "vista") { disegnaFoglioVista(); return; }
    if (foglio.tipo === "gruppo") { disegnaFoglioGruppo(); return; }
    if (foglio.tipo === "scelta") { if (foglio.eid) disegnaFoglioOpz(); else disegnaFoglioScelta(); return; }
    if (foglio.tipo === "conferma") {
      const e = trova(foglio.id); if (!e) { foglio = null; return; }
      const t = tipoDi(e), cmd = foglio.cmd;
      const testa = intestazioneF(icona(t), attiva(e), e.nome, testoStato(e));
      const ok = h("button", { type: "button", class: "cs-btn", text: "Conferma", "aria-label": "Conferma: " + ETICHETTE_CMD[cmd].toLowerCase() + " " + e.nome, onclick: () => { chiudiFoglio(); esegui(e.id, cmd, undefined, true); } });
      montaFoglio([testa, h("p", { class: "cs-f-testo", text: "Vuoi " + VERBI[cmd] + " «" + e.nome + "»? È un’azione che richiede conferma." }), ok, h("button", { type: "button", class: "cs-btn sec", text: "Annulla", onclick: chiudiFoglio })], e.nome, ok);
      return;
    }
    const d = trovaD(foglio.id); if (!d) { foglio = null; return; }
    const s = stanzaDiD(d.id), c = corpoD(d, s ? s.nome : "");
    const on = attivoD(d);
    const corpoF = [intestazioneF(icona(iconaDi(d)), on, d.nome, statoD(d)), ...c.nodi];
    corpoF.push(h("button", { type: "button", class: "cs-btn sec", text: "Nascondi da Casa", "aria-label": "Nascondi " + d.nome + " da Casa",
      onclick: async () => { chiudiFoglio(); await impostaVista(d.id, false); } }));
    montaFoglio(corpoF, d.nome, c.primo);
  }

  /* Foglio di un gruppo del «Sistema»: tutti i suoi dispositivi, ciascuno una riga espandibile con i propri controlli. */
  /* Nomi puliti degli altoparlanti: «My bedroom speaker» -> «Camera», «ALL» -> «Tutta la casa», niente maiuscole urlate. */
  function nomePulito(n) {
    let t = String(n || "").replace(/\s+/g, " ").trim();
    if (/^all$/i.test(t)) return "Tutta la casa";
    const ST = [[/bed ?room|camera/i, "Camera"], [/bath ?room|bagno/i, "Bagno"], [/living ?room|soggiorno|sala/i, "Soggiorno"], [/kitchen|cucina/i, "Cucina"]];
    if (/^(my )?(bedroom|bathroom|living room|kitchen)( speaker)?$/i.test(t) || /^(bathroom|bedroom|kitchen) speaker$/i.test(t)) { for (const [r, v] of ST) if (r.test(t)) return v; }
    if (t === t.toUpperCase() && /[A-Z]{2}/.test(t)) t = t.charAt(0) + t.slice(1).toLowerCase();
    return t;
  }
  const èGruppoAudio = (d) => { const p = d.principale, n = String(d.nome || ""); return /\+|tutta la casa|^all$/i.test(n) || (p && Array.isArray(att(p).group_members) && att(p).group_members.length > 1 && /\+|casa|^all$/i.test(n)); };
  const statoAudio = (e) => {
    const s0 = st(e), t = att(e).media_title ? String(att(e).media_title) : "";
    if (s0 === "playing" || s0 === "buffering") return "In riproduzione" + (t ? " · " + t : "");
    if (s0 === "paused") return "In pausa" + (t ? " · " + t : "");
    if (s0 === "off") return "Spento";
    return "Inattivo";
  };
  const bIcona = (nome, aria, fn, extra) => h("button", { type: "button", class: "cs-ib" + (extra ? " " + extra : ""), "aria-label": aria, onclick: fn }, icona(nome, 22));
  function cardAltoparlante(d) {
    const e = d.principale, reg = regolazione(e), suona = st(e) === "playing" || st(e) === "buffering";
    const imp = (d.controlli || []).filter(commutabile), chiave = "imp:" + d.id, aperto = espansi.has(chiave);
    const rig = [bIcona("precedente", "Precedente: " + nomePulito(d.nome), () => esegui(e.id, "imposta", "precedente")),
      bIcona(suona ? "pausa" : "play", (suona ? "Pausa: " : "Riproduci: ") + nomePulito(d.nome), () => esegui(e.id, suona ? "spegni" : "accendi"), "pp"),
      bIcona("successivo", "Successivo: " + nomePulito(d.nome), () => esegui(e.id, "imposta", "successivo"))];
    if (reg) {
      const lab = h("span", { class: "cs-spk-vol", text: reg.testo(reg.valore) });
      const inp = h("input", { type: "range", class: "cs-range cs-range-slim", min: reg.min, max: reg.max, step: reg.passo, "aria-label": "Volume di " + nomePulito(d.nome) });
      inp.value = String(reg.valore); pintaRange(inp, reg);
      inp.addEventListener("input", () => { const v = num(inp.value); if (v !== null) { lab.textContent = reg.testo(v); pintaRange(inp, reg); } });
      inp.addEventListener("change", () => { const v = num(inp.value); if (v !== null) esegui(e.id, "imposta", v); });
      rig.push(inp, lab);
    }
    return h("div", { class: "cs-spk" + (suona ? " on" : "") },
      h("div", { class: "cs-spk-testa" }, h("span", { class: "cs-spk-n", text: nomePulito(d.nome) }), h("span", { class: "cs-spk-s", text: statoAudio(e) })),
      h("div", { class: "cs-spk-ctl" }, ...rig),
      imp.length ? h("button", { type: "button", class: "cs-spk-imp", "aria-expanded": aperto ? "true" : "false", "aria-label": "Impostazioni di " + nomePulito(d.nome) + (aperto ? ": chiudi" : ": apri"),
        onclick: () => { if (espansi.has(chiave)) espansi.delete(chiave); else espansi.add(chiave); disegnaFoglio(); } }, h("span", { text: "Impostazioni" }), h("span", { class: "cs-spk-nn", text: String(imp.length) }), h("span", { "aria-hidden": "true", text: aperto ? "⌃" : "⌄" })) : null,
      imp.length && aperto ? h("div", { class: "cs-tg-lista" }, ...imp.map((c) => rigaControllo(c, d))) : null);
  }
  function foglioMedia(g) {
    const ds = (g.dispositivi || []).slice();
    const audio = ds.filter((d) => d.principale && tipoDi(d.principale) === "media");
    const gruppiA = audio.filter(èGruppoAudio), altop = audio.filter((d) => !èGruppoAudio(d));
    const altri = ds.filter((d) => !audio.includes(d));
    const suona = (d) => (st(d.principale) === "playing" ? 0 : st(d.principale) === "paused" ? 1 : 2);
    altop.sort((a, b) => suona(a) - suona(b) || nomePulito(a.nome).localeCompare(nomePulito(b.nome)));
    const nodi = [];
    if (altop.length) nodi.push(h("div", { class: "cs-f-sez", text: "Altoparlanti" }), ...altop.map(cardAltoparlante));
    if (gruppiA.length) nodi.push(h("div", { class: "cs-f-sez", text: "Gruppi" }), ...gruppiA.map((d) => {
      const e = d.principale, suonaG = st(e) === "playing";
      return h("div", { class: "cs-spk cs-spk-g" + (suonaG ? " on" : "") }, h("div", { class: "cs-spk-testa" }, h("span", { class: "cs-spk-n", text: nomePulito(d.nome) }), h("span", { class: "cs-spk-s", text: statoAudio(e) })),
        h("div", { class: "cs-spk-ctl" }, bIcona(suonaG ? "pausa" : "play", (suonaG ? "Pausa: " : "Riproduci: ") + nomePulito(d.nome), () => esegui(e.id, suonaG ? "spegni" : "accendi"), "pp")));
    }));
    const impAlt = []; for (const d of altri) { if (d.principale && commutabile(d.principale)) impAlt.push([d.principale, d]); for (const c of (d.controlli || []).filter(commutabile)) impAlt.push([c, d]); }
    if (impAlt.length) nodi.push(h("div", { class: "cs-f-sez", text: "Altro" }), h("div", { class: "cs-tg-lista" }, ...impAlt.map(([c, d]) => rigaControllo(c, d.principale === c ? { nome: "" } : d))));
    return nodi;
  }
  /* AdGuard, telecamere, meteo: una riga per dispositivo con i suoi interruttori compatti dentro. */
  function righeGruppo(g) {
    const unico = (g.dispositivi || []).length === 1;
    const ordinati = (g.dispositivi || []).slice().sort((a, b) => (attivoD(b) ? 1 : 0) - (attivoD(a) ? 1 : 0));
    return ordinati.map((d) => {
      if (unico) return h("div", { class: "cs-gr-corpo" }, ...corpoD(d, g.nome).nodi);
      const aperto = espansi.has(d.id);
      const testaR = h("button", { type: "button", class: "cs-gr-testa", "aria-expanded": aperto ? "true" : "false", "aria-label": d.nome + ", " + statoD(d) + (aperto ? ". Chiudi i dettagli" : ". Apri i dettagli"),
        onclick: () => { if (espansi.has(d.id)) espansi.delete(d.id); else espansi.add(d.id); disegnaFoglio(); } },
      h("span", { class: "cs-gr-n", text: d.nome }), h("span", { class: "cs-gr-s", text: statoD(d) }), h("span", { class: "cs-gr-c", "aria-hidden": "true", text: aperto ? "⌃" : "⌄" }));
      return h("div", { class: "cs-gr-riga" + (aperto ? " aperto" : "") }, testaR, aperto ? h("div", { class: "cs-gr-corpo" }, ...corpoD(d, g.nome).nodi) : null);
    });
  }
  function disegnaFoglioGruppo() {
    const g = gruppiDati().find((x) => x.id === foglio.id); if (!g) { foglio = null; return; }
    const corpoG = g.tipo === "media" ? h("div", { class: "cs-media" }, ...foglioMedia(g)) : h("div", { class: "cs-gr-lista" }, ...righeGruppo(g));
    const ndn = Number(g.non_disponibili) || 0;
    montaFoglio([intestazioneF(icona(iconaGruppo(g)), attivoGruppo(g), g.nome, statoGruppo(g)), corpoG,
      ndn ? h("p", { class: "cs-nd-nota", role: "status", text: plurale(ndn, "elemento non disponibile", "elementi non disponibili") + " (nascosti)" }) : null], g.nome, null);
  }

  /* Vista: cosa si vede in Casa. Le nascoste restano attive per notifiche e controlli; qui l'utente sceglie. */
  async function impostaVista(id, mostra) {
    mostraErrore("");
    try { await call("casa_vista_imposta", { id, mostra, conferma: true }); }
    catch (err) { mostraErrore("Non riesco a cambiare la vista adesso."); return false; }
    await ricarica(); return true;
  }

  async function disegnaFoglioVista() {
    const testaV = h("div", { class: "cs-f-testa" }, h("div", { class: "cs-f-tt" }, h("div", { class: "cs-f-nome", text: "Gestisci vista" }), h("div", { class: "cs-f-stato", text: "Nascosti da Casa, ancora attivi per notifiche e controlli" })), chiudi());
    const lista = h("div", { class: "cs-dati-lista", role: "group", "aria-label": "Elementi nascosti" });
    montaFoglio([testaV, lista], "Gestisci vista", null);
    lista.appendChild(h("p", { class: "cs-msg", role: "status", text: "Caricamento…" }));
    let r = null;
    try { r = await call("casa_vista"); } catch (err) { r = null; }
    if (!foglio || foglio.tipo !== "vista") return;
    svuota(lista);
    const nas = r && Array.isArray(r.nascoste) ? r.nascoste : null;
    if (!nas) { lista.appendChild(h("p", { class: "cs-msg", role: "alert", text: "Non riesco a leggere l’elenco adesso." })); return; }
    if (!nas.length) { lista.appendChild(h("p", { class: "cs-msg", role: "status", text: "Niente di nascosto: Casa mostra già tutto ciò che serve." })); return; }
    for (const n of nas) {
      const inp = h("input", { type: "checkbox", class: "cs-sw", "aria-label": "Mostra in Casa: " + n.nome });
      inp.checked = false;
      inp.addEventListener("change", async () => {
        inp.disabled = true;
        const ok = await impostaVista(n.id, inp.checked);
        if (!ok) { inp.checked = !inp.checked; inp.disabled = false; return; }
        if (foglio && foglio.tipo === "vista") disegnaFoglio();
      });
      lista.appendChild(h("label", { class: "cs-vista-riga" }, h("span", { class: "cs-d-l", text: n.nome + (n.stanza ? " · " + n.stanza : "") }), h("span", { class: "cs-d-v" }, h("span", { text: "Mostra in Casa" }), inp)));
    }
  }

  function disegnaFoglioMenu() {
    const voci = [["luce", "spegni", "Spegni tutte le luci"], ["tapparella", "chiudi", "Chiudi tutte le tapparelle"]];
    const righe = voci.map(([tipo, cmd, et]) => { const ids = bersagli(tipo, cmd);
      return h("button", { type: "button", class: "cs-f-voce", disabled: ids.length ? null : true, "aria-label": et + (ids.length ? " (" + ids.length + ")" : ": niente da fare"),
        onclick: () => { foglio = { tipo: "massa", ids, cmd, nomeTipo: tipo }; disegnaFoglio(); } },
        h("span", { text: et }), h("span", { class: "cs-f-n", text: ids.length ? String(ids.length) : "—" })); });
    const nn = dati && Number(dati.nascoste) > 0 ? Number(dati.nascoste) : 0;
    const vista = h("button", { type: "button", class: "cs-f-voce", "aria-label": "Gestisci vista" + (nn ? " (" + nn + " nascosti)" : ""),
      onclick: () => { foglio = { tipo: "vista" }; disegnaFoglio(); } }, h("span", { text: "Gestisci vista" }), h("span", { class: "cs-f-n", text: nn ? String(nn) : "" }));
    montaFoglio([h("div", { class: "cs-f-testa" }, h("div", { class: "cs-f-tt" }, h("div", { class: "cs-f-nome", text: "Azioni rapide" })), chiudi()), ...righe, vista], "Azioni rapide", righe.find((r) => !r.disabled));
  }

  function disegnaFoglioMisure() {
    const s = stanzeDati().find((x) => x.nome === foglio.stanza); if (!s) { foglio = null; return; }
    montaFoglio([h("div", { class: "cs-f-testa" }, h("div", { class: "cs-f-tt" }, h("div", { class: "cs-f-nome", text: "Misure · " + s.nome })), chiudi()),
      h("div", { class: "cs-dati-lista", role: "group", "aria-label": "Misure di " + s.nome }, ...(s.libere || []).map((m) => rigaDato(m, s.nome, false)))], "Misure di " + s.nome, null);
  }

  function disegnaFoglioMassa() {
    const { ids, cmd, nomeTipo } = foglio;
    const nome = nomeTipo === "luce" ? (ids.length === 1 ? "luce" : "luci") : (ids.length === 1 ? "tapparella" : "tapparelle");
    const q = (cmd === "spegni" ? "Spegnere " : "Chiudere ") + (ids.length === 1 ? "1 " : ids.length + " ") + nome + "?";
    const conf = h("button", { type: "button", class: "cs-btn", text: "Conferma", "aria-label": "Conferma: " + q,
      onclick: async () => { const lista = ids.slice(); chiudiFoglio(); for (const id of lista) await esegui(id, cmd); } });
    montaFoglio([h("p", { class: "cs-f-testo", text: q }), conf, h("button", { type: "button", class: "cs-btn sec", text: "Annulla", onclick: chiudiFoglio })], q, conf);
  }

  /* ---- Caricamento ---- */
  async function ricarica() {
    mostraErrore("");
    if (!dati) { svuota(corpo); corpo.appendChild(h("p", { class: "cs-msg", role: "status", text: "Caricamento…" })); }
    try {
      const r = await call("casa_home");
      const nuovo = r && typeof r === "object" ? r : { vuota: true, stanze: [] };
      NOTTE = vero(nuovo.notte);
      if (!Array.isArray(nuovo.stanze)) nuovo.stanze = [];
      if (opz.salvaCopia && !nuovo.vuota) { try { opz.salvaCopia(nuovo); } catch (e) { /* ignora */ } }   // prima di normalizzare: la copia resta leggera
      dati = normalizza(nuovo);
    } catch (err) {
      if (!dati) {
        svuota(corpo);
        corpo.appendChild(h("div", { class: "cs-vuoto" }, h("p", { class: "cs-vuoto-t", role: "alert", text: "Casa non raggiungibile" }),
          h("p", { class: "cs-vuoto-s", text: "Controlla la connessione e riprova." }),
          h("button", { type: "button", class: "cs-btn", text: "Riprova", onclick: ricarica })));
      } else mostraErrore("Aggiornamento non riuscito.");
      return;
    }
    if (dati.vuota || !haContenuto(dati)) { vuoto(); return; }
    costruisciNav(); render(); stampaOrario();
  }
  /* ---- Aggiornamento live: ogni ~10 s (pausa in background), sul posto, senza toccare fogli aperti / cursori in uso ---- */
  let inVolo = false, ultimoTocco = 0, timer = null, fermo = false;
  const adesso = () => { const t = new Date(), z = (n) => (n < 10 ? "0" : "") + n; return z(t.getHours()) + ":" + z(t.getMinutes()); };
  const segnaTocco = () => { ultimoTocco = Date.now(); };
  ["pointerdown", "touchstart", "input", "keydown"].forEach((n) => radice.addEventListener(n, segnaTocco));
  let toccando = false, ultimoScroll = 0, daRifare = false;
  radice.addEventListener("touchstart", () => { toccando = true; });
  ["touchend", "touchcancel"].forEach((n) => radice.addEventListener(n, () => { toccando = false; ultimoScroll = Date.now(); }));
  const scr0 = scorrevole(); if (scr0 && scr0.addEventListener) scr0.addEventListener("scroll", () => { ultimoScroll = Date.now(); }, { passive: true });
  const stoScorrendo = () => toccando || Date.now() - ultimoScroll < 1500;      // mai sostituire i nodi sotto il dito o durante l'inerzia (iPhone)
  const nascosto = () => typeof document !== "undefined" && (document.hidden === true || document.visibilityState === "hidden");
  function stampaOrario(dd) {
    dd = dd || dati; aggiornato.hidden = false;
    const nd = dd ? [].concat(dd.stanze || [], dd.gruppi || []).reduce((a, x) => a + (x.dispositivi || []).length, 0) : 0;
    const ns = dd ? (dd.stanze || []).filter((x) => x.nome !== "Altro" && (x.dispositivi || []).length).length : 0;
    const ok = !dd || dd.meta_ok !== false && ns > 0;
    aggiornato.classList.toggle("avv", !ok);
    aggiornato.textContent = "Aggiornato alle " + adesso() + (dd ? " · " + plurale(nd, "dispositivo", "dispositivi") + " · " + (ns === 1 ? "1 stanza" : ns + " stanze") + (ok ? "" : " · stanze: da controllare") : "");
  }
  const firmaF = () => { if (!foglio) return ""; if (foglio.tipo === "dettagli") return JSON.stringify(trovaD(foglio.id)); if (foglio.tipo === "gruppo") return JSON.stringify((gruppiDati().find((g) => g.id === foglio.id) || {}).dispositivi || null); if (foglio.tipo === "aperture") return JSON.stringify(dati.aperture || null); return "-"; };
  async function aggiorna() {
    if (fermo || inVolo || !dati || !haContenuto(dati) || occupati.size || nascosto()) return;
    if (stoScorrendo()) { daRifare = true; setTimeout(() => { if (daRifare && !fermo) aggiorna(); }, 1700); return; }
    daRifare = false; inVolo = true;
    try {
      const r = await call("casa_home");
      if (fermo || occupati.size || !r || typeof r !== "object" || r.vuota || !Array.isArray(r.stanze)) return;
      NOTTE = vero(r.notte);
      const nuovo = normalizza(r);
      stampaOrario(nuovo); mostraErrore("");
      if (JSON.stringify(nuovo) === JSON.stringify(dati)) return;       // niente è cambiato: non ridisegno nulla
      if (opz.salvaCopia) { try { opz.salvaCopia(nuovo); } catch (e) { /* ignora */ } }
      const prima = firmaF(), nomiPrima = stanzeDati().map((s) => s.nome).join("|") + "#" + gruppiDati().length;
      dati = nuovo;
      if (stanzeDati().map((s) => s.nome).join("|") + "#" + gruppiDati().length !== nomiPrima) costruisciNav();
      const perde = foglio && Date.now() - ultimoTocco < 6000;          // sto usando il foglio (cursore, interruttori): non lo ridisegno
      const sheet = livello.lastChild, scroll = sheet && sheet.scrollTop;
      if (foglio && !perde && firmaF() !== prima && ["dettagli", "gruppo", "aperture"].includes(foglio.tipo)) { render(); if (sheet && livello.lastChild) livello.lastChild.scrollTop = scroll; }
      else render(true);
    } catch (e) { /* un giro perso: riprovo al prossimo */ }
    finally { inVolo = false; }
  }
  const intervallo = opz.intervallo !== undefined ? opz.intervallo : (typeof window !== "undefined" ? 5000 : 0);
  const vivo = intervallo > 0;
  function ferma() { fermo = true; if (livello.parentNode && livello.parentNode !== radice && livello.parentNode.removeChild) livello.parentNode.removeChild(livello); if (timer) { clearInterval(timer); timer = null; } }
  if (vivo) {
    timer = setInterval(() => { if (radice.isConnected === false) { ferma(); return; } aggiorna(); }, intervallo);
    if (timer && timer.unref) timer.unref();
    const tk = setInterval(() => { if (fermo || radice.isConnected === false) { clearInterval(tk); return; } tickFine(); }, 15000);
    if (tk && tk.unref) tk.unref();
    if (typeof document !== "undefined" && document.addEventListener) document.addEventListener("visibilitychange", () => { if (!nascosto() && !fermo) aggiorna(); });
  }
  /* ultimo stato noto (da una copia locale recente): si vede subito, poi ricarica() porta quello fresco */
  if (opz.copia && typeof opz.copia === "object" && Array.isArray(opz.copia.stanze) && haContenuto(opz.copia)) {
    dati = normalizza(opz.copia); costruisciNav(); render();
  }
  ricarica();
  caricaGuarda();
  return { ricarica, chiudiFoglio, aggiorna, ferma };
}

/* ---- Stili ---------------------------------------------------------------------------------- */
export const CSS_CASA = `
.cs-ap-box{margin:0 0 var(--sp-3)}.cs-ap{display:flex;align-items:center;gap:var(--sp-2);width:100%;min-height:44px;border:0;border-radius:var(--r-ctl);padding:var(--sp-2) var(--sp-4);font:inherit;font-size:14px;text-align:left;cursor:pointer;background:var(--card);color:var(--text)}
.cs-ap.ok .cs-ap-v{color:var(--tint-fg)}.cs-ap.warn{background:var(--warn-bg);color:var(--warn-fg)}.cs-ap.warn .cs-ap-v{color:var(--warn-fg);font-weight:600}
.cs-ap-t{font-weight:600}.cs-ap-v{flex:1;text-align:right}.cs-ap-chev{opacity:.5}
.cs-ap-lista{display:flex;flex-direction:column;gap:2px;margin:6px 0 12px}.cs-ap-riga{display:flex;align-items:center;gap:var(--sp-2);padding:var(--sp-3) var(--sp-1);border-bottom:.5px solid var(--sep)}
.cs-ap-nome{flex:1}.cs-ap-stato{font-weight:600}.cs-ap-riga.warn .cs-ap-stato{color:var(--warn-fg)}.cs-ap-da{color:var(--sub);font-size:12px;min-width:52px;text-align:right}
.cs-agg{text-align:center;color:var(--sub);font-size:11px;margin:10px 0 4px}
.cs-fine{display:block;font-size:11px;color:var(--tint-fg,var(--sub));white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.cs-fine.ok{color:var(--sub)}
.cs-timer{margin:2px 0 var(--sp-3);padding:var(--sp-4);border-radius:var(--r-card);background:var(--card)}.cs-timer .cs-fine{font-size:calc(15px * var(--ts,1));font-weight:600;white-space:normal}
.cs-barra{margin-top:var(--sp-2);height:6px;border-radius:var(--r-pill);background:var(--chip);overflow:hidden}.cs-barra span{display:block;height:100%;border-radius:var(--r-pill);background:var(--accent);transition:width .6s}
.cs-finestra{display:block;font-size:11px;color:var(--sub)}.cs-finestra.avv,.cs-stato.avv{color:var(--warn-fg);font-weight:600}.cs-stato.avv{white-space:normal;overflow:visible;text-overflow:clip}
.cs-tess.avviso{box-shadow:inset 0 0 0 1.5px var(--warn-fg)}
.cs-guarda{margin:8px 0 12px}.cs-guarda-c{background:var(--card);border-radius:var(--r-card);padding:var(--sp-4);margin:var(--sp-2) 0}
.cs-guarda-t{font-weight:600}.cs-guarda-s{font-size:14px;opacity:.75;margin:4px 0 10px}.cs-guarda-b{display:flex;gap:var(--sp-2)}
.cs-btn-sec{background:var(--chip);color:var(--chip-fg)}
.cs{padding:0 var(--sp-4) var(--sp-5);color:var(--text);position:relative;-webkit-user-select:none;user-select:none}
.cs *{box-sizing:border-box}
.cs-corpo{padding-bottom:8px}
.cs-titolo{margin:0;padding:var(--sp-2) 0 var(--sp-1);font-size:calc(34px * var(--ts,1));line-height:1.15;font-weight:800;letter-spacing:-.025em}
.cs-err{margin:var(--sp-2) 0;padding:var(--sp-3) var(--sp-4);border-radius:var(--r-ctl);background:color-mix(in srgb,var(--danger-fg) 14%,var(--card));color:var(--danger-fg);font-size:calc(14px * var(--ts,1))}
.cs-barra{display:flex;align-items:center;gap:6px;margin:4px 0 2px}
.cs-barra.senza-pille{position:absolute;top:-46px;right:0;margin:0;height:44px;width:auto;z-index:3}
.cs-pille{display:flex;flex:1;min-width:0;flex-wrap:nowrap;gap:6px;overflow-x:auto;scrollbar-width:none;-webkit-overflow-scrolling:touch}
.cs-pille::-webkit-scrollbar{display:none}
.cs-pille{-webkit-mask-image:linear-gradient(to right,black calc(100% - 18px),transparent);mask-image:linear-gradient(to right,black calc(100% - 18px),transparent)}
.cs-pill{flex:0 0 auto;padding:var(--sp-2) var(--sp-3);border-radius:var(--r-pill);background:var(--chip);color:var(--sub);font-size:calc(13px * var(--ts,1));font-weight:600;line-height:1.2;white-space:nowrap}
.cs-pill.on{background:var(--tint-bg);color:var(--tint-fg)}
.cs-pill.warn{background:var(--warn-bg);color:var(--warn-fg)}
.cs-piu,.cs-sez-piu{flex:0 0 auto;width:44px;height:44px;border:0;border-radius:var(--r-pill);background:transparent;color:var(--accent);font:inherit;font-size:calc(24px * var(--ts,1));font-weight:700;line-height:1;-webkit-tap-highlight-color:transparent}
.cs-segwrap{overflow-x:auto;overflow-y:hidden;padding:var(--sp-1) var(--sp-4);margin:var(--sp-1) calc(-1 * var(--sp-4)) 0;-webkit-overflow-scrolling:touch;scrollbar-width:none}
.cs-segwrap::-webkit-scrollbar{display:none}
.cs-seg{display:flex;flex-wrap:nowrap;gap:var(--sp-2);min-width:100%;width:max-content;box-sizing:border-box}
.cs-segb{position:relative;flex:1 0 auto;height:36px;padding:0 var(--sp-4);border:0;border-radius:var(--r-pill);background:var(--chip);color:var(--chip-fg);font:inherit;font-size:calc(14px * var(--ts,1));font-weight:500;line-height:36px;white-space:nowrap;-webkit-tap-highlight-color:transparent}
.cs-segb::before{content:"";position:absolute;left:0;right:0;top:-4px;bottom:-4px}
.cs-segb.on{background:var(--accent);color:var(--on-accent);font-weight:600}
.cs-sez{margin:var(--sp-5) 0 0}
.cs-sez-testa{display:flex;align-items:center;gap:8px;min-height:32px;padding:0 var(--sp-1) var(--sp-2)}
.cs-stanza{margin:0;flex:1;min-width:0;font-size:calc(19px * var(--ts,1));font-weight:700;letter-spacing:-.01em}
.cs-meta{flex:0 0 auto;font-size:calc(13px * var(--ts,1));color:var(--sub);font-weight:500}
.cs-sez-piu{margin:-6px -8px -6px -4px}
.cs-griglia{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--sp-3)}
.cs-tess{position:relative;min-height:112px;overflow:hidden;overflow:clip;border-radius:var(--r-card);background:var(--card);color:var(--sub)}
.cs-tess.on{background:var(--card);color:var(--text)}
.cs-tess.occ{opacity:.65}
.cs-fill{position:absolute;left:0;right:0;bottom:0;background:var(--tint-bg);transition:height .2s}
.cs-tess button{margin:0;font:inherit;-webkit-tap-highlight-color:transparent;-webkit-touch-callout:none}
.cs-t-main{position:relative;z-index:1;display:flex;flex-direction:column;align-items:flex-start;justify-content:space-between;gap:var(--sp-3);width:100%;min-height:112px;padding:var(--sp-4);border:0;background:transparent;color:inherit;text-align:left}
.cs-t-ico{display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:var(--r-pill);background:var(--chip);color:var(--sub)}
.cs-t-ico svg{width:24px;height:24px}
.cs-tess.on .cs-t-ico{background:var(--tint-bg);color:var(--tint-fg)}
.cs-t-testi{display:flex;flex-direction:column;gap:1px;min-width:0;width:100%}
.cs-nome{font-size:calc(15px * var(--ts,1));font-weight:600;line-height:1.25;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cs-stato{font-size:calc(12px * var(--ts,1));color:var(--sub);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cs-tess.on .cs-stato{color:var(--tint-fg)}
.cs-t-piu{position:absolute;top:var(--sp-1);right:var(--sp-1);z-index:2;width:44px;height:44px;border:0;background:transparent;color:var(--sub);font-size:calc(24px * var(--ts,1));line-height:1}
.cs-dot{position:absolute;z-index:2;top:var(--sp-4);right:44px;width:9px;height:9px;border-radius:50%;background:var(--warn-fg)}
.cs-vuoto{text-align:center;padding:var(--sp-6) var(--sp-4)}
.cs-vuoto-ico{display:inline-flex;align-items:center;justify-content:center;width:64px;height:64px;border-radius:var(--r-pill);background:var(--tint-bg);color:var(--tint-fg);margin-bottom:var(--sp-3)}
.cs-vuoto-t{margin:0 0 6px;font-size:calc(18px * var(--ts,1));font-weight:700}
.cs-vuoto-s,.cs-msg{margin:0 0 16px;color:var(--sub);font-size:calc(15px * var(--ts,1))}
.cs-msg{text-align:center;padding:var(--sp-6) var(--sp-4)}
.cs-btn{display:flex;align-items:center;justify-content:center;width:100%;height:44px;min-height:44px;margin:var(--sp-2) 0 0;padding:0 var(--sp-5);border:0;border-radius:var(--r-pill);background:var(--accent);color:var(--on-accent);font:inherit;font-size:calc(16px * var(--ts,1));font-weight:700;line-height:1.2;text-align:center}
.cs-btn-sm{width:auto;height:36px;min-height:36px;margin:0;padding:0 14px;font-size:calc(14px * var(--ts,1))}
.cs-btn.sec{background:var(--chip);color:var(--chip-fg)}
.cs-vuoto .cs-btn{display:inline-flex;width:auto;padding:0 22px}
.cs-livello{display:contents}
.cs-vela{position:fixed;inset:0;background:color-mix(in srgb,var(--bg) 65%,transparent);z-index:60}
.cs-foglio{position:fixed;left:0;right:0;bottom:0;z-index:61;box-sizing:border-box;max-height:calc(100vh - env(safe-area-inset-top,0px) - 24px);max-height:calc(100dvh - env(safe-area-inset-top,0px) - 24px);overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;padding:var(--sp-2) var(--sp-5) calc(var(--sp-5) + env(safe-area-inset-bottom,0px));border-radius:var(--r-sheet) var(--r-sheet) 0 0;background:var(--card);color:var(--text);max-width:560px;margin:0 auto;box-shadow:0 -8px 30px color-mix(in srgb,var(--text) 14%,transparent)}
.cs-maniglia{width:40px;height:5px;border-radius:var(--r-pill);background:var(--sep);margin:0 auto var(--sp-3)}
.cs-f-testa{display:flex;align-items:center;gap:var(--sp-3);margin-bottom:var(--sp-3)}
.cs-f-ico{display:inline-flex;align-items:center;justify-content:center;flex:0 0 48px;width:48px;height:48px;border-radius:var(--r-pill);background:var(--chip);color:var(--sub)}
.cs-f-ico.on{background:var(--tint-bg);color:var(--tint-fg)}
.cs-f-tt{flex:1;min-width:0}
.cs-f-nome{font-size:calc(18px * var(--ts,1));font-weight:700}
.cs-f-stato{font-size:calc(14px * var(--ts,1));color:var(--sub)}
.cs-f-x{flex:0 0 auto;width:44px;height:44px;margin:0 calc(-1 * var(--sp-2)) 0 0;border:0;border-radius:var(--r-pill);background:var(--chip);color:var(--sub);font:inherit;font-size:calc(18px * var(--ts,1))}
.cs-f-testo{margin:4px 0 8px;font-size:calc(16px * var(--ts,1));line-height:1.4}
.cs-f-riga{display:flex;justify-content:space-between;align-items:baseline;margin:8px 0 2px;font-size:calc(15px * var(--ts,1))}
.cs-f-et{color:var(--sub)}
.cs-f-val{font-weight:700}
.cs-vista-riga{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:44px;padding:8px 2px;border-bottom:.5px solid var(--sep);font-size:calc(15px * var(--ts,1))}.cs-vista-riga .cs-d-l{flex:1;min-width:0}.cs-vista-riga .cs-d-v{white-space:nowrap;font-size:calc(13px * var(--ts,1));flex:none;display:flex;align-items:center;gap:8px;color:var(--sub)}.cs-sw{width:44px;height:26px;accent-color:var(--accent)}
.cs-f-voce{display:flex;align-items:center;justify-content:space-between;width:100%;height:auto;min-height:48px;line-height:1.2;padding:0 4px;border:0;border-top:.5px solid var(--sep);background:transparent;color:var(--text);font:inherit;font-size:calc(16px * var(--ts,1));text-align:left}
.cs-f-voce:disabled{color:var(--sub);opacity:.6}
.cs-f-n{color:var(--sub);font-size:calc(14px * var(--ts,1))}
.cs-range{display:block;width:100%;height:44px;margin:0 0 6px;accent-color:var(--accent)}
.cs-range-grande{-webkit-appearance:none;appearance:none;height:52px;background:transparent;margin:2px 0 8px}
.cs-range-grande::-webkit-slider-runnable-track{height:18px;border-radius:var(--r-pill);background:linear-gradient(to right,var(--accent) var(--p,50%),var(--chip) var(--p,50%))}
.cs-range-grande::-webkit-slider-thumb{-webkit-appearance:none;appearance:none;width:34px;height:34px;margin-top:-8px;border-radius:var(--r-pill);border:0;background:var(--card);box-shadow:0 0 0 1px var(--sep),0 2px 6px color-mix(in srgb,var(--text) 30%,transparent)}
.cs-range-grande::-moz-range-track{height:18px;border-radius:var(--r-pill);background:var(--chip)}
.cs-range-grande::-moz-range-progress{height:18px;border-radius:var(--r-pill);background:var(--accent)}
.cs-range-grande::-moz-range-thumb{width:34px;height:34px;border-radius:var(--r-pill);border:0;background:var(--card);box-shadow:0 0 0 1px var(--sep)}
.cs-presets{display:flex;gap:var(--sp-2);margin-top:var(--sp-1)}
.cs-preset{display:flex;align-items:center;justify-content:center;flex:1;height:44px;min-height:44px;padding:0 var(--sp-4);line-height:1.2;border:0;border-radius:var(--r-pill);background:var(--chip);color:var(--chip-fg);font:inherit;font-size:calc(15px * var(--ts,1));font-weight:600}
.cs-imp{display:flex;align-items:center;gap:12px;width:100%;min-height:60px;margin:var(--sp-2) 0 0;padding:var(--sp-2) var(--sp-3);border:0;border-radius:var(--r-ctl);background:var(--chip);color:var(--text);font:inherit;text-align:left}
.cs-imp-i{display:flex;align-items:center;justify-content:center;flex:0 0 36px;height:36px;border-radius:var(--r-pill);background:var(--tint-bg);color:var(--tint-fg)}
.cs-imp-t{display:flex;flex-direction:column;flex:1;min-width:0}
.cs-imp-e{font-size:calc(12px * var(--ts,1));color:var(--sub)}
.cs-imp-v{font-size:calc(17px * var(--ts,1));font-weight:700;line-height:1.25}
.cs-imp-f{flex:0 0 auto;font-size:calc(22px * var(--ts,1));color:var(--sub)}
.cs-barre{flex:1;display:flex;align-items:flex-end;justify-content:center;gap:6px;height:44px}
.cs-barre i{display:block;width:10px;border-radius:var(--r-pill);background:var(--chip)}
.cs-barre i.on{background:var(--accent)}
.cs-robot-dati .cs-pill{display:inline-flex;align-items:center;padding:var(--sp-2) var(--sp-3);border-radius:var(--r-pill);background:var(--tint-bg);color:var(--tint-fg);font-size:calc(14px * var(--ts,1));font-weight:600}
.cs-robot-dati{display:flex;flex-wrap:wrap;gap:8px;margin:4px 0 8px}
.cs-avviso{margin:var(--sp-1) 0;padding:var(--sp-3);border-radius:var(--r-ctl);background:var(--warn-bg);color:var(--warn-fg);font-size:calc(14px * var(--ts,1));font-weight:600}
.cs-chips{display:grid;grid-template-columns:repeat(auto-fit,minmax(96px,1fr));gap:8px;margin:4px 0 2px}
.cs-chip{display:flex;align-items:center;justify-content:center;min-width:0;height:44px;min-height:44px;padding:0 var(--sp-3);border:0;border-radius:var(--r-pill);background:var(--chip);color:var(--chip-fg);font:inherit;font-size:calc(15px * var(--ts,1));font-weight:600;line-height:1.2;text-align:center}
.cs-chip.on{background:var(--accent);color:var(--on-accent)}
.cs-step{display:flex;align-items:center;gap:8px}
.cs-step-v{flex:1;text-align:center;font-size:calc(22px * var(--ts,1));font-weight:700}
.cs-step-b{flex:0 0 64px;font-size:calc(26px * var(--ts,1));line-height:1}
.cs-dati-lista{margin-top:12px;border-top:.5px solid var(--sep)}
.cs-dato{display:flex;justify-content:space-between;align-items:baseline;gap:12px;min-height:40px;padding:10px 2px;border-bottom:.5px solid var(--sep);font-size:calc(15px * var(--ts,1));pointer-events:none}
.cs-d-l{color:var(--sub)}
.cs-d-v{font-weight:600;color:var(--text)}
.cs-dato.att .cs-d-v{color:var(--warn-fg)}
.cs-f-sez{margin:var(--sp-5) 0 var(--sp-1);font-size:calc(12px * var(--ts,1));font-weight:700;color:var(--sub);text-transform:uppercase;letter-spacing:.06em}
.cs-ctl-lista{border-top:.5px solid var(--sep)}
.cs-ctl-riga{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:48px;padding:6px 2px;border-bottom:.5px solid var(--sep);font-size:calc(15px * var(--ts,1))}
.cs-ctl-riga.occ{opacity:.6}.cs-ctl-l{flex:1;min-width:0}
.cs-sw{flex:0 0 auto;width:44px;height:26px;margin:0;accent-color:var(--accent)}
.cs-gr-lista{border-top:.5px solid var(--sep)}
.cs-gr-riga{border-bottom:.5px solid var(--sep)}
.cs-gr-testa{display:flex;align-items:center;gap:10px;width:100%;min-height:52px;padding:0 2px;border:0;background:transparent;color:var(--text);font:inherit;font-size:calc(15px * var(--ts,1));text-align:left}
.cs-gr-n{flex:1;min-width:0;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cs-gr-s{flex:0 0 auto;color:var(--sub);font-size:calc(13px * var(--ts,1))}
.cs-gr-c{flex:0 0 auto;color:var(--sub);width:20px;text-align:center}
.cs-gr-corpo{padding:0 2px 12px}
.cs-grp .cs-t-chev{pointer-events:none;display:flex;align-items:center;justify-content:center}
.cs-agg.avv,.cs-incompleto{color:var(--warn-fg)}
.cs-agg{padding:0 8px}
.cs-incompleto{display:flex;align-items:center;gap:var(--sp-3);margin:var(--sp-2) 0;padding:var(--sp-3) var(--sp-4);border-radius:var(--r-ctl);background:var(--warn-bg);font-size:calc(13px * var(--ts,1));line-height:1.35}.cs-incompleto>span{flex:1}
.cs-nd-box{margin:14px 0 0;text-align:center}
.cs-nd-b{display:inline-flex;align-items:center;justify-content:center;height:44px;min-height:44px;padding:0 var(--sp-4);border:0;border-radius:var(--r-pill);background:transparent;color:var(--sub);font:inherit;font-size:calc(13px * var(--ts,1));font-weight:600}
.cs-nd-riga{display:flex;align-items:center;gap:12px;min-height:52px;padding:6px 2px;border-bottom:.5px solid var(--sep)}
.cs-nd-t{flex:1;min-width:0}.cs-nd-n{font-size:calc(15px * var(--ts,1));font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.cs-nd-s{font-size:calc(12px * var(--ts,1));color:var(--sub)}
.cs-nd-x{display:flex;align-items:center;justify-content:center;flex:0 0 auto;height:44px;min-height:44px;padding:0 var(--sp-3);border:0;border-radius:var(--r-pill);background:transparent;color:var(--accent);font:inherit;font-size:calc(14px * var(--ts,1));font-weight:600}
.cs-nd-nota{margin:12px 0 0;text-align:center;color:var(--sub);font-size:calc(12px * var(--ts,1))}
.cs-media{display:flex;flex-direction:column;gap:8px}
.cs-spk{display:flex;flex-direction:column;gap:2px;padding:var(--sp-3) var(--sp-4) var(--sp-2);border-radius:var(--r-card);background:var(--chip)}
.cs-spk.on{background:var(--tint-bg)}
.cs-spk-testa{display:flex;flex-direction:column;gap:1px;min-width:0}
.cs-spk-n{font-size:calc(16px * var(--ts,1));font-weight:700;line-height:1.25;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cs-spk-s{font-size:calc(13px * var(--ts,1));color:var(--sub);line-height:1.25;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cs-spk.on .cs-spk-s{color:var(--tint-fg)}
.cs-spk-ctl{display:flex;align-items:center;gap:2px;min-height:44px}
.cs-ib{display:flex;align-items:center;justify-content:center;flex:0 0 44px;width:44px;height:44px;min-height:44px;padding:0;border:0;border-radius:var(--r-pill);background:transparent;color:var(--text);font:inherit;line-height:1}
.cs-ib.pp{background:var(--accent);color:var(--on-accent)}
.cs-ib svg{width:22px;height:22px}
.cs-range-slim{flex:1;min-width:0;width:auto;height:44px;margin:0 4px}
.cs-spk-vol{flex:0 0 auto;min-width:38px;text-align:right;font-size:calc(13px * var(--ts,1));font-weight:600;color:var(--sub)}
.cs-spk-imp{display:flex;align-items:center;gap:8px;width:100%;height:36px;min-height:36px;padding:0;border:0;border-top:.5px solid var(--sep);background:transparent;color:var(--sub);font:inherit;font-size:calc(13px * var(--ts,1));font-weight:600;line-height:1.2;text-align:left}
.cs-spk-imp>span:first-child{flex:1}.cs-spk-nn{font-weight:500}
.cs-tg-lista{display:flex;flex-direction:column;padding-bottom:4px}
.cs-tg-lista .cs-ctl-riga,.cs-ctl-riga{min-height:44px;padding:2px 2px;font-size:calc(14px * var(--ts,1))}
.cs-spk-g .cs-spk-ctl{min-height:44px}
.cs [hidden]{display:none!important}
`;
