/* Feed della Posta: le mail diventano schede da fare (non un elenco di oggetti).
   monta(p, h, box, opz): disegna il feed dentro `box`. p = pannello (call, _foglio, _conferma, _toast, _rimanda, _apriDettaglio).
   Lio non paga, non invia, non cambia password: «Facciamolo» mostra una checklist o un'anteprima, e solo con il tuo ok prepara
   un promemoria, un evento o una bozza (che non parte). Le ricevute e le mail senza azione stanno in un gruppo a parte. */

export const CSS = `
.fd{display:flex;flex-direction:column;gap:12px;margin:0 0 24px}
.fd-cerca{display:flex;gap:8px}
.fd-cerca input{flex:1;min-width:0;min-height:44px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--card);border:none;border-radius:var(--r-pill);padding:10px 16px;font-family:inherit}
.fd-cerca button{min-height:44px;min-width:44px}
.fd [hidden],.fd[hidden]{display:none}
.fd-una{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.fd-filtra{align-self:flex-start;min-height:44px}
.fd-viste{display:flex;gap:8px;overflow-x:auto;padding-bottom:2px}
.fd-chip{flex:none;display:inline-flex;align-items:center;min-height:44px;padding:0 14px;border-radius:var(--r-pill);background:var(--card);color:var(--text);border:none;font:inherit;cursor:pointer}
.fd-chip[aria-pressed="true"]{background:var(--accent);color:var(--on-accent)}
.fd-giorno{font-size:calc(13px * var(--ts,1));font-weight:600;color:var(--sub);margin:6px 4px 0;text-transform:none}
.fd-scheda{display:flex;gap:12px;padding:var(--sp-4);border-radius:var(--r-card);background:var(--card)}
.fd-em{flex:none;width:36px;height:36px;display:flex;align-items:center;justify-content:center;font-size:22px;border-radius:var(--r-pill);background:var(--tint-bg)}
.fd-c{flex:1;min-width:0;display:flex;flex-direction:column;gap:8px}
.fd-t{font-size:max(15px,calc(16px * var(--ts,1)));line-height:21px;font-weight:600;color:var(--text);overflow-wrap:anywhere}
.fd-r{font-size:calc(14px * var(--ts,1));line-height:20px;color:var(--sub);overflow-wrap:anywhere}
.fd-box{border-radius:var(--r-ctl);background:var(--field);padding:10px 12px;display:flex;flex-direction:column;gap:6px}
.fd-st{align-self:flex-start;font-size:calc(12px * var(--ts,1));font-weight:600;padding:3px 10px;border-radius:var(--r-pill);background:var(--tint-bg);color:var(--tint-fg)}
.fd-st.serve{background:var(--warn-bg);color:var(--warn-fg)}
.fd-st.fatto{background:var(--ok-bg);color:var(--ok-fg)}
.fd-kv{display:flex;justify-content:space-between;gap:12px;font-size:calc(14px * var(--ts,1));line-height:20px}
.fd-kv span:first-child{color:var(--sub)}
.fd-kv span:last-child{color:var(--text);text-align:right;overflow-wrap:anywhere}
.fd-az{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.fd-az .btn{min-height:44px}
.fd-az .primaria{flex:1 1 140px}
.fd-ic{min-width:44px;min-height:44px;border:none;border-radius:var(--r-pill);background:none;color:var(--sub);font:inherit;font-size:18px;cursor:pointer}
.fd-ic[aria-pressed="true"]{color:var(--accent)}
.fd-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;border-radius:var(--r-card);background:var(--card);color:var(--sub);font-size:calc(14px * var(--ts,1))}
.fd-info{border-radius:var(--r-card);background:var(--card);overflow:hidden}
.fd-info>button{width:100%;min-height:48px;display:flex;justify-content:space-between;align-items:center;padding:0 16px;border:none;background:none;color:var(--text);font:inherit;cursor:pointer}
.fd-info .fd-riga{padding:10px 16px;border-top:1px solid var(--sep);font-size:calc(14px * var(--ts,1));color:var(--text);overflow-wrap:anywhere}
.fd-info .fd-riga small{display:block;color:var(--sub)}
@media (prefers-reduced-motion:no-preference){.fd-scheda{animation:fdIn .18s ease-out}@keyframes fdIn{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}}
`;

/* ---------- parti pure (provate da tests/feed_ui.mjs) ---------- */
export const CLASSE_STATO = { "Serve il tuo controllo": "serve", "Fatto": "fatto" };

export function etichettaMinuti(n) {
  const m = Number(n) || 0;
  return m > 0 ? m + " min" : "";
}

export function etichettaGiorno(iso, oggiIso) {
  if (!iso) return "Senza data";
  const g = String(iso).slice(0, 10), o = String(oggiIso).slice(0, 10);
  const d = (s) => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10));
  const diff = Math.round((d(o) - d(g)) / 86400000);
  if (diff === 0) return "Oggi";
  if (diff === 1) return "Ieri";
  if (diff > 1 && diff < 7) return ["domenica", "lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato"][new Date(d(g)).getUTCDay()];
  return g.slice(8, 10) + "/" + g.slice(5, 7) + "/" + g.slice(0, 4);
}

/* La riga sotto il titolo: chi, entro quando e il primo dato utile; altrimenti il riassunto. */
export function rigaBreve(s) {
  const campi = (s.campi || []).slice(0, 2).map((k) => k.k + ": " + k.v);
  return campi.length ? campi.join(" · ") : (s.riassunto || "");
}

/* Le schede arrivano gia' ordinate per urgenza: si raggruppano per giorno senza cambiare l'ordine. */
export function raggruppaPerGiorno(schede, oggiIso) {
  const gruppi = [];
  (schede || []).forEach((s) => {
    const et = etichettaGiorno(s.giorno || s.ricevuta, oggiIso);
    const u = gruppi[gruppi.length - 1];
    if (u && u.etichetta === et) u.schede.push(s); else gruppi.push({ etichetta: et, schede: [s] });
  });
  return gruppi;
}

export function ariaScheda(s) {
  return [s.stato, s.titolo, s.riassunto, s.azione && s.azione.etichetta ? "Azione: " + s.azione.etichetta : ""].filter(Boolean).join(". ");
}

/* Cosa chiedere al server per «Facciamolo»: prima l'anteprima, poi (con l'ok) l'azione vera. */
export function richiestaAzione(key, azione, conferma) {
  const a = { key, azione };
  if (conferma === true) a.conferma = true;
  return a;
}

/* ---------- interfaccia ---------- */
const QUANTE = 5;   // poche alla volta: le altre con «Mostra altre»
const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

export function monta(p, h, box, opz) {
  const o = opz || {};
  let stato = { testo: "", vista: null, pagina: 0, firma: null, aperti: false };
  let vivo = true, timer = null;
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const cima = h("div", { class: "fd" });
  const lista = h("div", { class: "fd" });
  box.appendChild(cima); box.appendChild(lista);

  const campo = h("input", { type: "search", enterkeyhint: "search", placeholder: "Fammi un feed su… (es. solo bollette)", "aria-label": "Fammi un feed su" });
  const vai = h("button", { class: "btn primary", "aria-label": "Mostra il feed" }, "Vai");
  const viste = h("div", { class: "fd-viste", role: "group", "aria-label": "Viste salvate" });
  const filtri = h("div", { class: "fd", hidden: "" }, h("div", { class: "fd-cerca" }, campo, vai), viste);
  const apri = h("button", { class: "btn plain fd-filtra", "aria-expanded": "false" }, "Cerca nella posta");
  apri.addEventListener("click", () => {
    filtri.hidden = !filtri.hidden;
    apri.setAttribute("aria-expanded", filtri.hidden ? "false" : "true");
    if (!filtri.hidden) { caricaViste(); if (campo.focus) campo.focus(); } else if (stato.testo || stato.vista) { stato = { ...stato, testo: "", vista: null, pagina: 0 }; campo.value = ""; ricarica(); }
  });
  cima.appendChild(apri); cima.appendChild(filtri);

  const chiedi = () => ({ testo: stato.testo || undefined, vista: stato.vista || undefined, pagina: stato.pagina, limit: QUANTE });

  async function caricaViste() {
    let v = [];
    try { v = ((await p.call("mail_feed_viste", {})) || {}).viste || []; } catch (e) { /* senza viste */ }
    vuota(viste);
    const tutte = h("button", { class: "fd-chip", "aria-pressed": !stato.vista && !stato.testo ? "true" : "false" }, "Tutto");
    tutte.addEventListener("click", () => { stato = { ...stato, testo: "", vista: null, pagina: 0 }; campo.value = ""; ricarica(); caricaViste(); });
    viste.appendChild(tutte);
    v.forEach((x) => {
      const b = h("button", { class: "fd-chip", "aria-pressed": stato.vista === x.id ? "true" : "false", "aria-label": "Vista " + x.nome }, x.nome);
      b.addEventListener("click", () => { stato = { ...stato, vista: x.id, testo: "", pagina: 0 }; campo.value = ""; ricarica(); caricaViste(); });
      b.addEventListener("contextmenu", async (ev) => {
        ev.preventDefault();
        const si = await p._conferma({ titolo: "Togliere la vista «" + x.nome + "»?", conferma: "Togli", pericolo: true, testo: "Non cambia niente nella posta." });
        if (si) { try { await p.call("mail_feed_viste", { azione: "elimina", id: x.id, conferma: true }); if (stato.vista === x.id) stato.vista = null; caricaViste(); ricarica(); } catch (e) { dire(e.message); } }
      });
      viste.appendChild(b);
    });
    if (stato.testo) {
      const salva = h("button", { class: "fd-chip", "aria-label": "Salva questa vista" }, "＋ Salva vista");
      salva.addEventListener("click", async () => {
        try { await p.call("mail_feed_viste", { azione: "salva", testo: stato.testo, conferma: true }); dire("Vista salvata."); caricaViste(); } catch (e) { dire(e.message); }
      });
      viste.appendChild(salva);
    }
  }

  /* La scheda dice solo cosa fare: titolo, una riga, un bottone principale. Il resto sta dietro «⋯». */
  function scheda(s) {
    const el = h("article", { class: "fd-scheda", "aria-label": ariaScheda(s), "data-mkey": s.key });
    const c = h("div", { class: "fd-c" });
    el.appendChild(h("div", { class: "fd-em", "aria-hidden": "true" }, s.emoji || "✉️"));
    el.appendChild(c);
    c.appendChild(h("div", { class: "fd-t", text: s.titolo }));
    const riga = rigaBreve(s);
    if (riga) c.appendChild(h("div", { class: "fd-r fd-una", text: riga }));
    const az = h("div", { class: "fd-az" });
    if (s.azione && s.azione.id) {
      const f = h("button", { class: "btn primary primaria", "aria-label": s.azione.etichetta }, s.azione.etichetta);
      f.addEventListener("click", () => facciamolo(s));
      az.appendChild(f);
    }
    const fatto = h("button", { class: "btn plain", "aria-label": "Segna come fatto: " + s.titolo }, "Fatto");
    fatto.addEventListener("click", () => chiudi(s));
    const altro = h("button", { class: "fd-ic", "aria-label": "Altro su: " + s.titolo }, "⋯");
    altro.addEventListener("click", () => dettagli(s));
    az.appendChild(fatto); az.appendChild(altro);
    c.appendChild(az);
    return el;
  }

  function dettagli(s) {
    p._foglio(s.titolo, (corpo, chiudiFoglio) => {
      if (s.riassunto) corpo.appendChild(h("p", { class: "fd-r", text: s.riassunto }));
      (s.campi || []).forEach((k) => corpo.appendChild(h("div", { class: "fd-kv" }, h("span", { text: k.k }), h("span", { text: String(k.v) }))));
      const az = h("div", { class: "fd-az" });
      const mk = (nome, fn) => {
        const b = h("button", { class: "btn plain", "aria-label": nome }, nome);
        b.addEventListener("click", () => { if (chiudiFoglio) chiudiFoglio(); fn(); });
        az.appendChild(b);
      };
      mk("Apri mail", () => p._apriDettaglio(s.pratica_id ? s.pratica_id : "m:" + s.key, [s.pratica_id ? s.pratica_id : "m:" + s.key]));
      mk("Dopo", () => p._rimanda("m:" + s.key, ricarica));
      if (!["sicurezza", "bolletta", "rimbalzo"].includes(s.tipo)) mk("Non importante", () => nonImportante(s));
      mk("Perché lo vedo?", () => perche(s));
      corpo.appendChild(az);
    });
  }

  async function perche(s) {
    try {
      const r = await p.call("mail_feed_perche", { key: s.key });
      p._foglio("Perché lo vedo?", (corpo) => { corpo.appendChild(h("p", { class: "fd-r", text: r.perche || "Nessun motivo registrato." })); });
    } catch (e) { dire(e.message); }
  }

  async function chiudi(s) {
    const si = await p._conferma({ titolo: "Segnare come fatto?", conferma: "Fatto", testo: "La tolgo dal feed e chiudo la pratica collegata. La mail in Outlook non si tocca.", dettagli: [s.titolo] });
    if (!si) return;
    try { await p.call("mail_feed_azione", richiestaAzione(s.key, "chiudi", true)); dire("Fatto."); ricarica(); } catch (e) { dire(e.message); }
  }

  async function nonImportante(s) {
    const si = await p._conferma({ titolo: "Non importante?", conferma: "Conferma", testo: "Le prossime di questo mittente contano meno e finiscono tra le informative. Sicurezza e bollette restano sempre visibili.", dettagli: [s.mittente || ""] });
    if (!si) return;
    try { const r = await p.call("mail_feed_azione", richiestaAzione(s.key, "non_importante", true)); dire((r && r.msg) || "Fatto."); ricarica(); } catch (e) { dire(e.message); }
  }

  async function facciamolo(s) {
    let r;
    try { r = await p.call("mail_feed_azione", richiestaAzione(s.key, "facciamolo", false)); } catch (e) { dire(e.message); return; }
    if (r.tipo === "apri") { p._apriDettaglio(r.pratica_id ? r.pratica_id : "m:" + r.key, [r.pratica_id ? r.pratica_id : "m:" + r.key]); return; }
    p._foglio(s.azione.etichetta, (corpo) => {
      if (r.tipo === "checklist") {
        corpo.appendChild(h("p", { class: "fd-r", text: r.nota }));
        const ol = h("ol", { class: "fd-r" });
        (r.passi || []).forEach((x) => ol.appendChild(h("li", { text: x })));
        corpo.appendChild(ol);
        return;
      }
      if (r.nota) corpo.appendChild(h("p", { class: "fd-r", text: r.nota }));
      const pr = r.proposta || {};
      const righe = [pr.titolo, pr.scadenza ? "Per il " + pr.scadenza : null].filter(Boolean);
      righe.forEach((t) => corpo.appendChild(h("div", { class: "fd-t", text: t })));
      (r.campi || []).forEach((k) => corpo.appendChild(h("div", { class: "fd-kv" }, h("span", { text: k.k }), h("span", { text: String(k.v) }))));
      if (r.serve_conferma) {
        const ok = h("button", { class: "btn primary", "aria-label": "Conferma: " + s.azione.etichetta }, "Confermo");
        ok.addEventListener("click", async () => {
          ok.disabled = true;
          try {
            const f = await p.call("mail_feed_azione", richiestaAzione(s.key, "facciamolo", true));
            dire(f.msg || "Fatto.");
            if (f.tipo === "bozza") p._apriDettaglio(s.pratica_id ? s.pratica_id : "m:" + s.key, [s.pratica_id ? s.pratica_id : "m:" + s.key]);
            ricarica();
          } catch (e) { dire(e.message); ok.disabled = false; }
        });
        corpo.appendChild(h("div", { class: "fd-az" }, ok));
      }
    });
  }

  function disegna(d) {
    vuota(lista);
    if (!d.schede.length && !(d.informative && d.informative.n)) {
      lista.appendChild(h("div", { class: "fd-vuoto", text: stato.testo || stato.vista ? "Niente che corrisponde. Prova con altre parole." : "Niente da fare: posta a posto." }));
      return;
    }
    if (!d.schede.length) lista.appendChild(h("div", { class: "fd-vuoto", text: "Niente da fare adesso." }));
    d.schede.forEach((s) => lista.appendChild(scheda(s)));
    if (d.altre) {
      const piu = h("button", { class: "btn plain", "aria-label": "Mostra altre schede" }, "Mostra altre");
      piu.addEventListener("click", async () => {
        stato.pagina += 1;
        try { const r = await p.call("mail_feed", chiedi()); piu.remove(); r.schede.forEach((s) => lista.appendChild(scheda(s))); if (r.altre) lista.appendChild(piu); } catch (e) { dire(e.message); stato.pagina -= 1; }
      });
      lista.appendChild(piu);
    }
    const inf = d.informative;
    if (inf && inf.n && !stato.testo && !stato.vista) {
      const g = h("section", { class: "fd-info", "aria-label": "Solo informative" });
      const t = h("button", { "aria-expanded": stato.aperti ? "true" : "false" }, h("span", { text: "Solo informative · " + inf.n }), h("span", { "aria-hidden": "true", text: stato.aperti ? "▾" : "▸" }));
      const righe = h("div", {});
      const pieno = () => { vuota(righe); if (stato.aperti) inf.schede.forEach((s) => righe.appendChild(h("div", { class: "fd-riga" }, (s.emoji || "") + " " + s.titolo, h("small", { text: [s.mittente, s.giorno].filter(Boolean).join(" · ") })))); };
      t.addEventListener("click", () => { stato.aperti = !stato.aperti; t.setAttribute("aria-expanded", stato.aperti ? "true" : "false"); pieno(); });
      pieno();
      g.appendChild(t); g.appendChild(righe); lista.appendChild(g);
    }
  }

  async function ricarica(silenzio) {
    if (!vivo) return;
    if (!silenzio) { vuota(lista); lista.appendChild(p._spinner ? p._spinner() : h("div", { class: "fd-vuoto", text: "Carico…" })); }
    try {
      const d = await p.call("mail_feed", chiedi());
      if (!vivo) return;
      if (silenzio && d.firma === stato.firma && stato.pagina === 0) return;
      stato.firma = d.firma; stato.pagina = 0;
      disegna(d);
    } catch (e) {
      if (!silenzio) { vuota(lista); lista.appendChild(h("div", { class: "fd-vuoto", role: "alert", text: "Non riesco a caricare il feed. Riprova tra poco." })); }
    }
  }

  const parti = () => { stato = { ...stato, testo: campo.value.trim(), vista: null, pagina: 0 }; ricarica(); caricaViste(); };
  vai.addEventListener("click", parti);
  campo.addEventListener("keydown", (e) => { if (e.key === "Enter") parti(); });
  ricarica();
  // il feed si aggiorna da solo, ma solo se qualcosa e' cambiato (la firma) e senza far saltare lo scorrimento
  timer = setInterval(() => { if (box.isConnected === false) { box._fermaFeed(); return; } if (typeof document !== "undefined" && document.hidden) return; if (!stato.pagina) ricarica(true); }, o.intervallo || 45000);
  box._fermaFeed = () => { vivo = false; if (timer) clearInterval(timer); };
  return { ricarica, ferma: box._fermaFeed };
}
