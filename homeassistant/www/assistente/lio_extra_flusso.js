/* Chiamata: mentre Lio sta ancora cercando, legge le frasi brevi e fisse che il server mette a disposizione
   («Sto guardando la posta.»). Si interroga il server solo in stato "penso"; spento di default. Logica pura, senza DOM. */
export function creaFlusso(o) {
  const setT = o.setT || ((f, ms) => setTimeout(f, ms)), clearT = o.clearT || ((t) => clearTimeout(t));
  const ogni = o.ogni || 900;
  const dette = new Set();
  let acceso = false, tm = null, giro = 0;
  const ferma = () => { acceso = false; giro += 1; clearT(tm); tm = null; };
  const leggi = async (mio) => {
    let frasi = [];
    try { const r = await o.call("flusso_leggi", {}); frasi = (r && r.frasi) || []; } catch (e) { /* la chiamata va avanti lo stesso */ }
    if (mio !== giro) return;
    for (const f of frasi) {
      const k = f.turno + ":" + f.i;
      if (dette.has(k)) continue;
      dette.add(k);
      o.sess.avanzamento(String(f.testo || "").slice(0, 80));
    }
    tm = setT(() => leggi(mio), ogni);
  };
  return {
    /* da chiamare a ogni cambio di stato della sessione */
    stato(s) {
      const serve = !!(s && s.stato === "penso");
      if (serve && !acceso) { acceso = true; const mio = ++giro; tm = setT(() => leggi(mio), ogni); }
      else if (!serve && acceso) ferma();
    },
    ferma,
  };
}
