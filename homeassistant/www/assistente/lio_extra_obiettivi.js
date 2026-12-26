/* Obiettivi di Lio: traguardi a lungo termine dentro Oggi (non e' una quinta scheda). Tutti i numeri (passi, budget, giorni, rischio) li calcola il
   codice di Lio: qui si mostrano soltanto. Niente pagamenti, niente campi per carte o password: la spesa e' solo un numero che segni tu. */

export const CSS = `
.ob-sec{display:flex;flex-direction:column;gap:10px}
.ob-card{border:none;border-radius:var(--r-card);padding:var(--sp-4);background:var(--card);display:flex;flex-direction:column;gap:8px;min-height:44px}
.ob-card.tap{cursor:pointer}.ob-t{font-weight:700;font-size:calc(16px * var(--ts,1))}
.ob-sub{font-size:calc(13px * var(--ts,1));color:var(--sub)}
.ob-bar{height:8px;border-radius:6px;background:var(--chip);overflow:hidden}.ob-bar>i{display:block;height:100%;background:var(--accent);border-radius:6px}
.ob-bar.warn>i{background:var(--warn-fg)}.ob-bar.bad>i{background:var(--danger-fg)}
.ob-r{flex:none;font-size:12px;font-weight:700;border-radius:var(--r-pill);padding:2px 8px;background:var(--chip);color:var(--chip-fg)}
.ob-r.attenzione{background:var(--warn-bg);color:var(--warn-fg)}.ob-r.a_rischio,.ob-r.in_ritardo{background:var(--danger-bg);color:var(--danger-fg)}.ob-r.ok{background:var(--ok-bg);color:var(--ok-fg)}
.ob-riga{display:flex;align-items:center;gap:8px}.ob-riga .m{flex:1;min-width:0}
.ob-passo{display:flex;align-items:center;gap:8px;padding:6px 0;border-top:1px solid var(--sep);min-height:44px}
.ob-passo button.ck{flex:none;width:44px;height:44px;border-radius:var(--r-ctl);border:1.5px solid var(--accent);background:transparent;color:var(--on-accent);font-size:18px}
.ob-passo button.ck[aria-pressed="true"]{background:var(--accent)}
.ob-passo.fatto .tt{text-decoration:line-through;color:var(--sub)}
.ob-prossima{box-shadow:inset 0 0 0 1.5px var(--accent);border-radius:var(--r-ctl);padding:10px;background:var(--card)}
.ob-prossima b{display:block;font-size:calc(12px * var(--ts,1));color:var(--sub);text-transform:uppercase;letter-spacing:.04em}
.ob-campo{display:flex;gap:8px;align-items:center}.ob-campo input{flex:1;min-width:0;min-height:44px}
.ob-mod{display:flex;flex-wrap:wrap;gap:8px}.ob-mod button{min-height:44px}
.ob-nota{font-size:calc(12px * var(--ts,1));color:var(--sub)}
`;

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };
export const eur = (n) => (n === null || n === undefined || isNaN(Number(n)) ? "—" : Number(n).toLocaleString("it-IT", { maximumFractionDigits: 0 }) + " €");
export const RISCHIO = { ok: "In linea", attenzione: "Attenzione", a_rischio: "A rischio", in_ritardo: "In ritardo", nd: "Da iniziare" };
export const NOTA_SOLDI = "I soldi li leggo soltanto: non pago e non sposto niente. Le spese le segni tu.";

export function testoGiorni(g) {
  if (g === null || g === undefined) return "senza scadenza";
  if (g < 0) return "scaduto da " + (-g) + (g === -1 ? " giorno" : " giorni");
  if (g === 0) return "scade oggi";
  if (g === 1) return "scade domani";
  return "mancano " + g + " giorni";
}
export const classeBarra = (pct, tipo) => (tipo === "budget" ? (pct > 100 ? "bad" : pct >= 85 ? "warn" : "") : "");
export const pctSicura = (v) => Math.max(0, Math.min(100, Number(v) || 0));

/* riga di obiettivo (elenco e Oggi) */
function riga(h, o, onTap) {
  const barra = h("div", { class: "ob-bar", role: "progressbar", "aria-label": "Passi fatti", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pctSicura(o.pct_passi)) },
    h("i", { style: "width:" + pctSicura(o.pct_passi) + "%" }));
  const c = h("div", { class: "ob-card tap", role: "button", tabindex: "0", "aria-label": o.titolo + ". " + (RISCHIO[o.rischio] || "") + ". " + testoGiorni(o.giorni) + ". Prossima azione: " + o.prossima_azione },
    h("div", { class: "ob-riga" }, h("div", { class: "m" }, h("div", { class: "ob-t", text: o.titolo }), h("div", { class: "ob-sub", text: testoGiorni(o.giorni) + (o.pct_passi !== null && o.pct_passi !== undefined ? " · " + o.pct_passi + "% dei passi" : "") })),
      h("span", { class: "ob-r " + o.rischio, text: RISCHIO[o.rischio] || "" })),
    o.pct_passi !== null && o.pct_passi !== undefined ? barra : null,
    h("div", { class: "ob-sub", text: "Prossima: " + o.prossima_azione }));
  const vai = () => onTap(o);
  c.addEventListener("click", vai);
  c.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); vai(); } });
  return c;
}

/* Card per Oggi: al massimo 2 obiettivi che meritano attenzione, o l'invito a crearne uno. */
export async function cardOggi(p, h, box, apri) {
  let d = null;
  try { d = await p.call("obiettivi_piano", { max: 2 }); } catch (e) { d = null; }
  vuota(box);
  if (!d) return;
  const voci = d.voci || [];
  const sec = h("section", { class: "sec", "aria-label": "Obiettivi" }, h("div", { class: "eyebrow", text: "Obiettivi" }));
  voci.forEach((o) => {
    sec.appendChild(riga(h, o, () => apri(o.id)));
    if (o.perche) sec.appendChild(h("details", { class: "ob-perche" }, h("summary", { text: "Perché me lo dici?" }), o.perche.map((t) => h("div", { text: t }))));
  });
  const tutti = h("button", { class: "btn plain", style: "min-height:44px" }, voci.length ? "Tutti gli obiettivi" : "Segui un obiettivo (casa, bollette, viaggio…)");
  tutti.addEventListener("click", () => apri(null));
  sec.appendChild(tutti);
  box.appendChild(sec);
}

/* Pagina Obiettivi: elenco + nuovo + dettaglio. opz.dire(msg) mostra un avviso. */
export function monta(p, h, box, opz) {
  const dire = (opz && opz.dire) || ((m) => p._toast && p._toast(m));
  const corpo = h("div", { class: "ob-sec" });
  box.appendChild(corpo);
  const ctx = { p, h, corpo, dire, ridisegna: null };
  const elenco = () => montaElenco(ctx, (id) => (id ? dettaglio(id) : nuovo()));
  const dettaglio = (id) => montaDettaglio(ctx, id, elenco);
  const nuovo = () => montaNuovo(ctx, elenco, dettaglio);
  ctx.ridisegna = elenco;
  if (opz && opz.apri) dettaglio(opz.apri); else elenco();
  return { elenco, dettaglio, nuovo };
}

async function montaElenco(ctx, apri) {
  const { p, h, corpo, dire } = ctx;
  let d = null;
  try { d = await p.call("obiettivi_elenco"); } catch (e) { dire(e.message || "Non riesco a leggere gli obiettivi."); }
  vuota(corpo);
  if (!d) return;
  const nuovoB = h("button", { class: "btn primary", style: "min-height:44px" }, "Nuovo obiettivo");
  nuovoB.addEventListener("click", () => apri(null));
  corpo.appendChild(nuovoB);
  if (!(d.obiettivi || []).length) corpo.appendChild(h("div", { class: "ob-sub", text: "Nessun obiettivo ancora. Puoi anche scrivere in chat: «seguiamo la ristrutturazione del bagno»." }));
  (d.obiettivi || []).forEach((o) => corpo.appendChild(riga(h, o, (x) => apri(x.id))));
  corpo.appendChild(h("div", { class: "ob-nota", text: NOTA_SOLDI }));
  const imp = h("button", { class: "btn plain", style: "min-height:44px" }, "Promemoria e impostazioni");
  imp.addEventListener("click", () => montaImpostazioni(ctx, d.config || {}));
  corpo.appendChild(imp);
}

async function montaImpostazioni(ctx, cfg) {
  const { p, h, corpo, dire, ridisegna } = ctx;
  vuota(corpo);
  const voce = (k, nome, sub) => {
    const b = h("button", { class: "btn plain", role: "switch", "aria-checked": cfg[k] ? "true" : "false", style: "min-height:44px;justify-content:space-between;width:100%" }, nome + ": " + (cfg[k] ? "acceso" : "spento"));
    b.addEventListener("click", async () => {
      const si = await p._conferma({ titolo: nome + (cfg[k] ? " spento?" : " acceso?"), conferma: "Sì", testo: sub });
      if (!si) return;
      try { const r = await p.call("obiettivi_config", { [k]: !cfg[k], conferma: true }); cfg = r.config; montaImpostazioni(ctx, cfg); } catch (e) { dire(e.message); }
    });
    return b;
  };
  corpo.appendChild(h("div", { class: "ob-t", text: "Promemoria e impostazioni" }));
  corpo.appendChild(voce("nudge_attivi", "Promemoria graduali", "Ti avviso con calma man mano che si avvicina una scadenza. Mai di notte e al massimo " + (cfg.nudge_giorno || 2) + " al giorno."));
  corpo.appendChild(voce("salute_attiva", "Obiettivi di salute e benessere", "Restano solo su questo telefono e solo se li accendi tu."));
  const ind = h("button", { class: "btn plain", style: "min-height:44px" }, "Indietro");
  ind.addEventListener("click", ridisegna);
  corpo.appendChild(ind);
}

async function montaNuovo(ctx, elenco, dettaglio) {
  const { p, h, corpo, dire } = ctx;
  let m = null;
  try { m = await p.call("obiettivi_modelli"); } catch (e) { dire(e.message); }
  vuota(corpo);
  corpo.appendChild(h("div", { class: "ob-t", text: "Nuovo obiettivo" }));
  const titolo = h("input", { class: "ag-campo", type: "text", "aria-label": "Titolo", placeholder: "Es. Ristrutturazione del bagno", autocomplete: "off", maxlength: "80" });
  const scad = h("input", { class: "ag-campo", type: "date", "aria-label": "Scadenza (facoltativa)" });
  const budget = h("input", { class: "ag-campo", type: "text", inputmode: "decimal", "aria-label": "Budget in euro (facoltativo)", placeholder: "Budget € (facoltativo)", autocomplete: "off" });
  corpo.appendChild(h("div", { class: "ag-card" }, titolo, h("div", { class: "ob-campo" }, scad, budget)));
  corpo.appendChild(h("div", { class: "ob-sub", text: "Parti da un modello (con i passi già pronti) o crea un obiettivo vuoto." }));
  const lista = h("div", { class: "ob-mod" });
  const crea = async (modello, nome) => {
    const t = titolo.value.trim() || (modello ? nome : "");
    if (!t) { dire("Scrivi il titolo."); return; }
    const args = { titolo: t, modello: modello || "", scadenza: scad.value || "", budget: budget.value || "" };
    const si = await p._conferma({ titolo: "Creare l'obiettivo?", conferma: "Crea", testo: "«" + t + "»" + (modello ? " con i passi del modello «" + nome + "»" : " vuoto") + (args.scadenza ? ", entro il " + args.scadenza : "") + "." });
    if (!si) return;
    try { const r = await p.call("obiettivo_crea", Object.assign(args, { conferma: true })); dettaglio(r.id); } catch (e) { dire(e.message); }
  };
  ((m && m.modelli) || []).forEach((x) => {
    const b = h("button", { class: "btn plain", "aria-label": "Modello " + x.nome + ": " + x.passi.length + " passi" }, x.nome);
    b.addEventListener("click", () => crea(x.id, x.nome));
    lista.appendChild(b);
  });
  const vuoto = h("button", { class: "btn" }, "Vuoto");
  vuoto.addEventListener("click", () => crea("", ""));
  lista.appendChild(vuoto);
  corpo.appendChild(lista);
  const ind = h("button", { class: "btn plain", style: "min-height:44px" }, "Indietro");
  ind.addEventListener("click", elenco);
  corpo.appendChild(ind);
}

async function montaDettaglio(ctx, id, elenco) {
  const { p, h, corpo, dire } = ctx;
  let g = null;
  try { g = await p.call("obiettivo_scheda", { id }); } catch (e) { dire(e.message || "Obiettivo non trovato."); return elenco(); }
  vuota(corpo);
  const c = g.calcolo || {};
  const ricarica = () => montaDettaglio(ctx, id, elenco);
  const azione = async (cmd, args) => { try { await p.call(cmd, Object.assign({ id }, args)); ricarica(); } catch (e) { dire(e.message); } };
  const ind = h("button", { class: "btn plain", style: "min-height:44px" }, "Tutti gli obiettivi");
  ind.addEventListener("click", elenco);
  corpo.appendChild(ind);
  corpo.appendChild(h("div", { class: "ob-riga" }, h("div", { class: "m" }, h("div", { class: "ob-t", text: g.titolo }), h("div", { class: "ob-sub", text: g.scopo || "" })),
    h("span", { class: "ob-r " + c.rischio, text: RISCHIO[c.rischio] || "" })));
  const pa = c.prossima_azione || {};
  corpo.appendChild(h("div", { class: "ob-prossima", role: "group", "aria-label": "Prossima azione" }, h("b", { text: "Prossima azione" }), h("span", { text: pa.testo || "" })));
  if ((c.motivi || []).length) corpo.appendChild(h("div", { class: "ob-sub", text: "Attenzione: " + c.motivi.join("; ") + "." }));
  /* indicatori */
  const barra = (nome, pct, tipo, testo) => h("div", { class: "ob-card" }, h("div", { class: "ob-riga" }, h("div", { class: "m ob-t", text: nome }), h("span", { class: "ob-sub", text: testo })),
    h("div", { class: "ob-bar " + classeBarra(pct, tipo), role: "progressbar", "aria-label": nome, "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pctSicura(pct)) }, h("i", { style: "width:" + pctSicura(pct) + "%" })));
  if (c.pct_passi !== null && c.pct_passi !== undefined) corpo.appendChild(barra("Passi", c.pct_passi, "passi", c.passi_fatti + " di " + c.passi_tot));
  if (c.pct_tempo !== null && c.pct_tempo !== undefined) corpo.appendChild(barra("Tempo", c.pct_tempo, "tempo", testoGiorni(c.giorni)));
  else corpo.appendChild(h("div", { class: "ob-sub", text: "Scadenza: " + testoGiorni(c.giorni) }));
  if (g.budget) {
    corpo.appendChild(barra("Budget", c.pct_budget || 0, "budget", eur(c.spesa || 0) + " su " + eur(g.budget)));
    if (c.spesa_soldi !== null && c.spesa_soldi !== undefined) corpo.appendChild(h("div", { class: "ob-nota", text: "Da Soldi (categoria «" + g.categoria_soldi + "»): " + eur(c.spesa_soldi) + " · segnate a mano: " + eur(c.spesa_manuale) }));
    if (c.proposta_mensile) {
      const pr = h("button", { class: "btn plain", style: "min-height:44px" }, "Quanto mettere da parte al mese?");
      pr.addEventListener("click", async () => { try { const r = await p.call("obiettivo_proponi_soldi", { id }); dire(r.testo); } catch (e) { dire(e.message); } });
      corpo.appendChild(pr);
    }
  }
  /* passi */
  corpo.appendChild(h("div", { class: "eyebrow", text: "Passi" }));
  (g.passi || []).forEach((s) => {
    const ck = h("button", { class: "ck", "aria-pressed": s.fatto ? "true" : "false", "aria-label": (s.fatto ? "Fatto: " : "Da fare: ") + s.titolo }, s.fatto ? "✓" : "");
    ck.addEventListener("click", () => azione("obiettivo_passo_fatto", { passo: s.id, fatto: !s.fatto }));
    const togli = h("button", { class: "btn plain", "aria-label": "Togli il passo " + s.titolo }, "×");
    togli.addEventListener("click", async () => { if (await p._conferma({ titolo: "Togliere il passo?", conferma: "Togli", pericolo: true, testo: s.titolo })) azione("obiettivo_passo_togli", { passo: s.id }); });
    corpo.appendChild(h("div", { class: "ob-passo" + (s.fatto ? " fatto" : "") }, ck, h("div", { class: "m" }, h("div", { class: "tt", text: s.titolo }), s.scadenza ? h("div", { class: "ob-sub", text: "entro " + s.scadenza }) : null), togli));
  });
  const nuovoPasso = h("input", { class: "ag-campo", type: "text", "aria-label": "Nuovo passo", placeholder: "Aggiungi un passo", autocomplete: "off", maxlength: "120" });
  const aggiungi = h("button", { class: "btn", style: "min-height:44px" }, "Aggiungi");
  aggiungi.addEventListener("click", () => { const t = nuovoPasso.value.trim(); if (t) azione("obiettivo_passo_aggiungi", { titolo: t }); });
  corpo.appendChild(h("div", { class: "ob-campo" }, nuovoPasso, aggiungi));
  /* spesa */
  if (g.budget) {
    const imp = h("input", { class: "ag-campo", type: "text", inputmode: "decimal", "aria-label": "Spesa fatta in euro", placeholder: "Spesa fatta €", autocomplete: "off" });
    const nota = h("input", { class: "ag-campo", type: "text", "aria-label": "Per cosa", placeholder: "Per cosa", autocomplete: "off", maxlength: "80" });
    const segna = h("button", { class: "btn", style: "min-height:44px" }, "Segna");
    segna.addEventListener("click", () => { if (imp.value.trim()) azione("obiettivo_spesa", { importo: imp.value, nota: nota.value }); });
    corpo.appendChild(h("div", { class: "eyebrow", text: "Spese" }));
    corpo.appendChild(h("div", { class: "ob-campo" }, imp, nota, segna));
    corpo.appendChild(h("div", { class: "ob-nota", text: NOTA_SOLDI }));
  }
  /* collegamenti */
  if ((g.collegamenti || []).length) {
    corpo.appendChild(h("div", { class: "eyebrow", text: "Collegati" }));
    g.collegamenti.forEach((l) => corpo.appendChild(h("div", { class: "ob-sub", text: l.tipo + ": " + (l.dettaglio || l.etichetta || l.rif) + (l.stato ? " (" + l.stato + ")" : "") })));
  }
  /* note e storia */
  corpo.appendChild(h("div", { class: "eyebrow", text: "Note" }));
  (g.note || []).slice(-5).forEach((n) => corpo.appendChild(h("div", { class: "ob-sub", text: n.t.slice(0, 10) + " · " + n.testo })));
  const nt = h("input", { class: "ag-campo", type: "text", "aria-label": "Nuova nota", placeholder: "Scrivi una nota", autocomplete: "off", maxlength: "400" });
  const ntb = h("button", { class: "btn", style: "min-height:44px" }, "Salva");
  ntb.addEventListener("click", () => { const t = nt.value.trim(); if (t) azione("obiettivo_nota", { testo: t }); });
  corpo.appendChild(h("div", { class: "ob-campo" }, nt, ntb));
  if ((g.storia || []).length) {
    corpo.appendChild(h("div", { class: "eyebrow", text: "Storia" }));
    g.storia.slice(-6).reverse().forEach((s) => corpo.appendChild(h("div", { class: "ob-nota", text: s.t.slice(0, 10) + " · " + s.evento })));
  }
  /* azioni */
  const rap = h("button", { class: "btn plain", style: "min-height:44px" }, "Rapporto di avanzamento");
  rap.addEventListener("click", async () => {
    try {
      const r = await p.call("obiettivo_rapporto", { id });
      if (p._foglio) p._foglio("Rapporto", (b) => {
        b.appendChild(h("pre", { style: "white-space:pre-wrap;font:inherit", text: r.markdown }));
        const lib = h("button", { class: "btn primary", style: "min-height:44px" }, "Salva in Libreria");
        lib.addEventListener("click", async () => {
          if (!(await p._conferma({ titolo: "Salvare in Libreria?", conferma: "Salva", testo: "Il rapporto resta nella cartella di Lio." }))) return;
          try { const x = await p.call("obiettivo_rapporto_libreria", { id, conferma: true }); dire(x.libreria ? "Salvato in Libreria." : (x.avviso || "Non ho potuto salvarlo.")); } catch (e) { dire(e.message); }
        });
        b.appendChild(lib);
      });
    } catch (e) { dire(e.message); }
  });
  corpo.appendChild(rap);
  const chiuso = g.stato === "chiuso";
  const ch = h("button", { class: "btn plain", style: "min-height:44px" }, chiuso ? "Riapri" : "Segna come concluso");
  ch.addEventListener("click", async () => { if (await p._conferma({ titolo: chiuso ? "Riaprire?" : "Chiudere l'obiettivo?", conferma: chiuso ? "Riapri" : "Chiudi", testo: g.titolo })) azione("obiettivo_chiudi", { riapri: chiuso, conferma: true }); });
  corpo.appendChild(ch);
  const el = h("button", { class: "btn plain", style: "min-height:44px" }, "Elimina");
  el.addEventListener("click", async () => {
    if (!(await p._conferma({ titolo: "Eliminare l'obiettivo?", conferma: "Elimina", pericolo: true, testo: "Spariscono anche passi, note e storia." }))) return;
    try { await p.call("obiettivo_elimina", { id, conferma: true }); elenco(); } catch (e) { dire(e.message); }
  });
  corpo.appendChild(el);
}
