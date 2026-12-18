/* Lio per la persona con codice personale (partner): niente account di Home Assistant.
 * Stesso contratto del pannello (`hass.connection.subscribeEvents` + `hass.callWS(fire_event)`), ma sotto c'e' una richiesta HTTP
 * all'indirizzo di Lio con il codice nel corpo. Il ruolo vero lo decide il server (elenco chiuso di comandi): qui si nasconde
 * soltanto cio' che non si puo' usare, e si traduce il «no» del server in «Solo Riccardo puo' cambiarlo».
 * Pezzi indipendenti dal browser (si provano con node). */

export const CHIAVE = "lio_partner";
export const MSG_SOLO_RICCARDO = "Solo Riccardo può cambiarlo.";
/* comandi che il pannello puo' provare a mandare ma che il server rifiuta: li fermo prima (stesso messaggio) */
export const SOLO_RICCARDO = new Set(["automazioni_applica", "automazioni_param_imposta", "automazioni_annulla", "automazioni_proponi",
  "casa_vista_imposta", "casa_salva", "casa_nuovi_cerca", "casa_nuovi", "casa_nuovi_aggiungi", "settings_set", "regola_salva"]);
/* chi ha il SUO Lio (ruolo «membro»): le sole cose della Casa che restano di Riccardo; il resto (posta, soldi, impostazioni...) e' suo */
export const SOLO_RICCARDO_MEMBRO = new Set(["automazioni_applica", "automazioni_param_imposta", "automazioni_annulla", "automazioni_proponi",
  "casa_vista_imposta", "casa_salva", "casa_nuovi_cerca", "casa_nuovi", "casa_nuovi_aggiungi"]);
export const INTERVALLO_VIVO_MS = 5000;

export function normalizzaIndirizzo(t) {
  let u = String(t || "").trim().replace(/\/+$/, "");
  if (!u) return "";
  if (!/^https?:\/\//i.test(u)) u = "https://" + u;
  try { const x = new URL(u); return x.origin + (x.pathname !== "/" ? x.pathname.replace(/\/+$/, "") : ""); } catch (e) { return ""; }
}
export function normalizzaCodice(t) {
  const c = String(t || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  return c.length === 24 ? c.match(/.{4}/g).join("-") : c;
}
export function codiceValido(t) { return /^([A-Z2-9]{4}-){5}[A-Z2-9]{4}$/.test(normalizzaCodice(t)); }

export function creaMemoria(storage) {
  return {
    leggi() { try { const v = JSON.parse(storage.getItem(CHIAVE) || "null"); return v && v.url && v.codice ? v : null; } catch (e) { return null; } },
    salva(url, codice, ruolo) { try { storage.setItem(CHIAVE, JSON.stringify({ url, codice, ruolo: ruolo === "membro" ? "membro" : "partner" })); return true; } catch (e) { return false; } },
    esci() { try { storage.removeItem(CHIAVE); } catch (e) { /* niente */ } },
  };
}

/* Finto "hass" del pannello. Le risposte tornano come eventi `assistente_reply` con lo stesso req_id. */
export function creaHassPartner({ url, codice, fetchFn, perso, tempoMax = 25000, ruolo = "partner" }) {
  const bloccati = ruolo === "membro" ? SOLO_RICCARDO_MEMBRO : SOLO_RICCARDO;
  const ascoltatori = [];
  let online = true;
  const consegna = (req_id, ok, data, error) => {
    for (const cb of ascoltatori.slice()) { try { cb({ data: { req_id, ok, data, error } }); } catch (e) { /* un errore del pannello non ferma gli altri */ } }
  };
  const parla = async (req_id, cmd, args) => {
    const ac = typeof AbortController !== "undefined" ? new AbortController() : null;
    const t = ac ? setTimeout(() => ac.abort(), tempoMax) : null;
    try {
      const r = await fetchFn(url + "/lio", { method: "POST", headers: { "Content-Type": "application/json" }, cache: "no-store",
        body: JSON.stringify({ codice, cmd, args: args || {} }), signal: ac ? ac.signal : undefined });
      let d = null;
      try { d = await r.json(); } catch (e) { d = null; }
      online = true;
      if (r.status === 401) { if (perso) perso(); return consegna(req_id, false, null, "Il codice non è più valido: chiedi a Riccardo un codice nuovo."); }
      if (r.status === 403) return consegna(req_id, false, null, MSG_SOLO_RICCARDO);
      if (r.status === 429) return consegna(req_id, false, null, (d && d.error) || "Troppi tentativi: riprova tra qualche minuto.");
      if (!r.ok || !d) return consegna(req_id, false, null, "Qualcosa non ha funzionato.");
      return consegna(req_id, d.ok !== false && !d.error, d.data, d.error || null);
    } catch (e) {
      online = false;
      return consegna(req_id, false, null, "Non riesco a raggiungere Lio. Sei collegata alla rete giusta (Tailscale)?");
    } finally { if (t) clearTimeout(t); }
  };
  return {
    connection: {
      async subscribeEvents(cb) { ascoltatori.push(cb); return () => { const i = ascoltatori.indexOf(cb); if (i >= 0) ascoltatori.splice(i, 1); }; },
    },
    async callWS(msg) {
      const d = (msg && msg.event_data) || {};
      if (bloccati.has(d.cmd)) { Promise.resolve().then(() => consegna(d.req_id, false, null, MSG_SOLO_RICCARDO)); return {}; }
      parla(d.req_id, String(d.cmd || ""), d.args);
      return {};
    },
    riconnetti() { return Promise.resolve(); },
    connesso: () => online,
  };
}

/* Prima della prima apertura: controlla che indirizzo e codice funzionino (persona_me). Ritorna {ok, nome} oppure {ok:false, errore}. */
export async function provaAccesso({ url, codice, fetchFn }) {
  try {
    const r = await fetchFn(url + "/lio", { method: "POST", headers: { "Content-Type": "application/json" }, cache: "no-store",
      body: JSON.stringify({ codice, cmd: "persona_me", args: {} }) });
    let d = null;
    try { d = await r.json(); } catch (e) { d = null; }
    if (r.status === 401) return { ok: false, errore: "Codice non valido." };
    if (r.status === 429) return { ok: false, errore: "Troppi tentativi: riprova tra qualche minuto." };
    if (!r.ok || !d || !d.ok) return { ok: false, errore: "Lio non ha risposto come previsto: controlla l'indirizzo." };
    return { ok: true, nome: d.data && d.data.nome, ruolo: (d.data && d.data.ruolo) || "partner" };
  } catch (e) { return { ok: false, errore: "Non riesco a raggiungere Lio a questo indirizzo. Sei collegata a Tailscale?" }; }
}

/* Ruolo «membro»: ha il suo Lio completo (posta, soldi, agenda, documenti, chat) e la Casa condivisa. Niente di Riccardo: il server decide. */
export function applicaRuoloMembro(el, esci) {
  el._ruoloMembro = true;
  el._esci = esci;
}

/* Ruolo: una sola schermata (Casa) + Impostazioni ridotte, niente chat. `esci` toglie il codice dal telefono. */
export function applicaRuoloPartner(el, esci) {
  el._tab = "casa";
  el._soloTab = "casa";
  el._senzaChat = true;
  el._vociTab = [["casa", "Casa"], ["impostazioni", "Impostazioni"]];
  el._esci = esci;
  el._apriChiedi = () => { if (el._toast) el._toast(MSG_SOLO_RICCARDO); };
}
