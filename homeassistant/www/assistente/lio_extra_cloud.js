/* Cloud di Lio: collega Google Drive e OneDrive (lettura e scrittura) con un popup di autorizzazione, guarda lo spazio, propone dove risparmiare
   e ha un browser di cartelle essenziale (sfoglia, rinomina, sposta, cestina, nuova cartella).
   Ogni scrittura chiede una conferma esplicita e parte con conferma:true; "cestina" sposta nel cestino del provider (mai eliminazione definitiva)
   e dove il provider lo permette c'è "Annulla" (ripristino dal cestino, nome o cartella di prima).
   Google Drive, OneDrive, MEGA e iCloud Drive hanno la STESSA scheda e lo stesso foglio "Collega": cambia solo il passaggio delle
   credenziali (collegamento "oauth": finestra di login del provider; collegamento "rclone": email/ID Apple e password nel foglio,
   poi per iCloud il codice a 6 cifre). Una sola funzione di scheda e una sola di foglio, parametrizzate da pr.collegamento.
   Password e codice 2FA: solo in campi del foglio e nella chiamata al motore; subito dopo l'invio i campi e le variabili si azzerano;
   mai in toast, log o testo della pagina.
   Il Raspberry fa lo scambio del codice e tiene i token: qui non passano mai (si vede solo "collegato").
   Su iPhone con l'app a schermo intero il popup puo' essere bloccato o aprirsi fuori dall'app: si puo' sempre incollare il codice a mano.
   Nessuna scrittura parte senza un tocco di conferma. Solo variabili del tema nei colori.
   Uso: import { apriCloud } from "./lio_extra_cloud.js"; apriCloud(p, h, opzioni?)  (opzioni per i test: apri, ascolta, redirect, origine) */

export const CSS = `
.cl-sec{display:flex;flex-direction:column;gap:8px;margin:0 0 20px}
.cl-lista{border-radius:var(--r-card);background:var(--card);overflow:hidden;overflow:clip;isolation:isolate}
.cl-card{display:flex;flex-direction:column;gap:8px;padding:12px 16px;background:var(--card);border-bottom:1px solid var(--sep)}
.cl-card:last-child{border-bottom:none}
.cl-t{font-size:max(15px,calc(16px * var(--ts,1)));line-height:21px;font-weight:600;color:var(--text);overflow-wrap:anywhere}
.cl-s{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub);overflow-wrap:anywhere}
.cl-riga{display:flex;align-items:center;gap:12px;min-height:30px}
.cl-riga>.m{flex:1;min-width:0}
.cl-btns{display:flex;flex-wrap:wrap;gap:8px}
.cl-btns .btn{min-height:44px;flex:1 1 130px}
.cl-barra{height:6px;border-radius:3px;background:var(--field);overflow:hidden}
.cl-barra>i{display:block;height:100%;border-radius:3px;background:var(--accent)}
.cl-barra.alta>i{background:var(--warn-fg)}
.cl-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;font-size:calc(14px * var(--ts,1));color:var(--sub);background:var(--card);border-radius:var(--r-card)}
.cl-piede{padding:0 16px;font-size:calc(12px * var(--ts,1));line-height:16px;color:var(--sub)}
.cl-campo{width:100%;min-height:44px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:10px 12px}
.cl-cod{font-size:max(22px,calc(28px * var(--ts,1)));font-weight:700;letter-spacing:.12em;color:var(--text);text-align:center;padding:8px 0}
.cl-voce{display:flex;align-items:center;gap:10px;width:100%;min-height:44px;text-align:left;background:none;border:none;font:inherit;color:var(--text);padding:0;cursor:pointer}
.cl-voce .m{flex:1;min-width:0;overflow-wrap:anywhere}
.cl-banda{background:var(--field);border-radius:var(--r-ctl);padding:10px 12px;font-size:calc(13px * var(--ts,1));color:var(--text)}
.cl-link{display:flex;align-items:center;justify-content:center;min-height:44px;color:var(--accent);font-weight:600;text-decoration:none}
`;

const NON_DISP = "Questa parte non è ancora disponibile sul tuo Lio.";
const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

export function bytes(n) {
  const v = Number(n);
  if (!isFinite(v) || v < 0) return "—";
  if (v >= 1024 ** 4) return (v / 1024 ** 4).toFixed(1).replace(".", ",") + " TB";
  if (v >= 1024 ** 3) return (v / 1024 ** 3).toFixed(1).replace(".", ",") + " GB";
  if (v >= 1024 ** 2) return Math.round(v / 1024 ** 2) + " MB";
  return Math.round(v / 1024) + " KB";
}

const PERMESSI = { lettura_scrittura: ["Lettura e scrittura", "ok"], sola_lettura: ["Sola lettura", "warn"] };

const STATI = {
  collegato: ["Collegato", "ok"], non_collegato: ["Non collegato", ""], da_configurare: ["Da configurare", "warn"],
  da_ricollegare: ["Da ricollegare", "warn"],
};

/* Indirizzo di ritorno del popup: la pagina cloud_redirect.html accanto all'app. Va registrato uguale nella console del provider. */
export function indirizzoRitorno(opz) {
  if (opz && opz.redirect) return opz.redirect;
  try { return new URL("cloud_redirect.html", location.href).href; } catch (e) { return ""; }
}

/* Foglio a se' (resta per chi lo vuole): stesso contenuto della sezione dentro Copie e cloud. */
export function apriCloud(p, h, opz) {
  p._foglio("Cloud", (cp) => montaCloud(p, h, cp, opz));
}

/* Disegna il cloud dentro `cp` (una sezione di Impostazioni o un foglio). */
export function montaCloud(p, h, cp, opz) {
  opz = opz || {};
  const call = (c, a) => p.call(c, a);
  const redirect = indirizzoRitorno(opz);
  const apriPopup = opz.apri || ((url) => (typeof window !== "undefined" ? window.open(url, "lio_cloud", "popup,width=520,height=720") : null));
  const ascolta = opz.ascolta || ((fn) => { if (typeof window === "undefined") return () => {}; window.addEventListener("message", fn); return () => window.removeEventListener("message", fn); });
  const origine = opz.origine || (typeof location !== "undefined" ? location.origin : "");

  const sezione = (titolo, piede) => {
    const corpo = h("div", { class: "cl-lista" });
    return { el: h("section", { class: "cl-sec", "aria-label": titolo }, h("div", { class: "eyebrow", text: titolo }), corpo, piede ? h("div", { class: "cl-piede", text: piede }) : null), corpo };
  };
  const msg = (corpo, t) => { vuota(corpo); corpo.appendChild(h("div", { class: "cl-vuoto", role: "status", text: t })); };
  const badge = (t, cls) => h("span", { class: "badge " + (cls || ""), text: t });

  {
    const S1 = sezione("I tuoi cloud", "Ogni modifica chiede la tua conferma. Lio non elimina mai per sempre.");
    const S2 = sezione("Spazio e risparmio", "Stime da rivedere: Lio propone, decidi tu. Ogni cestino parte solo se approvi.");
    cp.appendChild(S1.el); cp.appendChild(S2.el);
    let chiudiAscolto = () => {};
    const ricarica = () => { chiudiAscolto(); carica(); };

    /* ---- collegamento: UN solo foglio "Collega <nome>" per tutti i cloud. Cambia solo il passaggio delle credenziali. */
    const INTRO = "Lio potrà leggere i tuoi file e guardare lo spazio. Non elimina mai per sempre e non svuota il cestino. Le chiavi restano nel tuo Raspberry.";
    const DETTAGLI = ["Lio potrà LEGGERE i tuoi file e guardare lo spazio; ogni modifica (dove consentita) chiede sempre la tua conferma.",
      "Non elimina mai per sempre e non svuota il cestino.", "Le chiavi restano nel tuo Raspberry."];
    const RE_NOME_MEGA = /^mega[a-z0-9_-]{0,20}$/;

    /* oauth, passo 2: popup + ripiego "incolla il codice" (dentro lo stesso foglio) */
    const mostraCodice = (pr, d, corpo, chiudi) => {
      vuota(corpo);
      const campo = h("input", { class: "cl-campo", type: "text", "aria-label": "Codice di autorizzazione", placeholder: "Incolla qui il codice", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
      const vai = h("button", { class: "btn primary" }, "Completa il collegamento");
      const nota = h("div", { class: "cl-s", role: "status", text: "Autorizza nella finestra che si apre. Se non si apre, o si apre fuori dall'app, tocca il link qui sotto e poi incolla qui il codice che vedi." });
      const link = h("a", { class: "cl-link", href: d.url, target: "_blank", rel: "noopener", "aria-label": "Apri la pagina di autorizzazione" }, "Apri la pagina di autorizzazione");
      const fine = (code) => p._azione(vai, async () => {
        await call("cloud_collega_completa", { provider: pr.id, state: d.state, code: String(code || "").trim(), conferma: true });
      }, pr.nome + " collegato.", ricarica).then(() => { if (chiudi) chiudi(); });
      vai.addEventListener("click", () => {
        if (!campo.value.trim()) { p._toast("Incolla prima il codice."); return; }
        fine(campo.value);
      });
      corpo.appendChild(nota); corpo.appendChild(link); corpo.appendChild(campo); corpo.appendChild(h("div", { class: "cl-btns" }, vai));
      const w = apriPopup(d.url);
      if (!w) nota.textContent = "Il popup è stato bloccato: tocca il link, autorizza, poi incolla qui il codice.";
      chiudiAscolto = ascolta((ev) => {
        const m = ev && ev.data && ev.data.lioCloud;
        if (!m || m.state !== d.state || !m.code) return;
        if (origine && ev.origin && ev.origin !== origine) return;   // solo dalla pagina di ritorno della stessa app
        campo.value = m.code;
        fine(m.code);
      });
    };

    /* oauth, passo 2 alternativo (OneDrive): codice da scrivere sulla pagina del provider */
    const mostraDevice = (pr, d, corpo, chiudi) => {
      vuota(corpo);
      const ho = h("button", { class: "btn primary" }, "Ho inserito il codice");
      ho.addEventListener("click", () => {
        ho.disabled = true;
        call("cloud_collega_completa", { provider: pr.id, state: d.state, conferma: true }).then((r) => {
          if (r && r.pronto === false) { ho.disabled = false; p._toast("Non ancora: finisci su Microsoft e riprova."); return; }
          p._toast(pr.nome + " collegato."); if (chiudi) chiudi(); ricarica();
        }, (e) => { ho.disabled = false; p._toast(e.message || "Non riesco adesso."); });
      });
      corpo.appendChild(h("div", { class: "cl-s", text: "Apri la pagina Microsoft e scrivi questo codice:" }));
      corpo.appendChild(h("div", { class: "cl-cod", role: "status", text: d.user_code || "" }));
      corpo.appendChild(h("a", { class: "cl-link", href: d.url, target: "_blank", rel: "noopener" }, "Apri la pagina di Microsoft"));
      corpo.appendChild(h("div", { class: "cl-btns" }, ho));
    };

    /* rclone, passo 2 (solo iCloud): codice a 6 cifre della verifica in due passaggi */
    const mostra2fa = (pr, nome, corpo, chiudi) => {
      vuota(corpo);
      const cod = h("input", { class: "cl-campo", type: "text", inputmode: "numeric", maxlength: "6", "aria-label": "Codice di verifica a 6 cifre", placeholder: "Codice a 6 cifre", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
      const ok = h("button", { class: "btn primary" }, "Conferma il codice");
      corpo.appendChild(h("div", { class: "cl-s", role: "status", text: "Apple ha mandato un codice a 6 cifre ai tuoi dispositivi. Scrivilo qui." }));
      corpo.appendChild(cod); corpo.appendChild(h("div", { class: "cl-btns" }, ok));
      ok.addEventListener("click", async () => {
        const c = String(cod.value || "").trim(); cod.value = "";
        if (!/^\d{6}$/.test(c)) { p._toast("Il codice sono 6 cifre."); return; }
        ok.disabled = true;
        const args = { nome, codice: c, conferma: true };
        try {
          await call("cloud_rclone_2fa", args);
          args.codice = "";
          p._toast(pr.nome + " collegato."); if (chiudi) chiudi(); ricarica();
        } catch (e) { args.codice = ""; ok.disabled = false; p._toast(e.message || "Non riesco adesso."); }
      });
    };

    /* Il foglio: stessa intestazione, stesso testo, stesso pulsante finale. Nel mezzo solo il passaggio delle credenziali. */
    const foglioCollega = (pr) => {
      const rclone = pr.collegamento === "rclone";
      const ric = pr.stato === "da_ricollegare" || (pr.stato === "collegato" && pr.ricollega_scrittura === true);
      const verbo = ric ? "Ricollega" : "Collega";
      const icloud = pr.tipo_rclone === "iclouddrive";
      p._foglio("Collega " + pr.nome, (c2, chiudi2) => {
        const corpo = h("div", { class: "cl-card" });
        c2.appendChild(corpo);
        const vai = h("button", { class: "btn primary", "aria-label": verbo + " " + pr.nome }, verbo);
        let utente = null, pw = null, nomeC = null;
        corpo.appendChild(h("div", { class: "cl-s", text: INTRO }));
        if (rclone) {
          if (pr.nuovo) nomeC = h("input", { class: "cl-campo", type: "text", "aria-label": "Nome dell'account (es. mega2)", placeholder: "Nome dell'account, es. mega2", value: pr.suggerito || "mega2", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
          utente = h("input", { class: "cl-campo", type: "text", inputmode: "email", "aria-label": icloud ? "ID Apple" : "Email di MEGA", placeholder: icloud ? "ID Apple (email)" : "Email di MEGA", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
          pw = h("input", { class: "cl-campo", type: "password", "aria-label": "Password", placeholder: icloud ? "Password dell'ID Apple" : "Password di MEGA", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
          if (nomeC) corpo.appendChild(nomeC);
          corpo.appendChild(utente); corpo.appendChild(pw);
          corpo.appendChild(h("div", { class: "cl-s", text: icloud
            ? "Serve la password normale dell'ID Apple (non quella per le app) e poi il codice di verifica. L'accesso vale 30 giorni, poi si ricollega. Funzione sperimentale."
            : "La password passa da qui solo per creare il collegamento: non viene salvata né registrata." }));
          if (!icloud) corpo.appendChild(h("a", { class: "cl-link", href: linkMega2fa, target: "_blank", rel: "noopener" }, "Account con verifica in due passaggi: guida"));
        } else {
          corpo.appendChild(h("div", { class: "cl-s", text: "Si apre la finestra di accesso di " + pr.nome + "." }));
        }
        corpo.appendChild(h("div", { class: "cl-btns" }, vai));
        vai.addEventListener("click", async () => {
          let nome = pr.id;
          if (rclone) {
            if (nomeC) nome = String(nomeC.value || "").trim();
            if (nomeC && !RE_NOME_MEGA.test(nome)) { p._toast("Il nome deve iniziare con «mega» (lettere minuscole, numeri, - o _)."); return; }
            if (!String(utente.value || "").trim() || !pw.value) { p._toast("Scrivi email e password."); return; }
          }
          const si = await p._conferma({ titolo: (ric ? "Ricollegare " : "Collegare ") + pr.nome + "?", conferma: verbo,
            testo: rclone ? "Invio l'email e la password al tuo Raspberry per creare il collegamento." : "Si apre la pagina di " + pr.nome + " per autorizzare.", dettagli: DETTAGLI });
          if (!si) return;
          vai.disabled = true;
          if (!rclone) {
            try {
              const args = { provider: pr.id, conferma: true, redirect_uri: redirect };
              const d = await call("cloud_collega_avvia", args);
              vai.disabled = false;
              if (d && d.metodo === "device") mostraDevice(pr, d, corpo, chiudi2); else mostraCodice(pr, d, corpo, chiudi2);
            } catch (e) { vai.disabled = false; p._toast(e.message || "Non riesco ad avviare il collegamento."); }
            return;
          }
          const args = { tipo: pr.tipo_rclone, nome, utente: String(utente.value || "").trim(), password: pw.value, conferma: true };
          pw.value = "";                      // la password esce subito dal campo: resta solo nella chiamata
          try {
            const r = await call(ric ? "cloud_rclone_ricollega" : "cloud_rclone_collega", args);
            args.password = "";
            if (r && r.serve_2fa) { vai.disabled = false; mostra2fa(pr, nome, corpo, chiudi2); return; }
            p._toast(pr.nome + " collegato."); if (chiudi2) chiudi2(); ricarica();
          } catch (e) { args.password = ""; vai.disabled = false; p._toast(e.message || "Non riesco adesso."); }
        });
      });
    };

    const scollega = async (pr, btn) => {
      const si = await p._conferma({ titolo: "Scollegare " + pr.nome + "?", conferma: "Scollega", pericolo: true,
        testo: "Lio non potrà più leggere " + pr.nome + ". I tuoi file non vengono toccati.", dettagli: ["Il collegamento e le chiavi vengono cancellati dal Raspberry."] });
      if (!si) return;
      const rclone = pr.collegamento === "rclone";
      p._azione(btn, async () => { await call(rclone ? "cloud_rclone_rimuovi" : "cloud_scollega", rclone ? { nome: pr.id, conferma: true } : { provider: pr.id, conferma: true }); }, pr.nome + " scollegato.", ricarica);
    };

    const impostazioni = (btn) => p._foglio("ID client", (c2, chiudi2) => {
      const g = h("input", { class: "cl-campo", type: "text", "aria-label": "ID client Google", placeholder: "ID client Google", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
      const m = h("input", { class: "cl-campo", type: "text", "aria-label": "ID applicazione Microsoft", placeholder: "ID applicazione Microsoft", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
      const salva = h("button", { class: "btn primary" }, "Salva");
      salva.addEventListener("click", async () => {
        const args = { conferma: true, redirect_uri: redirect };
        if (g.value.trim()) args.google_client_id = g.value.trim();
        if (m.value.trim()) args.ms_client_id = m.value.trim();
        if (!args.google_client_id && !args.ms_client_id) { p._toast("Scrivi almeno un ID."); return; }
        const si = await p._conferma({ titolo: "Salvare gli ID?", conferma: "Salva", testo: "Gli ID non sono segreti. Il segreto di Google va in secrets.yaml, non qui." });
        if (!si) return;
        p._azione(salva, async () => { await call("cloud_collega_config", args); }, "Salvato.", () => { if (chiudi2) chiudi2(); ricarica(); });
      });
      c2.appendChild(h("div", { class: "cl-card" },
        h("div", { class: "cl-s", text: "Indirizzo di ritorno da registrare nella console del provider (uguale, lettera per lettera):" }),
        h("div", { class: "cl-t", text: redirect || "(non disponibile)" }), g, m,
        h("div", { class: "cl-s", text: "Il segreto client di Google non si scrive qui: mettilo in secrets.yaml come cloud_google_client_secret." }),
        h("div", { class: "cl-btns" }, salva)));
    });

    /* ---- browser di cartelle essenziale: sfoglia, rinomina, sposta, cestina, nuova cartella (ogni scrittura con conferma) */
    const sfoglia = (pr) => p._foglio("Sfoglia " + pr.nome, (c2, chiudi2) => {
      const scr = pr.scrittura === true;
      const pila = [{ id: "root", nome: pr.nome }];
      let spostando = null, ultimo = null;
      const testa = h("div", { class: "cl-card" });
      const lista = h("div", { class: "cl-lista" });
      c2.appendChild(testa); c2.appendChild(lista);
      const qui = () => pila[pila.length - 1];
      const btnA = (t, cls, fn, label) => { const b = h("button", { class: "btn " + cls, "aria-label": label || t }, t); b.addEventListener("click", () => fn(b)); return b; };

      const eseguiScrittura = async (conf, comando, args, dopo) => {
        const si = await p._conferma(conf);
        if (!si) return null;
        try {
          const r = await call(comando, Object.assign({ provider: pr.id, conferma: true }, args));
          if (dopo) dopo(r);
          p._toast("Fatto.");
          return r;
        } catch (e) { p._toast(e.message || "Non riesco adesso."); return null; }
      };
      const annullaUltimo = async () => {
        const u = ultimo; if (!u || !u.annulla) return;
        const si = await p._conferma({ titolo: "Annullare?", conferma: "Annulla la modifica", testo: u.testo, dettagli: [u.come] });
        if (!si) return;
        try { await u.annulla(); ultimo = null; p._toast("Annullato."); } catch (e) { p._toast(e.message || "Non riesco ad annullare."); }
        carica();
      };

      const disegnaTesta = () => {
        vuota(testa);
        testa.appendChild(h("div", { class: "cl-t", text: pila.map((x) => x.nome).join(" / ") }));
        if (!scr) testa.appendChild(h("div", { class: "cl-s", text: "Permessi di sola lettura: per modificare, ricollega con permessi di scrittura." }));
        if (ultimo) {
          testa.appendChild(h("div", { class: "cl-banda", role: "status", text: ultimo.testo + (ultimo.annulla ? "" : " " + (ultimo.nota || "")) }));
        }
        if (spostando) testa.appendChild(h("div", { class: "cl-banda", role: "status", text: "Scegli la cartella di destinazione per «" + spostando.nome + "» e tocca «Sposta qui»." }));
        const b = h("div", { class: "cl-btns" });
        if (pila.length > 1) b.appendChild(btnA("Su", "plain", () => { pila.pop(); carica(); }, "Torna alla cartella superiore"));
        if (scr && !spostando) b.appendChild(btnA("Nuova cartella", "plain", nuovaCartella));
        if (spostando) {
          b.appendChild(btnA("Sposta qui", "primary", () => sposta(spostando, qui())));
          b.appendChild(btnA("Annulla spostamento", "plain", () => { spostando = null; carica(); }));
        }
        if (ultimo && ultimo.annulla) b.appendChild(btnA("Annulla l'ultima modifica", "plain", annullaUltimo));
        if (b.children.length) testa.appendChild(b);
      };

      const chiediNome = (titolo, iniziale, etichetta, vai) => p._foglio(titolo, (c3, chiudi3) => {
        const campo = h("input", { class: "cl-campo", type: "text", "aria-label": etichetta, value: iniziale || "", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
        const ok = h("button", { class: "btn primary" }, etichetta);
        ok.addEventListener("click", async () => {
          const v = String(campo.value || "").trim();
          if (!v) { p._toast("Scrivi un nome."); return; }
          const fatto = await vai(v);
          if (fatto && chiudi3) chiudi3();
        });
        c3.appendChild(h("div", { class: "cl-card" }, campo, h("div", { class: "cl-btns" }, ok)));
      });

      const nuovaCartella = () => chiediNome("Nuova cartella", "", "Crea la cartella", async (nome) => {
        const dove = qui();
        const r = await eseguiScrittura({ titolo: "Creare la cartella «" + nome + "»?", conferma: "Crea", testo: "In " + pila.map((x) => x.nome).join(" / ") + ".", dettagli: ["Non tocca nessun file esistente."] },
          "cloud_cartella_crea", { nome, genitore: dove.id });
        if (!r) return false;
        ultimo = { testo: "Creata la cartella «" + nome + "».", come: "La cartella nuova va nel cestino del provider.",
          annulla: r.annullabile ? () => call("cloud_cestina", { provider: pr.id, id: r.id, conferma: true }) : null, nota: "Per annullare apri il cestino del provider." };
        carica(); return true;
      });

      const rinomina = (v) => chiediNome("Rinomina", v.nome, "Rinomina", async (nome) => {
        if (nome === v.nome) { p._toast("Il nome è uguale."); return false; }
        const r = await eseguiScrittura({ titolo: "Rinominare «" + v.nome + "»?", conferma: "Rinomina", testo: "Nuovo nome: «" + nome + "».", dettagli: ["Il contenuto non cambia."] },
          "cloud_rinomina", { id: v.id, nome });
        if (!r) return false;
        const prima = r.nome_precedente || v.nome;
        ultimo = { testo: "Rinominato in «" + nome + "».", come: "Torna a «" + prima + "».", annulla: () => call("cloud_rinomina", { provider: pr.id, id: v.id, nome: prima, conferma: true }) };
        carica(); return true;
      });

      const sposta = async (v, dove) => {
        const r = await eseguiScrittura({ titolo: "Spostare «" + v.nome + "»?", conferma: "Sposta", testo: "Destinazione: " + pila.map((x) => x.nome).join(" / ") + ".", dettagli: ["Si può rimettere dov'era con Annulla."] },
          "cloud_sposta", { id: v.id, destinazione: dove.id });
        spostando = null;
        if (r) {
          const prima = r.cartella_precedente || "root";
          ultimo = { testo: "Spostato «" + v.nome + "».", come: "Torna nella cartella di prima.", annulla: () => call("cloud_sposta", { provider: pr.id, id: v.id, destinazione: prima, conferma: true }) };
        }
        carica();
      };

      const cestina = async (v) => {
        const r = await eseguiScrittura({ titolo: "Cestinare «" + v.nome + "»?", conferma: "Cestina", pericolo: true,
          testo: "Va nel cestino di " + pr.nome + ": non viene eliminato per sempre.", dettagli: ["Lio non svuota mai il cestino.", pr.id === "google" ? "Con Annulla lo togli dal cestino." : "Per annullare apri OneDrive > Cestino."] },
          "cloud_cestina", { id: v.id });
        if (r) {
          ultimo = { testo: "«" + v.nome + "» è nel cestino.", come: "Lo tolgo dal cestino.", nota: "Per annullare apri OneDrive > Cestino.",
            annulla: r.annullabile ? () => call("cloud_ripristina", { provider: pr.id, id: v.id, conferma: true }) : null };
        }
        carica();
      };

      const riga = (v) => {
        const card = h("div", { class: "cl-card" });
        const tit = v.cartella
          ? h("button", { class: "cl-voce", "aria-label": "Apri la cartella " + v.nome }, h("span", { class: "m", text: "Cartella · " + v.nome }))
          : h("div", { class: "cl-voce" }, h("span", { class: "m", text: v.nome }), h("span", { class: "cl-s", text: bytes(v.dimensione) }));
        if (v.cartella) tit.addEventListener("click", () => { pila.push({ id: v.id, nome: v.nome }); carica(); });
        card.appendChild(tit);
        if (scr && !spostando) {
          card.appendChild(h("div", { class: "cl-btns" },
            btnA("Rinomina", "plain", () => rinomina(v), "Rinomina " + v.nome),
            btnA("Sposta", "plain", () => { spostando = v; carica(); }, "Sposta " + v.nome),
            btnA("Cestina", "plain", () => cestina(v), "Cestina " + v.nome)));
        }
        return card;
      };

      async function carica() {
        disegnaTesta();
        msg(lista, "Leggo la cartella…");
        let r;
        try { r = await call("cloud_sfoglia", { provider: pr.id, cartella: qui().id }); } catch (e) { msg(lista, e.message || NON_DISP); return; }
        vuota(lista);
        const voci = (r && r.voci) || [];
        if (!voci.length) { msg(lista, "Cartella vuota."); return; }
        voci.forEach((v) => { if (!(spostando && v.id === spostando.id)) lista.appendChild(riga(v)); });
      }
      carica();
    });

    let linkMega2fa = "https://rclone.org/mega/";
    const riepilogo = (rp) => (rp && rp.totale ? h("div", { class: "cl-card" },
      h("div", { class: "cl-t", text: "Spazio di tutti i cloud: " + bytes(rp.usato) + " di " + bytes(rp.totale) }),
      h("div", { class: "cl-barra" + (rp.percentuale >= 85 ? " alta" : ""), role: "progressbar", "aria-label": "Spazio totale usato", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(Math.round(rp.percentuale || 0)) },
        h("i", { style: "width:" + Math.max(0, Math.min(100, Number(rp.percentuale) || 0)) + "%" })),
      h("div", { class: "cl-s", text: "Liberi " + bytes(rp.libero) + (rp.cloud ? " · " + rp.cloud + " cloud" : "") })) : null);

    /* ---- una scheda per provider */
    const scheda = (pr) => {
      const [et, cls] = STATI[pr.stato] || [pr.stato, ""];
      const sp = pr.spazio;
      const card = h("div", { class: "cl-card" },
        h("div", { class: "cl-riga" }, h("div", { class: "m" }, h("div", { class: "cl-t", text: pr.nome })), badge(et, cls)),
        PERMESSI[pr.permessi] ? h("div", { class: "cl-riga" }, badge(PERMESSI[pr.permessi][0], PERMESSI[pr.permessi][1])) : null,
        pr.nota ? h("div", { class: "cl-s", text: pr.nota }) : null);
      if (sp && sp.totale) {
        const pc = Math.max(0, Math.min(100, Number(sp.percentuale) || 0));
        card.appendChild(h("div", { class: "cl-barra" + (pc >= 85 ? " alta" : ""), role: "progressbar", "aria-label": "Spazio usato di " + pr.nome, "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pc) },
          h("i", { style: "width:" + pc + "%" })));
        card.appendChild(h("div", { class: "cl-s", text: "Usati " + bytes(sp.usato) + " di " + bytes(sp.totale) + " (liberi " + bytes(sp.libero) + ")" + (sp.cestino ? " · cestino " + bytes(sp.cestino) : "") }));
      } else if (sp) {
        card.appendChild(h("div", { class: "cl-s", text: "Usati " + bytes(sp.usato) + " (senza limite dichiarato)" }));
      }
      (pr.istruzioni || []).forEach((s, i) => card.appendChild(h("div", { class: "cl-s", text: (i + 1) + ". " + s })));
      /* Stessi pulsanti, stesse etichette, stesso ordine per ogni cloud: Collega / Ricollega, Sfoglia i file, Scollega. */
      const btns = h("div", { class: "cl-btns" });
      const bt = (t, cls, fn, label) => { const b = h("button", { class: "btn " + cls, "aria-label": label || t }, t); b.addEventListener("click", () => fn(b)); btns.appendChild(b); };
      if (pr.stato === "non_collegato") bt("Collega", "primary", () => foglioCollega(pr), "Collega " + pr.nome);
      if (pr.stato === "da_ricollegare") bt("Ricollega", "primary", () => foglioCollega(pr), "Ricollega " + pr.nome);
      if (pr.stato === "collegato" && pr.ricollega_scrittura) bt("Ricollega", "primary", () => foglioCollega(pr), "Ricollega " + pr.nome + " con permessi di scrittura");
      if (pr.stato === "da_configurare" && pr.collegamento !== "rclone") bt("Imposta ID client", "primary", (b) => impostazioni(b));
      if (pr.stato === "collegato" && pr.sfogliabile !== false) bt("Sfoglia i file", "plain", () => sfoglia(pr), "Sfoglia " + pr.nome);
      if (pr.stato === "collegato" || pr.stato === "da_ricollegare") bt("Scollega", "plain", (b) => scollega(pr, b), "Scollega " + pr.nome);
      if (btns.children.length) card.appendChild(btns);
      return card;
    };

    /* ---- analisi */
    const mostraAnalisi = (d) => {
      vuota(S2.corpo);
      if (!d.provider.length) { msg(S2.corpo, "Collega un cloud per vedere dove risparmiare."); return; }
      { const rp2 = riepilogo(d.riepilogo); if (rp2) S2.corpo.appendChild(rp2); }
      S2.corpo.appendChild(h("div", { class: "cl-card" },
        h("div", { class: "cl-t", text: "Risparmio potenziale: " + bytes(d.risparmio_potenziale) }),
        h("div", { class: "cl-s", text: d.proposte_nuove ? d.proposte_nuove + " proposte nel Centro di Lio." : (d.avviso || "") })));
      for (const r of d.provider) {
        if (r.errore) { S2.corpo.appendChild(h("div", { class: "cl-card" }, h("div", { class: "cl-t", text: r.nome }), h("div", { class: "cl-s", text: r.errore }))); continue; }
        const righe = [];
        if (r.cestino) righe.push("Cestino: " + bytes(r.cestino));
        if (r.duplicati_n) righe.push("Doppi: " + r.duplicati_n + " gruppi, " + bytes(r.duplicati_spreco) + " recuperabili" + (r.duplicati[0] ? " (es. " + r.duplicati[0].nomi[0] + ")" : ""));
        if (r.vecchi && r.vecchi.n) righe.push("Vecchi e grandi: " + r.vecchi.n + " file, " + bytes(r.vecchi.dimensione) + (r.vecchi.mai_aperti ? ", " + r.vecchi.mai_aperti + " mai aperti" : ""));
        if (r.grandi_n) righe.push("File da oltre 100 MB: " + r.grandi_n + " (" + bytes(r.grandi_totale) + ")" + (r.grandi[0] ? ", il più grande " + r.grandi[0].nome : ""));
        if (!righe.length) righe.push("Niente di particolare da liberare.");
        if (r.parziale) righe.push("Ho guardato solo i " + r.file_letti + " file più grandi: il resto è escluso.");
        if (r.nota_vecchi) righe.push(r.nota_vecchi);
        const cest = (r.cestinabili || []).map((c) => c.tipo === "doppione"
          ? "Doppione: «" + c.nome + "» (" + bytes(c.dimensione) + ") in " + c.cartella + " — si propone di cestinarlo e tenere «" + c.tieni.nome + "» in " + c.tieni.cartella
          : "Non aperto da anni: «" + c.nome + "» (" + bytes(c.dimensione) + ") in " + c.cartella + " — si propone di cestinarlo");
        const sug = r.solo_testo ? (r.suggerimenti || []) : [];
        if (r.nota_parziale) righe.push(r.nota_parziale);
        S2.corpo.appendChild(h("div", { class: "cl-card" }, h("div", { class: "cl-t", text: r.nome }), righe.map((t) => h("div", { class: "cl-s", text: t })),
          cest.length ? h("div", { class: "cl-t", text: "Da approvare nel Centro (restano nel cestino, recuperabili)" }) : null, cest.map((t) => h("div", { class: "cl-s", text: t })),
          sug.length ? h("div", { class: "cl-t", text: "Da sistemare a mano (su MEGA Lio non cancella)" }) : null, sug.map((t) => h("div", { class: "cl-s", text: t }))));
      }
      const cons = (d.confronto && d.confronto.consigli) || [];
      if (cons.length) S2.corpo.appendChild(h("div", { class: "cl-card" }, h("div", { class: "cl-t", text: "Quale usare" }), cons.map((t) => h("div", { class: "cl-s", text: t }))));
    };

    const analizza = h("button", { class: "btn primary" }, "Analizza lo spazio");
    analizza.addEventListener("click", async () => {
      analizza.disabled = true; vuota(S2.corpo); msg(S2.corpo, "Guardo i tuoi cloud, può volerci un po'…");
      try { mostraAnalisi(await call("cloud_spazio_analisi", {})); } catch (e) { msg(S2.corpo, e.message || NON_DISP); }
      analizza.disabled = false;
    });
    const attesa = () => { vuota(S2.corpo); S2.corpo.appendChild(h("div", { class: "cl-card" }, h("div", { class: "cl-s", text: "Lio guarda solo i nomi, le dimensioni e le date dei file." }), h("div", { class: "cl-btns" }, analizza))); };

    async function carica() {
      msg(S1.corpo, "Controllo…");
      let r;
      try { r = await call("cloud_collega_stato", { spazio: true, redirect_uri: redirect }); } catch (e) { msg(S1.corpo, NON_DISP); msg(S2.corpo, NON_DISP); return; }
      vuota(S1.corpo);
      linkMega2fa = (r && r.link_guida_mega_2fa) || linkMega2fa;
      const rp = riepilogo(r && r.riepilogo); if (rp) S1.corpo.appendChild(rp);
      const elenco = (r && r.provider) || [];
      for (const pr of elenco) S1.corpo.appendChild(scheda(pr));
      const usati = new Set(elenco.map((x) => x.id));
      let n = 2; while (usati.has("mega" + n)) n += 1;
      const piuMega = h("button", { class: "btn plain" }, "Aggiungi un altro MEGA");
      piuMega.addEventListener("click", () => foglioCollega({ id: "", nome: "MEGA", stato: "non_collegato", collegamento: "rclone", tipo_rclone: "mega", nuovo: true, suggerito: "mega" + n }));
      S1.corpo.appendChild(h("div", { class: "cl-card" }, h("div", { class: "cl-s", text: "Più account MEGA = più spazio. Ognuno compare qui come una scheda a parte." }), h("div", { class: "cl-btns" }, piuMega)));
      if (!(r && r.provider && r.provider.length)) msg(S1.corpo, NON_DISP);
      attesa();
    }
    carica();
  }
}
