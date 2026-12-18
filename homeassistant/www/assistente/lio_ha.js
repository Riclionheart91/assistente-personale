/* Lio: accesso a Home Assistant e collegamento in tempo reale, senza il menu di Home Assistant.
 * Due pezzi indipendenti dal browser (cosi' si provano con node):
 *   creaAuth  - accesso una volta sola con il login di Home Assistant, poi il rinnovo e' automatico
 *   creaHass  - finto "hass" per il pannello: eventi e comandi sul websocket di Home Assistant
 */

const CHIAVE = "lio_ha";

export function creaAuth({ origine, pagina, storage, fetchFn, vai, adesso = () => Date.now() }) {
  // Servita da Home Assistant il client e' l'origine; da un altro sito (es. GitHub Pages) e' la cartella dell'app: Home Assistant
  // accetta il ritorno al login solo sullo stesso sito del client.
  let origPagina = "";
  try { origPagina = new URL(pagina).origin; } catch (e) { origPagina = ""; }
  const clientId = !origPagina || origPagina === origine ? origine + "/" : pagina.replace(/[^/]*$/, "");
  const leggi = () => { try { return JSON.parse(storage.getItem(CHIAVE) || "null"); } catch (e) { return null; } };
  const salva = (t) => { try { t ? storage.setItem(CHIAVE, JSON.stringify(t)) : storage.removeItem(CHIAVE); } catch (e) { /* niente */ } };

  const chiediToken = async (corpo) => {
    const r = await fetchFn(origine + "/auth/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams(Object.assign({ client_id: clientId }, corpo)).toString(),
    });
    let d = null;
    try { d = await r.json(); } catch (e) { d = null; }
    if (!r.ok || !d || !d.access_token) { const e = new Error("Accesso non riuscito."); e.stato = r.status; throw e; }
    return d;
  };

  return {
    haToken() { const t = leggi(); return !!(t && t.refresh); },
    /* Torna da Home Assistant con ?code=...: lo scambio con i gettoni e pulisco l'indirizzo. */
    async completaAccesso(search) {
      const q = new URLSearchParams(search || "");
      const code = q.get("code");
      if (!code) return false;
      const atteso = (() => { try { return storage.getItem(CHIAVE + "_state"); } catch (e) { return null; } })();
      if (atteso && q.get("state") && q.get("state") !== atteso) throw new Error("Accesso non valido: riprova.");
      const d = await chiediToken({ grant_type: "authorization_code", code });
      salva({ access: d.access_token, refresh: d.refresh_token, scade: adesso() + (d.expires_in || 1800) * 1000 });
      return true;
    },
    iniziaAccesso() {
      const state = Math.random().toString(36).slice(2);
      try { storage.setItem(CHIAVE + "_state", state); } catch (e) { /* niente */ }
      const u = origine + "/auth/authorize?" + new URLSearchParams({
        response_type: "code", client_id: clientId, redirect_uri: pagina, state }).toString();
      vai(u);
    },
    /* Gettone valido: quello salvato finche' dura, altrimenti lo rinnovo con il refresh token. */
    async ottieniToken(forza) {
      const t = leggi();
      if (!t || !t.refresh) throw new Error("Serve l'accesso.");
      if (!forza && t.access && t.scade > adesso() + 60000) return t.access;
      try {
        const d = await chiediToken({ grant_type: "refresh_token", refresh_token: t.refresh });
        salva({ access: d.access_token, refresh: t.refresh, scade: adesso() + (d.expires_in || 1800) * 1000 });
        return d.access_token;
      } catch (e) {
        if (e.stato === 400 || e.stato === 401 || e.stato === 403) salva(null);  // accesso revocato: si rifa' il login
        throw e;
      }
    },
    esci() { salva(null); },
  };
}

export function creaHass({ wsUrl, ottieniToken, WS }) {
  let sock = null, pronto = null, seq = 0;
  const attese = new Map();      // id -> { ok, ko }
  const flussi = new Map();      // id -> callback degli eventi
  const iscritti = [];           // { tipo, cb }: da rifare a ogni riconnessione

  const rifiutaTutte = (msg) => {
    for (const a of attese.values()) a.ko(new Error(msg));
    attese.clear();
  };

  const invia = (s, msg) => new Promise((ok, ko) => {
    const id = ++seq;
    attese.set(id, { ok, ko });
    try { s.send(JSON.stringify(Object.assign({ id }, msg))); } catch (e) { attese.delete(id); e.nonPartito = true; ko(e); }
  });

  const iscrivi = async (s, voce) => {
    const id = ++seq;
    flussi.set(id, voce.cb);
    await new Promise((ok, ko) => {
      attese.set(id, { ok, ko });
      try { s.send(JSON.stringify({ id, type: "subscribe_events", event_type: voce.tipo })); } catch (e) { attese.delete(id); ko(e); }
    });
    voce.id = id;
  };

  const connetti = () => {
    if (pronto) return pronto;
    pronto = (async () => {
      let forza = false;
      for (let tentativo = 0; tentativo < 2; tentativo += 1) {
        const token = await ottieniToken(forza);
        try { return await apri(token); } catch (e) {
          if (e.messaggio !== "auth" || tentativo) throw e;
          forza = true;  // gettone scaduto o rifiutato: ne chiedo uno nuovo e riprovo una volta
        }
      }
      throw new Error("Connessione non riuscita.");
    })();
    pronto.catch(() => { pronto = null; });
    return pronto;
  };

  const apri = (token) => new Promise((ok, ko) => {
    const s = new WS(wsUrl);
    let aperto = false;
    s.onmessage = (m) => {
      let d;
      try { d = JSON.parse(m.data); } catch (e) { return; }
      if (d.type === "auth_required") s.send(JSON.stringify({ type: "auth", access_token: token }));
      else if (d.type === "auth_invalid") { const e = new Error("Accesso rifiutato."); e.messaggio = "auth"; ko(e); try { s.close(); } catch (e2) { /* ok */ } }
      else if (d.type === "auth_ok") {
        aperto = true; sock = s;
        Promise.all(iscritti.map((v) => iscrivi(s, v))).then(() => ok(s), ko);
      } else if (d.type === "result") {
        const a = attese.get(d.id);
        if (!a) return;
        attese.delete(d.id);
        if (d.success) a.ok(d.result); else a.ko(new Error((d.error && d.error.message) || "Richiesta non riuscita."));
      } else if (d.type === "event") {
        const cb = flussi.get(d.id);
        if (cb) { try { cb(d.event); } catch (e) { /* un errore del pannello non ferma gli altri */ } }
      }
    };
    s.onclose = () => {
      if (sock === s) { sock = null; pronto = null; flussi.clear(); rifiutaTutte("Connessione persa."); }
      if (!aperto) ko(new Error("Connessione non riuscita."));
    };
    s.onerror = () => { /* la chiusura segue */ };
  });

  const mandaComando = async (msg) => {
    for (let tentativo = 0; ; tentativo += 1) {
      const s = await connetti();
      try { return await invia(s, msg); } catch (e) {
        // riprovo una volta solo se il comando NON e' partito (collegamento gia' chiuso): dopo la partenza non lo rimando, sarebbe un doppione
        if (tentativo || !e.nonPartito) throw e;
        pronto = null;
      }
    }
  };

  return {
    connection: {
      async subscribeEvents(cb, tipo) {
        const voce = { tipo, cb, id: 0 };
        iscritti.push(voce);
        const s = await connetti();
        if (!voce.id) await iscrivi(s, voce);
        return () => {
          const i = iscritti.indexOf(voce);
          if (i >= 0) iscritti.splice(i, 1);
          flussi.delete(voce.id);
          if (sock && voce.id) invia(sock, { type: "unsubscribe_events", subscription: voce.id }).catch(() => {});
        };
      },
    },
    callWS: (msg) => mandaComando(msg),
    /* Dopo che l'app torna in primo piano il collegamento puo' essere stato chiuso dal telefono. */
    riconnetti: () => connetti().catch(() => {}),
    connesso: () => !!sock,
  };
}
