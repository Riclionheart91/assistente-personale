// Chiamata continua (prova): rilevatore di voce e sessione, con microfono, trascrizione e audio finti.
import assert from "node:assert/strict";
import path from "node:path";
import { pathToFileURL } from "node:url";
const D = await import(pathToFileURL(path.resolve("homeassistant/www/assistente/lio_extra_dialogo_core.js")).href);

const pezzo = (ms) => new Int16Array(Math.round((D.HZ * ms) / 1000));
const tick = () => new Promise((r) => setImmediate(r));
const attendi = async (cond, n = 50) => { for (let i = 0; i < n && !cond(); i += 1) await tick(); };

// ---- VAD: voce -> inizio, silenzio -> fine; scarti; rumore
{
  const ev = [];
  const v = D.creaVad({ onInizio: () => ev.push("inizio"), onFine: (a) => ev.push("fine:" + Math.round((a.length / D.HZ) * 1000)), onScarto: () => ev.push("scarto") });
  for (let i = 0; i < 10; i += 1) v.alimenta(0.003, pezzo(100));          // rumore di fondo: niente
  assert.deepEqual(ev, []);
  for (let i = 0; i < 2; i += 1) v.alimenta(0.2, pezzo(100));              // 200 ms di voce >= 180 ms: inizio
  assert.deepEqual(ev, ["inizio"]);
  for (let i = 0; i < 8; i += 1) v.alimenta(0.2, pezzo(100));              // continua a parlare
  for (let i = 0; i < 9; i += 1) v.alimenta(0.003, pezzo(100));            // 900 ms di silenzio >= 850: fine
  assert.equal(ev.length, 2);
  assert.ok(ev[1].startsWith("fine:"));
  assert.ok(Number(ev[1].slice(5)) >= 1000, "l'audio include anche i 400 ms prima dell'inizio");
  // un colpetto breve non e' una frase
  const ev2 = [];
  const v2 = D.creaVad({ onInizio: () => ev2.push("i"), onFine: () => ev2.push("f"), onScarto: () => ev2.push("s"), minMs: 700 });
  v2.alimenta(0.3, pezzo(200)); for (let i = 0; i < 10; i += 1) v2.alimenta(0.003, pezzo(100));
  assert.deepEqual(ev2, ["i", "s"]);
  // un click isolato (50 ms) non fa nemmeno iniziare
  const ev3 = []; const v3 = D.creaVad({ onInizio: () => ev3.push("i") });
  v3.alimenta(0.5, pezzo(50)); v3.alimenta(0.003, pezzo(100)); assert.deepEqual(ev3, []);
  // mentre Lio parla serve piu' voce per interromperlo (soglia doppia)
  for (const [parla, atteso] of [[true, []], [false, ["i"]]]) {
    const ev4 = []; const v4 = D.creaVad({ parlando: () => parla, onInizio: () => ev4.push("i") });
    for (let i = 0; i < 3; i += 1) v4.alimenta(0.02, pezzo(100));
    assert.deepEqual(ev4, atteso, "livello 0.02 con parlando=" + parla);
  }
}

// ---- sessione
function ambiente() {
  const st = { cb: null, mic: { avvii: 0, fermi: 0 }, suonate: [], richieste: [], mandati: [], snap: [], fermate: 0, trascritto: "che tempo fa" };
  let chiudiSuono = null;
  const mic = { onPezzo: (f) => { st.cb = f; }, avvia: async () => { st.mic.avvii += 1; return true; }, muto() {}, ferma: () => { st.mic.fermi += 1; } };
  const player = { sblocca() {}, suona: (d) => new Promise((r) => { st.suonate.push(d.audio); chiudiSuono = r; }), ferma: () => { st.fermate += 1; if (chiudiSuono) { const c = chiudiSuono; chiudiSuono = null; c(); } } };
  const s = D.creaSessioneContinua({
    mic, player, trascrivi: async () => st.trascritto,
    parla: async (f) => { st.richieste.push(f); return { mime: "audio/mpeg", audio: "AUD:" + f }; },
    manda: async (t) => { st.mandati.push(t); }, onCambio: (x) => st.snap.push(x),
  });
  st.s = s; st.fineSuono = () => { const c = chiudiSuono; chiudiSuono = null; if (c) c(); };
  st.parla = (ms) => { for (let t = 0; t < ms; t += 100) st.cb(0.2, pezzo(100)); };
  st.sta = (ms) => { for (let t = 0; t < ms; t += 100) st.cb(0.003, pezzo(100)); };
  return st;
}
{
  const a = ambiente(), s = a.s;
  assert.equal(s.avvia(), true); await tick();
  assert.equal(s.stato().micAcceso, true); assert.equal(s.stato().stato, "ascolto");
  // frase -> penso -> invio
  a.parla(500); a.sta(1000); await attendi(() => a.mandati.length);
  assert.deepEqual(a.mandati, ["che tempo fa"]);
  // risposta -> parlo: prima frase subito, la seconda pronta mentre suona la prima
  s.risposta({ testo: "Oggi c'è sole su tutta la città e il cielo è sereno. La massima sarà di dieci gradi nel pomeriggio." });
  await attendi(() => a.suonate.length === 1);
  assert.equal(s.stato().stato, "parlo"); assert.ok(a.suonate[0].startsWith("AUD:Oggi"));
  assert.equal(a.richieste.length, 2, "la frase dopo e' gia' stata richiesta (nessuna pausa)");
  // il microfono resta aperto mentre parla: se parli sopra, si ferma subito
  a.parla(300);
  assert.ok(a.fermate >= 1, "parlare sopra ferma l'audio");
  await tick(); assert.equal(s.stato().stato, "ascolto");
  assert.equal(a.suonate.length, 1, "le frasi dopo non partono");
  a.sta(1000); await attendi(() => a.mandati.length === 2);
}
{
  // senza interruzioni arriva in fondo e torna ad ascoltare
  const a = ambiente(), s = a.s; s.avvia(); await tick();
  s.risposta({ testo: "Prima frase lunga abbastanza. Seconda frase lunga abbastanza." });
  await attendi(() => a.suonate.length === 1); a.fineSuono();
  await attendi(() => a.suonate.length === 2); a.fineSuono();
  await attendi(() => s.stato().stato === "ascolto");
  assert.equal(s.stato().stato, "ascolto");
}
{
  // dati sensibili: non si inviano, si risponde a voce
  const a = ambiente(), s = a.s; s.avvia(); await tick();
  a.trascritto = "la password del wifi \u00E8 casa1234"; a.parla(500); a.sta(1000);
  await attendi(() => a.suonate.length === 1);
  assert.deepEqual(a.mandati, []);
  assert.equal(a.suonate[0], "AUD:Questo non lo scrivo in chat: usa la finestra protetta.");
}
{
  // muto: niente ascolto, niente voce; termina chiude il microfono
  const a = ambiente(), s = a.s; s.avvia(); await tick();
  s.muto(true); a.parla(500); a.sta(1000); await tick(); assert.deepEqual(a.mandati, []);
  s.termina(); assert.equal(a.mic.fermi, 1); assert.equal(s.stato().stato, "fermo");
}
{
  // se la voce non funziona, avviso e si resta in ascolto
  const a = ambiente(), s = a.s; s.avvia(); await tick();
  const msgs = [];
  const b = D.creaSessioneContinua({
    mic: { onPezzo() {}, avvia: async () => true, muto() {}, ferma() {} }, player: { sblocca() {}, suona: async () => {}, ferma() {} },
    trascrivi: async () => "", parla: async () => { throw new Error("tts"); }, manda: async () => {}, onMessaggio: (m) => msgs.push(m),
  });
  b.avvia(); await tick(); b.risposta({ testo: "Una risposta qualsiasi lunga abbastanza." });
  await attendi(() => msgs.length); assert.ok(msgs[0].includes("voce")); await tick(); assert.equal(b.stato().stato, "ascolto");
}
console.log("dialogo_core_ui ok");
