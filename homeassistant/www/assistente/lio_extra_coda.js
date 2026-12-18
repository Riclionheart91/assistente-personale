/* Lio - coda offline per le azioni di scrittura (modulo ES, nessuna dipendenza).
   Ogni azione ha un op_id creato una sola volta e rimandato identico a ogni tentativo:
   il server (mail_assistant, dispatch) ignora un op_id gia' applicato, quindi se la risposta
   si perde e l'azione viene reinviata non si applica due volte. */

export const CHIAVE_CODA = "lio_coda_v1";

export function erroreDiRete(e) {
  const m = String((e && e.message) || e || "");
  return /non risponde|non riesco a contattare|network|failed to fetch|offline|timeout/i.test(m);
}

export function nuovoOpId(rnd = Math.random, ora = Date.now) {
  return "op" + ora().toString(36) + rnd().toString(36).slice(2, 10);
}

/* opz: { call(cmd,args)->Promise, storage, online()->bool, idFn, setTimeoutFn } */
export function creaCoda(opz) {
  const st = opz.storage, call = opz.call, idFn = opz.idFn || nuovoOpId;
  const online = opz.online || (() => (typeof navigator === "undefined" ? true : navigator.onLine !== false));
  const ascoltatori = new Set();
  let ops = [];
  let invio = null;
  try { const g = JSON.parse(st.getItem(CHIAVE_CODA) || "[]"); if (Array.isArray(g)) ops = g.filter((o) => o && o.op_id && o.cmd); } catch (e) { ops = []; }
  const salva = () => { try { st.setItem(CHIAVE_CODA, JSON.stringify(ops)); } catch (e) { /* resta in memoria */ } };
  const notifica = () => { ascoltatori.forEach((f) => { try { f(ops.length); } catch (e) { /* ignora */ } }); };

  async function svuota() {
    if (invio) return invio;
    invio = (async () => {
      while (ops.length && online()) {
        const o = ops[0];
        try { await call(o.cmd, Object.assign({}, o.args, { op_id: o.op_id })); }
        catch (e) { if (erroreDiRete(e)) break; /* rifiutata dal server: inutile riprovare */ }
        ops.shift(); salva(); notifica();
      }
    })().finally(() => { invio = null; });
    return invio;
  }

  /* Esegue subito se c'e' rete; se manca o cade, resta in coda. Risolve {ok, inCoda, data}. */
  async function esegui(cmd, args) {
    const op = { op_id: idFn(), cmd, args: args || {} };
    if (ops.length || !online()) { ops.push(op); salva(); notifica(); svuota(); return { ok: true, inCoda: true }; }
    try { return { ok: true, inCoda: false, data: await call(cmd, Object.assign({}, op.args, { op_id: op.op_id })) }; }
    catch (e) {
      if (!erroreDiRete(e)) throw e;
      ops.push(op); salva(); notifica();
      return { ok: true, inCoda: true };
    }
  }

  return {
    esegui, svuota,
    inAttesa: () => ops.length,
    elenco: () => ops.slice(),
    onCambio: (f) => { ascoltatori.add(f); return () => ascoltatori.delete(f); },
  };
}

/* Badge "N azioni in attesa": nascosto a zero. h = helper di panel_main (h(tag, attrs, ...figli)) o document. */
export function creaBadge(doc, coda) {
  const el = doc.createElement("button");
  el.className = "chip-b coda-badge";
  el.setAttribute("aria-live", "polite");
  const aggiorna = (n) => {
    el.hidden = !n; el.style.display = n ? "" : "none";
    el.textContent = n === 1 ? "1 azione in attesa" : n + " azioni in attesa";
  };
  el.addEventListener("click", () => coda.svuota());
  coda.onCambio(aggiorna); aggiorna(coda.inAttesa());
  return el;
}

/* Riprova da sola quando torna la rete (win = window). */
export function collegaRete(win, coda) {
  if (win && win.addEventListener) win.addEventListener("online", () => coda.svuota());
  coda.svuota();
}
