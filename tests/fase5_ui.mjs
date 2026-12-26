import assert from "node:assert/strict";
globalThis.localStorage = (() => { const m = {}; return { getItem: (k) => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = String(v); } }; })();
const W = "../homeassistant/www/assistente/";
const { creaFlusso } = await import(W + "lio_extra_flusso.js");
const V = await import(W + "lio_extra_voce_core.js");
const D = await import(W + "lio_extra_dialogo_core.js");
const tick = () => new Promise((r) => setTimeout(r, 0));

// interrogazione solo in «penso», ogni frase una volta sola
{
  let coda = [], chiamate = 0;
  const dette = [];
  const fl = creaFlusso({ call: async (c) => { assert.equal(c, "flusso_leggi"); chiamate += 1; return { frasi: [{ turno: 1, i: 0, testo: "Sto guardando la posta." }] }; },
    sess: { avanzamento: (t) => dette.push(t) }, setT: (f) => { coda.push(f); return f; }, clearT: (t) => { coda = coda.filter((x) => x !== t); } });
  const gira = async () => { const c = coda; coda = []; for (const f of c) await f(); await tick(); };
  fl.stato({ stato: "ascolto" }); await gira();
  assert.equal(chiamate, 0);
  fl.stato({ stato: "penso" }); await gira(); await gira();
  assert.equal(chiamate, 2); assert.deepEqual(dette, ["Sto guardando la posta."]);
  fl.stato({ stato: "parlo" }); await gira();
  assert.equal(chiamate, 2); assert.equal(coda.length, 0);
}

// chiamata a turni: la frase si sente, poi la risposta si accoda normalmente
{
  const dette = []; let rec = null, sciogli;
  class SR { constructor() { rec = this; } start() {} abort() {} }
  class Utt { constructor(t) { this.text = t; } }
  const ss = { speak: (u) => { dette.push(u.text); ss.u = u; }, cancel() {}, getVoices: () => [] };
  const s = V.creaSessione({ SR, ss, Utt, manda: () => new Promise((r) => { sciogli = r; }), setT: () => 0, clearT() {} });
  s.avanzamento("Sto guardando la posta.");
  s.avvia();
  s.avanzamento("fuori da «penso» non si dice");
  assert.deepEqual(dette.filter((x) => x.trim()), []);
  let pausa = null;
  const s2 = V.creaSessione({ SR, ss, Utt, manda: () => new Promise((r) => { sciogli = r; }), setT: (f) => { pausa = f; return 1; }, clearT() {}, silenzioMs: 0 });
  s2.avvia();
  rec.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: "che mail ho" }], { isFinal: true })] });
  pausa();
  assert.equal(s2.stato().stato, "penso");
  dette.length = 0;
  s2.avanzamento("Sto guardando la posta.");
  s2.avanzamento("Guardo l'agenda.");
  assert.deepEqual(dette, ["Sto guardando la posta."], "non si accumulano");
  assert.equal(s2.stato().stato, "penso");
  s2.risposta({ testo: "Hai due mail." });
  ss.u.onend();
  assert.equal(dette.at(-1), "Hai due mail.");
  sciogli();
}

// chiamata continua: resta «penso», la risposta vera taglia la frase; senza risposta si torna ad ascoltare
for (const conRisposta of [true, false]) {
  const suonate = []; let cb, chiudi = null, sciogli;
  const s = D.creaSessioneContinua({
    mic: { onPezzo: (f) => { cb = f; }, avvia: async () => true, muto() {}, ferma() {} },
    player: { sblocca() {}, suona: (d) => new Promise((r) => { suonate.push(d.audio); chiudi = r; }), ferma: () => { if (chiudi) chiudi(); } },
    trascrivi: async () => "che mail ho", parla: async (f) => ({ mime: "audio/mpeg", audio: f }),
    manda: () => new Promise((r) => { sciogli = r; }),
  });
  s.avvia(); await tick();
  for (let i = 0; i < 5; i += 1) cb(0.2, new Int16Array(1600));
  for (let i = 0; i < 10; i += 1) cb(0.001, new Int16Array(1600));
  await tick(); await tick();
  assert.equal(s.stato().stato, "penso");
  s.avanzamento("Sto guardando la posta."); await tick();
  assert.deepEqual(suonate, ["Sto guardando la posta."]);
  assert.equal(s.stato().stato, "penso");
  if (conRisposta) {
    s.risposta({ testo: "Hai due mail." }); await tick();
    assert.equal(suonate.at(-1), "Hai due mail."); assert.equal(s.stato().stato, "parlo");
    sciogli(); await tick();
  } else {
    sciogli(); await tick(); chiudi(); await tick();
    assert.equal(s.stato().stato, "ascolto");
  }
  s.termina();
}
console.log("fase5_ui ok");
