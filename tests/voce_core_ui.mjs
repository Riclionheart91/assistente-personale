// Voce continua: logica pura (segmentazione, pulizia, filtro dati sensibili, stati) e sessione con SpeechRecognition/speechSynthesis finti.
// Uso: node tests/voce_core_ui.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
globalThis.localStorage = (() => { const m = {}; return { getItem: (k) => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = String(v); } }; })();
const C = await import("../homeassistant/www/assistente/lio_extra_voce_core.js");

// ---- pulizia per la voce
assert.equal(C.pulisciPerVoce("**Ciao** _mondo_ \u{1F600}"), "Ciao mondo");
assert.equal(C.pulisciPerVoce("Vedi [il sito](https://esempio.it/x) ora"), "Vedi il sito ora");
assert.equal(C.pulisciPerVoce("Apri https://esempio.it/a?b=1 subito"), "Apri un link a schermo subito");
assert.equal(C.pulisciPerVoce("# Titolo\n- uno\n- due\n1. tre"), "Titolo\nuno\ndue\ntre");
assert.equal(C.pulisciPerVoce("Prima ```code\nx=1\n``` dopo"), "Prima dopo");
assert.ok(!/\d{6,}/.test(C.pulisciPerVoce("Il codice 1234567890 e' qui")));
assert.ok(!/IT60/.test(C.pulisciPerVoce("IBAN IT60 X054 2811 1010 0000 0123 456")));
assert.equal(C.pulisciPerVoce(null), "");

// ---- frasi
assert.deepEqual(C.segmentaFrasi("Ho trovato tre opzioni. Guarda lo schermo! Vuoi che continui?"), ["Ho trovato tre opzioni.", "Guarda lo schermo!", "Vuoi che continui?"]);
assert.deepEqual(C.segmentaFrasi(""), []);
assert.deepEqual(C.segmentaFrasi("S\u00EC. Va bene, procedo con la ricerca adesso."), ["S\u00EC. Va bene, procedo con la ricerca adesso."]);
const lunga = "parola ".repeat(80).trim() + ", " + "altra ".repeat(20);
assert.ok(C.segmentaFrasi(lunga, 120).every((x) => x.length <= 125));
assert.deepEqual(C.segmentaFrasi("\u{1F600} ..."), []);

// ---- dati sensibili
const blocca = (t, ctx) => C.filtraSensibile(t, ctx).blocca;
assert.equal(blocca("la mia password \u00E8 pippo"), true);
assert.equal(blocca("il CVV \u00E8 123"), true);
assert.equal(blocca("ecco l'IBAN IT60 X054 2811 1010 0000 0123 456"), true);
assert.equal(blocca("il pin della carta"), true);
assert.equal(blocca("4539 1488 0343 6467"), true);
assert.equal(blocca("123456", { chiestoCodice: true }), true);
assert.equal(blocca("uno due tre quattro cinque sei", { chiestoCodice: true }), true);
assert.equal(blocca("1 2 3 4 5 6"), true);
assert.equal(blocca("492 817"), true);
assert.equal(blocca("492817"), true);
assert.equal(blocca("492817 euro"), false);
assert.equal(blocca("compra 3 pacchi di pasta e 2 di riso"), false);
assert.equal(blocca("che tempo fa domani"), false);
assert.equal(blocca("sono le 10 e 30"), false);
assert.equal(C.richiedeCodice("Ti ho mandato un SMS: dimmi il codice che hai ricevuto."), true);
assert.equal(C.richiedeCodice("Ecco la lista della spesa."), false);

// ---- eco e interruzione
assert.equal(C.eEco("Ho trovato tre opzioni per il latte", "trovato tre opzioni"), true);
assert.equal(C.eEco("Ho trovato tre opzioni per il latte", "fermati un attimo"), false);
assert.equal(C.interrompeLio("Ho trovato tre opzioni per il latte", "aspetta fermati"), true);
assert.equal(C.interrompeLio("Ho trovato tre opzioni per il latte", "tre opzioni"), false);
assert.equal(C.interrompeLio("qualcosa", "ok"), false);

// ---- stati
assert.equal(C.transizione("fermo", "avvia"), "ascolto");
assert.equal(C.transizione("ascolto", "frase"), "penso");
assert.equal(C.transizione("penso", "risposta"), "parlo");
assert.equal(C.transizione("parlo", "fineParlato"), "ascolto");
assert.equal(C.transizione("parlo", "interrompi"), "ascolto");
assert.equal(C.transizione("penso", "senzaRisposta"), "ascolto");
assert.equal(C.transizione("parlo", "termina"), "fermo");
assert.equal(C.transizione("fermo", "frase"), "fermo");
assert.equal(C.transizione("boh", "x"), "fermo");
assert.equal(C.testoStato("ascolto", { fase: "cerco su Esselunga" }), "Lavoro: cerco su Esselunga");
assert.equal(C.testoStato("ascolto", {}), "Ascolto");
assert.equal(C.testoStato("penso"), "Penso");
assert.equal(C.testoStato("parlo", { fase: "x" }), "Parlo");
assert.equal(C.testoStato("ascolto", { muto: true }), "Microfono spento");

// ---- lavori
assert.equal(C.faseLavoro([{ stato: "in_corso", passo_corrente: "\u{1F50E} Cerco il latte", tipo: "acquisto" }]), "Cerco il latte");
assert.equal(C.faseLavoro([{ stato: "finito" }]), "");
assert.equal(C.faseLavoro([{ stato: "serve_te" }]), "aspetto la tua scelta");
const j = (stato, tipo) => [{ id: "1", stato, tipo: tipo || "acquisto" }];
assert.equal(C.annunciaLavori(null, j("in_corso")), "");
assert.equal(C.annunciaLavori(j("in_corso"), j("in_corso")), "");
assert.equal(C.annunciaLavori(j("in_corso"), j("finito")), "Ho trovato delle opzioni: guarda lo schermo.");
assert.equal(C.annunciaLavori(j("in_corso", "ricerca"), j("finito", "ricerca")), "Ho finito la ricerca: guarda lo schermo.");
assert.equal(C.annunciaLavori(j("in_corso"), j("serve_te")), "Mi serve una tua scelta: guarda lo schermo.");
assert.ok(C.annunciaLavori(j("in_corso"), j("errore")).includes("guarda lo schermo"));
assert.equal(C.codaRisposta({ tocco: { etichetta: "x" } }), "Serve il tuo tocco per confermare.");
assert.equal(C.codaRisposta({ scelte: [{ testo: "A" }] }), "Guarda lo schermo per scegliere.");
assert.equal(C.codaRisposta({}), "");

// ---- impostazioni
assert.equal(C.pulisciImp({ vel: 9, voce: 5 }).vel, 1.5);
assert.equal(C.pulisciImp({ vel: "x" }).vel, 1);
assert.equal(C.pulisciImp({ voce: 5 }).voce, "");
C.salvaImp({ vel: 0.1 }); assert.equal(C.leggiImp().vel, 0.7);
assert.equal(C.leggiImp({ getItem() { throw new Error("no"); } }).vel, 1);
const voci = [{ name: "Alice (compact)", lang: "it-IT", voiceURI: "a" }, { name: "Luca (Premium)", lang: "it-IT", voiceURI: "b" }, { name: "Sam", lang: "en-US", voiceURI: "c" }];
assert.equal(C.scegliVoce(voci).voiceURI, "b");
assert.equal(C.scegliVoce(voci, "a").voiceURI, "a");
assert.equal(C.scegliVoce([{ lang: "en-US" }]), null);

// ---- mock: tempo manuale, SpeechRecognition, speechSynthesis
function tempo() {
  let t = 0, id = 0; const q = new Map();
  return {
    now: () => t, setT: (f, ms) => { id += 1; q.set(id, { f, a: t + ms }); return id; }, clearT: (i) => { q.delete(i); },
    avanza(ms) { const fine = t + ms; for (;;) { let m = null; for (const [i, x] of q) if (x.a <= fine && (!m || x.a < m[1].a)) m = [i, x]; if (!m) break; q.delete(m[0]); t = m[1].a; m[1].f(); } t = fine; },
  };
}
function mockSR() {
  const K = class { constructor() { K.istanze.push(this); this.avviata = false; this.abortita = false; } start() { if (K.rifiuta) throw new Error("not-allowed"); this.avviata = true; K.avvii += 1; } abort() { this.abortita = true; this.avviata = false; } stop() { this.avviata = false; } };
  K.istanze = []; K.avvii = 0; K.rifiuta = false;
  K.ultima = () => K.istanze[K.istanze.length - 1];
  K.dici = (r, testo, finale) => r.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: testo }], { isFinal: !!finale })] });
  return K;
}
function mockSS() {
  const ss = { dette: [], inCorso: null, cancellate: 0, speak(u) { this.dette.push(u.text); this.inCorso = u; }, cancel() { this.cancellate += 1; const u = this.inCorso; this.inCorso = null; if (u && u.onend) u.onend(); }, getVoices: () => [], finisci() { const u = this.inCorso; this.inCorso = null; if (u && u.onend) u.onend(); } };
  const Utt = class { constructor(t) { this.text = t; } };
  return { ss, Utt };
}

// ---- ascolto: riavvio controllato, pausa fine frase, silenzio, permessi
{
  const T = tempo(), SR = mockSR(), frasi = [], errori = [];
  const a = C.creaAscolto({ SR, setT: T.setT, clearT: T.clearT, now: T.now, onFrase: (t) => frasi.push(t), onErrore: (e) => errori.push(e) });
  assert.equal(SR.avvii, 0, "il microfono non parte da solo");
  assert.equal(a.start(), true); assert.equal(SR.avvii, 1);
  assert.equal(SR.ultima().lang, "it-IT"); assert.equal(SR.ultima().continuous, true);
  SR.dici(SR.ultima(), "compra il latte", false); T.avanza(500); assert.deepEqual(frasi, []);
  T.avanza(1000); assert.deepEqual(frasi, ["compra il latte"]);
  assert.equal(SR.istanze[0].abortita, true, "dopo un interim si butta il finale tardivo");
  SR.istanze[0].onend(); T.avanza(300); assert.equal(SR.avvii, 2, "riparte da solo dopo onend");
  SR.dici(SR.ultima(), "e anche il pane", true); T.avanza(800); assert.deepEqual(frasi, ["compra il latte", "e anche il pane"]);
  // onend con testo in buffer: lo manda comunque
  SR.dici(SR.ultima(), "ciao", false); SR.ultima().onend(); assert.equal(frasi[2], "ciao");
  // stop
  a.stop(); assert.equal(a.attivo(), false); T.avanza(5000); assert.equal(SR.avvii, 2);
  // permessi negati: errore chiaro, poi si puo' riprovare
  a.start(); SR.ultima().onerror({ error: "not-allowed" }); assert.deepEqual(errori, ["negato"]); assert.equal(a.attivo(), false);
  assert.equal(a.start(), true, "dopo il rifiuto si puo' riprovare con un tocco");
  // silenzio: 2 minuti
  T.avanza(119000); assert.equal(a.attivo(), true); T.avanza(2000); assert.equal(a.attivo(), false); assert.equal(errori[errori.length - 1], "silenzio");
  // parlare riazzera il silenzio
  errori.length = 0; a.start(); T.avanza(100000); SR.dici(SR.ultima(), "sono qui", true); T.avanza(100000); assert.equal(a.attivo(), true);
  a.stop();
  // onend a raffica: si ferma con errore invece di girare all'infinito
  const b = C.creaAscolto({ SR, setT: T.setT, clearT: T.clearT, now: T.now, onFrase() {}, onErrore: (e) => errori.push(e) });
  b.start(); for (let i = 0; i < 12 && b.attivo(); i += 1) { SR.ultima().onend(); T.avanza(300); }
  assert.equal(b.attivo(), false); assert.equal(errori[errori.length - 1], "instabile");
  // non supportato
  const c = C.creaAscolto({ SR: null, onFrase() {}, onErrore: (e) => errori.push(e) });
  assert.equal(c.start(), false); assert.equal(errori[errori.length - 1], "nonSupportato");
}

// ---- lettura a voce: coda e interruzione
{
  const T = tempo(), { ss, Utt } = mockSS();
  let vuota = 0;
  const p = C.creaParlato({ ss, Utt, setT: T.setT, clearT: T.clearT, imp: () => ({ vel: 1.2 }), onVuota: () => { vuota += 1; } });
  p.accoda("**Ciao.** Sono Lio! Guarda https://x.it/y");
  assert.equal(ss.dette[0].includes("Ciao"), true);
  ss.finisci(); ss.finisci();
  assert.ok(ss.dette.join(" ").includes("un link a schermo"));
  assert.equal(p.inCorso(), false); assert.equal(vuota, 1);
  // ferma subito
  p.accoda("Prima frase lunga abbastanza. Seconda frase lunga abbastanza. Terza frase lunga abbastanza.");
  const n = ss.dette.length; assert.equal(p.inCorso(), true);
  p.ferma(); assert.equal(p.inCorso(), false); assert.equal(ss.dette.length, n, "dopo ferma non parte altro");
  // se onend non arriva mai, il guardiano passa oltre
  p.accoda("Questa e la prima frase lunga. Questa e la seconda frase lunga."); const m = ss.dette.length; T.avanza(10000); assert.ok(ss.dette.length > m);
}

// ---- iPhone: il microfono si spegne mentre Lio parla (altrimenti la voce non si sente) e riparte dopo
{
  const T = tempo(), SR = mockSR(), { ss, Utt } = mockSS();
  const s = C.creaSessione({ SR, ss, Utt, setT: T.setT, clearT: T.clearT, now: T.now, imp: () => ({ vel: 1 }), pausaMic: true, manda: async () => {} });
  assert.equal(s.avvia(), true); assert.equal(s.stato().micAcceso, true);
  const avvii = SR.avvii;
  s.risposta({ testo: "Domani sole. Massima di venti gradi." });
  assert.equal(s.stato().micAcceso, false, "mentre parla il microfono e' spento");
  ss.finisci(); ss.finisci(); ss.finisci();
  assert.equal(s.stato().micAcceso, true, "finito di parlare il microfono riparte");
  assert.ok(SR.avvii > avvii, "il riconoscimento e' stato riavviato");
  assert.equal(s.stato().stato, "ascolto");
  // da muto non riparte da solo
  s.muto(true); s.risposta({ testo: "Una frase che non sento." }); ss.finisci(); ss.finisci();
  assert.equal(s.stato().micAcceso, false);
}

// ---- sessione completa
{
  const T = tempo(), SR = mockSR(), { ss, Utt } = mockSS(), inviati = [], snap = [], msgs = [];
  let risolvi = null;
  const s = C.creaSessione({ SR, ss, Utt, setT: T.setT, clearT: T.clearT, now: T.now, imp: () => ({ vel: 1 }), onCambio: (x) => snap.push(x), onMessaggio: (m) => msgs.push(m),
    manda: (t) => { inviati.push(t); return new Promise((r) => { risolvi = r; }); } });
  assert.equal(SR.avvii, 0);
  assert.equal(s.avvia(), true); assert.equal(s.stato().stato, "ascolto"); assert.equal(s.stato().micAcceso, true);
  // frase -> invio -> penso
  SR.dici(SR.ultima(), "che tempo fa domani", true); T.avanza(800);
  assert.deepEqual(inviati, ["che tempo fa domani"]); assert.equal(s.stato().stato, "penso");
  // risposta -> parlo
  s.risposta({ testo: "Domani sole. Massima di venti gradi.", scelte: [{ testo: "Ok" }] });
  assert.equal(s.stato().stato, "parlo"); assert.equal(ss.dette[ss.dette.length - 1].includes("Domani sole"), true);
  // eco: la mia voce captata non interrompe e non viene inviata
  SR.dici(SR.ultima(), "domani sole massima", false); assert.equal(ss.inCorso !== null, true); T.avanza(2000); assert.equal(inviati.length, 1);
  // barge-in: parlo io sopra
  SR.dici(SR.ultima(), "aspetta fermati un attimo", false);
  assert.equal(ss.inCorso, null, "la voce si ferma subito"); assert.equal(s.stato().stato, "ascolto");
  T.avanza(1500); assert.equal(inviati[1], "aspetta fermati un attimo");
  risolvi();
  // dati sensibili: non si inviano, si risponde a voce
  const prima = inviati.length;
  SR.dici(SR.ultima(), "la password del wifi \u00E8 casa1234", true); T.avanza(800);
  assert.equal(inviati.length, prima); assert.equal(msgs[msgs.length - 1], "Questo non lo scrivo in chat: usa la finestra protetta.");
  assert.ok(ss.dette.includes("Questo non lo scrivo in chat: usa la finestra protetta."));
  // codice dopo richiesta di codice
  s.risposta({ testo: "Ti ho mandato un SMS: dimmi il codice che hai ricevuto." }); ss.finisci(); ss.finisci(); ss.finisci();
  SR.dici(SR.ultima(), "123456", true); T.avanza(800); assert.equal(inviati.length, prima);
  // lavori: fase e annuncio
  s.lavori([{ id: "9", stato: "in_corso", tipo: "acquisto", passo_corrente: "Cerco il latte" }]);
  assert.equal(s.stato().fase, "Cerco il latte");
  ss.cancel(); const d0 = ss.dette.length;
  s.lavori([{ id: "9", stato: "finito", tipo: "acquisto" }]);
  assert.equal(ss.dette[d0], "Ho trovato delle opzioni: guarda lo schermo.");
  // muto: microfono spento, nessun invio
  s.muto(true); assert.equal(s.stato().micAcceso, false); assert.equal(SR.ultima().abortita || !SR.ultima().avviata, true);
  s.muto(false); assert.equal(s.stato().micAcceso, true);
  // schermo bloccato / sfondo: tutto spento, riparte solo col tocco
  s.sfondo(); assert.equal(s.stato().stato, "fermo"); assert.equal(s.stato().micAcceso, false);
  const av = SR.avvii; T.avanza(10000); assert.equal(SR.avvii, av, "non riparte da solo");
  assert.equal(s.riprendi(), true); assert.equal(s.stato().micAcceso, true);
  // silenzio di 2 minuti: microfono spento, la chiamata resta
  T.avanza(125000); assert.equal(s.stato().micAcceso, false); assert.equal(s.stato().attiva, true); assert.equal(msgs[msgs.length - 1].includes("2 minuti"), true);
  // termina
  s.riprendi(); s.termina(); assert.equal(s.stato().attiva, false); assert.equal(s.stato().micAcceso, false);
}

// ---- senza SpeechRecognition: messaggio chiaro con l'alternativa
{
  const msgs = [];
  const s = C.creaSessione({ SR: null, ss: null, Utt: null, manda: async () => {}, onMessaggio: (m) => msgs.push(m) });
  assert.equal(s.avvia(), false);
  assert.ok(/tastiera/.test(msgs[0]) && /dettare/.test(msgs[0]));
}
// ---- permessi negati poi riprova
{
  const T = tempo(), SR = mockSR(), msgs = [];
  const s = C.creaSessione({ SR, ss: null, Utt: null, setT: T.setT, clearT: T.clearT, now: T.now, manda: async () => {}, onMessaggio: (m) => msgs.push(m) });
  s.avvia(); SR.ultima().onerror({ error: "not-allowed" });
  assert.ok(/non \u00E8 consentito/.test(msgs[msgs.length - 1])); assert.equal(s.stato().stato, "fermo");
  assert.equal(s.riprendi(), true); assert.equal(s.stato().micAcceso, true);
}

// ---- il core non invia mai audio: nessuna registrazione ne' rete
const src = readFileSync(new URL("../homeassistant/www/assistente/lio_extra_voce_core.js", import.meta.url), "utf8");
assert.ok(!/MediaRecorder|getUserMedia|fetch\(|XMLHttpRequest|WebSocket|voce_casa|notifica_vocale/.test(src));
console.log("voce_core_ui ok");
