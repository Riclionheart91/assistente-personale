/* Lio: copia locale delle letture lente e di sola lettura (mostra subito l'ultimo dato, poi aggiorna).
 * Regole: solo comandi nell'elenco COMANDI_LETTURA; mai con "conferma"; dopo ogni scrittura il pannello chiama svuota().
 * Le copie hanno una scadenza (TTL) e un tetto di dimensione. Nessuna eccezione verso il chiamante. */
export const PREFISSO = "assistente_cache_r_";   // gia' coperto dallo svuotamento dopo le scritture
export const TTL_MS = 6 * 3600 * 1000;
export const MAX_CARATTERI = 150000;
export const COMANDI_LETTURA = Object.freeze({
  accantonamenti: TTL_MS,
  mittenti_rifiutati: TTL_MS,
  casa_home: 10 * 60 * 1000,      // stato dei dispositivi: vale poco
  proposte_elenco: 30 * 60 * 1000,
  controlli_elenco: 30 * 60 * 1000,
});

const chiaveDi = (cmd, args) => PREFISSO + cmd + (args && Object.keys(args).length ? ":" + JSON.stringify(args) : "");

export function creaCopie({ storage, ora = () => Date.now() } = {}) {
  const st = storage !== undefined ? storage : (typeof globalThis.localStorage !== "undefined" ? globalThis.localStorage : null);
  let gen = 0;
  const lecito = (cmd, args) => Object.prototype.hasOwnProperty.call(COMANDI_LETTURA, cmd) && !(args && args.conferma);
  const copie = {
    lecito,
    leggi(cmd, args) {
      if (!st || !lecito(cmd, args)) return null;
      try {
        const v = JSON.parse(st.getItem(chiaveDi(cmd, args)) || "null");
        if (!v || v.d === undefined || typeof v.t !== "number") return null;
        if (ora() - v.t > COMANDI_LETTURA[cmd] || v.t > ora() + 60000) return null;
        return { dati: v.d, t: v.t };
      } catch (e) { return null; }
    },
    salva(cmd, args, dati) {
      if (!st || !lecito(cmd, args) || dati === undefined) return false;
      try {
        const s = JSON.stringify({ t: ora(), d: dati });
        if (s.length > MAX_CARATTERI) return false;
        st.setItem(chiaveDi(cmd, args), s); return true;
      } catch (e) { return false; }
    },
    svuota() {
      gen += 1;
      if (!st) return;
      try {
        for (let i = st.length - 1; i >= 0; i--) { const k = st.key(i); if (k && k.startsWith(PREFISSO)) st.removeItem(k); }
      } catch (e) { /* ignora */ }
    },
    generazione: () => gen,
    /* Legge con copia: onCopia(dati) subito se c'e' una copia valida; ritorna la promessa del dato fresco (che viene salvato,
       a meno che nel frattempo non ci sia stata una scrittura). Comandi non ammessi: passa dritto a call(). */
    async leggiConCopia(call, cmd, args, onCopia) {
      if (!lecito(cmd, args)) return call(cmd, args);
      const g = gen;
      const c = copie.leggi(cmd, args);
      if (c && onCopia) { try { onCopia(c.dati, c.t); } catch (e) { /* ignora */ } }
      const fresco = await call(cmd, args);
      if (g === gen) copie.salva(cmd, args, fresco);
      return fresco;
    },
  };
  return copie;
}

/* Elenco proposte per la scheda Oggi / Impostazioni: stessa logica di lio_extra_centro.js, ma senza caricarlo. */
export async function elencoProposte(call, dom) {
  let ultimo = null;
  for (const cmd of ["proposte_elenco", "controlli_elenco"]) {
    try {
      const r = await call(cmd, dom ? { dominio: dom } : {});
      return { voci: r && Array.isArray(r.voci) ? r.voci : [], cmd: cmd === "proposte_elenco" ? "proposta" : "controlli" };
    } catch (e) { ultimo = e; }
  }
  throw ultimo || new Error("Non disponibile.");
}
