/* Automazioni della casa: i motori di Home Assistant (clima, tapparelle, sveglia, sicurezza, notifiche…) visti e regolati da Lio.
   Elenco dei motori con interruttore, scheda con intestazione (‹ Indietro, nome, interruttore, ✕) e i parametri (controlli adatti al tipo),
   «Chiedi a Lio» compatto -> anteprima prima→dopo -> Applica.
   Cose normali: UN tocco (si applica da sola, con «Annulla» nel toast). Frigate, telecamere e allarmi: conferma e poi seconda conferma.
   Se un comando manca sul motore, quella parte lo dice con garbo. Solo variabili del tema nei colori; bersagli di almeno 44px. */

export const CSS = `
.au-sec{display:flex;flex-direction:column;gap:6px;margin:0 0 18px}
.au-sec>.eyebrow{font-size:calc(13px * var(--ts,1));font-weight:400;letter-spacing:0;padding:0 16px;color:var(--sub);text-transform:none}
.au-lista{border-radius:var(--r-card);background:var(--bg);overflow:hidden}
.au-card{display:flex;flex-direction:column;gap:8px;padding:var(--sp-3) var(--sp-4);background:transparent;border-bottom:1px solid var(--sep)}
.au-card:last-child{border-bottom:none}
.au-riga{display:flex;align-items:center;gap:12px;min-height:44px}
.au-voce{display:flex;align-items:center;gap:12px;flex:1;min-width:0;min-height:44px;padding:0;border:none;background:none;color:var(--text);text-align:left}
.au-voce .m{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.au-ico{flex:none;width:32px;text-align:center;font-size:calc(22px * var(--ts,1))}
.au-t{font-size:max(15px,calc(17px * var(--ts,1)));font-weight:600;color:var(--text);overflow-wrap:anywhere}
.au-s{font-size:calc(14px * var(--ts,1));line-height:19px;color:var(--sub);overflow-wrap:anywhere}
.au-badges{display:flex;flex-wrap:wrap;gap:6px}
.au-btns{display:flex;flex-wrap:wrap;gap:8px}
.au-btns .btn{min-height:44px;flex:1 1 130px}
.au-piede{padding:0 16px;font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub)}
.au-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;font-size:calc(15px * var(--ts,1));color:var(--sub);background:var(--bg);border-radius:var(--r-card)}
.au-testo{width:100%;min-height:64px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:10px 12px;resize:vertical}
.au-campo{box-sizing:border-box;min-height:44px;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:0 12px}
.au-par{display:flex;flex-direction:column;gap:6px}
.au-ctl{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.au-ctl .btn{min-height:44px;min-width:44px}
.au-val{min-width:64px;text-align:center;font-size:max(16px,calc(17px * var(--ts,1)));font-weight:600;color:var(--text)}
.au-range{flex:1 1 140px;min-height:44px;accent-color:var(--accent)}
.au-avviso{padding:10px 12px;border-radius:var(--r-ctl);background:var(--field);color:var(--text);font-size:calc(14px * var(--ts,1));line-height:19px}
.au-diff{display:flex;flex-wrap:wrap;gap:6px;align-items:baseline;font-size:calc(15px * var(--ts,1));color:var(--text)}
.au-diff .p{color:var(--sub)}
.au-testa{display:flex;flex-direction:column;gap:4px;padding:0 0 8px;border-bottom:1px solid var(--sep);margin:0 0 12px}
.au-testa-r{display:flex;align-items:center;gap:8px;min-height:44px}
.au-testa-r .sp{flex:1}
.au-testa .btn{min-height:44px;min-width:44px;padding:0 12px}
.au-nome{display:flex;align-items:center;gap:10px;min-height:44px}
.au-nome .m{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.au-nome .au-h{font-size:max(20px,calc(22px * var(--ts,1)));font-weight:700;color:var(--text);overflow-wrap:anywhere}
.au-chiedi{display:flex;align-items:center;gap:8px;width:100%;min-height:44px;box-sizing:border-box;padding:0 14px;border:none;border-radius:var(--r-ctl);background:var(--field);color:var(--sub);font-size:max(15px,calc(16px * var(--ts,1)));text-align:left}
.au-fondo{height:28px;flex:none}
.au-sw{position:relative;display:inline-flex}
.au-sw .sw{position:relative}
.au-sw .sw::before{content:"";position:absolute;inset:-7px -5px}
.au-sub-nc{color:var(--sub)}
`;

const NON_DISP = "Questa parte non è ancora disponibile sul tuo Lio.";
const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };
const mancante = (e) => !!e && /sconosciuto|non .*disponibile|unknown command/i.test(String(e.message || e));
const acceso = (v) => v === true || /^(on|true|1|acceso|attivo)$/i.test(String(v));
const dataIt = (s) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(String(s || ""));
  return m ? m[3] + "/" + m[2] + (m[4] ? " alle " + m[4] + ":" + m[5] : "") : "";
};
const num = (v, d) => { const n = Number(v); return Number.isFinite(n) ? n : d; };
const fmt = (v, unita) => { if (v === null || v === undefined || v === "") return "—"; const t = typeof v === "number" ? String(v).replace(".", ",") : String(v); return unita ? t + " " + unita : t; };
const opzioniDi = (o) => (o || []).map((x) => (x && typeof x === "object") ? { v: x.valore !== undefined ? x.valore : x.value, n: x.nome || x.label || String(x.valore) } : { v: x, n: String(x) });
const mostra = (par, v) => {
  if (par.tipo === "interruttore") return acceso(v) ? "acceso" : "spento";
  if (par.tipo === "scelta") { const o = opzioniDi(par.opzioni).find((x) => String(x.v) === String(v)); return o ? o.n : fmt(v); }
  return fmt(v, par.tipo === "numero" ? par.unita : "");
};
export const CFG = { debounce: 600 };   // attesa dopo l'ultimo tocco su cursore/± prima di applicare (i test la mettono a 0)
const statoTesto = (m) => m.stato === "on" ? "Acceso" : m.stato === "off" ? "Spento" : "Non collegato";
const statoSpiega = "Non vedo l'interruttore generale in Home Assistant, ma i parametri si regolano lo stesso.";
const GRUPPI_ORDINE = ["Clima", "Tapparelle", "Sveglia", "Casa e sicurezza", "Notifiche"];

export function apriAutomazioni(p, h) {
  const call = (c, a) => p.call(c, a);
  const badge = (t, cls) => h("span", { class: "badge " + (cls || ""), text: t });
  const sezione = (titolo, piede) => {
    const corpo = h("div", { class: "au-lista" });
    const el = h("section", { class: "au-sec", "aria-label": titolo || "Sezione" }, titolo ? h("div", { class: "eyebrow", text: titolo }) : null, corpo, piede ? h("div", { class: "au-piede", text: piede }) : null);
    return { el, corpo };
  };
  const msg = (corpo, t) => { vuota(corpo); corpo.appendChild(h("div", { class: "au-vuoto", role: "status", text: t })); };
  const interruttore = (nome, on, fn) => {
    const sw = h("button", { class: "sw", role: "switch", "aria-checked": on ? "true" : "false", "aria-label": nome });
    sw.addEventListener("click", () => fn(sw.getAttribute("aria-checked") !== "true", sw));
    return h("span", { class: "au-sw" }, sw);
  };
  const swDi = (w) => (w.firstChild && w.firstChild.getAttribute) ? w.firstChild : w;
  // toast con «Annulla» (se il pannello lo ha) che rimette com'era l'ultima modifica
  const toastAnnulla = (testo, dopo) => {
    const fn = async () => { try { const e = await call("automazioni_annulla", { conferma: true }); p._toast((e && e.testo) || "Rimessa com'era."); } catch (er) { p._toast("Non riesco ad annullare adesso."); } if (dopo) dopo(); };
    if (p._toastConAnnulla) p._toastConAnnulla(testo, fn); else p._toast(testo);
  };
  // doppia conferma per le cose delicate; ritorna {ok, delicata}
  const confermaModifiche = async (titolo, righe, delicato) => {
    const si = await p._conferma({ titolo, conferma: "Applica", testo: righe.join("\n") });
    if (!si) return { ok: false };
    if (!delicato) return { ok: true, delicata: false };
    const si2 = await p._conferma({ titolo: "Frigate/telecamere/allarmi: confermi?", pericolo: true, conferma: "Sì, confermo",
      testo: "Stai cambiando una cosa legata alla sicurezza della casa. Puoi annullare subito dopo, ma controlla bene." });
    return { ok: !!si2, delicata: true };
  };

  p._foglio("Automazioni", (cp, chiudi) => {
    const sheet = cp && cp.parentNode;
    // il foglio standard ha titolo e «Chiudi» fuori dall'area scorrevole: qui li sostituisce un'intestazione con ✕ (più spazio ai parametri)
    if (sheet && sheet.childNodes) for (const c of Array.from(sheet.childNodes)) {
      if (c && c.tagName === "H2") c.style.display = "none";
      if (c && c.classList && c.classList.contains("btn-row")) c.style.display = "none";
    }
    let testaEl = null;
    const metti = (el) => {
      if (testaEl && testaEl.parentNode) testaEl.parentNode.removeChild(testaEl);
      testaEl = el;
      if (sheet && sheet.insertBefore) sheet.insertBefore(el, cp); else cp.appendChild(el);
    };
    const bChiudi = () => { const b = h("button", { class: "btn plain", "aria-label": "Chiudi" }, "✕"); b.addEventListener("click", () => { if (chiudi) chiudi(); }); return b; };
    const testaElenco = () => metti(h("div", { class: "au-testa" }, h("div", { class: "au-testa-r" }, h("div", { class: "au-h", style: "font-size:20px;font-weight:700;color:var(--text)", text: "Automazioni" }), h("span", { class: "sp" }), bChiudi())));
    let ultimoAnnulla = false;
    const piede = h("div", { class: "au-btns", style: "padding:0 16px" });
    let vista = null;      // funzione che ridisegna la vista corrente
    const aggiornaAnnulla = (puo) => {
      vuota(piede);
      if (!puo) return;
      const ann = h("button", { class: "btn plain", style: "min-height:44px" }, "Annulla ultima modifica");
      ann.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: "Annullare l'ultima modifica?", conferma: "Annulla modifica", testo: "Rimetto il valore com'era prima." });
        if (!si) return;
        p._azione(ann, async () => { const e = await call("automazioni_annulla", { conferma: true }); if (e && e.testo) p._toast(e.testo); }, null, () => { if (vista) vista(); });
      });
      piede.appendChild(ann);
    };
    const fondo = () => h("div", { class: "au-fondo", "aria-hidden": "true" });

    /* Interruttore generale di un motore: un tocco (con Annulla nel toast); doppia conferma solo per i delicati */
    const commutaMotore = async (m, nuovo, el, dopo) => {
      const args = { entity: m.interruttore.entity, valore: nuovo, conferma: true };
      if (m.delicato) {
        const c = await confermaModifiche((nuovo ? "Accendere " : "Spegnere ") + m.nome + "?", [m.nome + ": " + (nuovo ? "spento → acceso" : "acceso → spento")], true);
        if (!c.ok) return;
        args.conferma_delicata = true;
      }
      el.disabled = true;
      try { await call("automazioni_param_imposta", args); } catch (e) { el.disabled = false; p._toast((e && e.message) || "Non riuscito."); return; }
      el.disabled = false; el.setAttribute("aria-checked", nuovo ? "true" : "false"); m.stato = nuovo ? "on" : "off";
      toastAnnulla(nuovo ? m.nome + " acceso." : m.nome + " spento.", () => { if (vista) vista(); });
      aggiornaAnnulla(true);
      if (dopo) dopo();
    };

    /* Chiedi a Lio: una riga che si apre al tocco; poi campo + anteprima prima→dopo */
    const chiediLio = (contenitore, motoreId) => {
      const apri = h("button", { class: "au-chiedi", "aria-label": "Chiedi a Lio", "aria-expanded": "false" }, "✨ Chiedi a Lio…");
      const S = sezione("", "Scrivi cosa vuoi cambiare: Lio mostra prima e dopo, e non tocca niente finché non confermi.");
      S.el.style.display = "none";
      contenitore.appendChild(h("div", { class: "au-sec" }, apri));
      contenitore.appendChild(S.el);
      const campo = h("textarea", { class: "au-testo", "aria-label": "Cosa vuoi cambiare", placeholder: "Es. clima a 24 d'estate quando non ci sono" });
      const anteprima = h("div", { class: "au-card" });
      anteprima.style.display = "none";
      const chiedi = h("button", { class: "btn primary", style: "min-height:44px" }, "Chiedi");
      const richiudi = h("button", { class: "btn plain", style: "min-height:44px" }, "Chiudi");
      S.corpo.appendChild(h("div", { class: "au-card" }, campo, h("div", { class: "au-btns" }, chiedi, richiudi)));
      S.corpo.appendChild(anteprima);
      apri.addEventListener("click", () => { S.el.style.display = ""; apri.style.display = "none"; apri.setAttribute("aria-expanded", "true"); if (campo.focus) campo.focus(); });
      richiudi.addEventListener("click", () => { S.el.style.display = "none"; apri.style.display = ""; apri.setAttribute("aria-expanded", "false"); vuota(anteprima); anteprima.style.display = "none"; });
      const mostraAnteprima = (d) => {
        vuota(anteprima);
        anteprima.style.display = "";
        const mod = (d && d.modifiche) || [];
        if (d && d.spiegazione) anteprima.appendChild(h("div", { class: "au-s", text: d.spiegazione }));
        if (!mod.length) { anteprima.appendChild(h("div", { class: "au-avviso", role: "status", text: "Non ho trovato niente da cambiare: prova a dirlo in altro modo." })); return; }
        for (const m of mod) {
          anteprima.appendChild(h("div", { class: "au-diff" }, h("span", { class: "au-t", text: m.nome || m.entity }),
            h("span", { class: "p", text: fmt(m.prima) + " → " }), h("b", { text: fmt(m.dopo) }), m.delicato ? badge("Sicurezza", "tint") : null));
        }
        const applica = h("button", { class: "btn primary" }, "Applica");
        const scarta = h("button", { class: "btn plain" }, "Scarta");
        scarta.addEventListener("click", () => { vuota(anteprima); anteprima.style.display = "none"; });
        applica.addEventListener("click", async () => {
          const delicato = mod.some((m) => m.delicato);
          const c = await confermaModifiche("Applicare queste modifiche?", mod.map((m) => (m.nome || m.entity) + ": " + fmt(m.prima) + " → " + fmt(m.dopo)), delicato);
          if (!c.ok) return;
          const args = { modifiche: mod, conferma: true };
          if (c.delicata) args.conferma_delicata = true;
          p._azione(applica, () => call("automazioni_applica", args), "Modifiche applicate.", () => { aggiornaAnnulla(true); if (vista) vista(); });
        });
        anteprima.appendChild(h("div", { class: "au-btns" }, applica, scarta));
      };
      chiedi.addEventListener("click", () => {
        const t = String(campo.value || "").trim();
        if (t.length < 4) { p._toast("Scrivi cosa vuoi cambiare."); return; }
        p._azione(chiedi, async () => {
          const a = { testo: t };
          if (motoreId) a.motore = motoreId;
          mostraAnteprima(await call("automazioni_proponi", a));
        }, null, () => { chiedi.disabled = false; });
      });
    };

    /* Scheda di un motore: intestazione ‹ Indietro / nome / interruttore / ✕, poi i parametri */
    const scheda = async (m) => {
      vista = () => scheda(m);
      vuota(cp);
      const torna = h("button", { class: "btn plain", "aria-label": "Indietro" }, "‹ Indietro");
      torna.addEventListener("click", () => elenco());
      const haSw = !!(m.interruttore && m.interruttore.entity) && (m.stato === "on" || m.stato === "off");
      const sw = haSw ? interruttore("Attivo: " + m.nome, m.stato === "on", (nuovo, el) => commutaMotore(m, nuovo, el)) : null;
      metti(h("div", { class: "au-testa" },
        h("div", { class: "au-testa-r" }, torna, h("span", { class: "sp" }), bChiudi()),
        h("div", { class: "au-nome" }, h("span", { class: "au-ico", "aria-hidden": "true", text: m.icona || "⚙️" }),
          h("div", { class: "m" }, h("div", { class: "au-h", text: m.nome }), h("div", { class: "au-s", text: statoTesto(m) + (m.ultima ? " · ultima " + dataIt(m.ultima) : "") })), sw),
        haSw ? null : h("div", { class: "au-s", text: statoSpiega })));
      chiediLio(cp, m.id);
      const S = sezione("", m.descrizione || "");
      cp.appendChild(S.el);
      let d;
      try { d = await call("automazioni_motore", { id: m.id }); } catch (e) { msg(S.corpo, mancante(e) ? NON_DISP : (e && e.message) || NON_DISP); cp.appendChild(fondo()); return; }
      d = d || {};
      vuota(S.corpo);
      const pars = d.parametri || [];
      if (!pars.length) S.corpo.appendChild(h("div", { class: "au-vuoto", role: "status", text: "Questo motore non ha parametri da regolare." }));
      const perGruppo = {};
      for (const x of pars) (perGruppo[x.gruppo || "Parametri"] = perGruppo[x.gruppo || "Parametri"] || []).push(x);
      for (const g of Object.keys(perGruppo)) {
        const SG = sezione(g);
        cp.appendChild(SG.el);
        for (const x of perGruppo[g]) SG.corpo.appendChild(parametro(x, m));
      }
      if (S.corpo.children.length === 0) S.el.style.display = "none";
      const regole = d.regole || [];
      if (regole.length) {
        const SR = sezione("Regole di questo motore");
        cp.appendChild(SR.el);
        for (const r of regole) SR.corpo.appendChild(h("div", { class: "au-card" },
          h("div", { class: "au-riga" }, h("div", { class: "au-voce" }, h("div", { class: "m" }, h("div", { class: "au-t", text: r.nome }),
            r.riassunto ? h("div", { class: "au-s", text: r.riassunto }) : null)), badge(r.stato === "on" ? "Accesa" : "Spenta"))));
      }
      cp.appendChild(piede);
      cp.appendChild(fondo());
    };

    /* Un parametro: controllo adatto al tipo. Normale = si applica da solo (un tocco, Annulla nel toast).
       Delicato (Frigate, telecamere, allarmi) = «Applica» + conferma + seconda conferma. */
    const parametro = (x, m) => {
      const delicato = !!x.delicato || !!m.delicato;
      let bozza = x.valore;
      const val = h("span", { class: "au-val", "aria-live": "polite", text: mostra(x, bozza) });
      const applica = h("button", { class: "btn primary" }, "Applica");
      applica.style.display = "none";
      let tm = null, sincronizza = () => {};
      const dopoValore = () => x.tipo === "interruttore" ? acceso(bozza) : (x.tipo === "numero" ? num(bozza, bozza) : bozza);
      const esegui = async () => {
        if (String(bozza) === String(x.valore)) return;
        const prima = x.valore;
        ctl.setAttribute("aria-busy", "true");
        try {
          const r = await call("automazioni_param_imposta", { entity: x.entity, valore: dopoValore(), conferma: true });
          x.valore = bozza; aggiornaAnnulla(true);
          toastAnnulla((r && r.testo) || (x.nome + ": " + mostra(x, prima) + " → " + mostra(x, bozza)), () => { if (vista) vista(); });
        } catch (e) { bozza = x.valore; p._toast((e && e.message) || "Non riuscito."); }
        ctl.setAttribute("aria-busy", "false");
        sincronizza();
      };
      const cambiata = (subito) => {
        val.textContent = mostra(x, bozza);
        if (delicato) { applica.style.display = String(bozza) === String(x.valore) ? "none" : ""; return; }
        if (tm) clearTimeout(tm);
        if (subito) esegui(); else tm = setTimeout(esegui, CFG.debounce);
      };
      const ctl = h("div", { class: "au-ctl" });
      if (x.tipo === "numero") {
        const mn = num(x.min, 0), mx = num(x.max, 100), st = num(x.step, 1) || 1;
        let range = null;
        const passo = (dir) => { const n = Math.min(mx, Math.max(mn, Math.round((num(bozza, mn) + dir * st) / st) * st)); bozza = Math.round(n * 1000) / 1000; if (range) range.value = String(bozza); cambiata(false); };
        const meno = h("button", { class: "btn plain", "aria-label": "Diminuisci " + x.nome }, "−");
        const piu = h("button", { class: "btn plain", "aria-label": "Aumenta " + x.nome }, "+");
        meno.addEventListener("click", () => passo(-1)); piu.addEventListener("click", () => passo(1));
        if (Number.isFinite(mn) && Number.isFinite(mx) && mx > mn && (mx - mn) / st <= 200) {
          range = h("input", { class: "au-range", type: "range", min: String(mn), max: String(mx), step: String(st), value: String(num(bozza, mn)), "aria-label": x.nome });
          range.addEventListener("input", () => { bozza = num(range.value, bozza); cambiata(false); });
        }
        sincronizza = () => { val.textContent = mostra(x, bozza); if (range) range.value = String(num(bozza, mn)); };
        ctl.appendChild(meno); ctl.appendChild(val); ctl.appendChild(piu); if (range) ctl.appendChild(range);
      } else if (x.tipo === "interruttore") {
        ctl.appendChild(val);
        const w = interruttore(x.nome, acceso(bozza), (nuovo, el) => { bozza = nuovo; el.setAttribute("aria-checked", nuovo ? "true" : "false"); cambiata(true); });
        sincronizza = () => { val.textContent = mostra(x, bozza); swDi(w).setAttribute("aria-checked", acceso(bozza) ? "true" : "false"); };
        ctl.appendChild(w);
      } else if (x.tipo === "scelta") {
        const sel = h("select", { class: "au-campo", "aria-label": x.nome });
        for (const o of opzioniDi(x.opzioni)) sel.appendChild(h("option", { value: String(o.v), selected: String(o.v) === String(bozza) ? "" : null }, o.n));
        sel.value = String(bozza === undefined || bozza === null ? "" : bozza);
        sel.addEventListener("change", () => { bozza = sel.value; cambiata(true); });
        sincronizza = () => { sel.value = String(bozza === undefined || bozza === null ? "" : bozza); };
        ctl.appendChild(sel);
      } else {
        const inp = h("input", { class: "au-campo", type: x.tipo === "orario" ? "time" : "text", value: String(bozza === undefined || bozza === null ? "" : bozza), "aria-label": x.nome, maxlength: x.tipo === "orario" ? null : "120" });
        inp.addEventListener("input", () => { bozza = inp.value; if (delicato) cambiata(false); });
        inp.addEventListener("change", () => { bozza = inp.value; cambiata(true); });   // si applica a campo confermato, non a ogni lettera
        sincronizza = () => { inp.value = String(bozza === undefined || bozza === null ? "" : bozza); };
        ctl.appendChild(inp);
      }
      applica.addEventListener("click", async () => {
        const c = await confermaModifiche("Cambiare «" + x.nome + "»?", [x.nome + ": " + mostra(x, x.valore) + " → " + mostra(x, bozza)], true);
        if (!c.ok) return;
        const args = { entity: x.entity, valore: dopoValore(), conferma: true };
        if (c.delicata) args.conferma_delicata = true;
        p._azione(applica, async () => { const r = await call("automazioni_param_imposta", args); if (r && r.testo) p._toast(r.testo); }, null, () => { x.valore = bozza; cambiata(false); aggiornaAnnulla(true); });
      });
      return h("div", { class: "au-card" }, h("div", { class: "au-par" },
        h("div", { class: "au-t", text: x.nome }), x.descrizione ? h("div", { class: "au-s", text: x.descrizione }) : null,
        h("div", { class: "au-badges" }, x.delicato ? badge("Sicurezza", "tint") : null),
        ctl, delicato ? h("div", { class: "au-btns" }, applica) : null));
    };

    /* Elenco dei motori */
    const elenco = async () => {
      vista = elenco;
      vuota(cp);
      testaElenco();
      const S = sezione("");
      let r;
      try { r = await call("automazioni_motori", {}); } catch (e) {
        msg(S.corpo, mancante(e) ? NON_DISP : (e && e.message) || NON_DISP); cp.appendChild(S.el); return;
      }
      r = r || {};
      const motori = r.motori || [];
      if (!motori.length) { msg(S.corpo, "Non trovo ancora automazioni da mostrare."); cp.appendChild(S.el); return; }
      if (r.scrittura_pronta === false) cp.appendChild(h("div", { class: "au-avviso", role: "status", text: "Posso leggerle ma non cambiarle: manca il collegamento a Home Assistant." }));
      chiediLio(cp, null);
      const gruppi = {};
      for (const m of motori) (gruppi[m.gruppo || "Altro"] = gruppi[m.gruppo || "Altro"] || []).push(m);
      const nomi = Object.keys(gruppi).sort((a, b) => { const i = GRUPPI_ORDINE.indexOf(a), j = GRUPPI_ORDINE.indexOf(b); return (i < 0 ? 99 : i) - (j < 0 ? 99 : j); });
      for (const g of nomi) {
        const SG = sezione(g);
        cp.appendChild(SG.el);
        for (const m of gruppi[g]) {
          const apri = h("button", { class: "au-voce", "aria-label": "Apri: " + m.nome },
            h("span", { class: "au-ico", "aria-hidden": "true", text: m.icona || "⚙️" }),
            h("div", { class: "m" }, h("div", { class: "au-t", text: m.nome }),
              h("div", { class: "au-s" + (m.stato === "on" || m.stato === "off" ? "" : " au-sub-nc"), text: statoTesto(m) + (m.n_parametri ? " · " + m.n_parametri + " parametri" : "") + (m.ultima ? " · ultima " + dataIt(m.ultima) : "") }),
              m.delicato ? h("div", { class: "au-badges" }, badge("Sicurezza", "tint")) : null));
          apri.addEventListener("click", () => scheda(m));
          const riga = h("div", { class: "au-riga" }, apri);
          if (m.interruttore && m.interruttore.entity && (m.stato === "on" || m.stato === "off")) {
            riga.appendChild(interruttore("Attivo: " + m.nome, m.stato === "on", (nuovo, el) => commutaMotore(m, nuovo, el)));
          }
          SG.corpo.appendChild(h("div", { class: "au-card" }, riga));
        }
      }
      cp.appendChild(piede);
      cp.appendChild(fondo());
      aggiornaAnnulla(!!r.puo_annullare);
    };
    elenco();
  });
}
