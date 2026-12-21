/* Regole della casa: le automazioni di Home Assistant viste e gestite da Lio.
   Elenco con interruttore on/off, scheda di dettaglio, «Descrivi una regola» -> anteprima -> Applica (con conferma),
   Annulla ultima modifica. Se un comando manca sul motore, quella parte lo dice con garbo e il resto funziona.
   Nessuna scrittura parte senza un tocco di conferma. Solo variabili del tema nei colori; bersagli di almeno 44px. */

export const CSS = `
.rg-sec{display:flex;flex-direction:column;gap:6px;margin:0 0 18px}
.rg-sec>.eyebrow{font-size:calc(13px * var(--ts,1));font-weight:400;letter-spacing:0;padding:0 16px;color:var(--sub);text-transform:none}
.rg-lista{border-radius:var(--r-card);background:var(--bg);overflow:hidden}
.rg-card{display:flex;flex-direction:column;gap:6px;padding:var(--sp-3) var(--sp-4);background:transparent;border-bottom:1px solid var(--sep)}
.rg-card:last-child{border-bottom:none}
.rg-riga{display:flex;align-items:center;gap:12px;min-height:44px}
.rg-voce{display:flex;align-items:center;gap:12px;flex:1;min-width:0;min-height:44px;padding:0;border:none;background:none;color:var(--text);text-align:left}
.rg-voce .m{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.rg-t{font-size:max(15px,calc(17px * var(--ts,1)));font-weight:600;color:var(--text);overflow-wrap:anywhere}
.rg-s{font-size:calc(14px * var(--ts,1));line-height:19px;color:var(--sub);overflow-wrap:anywhere}
.rg-badges{display:flex;flex-wrap:wrap;gap:6px}
.rg-btns{display:flex;flex-wrap:wrap;gap:8px}
.rg-btns .btn{min-height:44px;flex:1 1 130px}
.rg-piede{padding:0 16px;font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub)}
.rg-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;font-size:calc(15px * var(--ts,1));color:var(--sub);background:var(--bg);border-radius:var(--r-card)}
.rg-testo{width:100%;min-height:88px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:10px 12px;resize:vertical}
.rg-cod{margin:0;padding:10px 12px;border-radius:var(--r-ctl);background:var(--field);color:var(--text);font-size:calc(12px * var(--ts,1));line-height:16px;overflow:auto;max-height:240px;white-space:pre-wrap;overflow-wrap:anywhere}
.rg-det>summary{min-height:44px;display:flex;align-items:center;color:var(--accent);font-size:calc(14px * var(--ts,1))}
.rg-testa{display:flex;align-items:center;gap:8px;min-height:44px;padding:0 0 8px;margin:0 0 12px;border-bottom:1px solid var(--sep)}
.rg-testa .sp{flex:1}
.rg-testa .rg-h{font-size:20px;font-weight:700;color:var(--text);flex:1;min-width:0;overflow-wrap:anywhere}
.rg-testa .btn{min-height:44px;min-width:44px;padding:0 12px}
.rg-fondo{height:28px;flex:none}
.rg-sw{position:relative;display:inline-flex}
.rg-sw .sw{position:relative}
.rg-sw .sw::before{content:"";position:absolute;inset:-7px -5px}
.rg-avviso{padding:10px 12px;border-radius:var(--r-ctl);background:var(--field);color:var(--text);font-size:calc(14px * var(--ts,1));line-height:19px}
`;

const CAT_IDEE = [["clima", "Clima"], ["tapparelle", "Tapparelle"], ["presenza", "Presenza"], ["monitoraggio", "Monitoraggio"]];
const AVVISO_SOVRAPPOSIZIONE = "In casa ci sono già motori che governano clima e tapparelle (AppDaemon): una regola nuova può sovrapporsi e far succedere le cose due volte. Per questo la creo spenta: accendila solo dopo aver fermato quello che già fa lo stesso lavoro.";
const NON_DISP = "Questa parte non è ancora disponibile sul tuo Lio.";
const ORIGINI = { lio: "Creata da Lio", interfaccia: "Dall'interfaccia di Home Assistant", file: "Scritta in un file", sconosciuta: "Origine non nota" };
const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };
const mancante = (e) => !!e && /sconosciuto|non .*disponibile|unknown command/i.test(String(e.message || e));
const dataIt = (s) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(String(s || ""));
  return m ? m[3] + "/" + m[2] + (m[4] ? " alle " + m[4] + ":" + m[5] : "") : "";
};

export function apriRegole(p, h) {
  const call = (c, a) => p.call(c, a);
  const badge = (t, cls) => h("span", { class: "badge " + (cls || ""), text: t });
  const sezione = (titolo, piede) => {
    const corpo = h("div", { class: "rg-lista" });
    const el = h("section", { class: "rg-sec", "aria-label": titolo }, h("div", { class: "eyebrow", text: titolo }), corpo, piede ? h("div", { class: "rg-piede", text: piede }) : null);
    return { el, corpo };
  };
  const msg = (corpo, t) => { vuota(corpo); corpo.appendChild(h("div", { class: "rg-vuoto", role: "status", text: t })); };
  const interruttore = (nome, on, fn) => {
    const sw = h("button", { class: "sw", role: "switch", "aria-checked": on ? "true" : "false", "aria-label": nome });
    sw.addEventListener("click", () => fn(sw.getAttribute("aria-checked") !== "true", sw));
    return h("span", { class: "rg-sw" }, sw);
  };

  p._foglio("Regole della casa", (cp, chiudi) => {
    const rifai = () => apriRegole(p, h);
    // titolo e «Chiudi» del foglio standard sono fuori dall'area scorrevole: li sostituisce un'intestazione con ✕ (più spazio alla lista)
    const sheet = cp && cp.parentNode;
    if (sheet && sheet.childNodes) for (const c of Array.from(sheet.childNodes)) {
      if (c && c.tagName === "H2") c.style.display = "none";
      if (c && c.classList && c.classList.contains("btn-row")) c.style.display = "none";
    }
    let testaEl = null;
    const testa = (titolo, indietro) => {
      if (testaEl && testaEl.parentNode) testaEl.parentNode.removeChild(testaEl);
      const x = h("button", { class: "btn plain", "aria-label": "Chiudi" }, "✕");
      x.addEventListener("click", () => { if (chiudi) chiudi(); });
      let back = null;
      if (indietro) { back = h("button", { class: "btn plain", "aria-label": "Indietro" }, "‹ Indietro"); back.addEventListener("click", indietro); }
      testaEl = h("div", { class: "rg-testa" }, back, h("div", { class: "rg-h", text: back ? "" : titolo }), x);
      if (sheet && sheet.insertBefore) sheet.insertBefore(testaEl, cp); else cp.appendChild(testaEl);
    };
    testa("Regole della casa");

    /* 1. Descrivi una regola */
    const S1 = sezione("Descrivi una regola", "Scrivi come parleresti: Lio prepara una bozza e non cambia niente finché non confermi.");
    cp.appendChild(S1.el);
    const campo = h("textarea", { class: "rg-testo", "aria-label": "Descrivi una regola", placeholder: "Es. Ogni sera alle 19 accendi la luce del soggiorno" });
    const anteprima = h("div", { class: "rg-card" });
    const prepara = h("button", { class: "btn primary", style: "min-height:44px" }, "Prepara la regola");
    S1.corpo.appendChild(h("div", { class: "rg-card" }, campo, h("div", { class: "rg-btns" }, prepara)));
    S1.corpo.appendChild(anteprima);
    anteprima.style.display = "none";

    // `box`: dove disegnare l'anteprima; `idea`: {avviso} quando arriva da «Idee pronte» (nasce spenta, con scelta di accenderla)
    const mostraAnteprima = (d, box = anteprima, idea = null) => {
      vuota(box);
      box.style.display = "";
      const applica = h("button", { class: "btn primary" }, idea ? "Crea spenta" : d.nuova === false ? "Aggiorna la regola" : "Applica");
      const accendi = idea ? h("button", { class: "btn plain" }, "Crea e accendi") : null;
      const scarta = h("button", { class: "btn plain" }, "Scarta");
      scarta.addEventListener("click", () => { vuota(box); if (box === anteprima) box.style.display = "none"; if (idea && idea.torna) idea.torna(); });
      const crea = (bottone, attiva) => bottone.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: idea ? "Creare questa regola?" : "Applicare questa regola?", conferma: idea ? (attiva ? "Crea e accendi" : "Crea spenta") : "Applica",
          testo: (d.descrizione || "") + (attiva ? "" : " Nasce spenta.") });
        if (!si) return;
        p._azione(bottone, () => call("regole_ha_applica", { struttura: d.struttura, id: d.nuova === false ? d.id_proposto : undefined, attiva, conferma: true }),
          idea && !attiva ? "Regola creata, spenta." : "Regola salvata.", rifai);
      });
      crea(applica, idea ? false : d.attiva !== false);
      if (accendi) crea(accendi, true);
      if (!idea) box.appendChild(h("div", { class: "rg-t", text: (d.struttura && d.struttura.alias) || "Nuova regola" }));
      box.appendChild(h("div", { class: "rg-s", text: d.descrizione || "" }));
      // dalle idee: UN solo avviso sulla sovrapposizione (il nostro), senza ripetere quello del motore
      if (idea && idea.avviso) box.appendChild(h("div", { class: "rg-avviso", role: "status", text: idea.avviso }));
      for (const a of (d.avvisi || [])) { if (idea && idea.avviso && /sovrappon|due volte/i.test(String(a))) continue; box.appendChild(h("div", { class: "rg-avviso", role: "status", text: a })); }
      if (d.yaml) box.appendChild(h("details", { class: "rg-det" }, h("summary", { text: "Vedi come la scrivo in Home Assistant" }), h("pre", { class: "rg-cod", text: d.yaml })));
      box.appendChild(h("div", { class: "rg-btns" }, d.applicabile === false ? null : applica, d.applicabile === false ? null : accendi, scarta));
    };
    const proponi = (args, bottone) => p._azione(bottone, async () => {
      const r = await call("regole_ha_proponi", args);
      mostraAnteprima(r || {});
    }, null, () => { bottone.disabled = false; });
    prepara.addEventListener("click", () => {
      const t = String(campo.value || "").trim();
      if (t.length < 6) { p._toast("Scrivi la regola in una frase."); return; }
      proponi({ testo: t }, prepara);
    });

    /* 1b. Idee pronte per la tua casa (regole già preparate sulle cose che hai: clima, tapparelle, presenza, monitoraggio) */
    const SI = sezione("Idee pronte per la tua casa", "Ogni idea la vedi in anteprima e la crei solo se confermi. Nascono spente.");
    const idee = async () => {
      let r;
      try { r = await call("regole_ha_ricette", {}); } catch (e) { return; }        // motore vecchio o HA non raggiungibile: la sezione non compare
      const lista = (r && r.ricette) || [];
      if (S2.el.parentNode === cp) cp.insertBefore(SI.el, S2.el); else cp.appendChild(SI.el);     // la sezione compare solo se il motore la sa fare
      vuota(SI.corpo);
      if (!lista.length) { msg(SI.corpo, "Per ora non ho idee nuove. Se abiliti luci, clima e tapparelle in Impostazioni > Casa, ne preparo io."); return; }
      for (const [cat, nomeCat] of CAT_IDEE) {
        for (const i of lista.filter((x) => x.categoria === cat)) {
          const box = h("div", { class: "rg-card", style: "display:none;padding:0;border:none" });
          const crea = h("button", { class: "btn primary", "aria-label": "Crea la regola: " + i.titolo }, "Crea la regola");
          crea.addEventListener("click", () => p._azione(crea, async () => {
            const d = await call("regole_ha_proponi", { struttura: i.struttura });
            mostraAnteprima(d || {}, box, { avviso: cat === "clima" || cat === "tapparelle" ? AVVISO_SOVRAPPOSIZIONE : "", torna: () => { crea.style.display = ""; } });
            crea.style.display = "none";     // l'anteprima ha già i suoi pulsanti
          }, null, () => { crea.disabled = false; }));
          SI.corpo.appendChild(h("div", { class: "rg-card" }, h("div", { class: "rg-badges" }, badge(nomeCat, "tint")), h("div", { class: "rg-t", text: i.titolo }),
            h("div", { class: "rg-s", text: i.motivo || "" }),
            i.riassunto ? h("details", { class: "rg-det" }, h("summary", { text: "Dettagli" }), h("div", { class: "rg-s", text: i.riassunto })) : null, h("div", { class: "rg-btns" }, crea), box));
        }
      }
    };
    idee();

    /* 2. Elenco */
    const S2 = sezione("Le tue regole", "Le regole create da Lio le puoi cambiare da qui; le altre le leggo e le accendo o spengo, senza modificarle.");
    cp.appendChild(S2.el);
    const piede = h("div", { class: "rg-btns", style: "padding:0 16px" });
    cp.appendChild(piede);
    cp.appendChild(h("div", { class: "rg-fondo", "aria-hidden": "true" }));

    const scheda = (r) => {
      const sw = interruttore("Attiva: " + r.nome, r.stato === "on", async (nuovo, el) => {
        const si = await p._conferma({ titolo: (nuovo ? "Accendere" : "Spegnere") + " la regola?", conferma: nuovo ? "Accendi" : "Spegni", testo: r.nome });
        if (!si) return;
        p._azione(el, () => call("regole_ha_stato", { id: r.id || r.entity_id, attiva: nuovo, conferma: true }), nuovo ? "Regola accesa." : "Regola spenta.",
          () => { el.setAttribute("aria-checked", nuovo ? "true" : "false"); el.disabled = false; r.stato = nuovo ? "on" : "off"; });
      });
      const apri = h("button", { class: "rg-voce", "aria-label": "Dettagli: " + r.nome },
        h("div", { class: "m" }, h("div", { class: "rg-t", text: r.nome }),
          r.riassunto ? h("div", { class: "rg-s", text: r.riassunto }) : h("div", { class: "rg-s", text: r.nota || "" }),
          h("div", { class: "rg-badges" }, badge(ORIGINI[r.origine] || ORIGINI.sconosciuta, r.origine === "lio" ? "ok" : "tint"),
            r.ultima_esecuzione ? badge("Ultima: " + dataIt(r.ultima_esecuzione)) : null)));
      apri.addEventListener("click", () => dettaglio(r));
      return h("div", { class: "rg-card" }, h("div", { class: "rg-riga" }, apri, sw));
    };

    const carica = async () => {
      let r;
      try { r = await call("regole_ha_elenco", {}); } catch (e) { msg(S2.corpo, mancante(e) ? NON_DISP : (e && e.message) || NON_DISP); return; }
      r = r || {};
      vuota(S2.corpo);
      if (r.avviso) S2.corpo.appendChild(h("div", { class: "rg-card" }, h("div", { class: "rg-avviso", role: "status", text: r.avviso })));
      const voci = r.regole || [];
      if (!voci.length) S2.corpo.appendChild(h("div", { class: "rg-vuoto", role: "status", text: "Non ci sono ancora regole." }));
      for (const x of voci) S2.corpo.appendChild(scheda(x));
      vuota(piede);
      if (r.puo_annullare) {
        const ann = h("button", { class: "btn plain", style: "min-height:44px" }, "Annulla ultima modifica");
        ann.addEventListener("click", async () => {
          const si = await p._conferma({ titolo: "Annullare l'ultima modifica?", conferma: "Annulla modifica", testo: "Rimetto le regole come erano prima dell'ultimo cambiamento." });
          if (!si) return;
          p._azione(ann, async () => { const e = await call("regole_ha_annulla", { conferma: true }); if (e && e.testo) p._toast(e.testo); }, null, rifai);
        });
        piede.appendChild(ann);
      }
    };
    carica();

    /* 3. Scheda di dettaglio (nello stesso foglio) */
    const dettaglio = async (r) => {
      vuota(cp);
      testa(r.nome, rifai);
      const S = sezione(r.nome);
      cp.appendChild(S.el);
      const torna = h("div", { class: "rg-fondo", "aria-hidden": "true" });
      let d;
      try { d = await call("regole_ha_dettaglio", { id: r.id || r.entity_id }); } catch (e) { msg(S.corpo, mancante(e) ? NON_DISP : (e && e.message) || NON_DISP); S.corpo.appendChild(torna); return; }
      d = d || r;
      const card = h("div", { class: "rg-card" });
      card.appendChild(h("div", { class: "rg-badges" }, badge(ORIGINI[d.origine] || ORIGINI.sconosciuta, d.origine === "lio" ? "ok" : "tint"), badge(d.stato === "on" ? "Accesa" : "Spenta"),
        d.modificabile ? badge("La puoi cambiare da qui", "ok") : badge("Solo lettura")));
      if (d.ultima_esecuzione) card.appendChild(h("div", { class: "rg-s", text: "Ultima esecuzione: " + dataIt(d.ultima_esecuzione) }));
      if (d.riassunto) {
        card.appendChild(h("div", { class: "rg-t", text: "Cosa fa" }));
        for (const [k, lista] of [["Quando", d.quando], ["Solo se", d.se], ["Allora", d.allora]]) {
          if (lista && lista.length) card.appendChild(h("div", { class: "rg-s", text: k + ": " + lista.join(" · ") }));
        }
      } else card.appendChild(h("div", { class: "rg-s", text: d.nota || "Non riesco a leggerne i dettagli." }));
      if (d.delicata) card.appendChild(h("div", { class: "rg-avviso", text: "Riguarda la sicurezza: la accendi o spegni da Home Assistant." }));
      if (d.yaml) card.appendChild(h("details", { class: "rg-det" }, h("summary", { text: "Come è scritta in Home Assistant" }), h("pre", { class: "rg-cod", text: d.yaml })));
      const bt = h("div", { class: "rg-btns" });
      if (d.copia_possibile) {
        const copia = h("button", { class: "btn primary" }, "Prepara una copia gestibile");
        copia.addEventListener("click", async () => {
          try { mostraCopia(await call("regole_ha_proponi", { copia_di: d.id || d.entity_id })); }
          catch (e) { p._toast((e && e.message) || NON_DISP); }
        });
        bt.appendChild(copia);
      } else if (!d.modificabile) {
        card.appendChild(h("div", { class: "rg-s", text: "Per questa regola ti posso solo fare il riepilogo: l'originale non lo tocco mai." }));
      }
      card.appendChild(bt);
      S.corpo.appendChild(card);
      S.corpo.appendChild(torna);
    };
    const mostraCopia = (pr) => {
      vuota(cp);
      testa("Copia gestibile", rifai);
      const S = sezione("Copia gestibile");
      cp.appendChild(S.el);
      const card = h("div", { class: "rg-card" });
      S.corpo.appendChild(card);
      const d = pr || {};
      card.appendChild(h("div", { class: "rg-t", text: (d.struttura && d.struttura.alias) || "Copia" }));
      card.appendChild(h("div", { class: "rg-s", text: d.descrizione || "" }));
      for (const a of (d.avvisi || [])) card.appendChild(h("div", { class: "rg-avviso", role: "status", text: a }));
      const applica = h("button", { class: "btn primary" }, "Applica");
      const indietro = h("button", { class: "btn plain" }, "Indietro");
      indietro.addEventListener("click", rifai);
      applica.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: "Creare la copia?", conferma: "Crea la copia", testo: (d.descrizione || "") + " Nasce spenta; l'originale non cambia." });
        if (!si) return;
        p._azione(applica, () => call("regole_ha_applica", { struttura: d.struttura, attiva: false, conferma: true }), "Copia creata, spenta.", rifai);
      });
      card.appendChild(h("div", { class: "rg-btns" }, applica, indietro));
    };
  });
}
