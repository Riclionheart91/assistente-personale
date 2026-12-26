/* Centro di Lio: proposte da approvare, controlli della casa, autonomia, IA, fornitori, scorciatoie di posta.
   Ogni sezione si carica da sola: se un comando non esiste ancora sul motore, quella sezione lo dice con garbo e il resto funziona.
   Nessuna scrittura parte senza un tocco di conferma. Solo variabili del tema nei colori. */

export const CSS = `
.ct-sec{display:flex;flex-direction:column;gap:6px;margin:0 0 18px}
.ct-sec>.eyebrow{font-size:calc(13px * var(--ts,1));font-weight:400;letter-spacing:0;padding:0 16px;color:var(--sub);text-transform:none}
.ct-lista{border-radius:var(--r-card);background:var(--bg);overflow:hidden}
.ct-card{display:flex;flex-direction:column;gap:6px;padding:var(--sp-4);background:transparent;border-bottom:1px solid var(--sep)}
.ct-card:last-child{border-bottom:none}
.ct-t{font-size:max(15px,calc(17px * var(--ts,1)));font-weight:600;color:var(--text);overflow-wrap:anywhere}
.ct-s{font-size:calc(14px * var(--ts,1));line-height:19px;color:var(--sub);overflow-wrap:anywhere}
.ct-badges{display:flex;flex-wrap:wrap;gap:6px}
.ct-riga{display:flex;align-items:center;gap:12px;min-height:44px}
.ct-riga>.m{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.ct-fl{flex:1}
.ct-btns{display:flex;flex-wrap:wrap;gap:8px}
.ct-btns .btn{min-height:44px;flex:1 1 130px}
.ct-piede{padding:0 16px;font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub)}
.ct-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;font-size:calc(15px * var(--ts,1));color:var(--sub);background:var(--bg);border-radius:var(--r-card)}
.ct-num{width:92px;min-height:44px;text-align:right;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:0 12px}
.ct-testo{width:100%;min-height:44px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:0 12px}
.ct-barra{height:8px;border-radius:4px;background:var(--field);overflow:hidden}
.ct-barra>i{display:block;height:100%;border-radius:4px;background:var(--accent)}
.ct-barra.alta>i{background:var(--warn-fg)}
.ct-voce{display:flex;align-items:center;gap:12px;width:100%;min-height:44px;padding:8px 16px;border:none;border-bottom:1px solid var(--sep);background:transparent;color:var(--text);text-align:left;box-sizing:border-box}
.ct-voce:last-child{border-bottom:none}
.ct-voce .m{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.ct-voce .chev{color:var(--sub);opacity:.7}
.ct-voce:active{background:var(--field)}
.ct-ragiona{display:flex;align-items:center;gap:12px;min-height:44px;padding:0 16px;border-top:1px solid var(--sep);background:var(--card);color:var(--text);font-size:calc(15px * var(--ts,1))}
.ct-ragiona .m{flex:1;min-width:0}
.ct-ragiona .ss{display:block;font-size:calc(12px * var(--ts,1));color:var(--sub)}
.ct-nota{align-self:flex-start;max-width:85%;margin:2px 4px 6px;font-size:calc(12px * var(--ts,1));line-height:16px;color:var(--sub)}
.ct-nota button{border:none;background:none;color:var(--accent);font-weight:600;padding:8px 0;min-height:44px;font-size:inherit}
`;

const NON_DISP = "Questa parte non è ancora disponibile sul tuo Lio.";
const DOMINI = { casa: "Casa", mail: "Posta", posta: "Posta", soldi: "Soldi", wallet: "Soldi", bollette: "Bollette", pratiche: "Pratiche", calendario: "Calendario", spesa: "Spesa", clima: "Clima", frigo: "Frigo" };
const TIPI_ENT = ["fornitore", "banca", "negozio", "persona", "altro"];

const eur = (n) => { const v = Number(n); return isFinite(v) ? v.toFixed(2).replace(".", ",") + " €" : "—"; };
const dataIt = (s) => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || "")); return m ? m[3] + "/" + m[2] : String(s || ""); };
const num = (v) => { const n = parseFloat(String(v).replace(",", ".")); return isFinite(n) ? n : null; };
const fmt = (n) => String(n === undefined || n === null ? "" : n).replace(".", ",");
const etichetta = (k) => { const t = String(k || "").replace(/_/g, " ").trim(); return t ? t[0].toUpperCase() + t.slice(1) : ""; };
const dominio = (d) => DOMINI[String(d || "").toLowerCase()] || etichetta(d);
const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

/* Elenco delle proposte aperte: prima il comando nuovo, poi quello dei controlli (stesso formato). Ritorna {voci, cmd} oppure lancia. */
export async function elencoProposte(call, dom) {
  let ultimo = null;
  for (const cmd of ["proposte_elenco", "controlli_elenco"]) {
    try {
      const r = await call(cmd, dom ? { dominio: dom } : {});
      return { voci: r && Array.isArray(r.voci) ? r.voci : [], cmd: cmd === "proposte_elenco" ? "proposta" : "controlli" };
    } catch (e) { ultimo = e; }
  }
  throw ultimo || new Error(NON_DISP);
}


/* Un solo modo di approvare e di ignorare una proposta, usato da Centro e Casa. Approvare puo' chiedere "Eseguire ora?" (con i dati del comando). */
const leggibile = (args) => Object.entries(args || {}).filter(([k]) => k !== "conferma").map(([k, x]) => {
  const t = typeof x === "object" && x !== null ? JSON.stringify(x) : String(x);
  return k.replace(/_/g, " ") + ": " + (t.length > 60 ? t.slice(0, 57) + "..." : t);
});
export function approvaProposta(p, call, v, cmdA, btn, dopo) {
  let daEseguire = null;
  return p._azione(btn, async () => {
    const rr = await call(cmdA, { id: v.id, conferma: true });
    daEseguire = rr && rr.da_eseguire && rr.da_eseguire.comando ? rr.da_eseguire : null;
  }, "Approvata.", async () => {
    if (daEseguire) {
      const d = daEseguire;
      const dettagli = [v.motivo || "", "Azione: " + String(d.comando || "").replace(/_/g, " ")].concat(leggibile(d.args)).filter(Boolean);
      const si = await p._conferma({ titolo: "Eseguire ora?", conferma: "Esegui", testo: "Lio ti propone di fare questo adesso: " + (v.titolo || "") + ".", dettagli });
      if (si) { try { await call(d.comando, Object.assign({}, d.args || {}, { conferma: true })); p._toast("Fatto."); } catch (e) { p._toast(e.message || "Non riesco adesso."); } }
      else p._toast("Approvata, non eseguita.");
    }
    if (dopo) dopo();
  });
}
export async function ignoraProposta(p, call, v, cmdR, btn, dopo) {
  const si = await p._conferma({ titolo: "Ignorare la proposta?", conferma: "Ignora", testo: "Non te la ripropongo.", dettagli: [v.titolo || ""] });
  if (si) return p._azione(btn, () => call(cmdR, { id: v.id, conferma: true }), "Ignorata.", dopo);
}

/* Foglio principale. `sez` (facoltativo): "proposte" apre gia' in cima alle proposte. */
export function apriCentro(p, h, sez) {
  const call = (c, a) => p.call(c, a);
  const sezione = (titolo, piede) => {
    const corpo = h("div", { class: "ct-lista" });
    const el = h("section", { class: "ct-sec", "aria-label": titolo }, h("div", { class: "eyebrow", text: titolo }), corpo, piede ? h("div", { class: "ct-piede", text: piede }) : null);
    return { el, corpo };
  };
  const msg = (corpo, testo) => { vuota(corpo); corpo.appendChild(h("div", { class: "ct-vuoto", role: "status", text: testo })); };
  const badge = (t, cls) => h("span", { class: "badge " + (cls || ""), text: t });
  const interruttore = (nome, on, fn) => {
    const sw = h("button", { class: "sw", role: "switch", "aria-checked": on ? "true" : "false", "aria-label": nome });
    sw.addEventListener("click", () => fn(sw.getAttribute("aria-checked") !== "true", sw));
    return sw;
  };
  const mostra = (sw, on) => sw.setAttribute("aria-checked", on ? "true" : "false");

  p._foglio("Centro di Lio", (cp, chiudi) => {
    const torna = (s) => () => { apriCentro(p, h, s); };

    /* 1. Da approvare */
    const S1 = sezione("Da approvare", "Lio non fa nulla da solo su queste cose: le prendi in carico tu, oppure le ignori.");
    cp.appendChild(S1.el);
    const carica1 = async () => {
      let r;
      try { r = await elencoProposte(call); } catch (e) { msg(S1.corpo, NON_DISP); return; }
      vuota(S1.corpo);
      if (!r.voci.length) { msg(S1.corpo, "Niente da approvare adesso."); return; }
      const cmdA = r.cmd === "proposta" ? "proposta_approva" : "controlli_approva";
      const cmdR = r.cmd === "proposta" ? "proposta_rifiuta" : "controlli_rifiuta";
      // pulizia in blocco (anteprima + conferma): solo «ignora», niente viene eseguito o cancellato
      if (r.cmd === "proposta" && r.voci.length >= 5) {
        try {
          const gg = await call("proposte_gruppi", {});
          const gruppi = ((gg && gg.gruppi) || []).slice(0, 5);
          if (gruppi.length) {
            const box = h("div", { class: "ct-card" }, h("div", { class: "ct-t", text: "Pulizia veloce" }),
              h("div", { class: "ct-s", text: "Sono " + r.voci.length + ". Prima di una per una, puoi ignorarne un gruppo intero: vedi l'anteprima e confermi." }));
            for (const g of gruppi) {
              const b = h("button", { class: "btn plain", style: "min-height:44px;width:100%;text-align:left;margin-top:8px" }, "Ignora: " + g.titolo + " (" + g.n + ")");
              b.addEventListener("click", async () => {
                const dett = (g.esempi || []).slice(0, 4).concat(g.n > 4 ? ["…e altre " + (g.n - 4)] : []);
                const si = await p._conferma({ titolo: "Ignorare " + g.n + (g.n === 1 ? " proposta?" : " proposte?"), conferma: "Ignora " + g.n,
                  testo: g.titolo + ". Non le ripropongo per un po'. Non cambia nient'altro: nessun file o dato viene cancellato.", dettagli: dett });
                if (si) p._azione(b, () => call("proposte_ignora_gruppo", { id: g.id, attese: g.n, conferma: true }), "Ignorate.", carica1);
              });
              box.appendChild(b);
            }
            S1.corpo.appendChild(box);
          }
        } catch (e) { /* senza gruppi resta l'elenco */ }
      }
      const mostra = (voci) => { for (const v of voci) {
        const certo = String(v.certezza || "").toLowerCase() === "certo";
        const bg = h("div", { class: "ct-badges" },
          v.dominio ? badge(dominio(v.dominio), "tint") : null,
          v.certezza ? badge(certo ? "Certo" : "Probabile", certo ? "ok" : "warn") : null,
          v.scade ? badge("Entro " + dataIt(v.scade)) : null);
        // il pulsante dice cosa succede davvero: con un comando («Spegni la regola») o, se è solo un'informazione, «Ho capito»
        const preso = h("button", { class: "btn primary" }, v.azione_testo || (v.nota ? "Ho capito" : "Approva"));
        const ignora = h("button", { class: "btn plain" }, v.rifiuta_testo || (v.azione_testo ? "Tienila così" : "Ignora"));
        preso.addEventListener("click", () => approvaProposta(p, call, v, cmdA, preso, carica1));
        ignora.addEventListener("click", () => ignoraProposta(p, call, v, cmdR, ignora, carica1));
        S1.corpo.appendChild(h("div", { class: "ct-card" },
          h("div", { class: "ct-t", text: v.titolo || "Proposta" }), bg,
          v.motivo ? h("div", { class: "ct-s", text: v.motivo }) : null,
          v.fonte ? h("div", { class: "ct-s", text: "Fonte: " + v.fonte }) : null,
          !certo && v.certezza ? h("div", { class: "ct-s", text: "Probabile: l'ho dedotto io, controlla prima." }) : null,
          v.nota ? h("div", { class: "ct-s", text: "Suggerimento: " + v.nota }) : null,
          h("div", { class: "ct-btns" }, preso, ignora)));
      } };
      mostra(r.voci.slice(0, 3));
      if (r.voci.length > 3) {
        const piu = h("button", { class: "btn plain", style: "margin:12px 16px;min-height:44px" }, "Mostra le altre " + (r.voci.length - 3));
        piu.addEventListener("click", () => { piu.remove(); mostra(r.voci.slice(3)); });
        S1.corpo.appendChild(piu);
      }
    };
    carica1();

    /* 2. Controlli della casa */
    const S2 = sezione("Controlli della casa", "Lio li esegue ogni tanto e ti propone, senza toccare nulla.");
    cp.appendChild(S2.el);
    const carica2 = async () => {
      let r;
      try { r = await call("controlli_config", {}); } catch (e) { msg(S2.corpo, NON_DISP); return; }
      vuota(S2.corpo);
      const voci = (r && r.voci) || [];
      if (!voci.length) { msg(S2.corpo, "Nessun controllo configurato."); }
      for (const c of voci) {
        const sw = interruttore("Attiva: " + (c.nome || c.id), !!c.attivo, async (nuovo, el) => {
          const si = await p._conferma({ titolo: (nuovo ? "Attivare" : "Spegnere") + " il controllo?", conferma: nuovo ? "Attiva" : "Spegni", testo: (c.nome || c.id) + (c.descrizione ? ": " + c.descrizione : "") });
          if (si) p._azione(el, () => call("controlli_config_salva", { id: c.id, attivo: nuovo, conferma: true }), nuovo ? "Controllo attivo." : "Controllo spento.", () => { mostra(el, nuovo); el.disabled = false; c.attivo = nuovo; });
        });
        const card = h("div", { class: "ct-card" },
          h("div", { class: "ct-riga" }, h("div", { class: "m" }, h("div", { class: "ct-t", text: c.nome || c.id }), c.area ? h("div", { class: "ct-s", text: etichetta(c.area) }) : null), sw),
          c.descrizione ? h("div", { class: "ct-s", text: c.descrizione }) : null);
        for (const [k, s] of Object.entries(c.soglie || {})) {
          const un = s.unita ? " " + s.unita : "";
          const campo = h("input", { class: "ct-num", type: "text", inputmode: "decimal", "aria-label": etichetta(k) + (un ? " in" + un : ""), value: fmt(s.valore) });
          campo.value = fmt(s.valore);
          const intervallo = (s.minimo !== undefined && s.minimo !== null && s.massimo !== undefined && s.massimo !== null) ? "da " + fmt(s.minimo) + " a " + fmt(s.massimo) + un : "";
          campo.addEventListener("change", async () => {
            const n = num(campo.value);
            const fuori = n === null || (s.minimo !== undefined && s.minimo !== null && n < s.minimo) || (s.massimo !== undefined && s.massimo !== null && n > s.massimo);
            if (fuori) { p._toast(intervallo ? "Scegli un valore " + intervallo + "." : "Scrivi un numero."); campo.value = fmt(s.valore); return; }
            if (n === s.valore) return;
            const si = await p._conferma({ titolo: "Cambiare la soglia?", conferma: "Salva", testo: etichetta(k) + ": da " + fmt(s.valore) + un + " a " + fmt(n) + un + "." });
            if (!si) { campo.value = fmt(s.valore); return; }
            p._azione(campo, () => call("controlli_config_salva", { id: c.id, soglie: { [k]: n }, conferma: true }), "Soglia salvata.", () => { s.valore = n; campo.disabled = false; });
          });
          card.appendChild(h("div", { class: "ct-riga" }, h("div", { class: "m" }, h("div", { class: "ct-s", text: etichetta(k) + (un ? " (" + s.unita + ")" : "") }), intervallo ? h("div", { class: "ct-s", text: etichetta(intervallo) }) : null), campo));
        }
        S2.corpo.appendChild(card);
      }
      const ora = h("button", { class: "btn plain", style: "margin:12px 16px;min-height:44px" }, "Controlla ora");
      ora.addEventListener("click", () => p._azione(ora, async () => {
        const rr = await call("controlli_esegui", {});
        const n = ((rr && rr.nuove) || []).length;
        p._toast(n ? (n === 1 ? "Una cosa nuova da guardare." : n + " cose nuove da guardare.") : "Tutto a posto, niente di nuovo.");
      }, null, () => { ora.disabled = false; carica1(); }));
      S2.corpo.appendChild(ora);
    };
    carica2();

    /* 3. Autonomia */
    const S3 = sezione("Autonomia");
    cp.appendChild(S3.el);
    const carica3 = async () => {
      let r;
      try { r = await call("autonomia_stato", {}); } catch (e) { msg(S3.corpo, NON_DISP); return; }
      r = r || {};
      vuota(S3.corpo);
      const prudente = String(r.modalita || "prudente").toLowerCase() === "prudente";
      S3.corpo.appendChild(h("div", { class: "ct-card" },
        h("div", { class: "ct-riga" }, h("div", { class: "ct-t ct-fl", text: "Modalità" }), badge(etichetta(r.modalita || "prudente"), "tint")),
        h("div", { class: "ct-s", text: prudente ? "Prudente: Lio propone e tu approvi. Denaro, invio di mail, cancellazioni e serrature chiedono sempre conferma." : "Lio può fare da solo le cose a basso rischio e ti avvisa. Denaro, invio di mail, cancellazioni e serrature chiedono sempre conferma." }),
        r.max_auto_giorno !== undefined ? h("div", { class: "ct-s", text: "Oggi ho agito da sola " + (r.azioni_oggi || 0) + " volte su " + r.max_auto_giorno + " possibili." }) : null));
      for (const t of (r.tipi || [])) {
        const card = h("div", { class: "ct-card" },
          h("div", { class: "ct-riga" }, h("div", { class: "m" }, h("div", { class: "ct-t", text: etichetta(t.tipo) }), h("div", { class: "ct-s", text: dominio(t.dominio) })),
            badge(Number(t.livello) >= 3 ? "Da sola e ti avviso" : "Propone e aspetta", Number(t.livello) >= 3 ? "ok" : "")));
        if (t.sempre_conferma) card.appendChild(h("div", { class: "ct-s", text: "Chiede sempre conferma." }));
        else {
          if (t.approvazioni_di_fila) card.appendChild(h("div", { class: "ct-s", text: "Approvata " + t.approvazioni_di_fila + (t.approvazioni_di_fila === 1 ? " volta" : " volte") + " di fila." }));
          if (t.puo_salire) {
            const b = h("button", { class: "btn plain" }, "Posso farlo da solo e avvisarti?");
            b.addEventListener("click", async () => {
              const si = await p._conferma({ titolo: "Fare da sola?", conferma: "Sì, da sola", testo: "Lio farà «" + etichetta(t.tipo) + "» (" + dominio(t.dominio) + ") senza chiederti ogni volta e ti avviserà dopo." });
              if (si) p._azione(b, () => call("autonomia_imposta", { dominio: t.dominio, tipo: t.tipo, livello: 3, conferma: true }), "Ok, lo faccio da sola e ti avviso.", carica3);
            });
            card.appendChild(h("div", { class: "ct-btns" }, b));
          }
        }
        S3.corpo.appendChild(card);
      }
    };
    carica3();

    /* 4. Intelligenza artificiale */
    const S4 = sezione("Intelligenza artificiale", "Il tetto limita quante volte Lio usa l'IA: finito il tetto, smette fino al giorno o al mese dopo.");
    cp.appendChild(S4.el);
    const carica4 = async () => {
      let r;
      try { r = await call("ia_stato", {}); } catch (e) { msg(S4.corpo, NON_DISP); return; }
      r = r || {};
      vuota(S4.corpo);
      const barra = (nome, usate, tetto) => {
        const pc = tetto > 0 ? Math.min(100, Math.round((usate / tetto) * 100)) : 0;
        const b = h("div", { class: "ct-barra" + (pc >= 80 ? " alta" : ""), role: "progressbar", "aria-label": nome, "aria-valuemin": "0", "aria-valuemax": String(tetto || 0), "aria-valuenow": String(usate || 0) }, h("i", { style: "width:" + pc + "%" }));
        return h("div", { class: "ct-card" }, h("div", { class: "ct-riga" }, h("div", { class: "ct-t ct-fl", text: nome }), h("div", { class: "ct-s", text: (usate || 0) + " di " + (tetto || 0) })), b);
      };
      S4.corpo.appendChild(h("div", { class: "ct-card" }, h("div", { class: "ct-riga" }, h("div", { class: "ct-t ct-fl", text: "IA" }), badge(r.attiva ? "Attiva" : "Spenta", r.attiva ? "ok" : "warn")),
        !r.attiva ? h("div", { class: "ct-s", text: "È spenta in Impostazioni › Privacy e IA: Lio ragiona senza." }) : null));
      S4.corpo.appendChild(barra("Chiamate di oggi", r.chiamate_oggi, r.tetto_giorno));
      S4.corpo.appendChild(barra("Chiamate del mese", r.chiamate_mese, r.tetto_mese));
      if (r.resta_mese !== undefined && r.resta_mese !== null) S4.corpo.appendChild(h("div", { class: "ct-card" }, h("div", { class: "ct-s", text: "Ne restano " + r.resta_mese + " questo mese." })));
      const tm = h("input", { class: "ct-num", type: "text", inputmode: "numeric", "aria-label": "Tetto al mese", value: String(r.tetto_mese || 0) });
      const tg = h("input", { class: "ct-num", type: "text", inputmode: "numeric", "aria-label": "Tetto al giorno", value: String(r.tetto_giorno || 0) });
      tm.value = String(r.tetto_mese || 0); tg.value = String(r.tetto_giorno || 0);
      const salva = h("button", { class: "btn primary" }, "Salva i tetti");
      salva.addEventListener("click", async () => {
        const m = num(tm.value), g = num(tg.value);
        if (m === null || g === null || m < 0 || g < 0 || m !== Math.round(m) || g !== Math.round(g)) { p._toast("Scrivi numeri interi, zero o più."); return; }
        if (m < g) { p._toast("Il tetto al mese non può essere sotto quello al giorno."); return; }
        const si = await p._conferma({ titolo: "Cambiare i tetti?", conferma: "Salva", testo: "Al giorno " + g + ", al mese " + m + " chiamate." });
        if (si) p._azione(salva, () => call("ia_imposta", { tetto_mese: m, tetto_giorno: g, conferma: true }), "Tetti salvati.", carica4);
      });
      S4.corpo.appendChild(h("div", { class: "ct-card" },
        h("div", { class: "ct-riga" }, h("div", { class: "ct-s ct-fl", text: "Tetto al giorno" }), tg),
        h("div", { class: "ct-riga" }, h("div", { class: "ct-s ct-fl", text: "Tetto al mese" }), tm),
        h("div", { class: "ct-btns" }, salva)));
    };
    carica4();

    /* 5. Fornitori */
    const S5 = sezione("Fornitori", "Qui dico a Lio chi è chi: così collego mail, bollette e movimenti dello stesso fornitore.");
    cp.appendChild(S5.el);
    const no = (() => { try { return new Set(JSON.parse(globalThis.localStorage.getItem("lio_centro_no") || "[]")); } catch (e) { return new Set(); } })();
    const salvaNo = () => { try { globalThis.localStorage.setItem("lio_centro_no", JSON.stringify([...no])); } catch (e) { /* solo in memoria */ } };
    const carica5 = async () => {
      let r;
      try { r = await call("anagrafica_elenco", {}); } catch (e) { msg(S5.corpo, NON_DISP); return; }
      r = r || {};
      vuota(S5.corpo);
      const ent = r.entita || [];
      const nomeDi = (x) => { if (x && typeof x === "object") return x.nome || x.id; const e = ent.find((y) => y.id === x); return e ? e.nome : String(x); };
      const idDi = (x) => (x && typeof x === "object" ? x.id : x);
      const sug = (r.suggerimenti || []).filter((s) => !no.has(idDi(s.a) + "|" + idDi(s.b)));
      for (const s of sug) {
        const si_ = h("button", { class: "btn primary" }, "Sono lo stesso");
        const no_ = h("button", { class: "btn plain" }, "No");
        si_.addEventListener("click", async () => {
          const ok = await p._conferma({ titolo: "Sono lo stesso?", conferma: "Unisci", testo: "Per Lio «" + nomeDi(s.a) + "» e «" + nomeDi(s.b) + "» diventano un solo fornitore.", dettagli: [s.motivo || ""].filter(Boolean) });
          if (ok) p._azione(si_, () => call("anagrafica_conferma_suggerimento", { a: idDi(s.a), b: idDi(s.b), conferma: true }), "Uniti.", carica5);
        });
        no_.addEventListener("click", () => { no.add(idDi(s.a) + "|" + idDi(s.b)); salvaNo(); carica5(); });
        S5.corpo.appendChild(h("div", { class: "ct-card" },
          h("div", { class: "ct-t", text: nomeDi(s.a) + " e " + nomeDi(s.b) + "?" }),
          h("div", { class: "ct-badges" }, badge(s.certo ? "Certo" : "Probabile", s.certo ? "ok" : "warn")),
          s.motivo ? h("div", { class: "ct-s", text: s.motivo }) : null,
          h("div", { class: "ct-btns" }, si_, no_)));
      }
      for (const e of ent) {
        const riga = h("button", { class: "ct-voce", "aria-label": "Apri " + e.nome }, h("span", { class: "m" }, h("span", { class: "ct-t", text: e.nome }),
          h("span", { class: "ct-s", text: [etichetta(e.tipo), (e.alias || []).length ? (e.alias.length + (e.alias.length === 1 ? " nome collegato" : " nomi collegati")) : null].filter(Boolean).join(" · ") })),
          h("span", { class: "chev", "aria-hidden": "true", text: "›" }));
        riga.addEventListener("click", () => dettaglio(e));
        S5.corpo.appendChild(riga);
      }
      if (!ent.length && !sug.length) S5.corpo.appendChild(h("div", { class: "ct-vuoto", role: "status", text: "Nessun fornitore ancora." }));
      const nc = r.non_collegati || {};
      if (nc.mail || nc.wallet) S5.corpo.appendChild(h("div", { class: "ct-card" }, h("div", { class: "ct-s", text: "Da collegare: " + (nc.mail || 0) + " mittenti di posta e " + (nc.wallet || 0) + " nomi in Wallet." })));
      const nuovo = h("button", { class: "btn plain", style: "margin:12px 16px;min-height:44px" }, "Nuovo fornitore");
      nuovo.addEventListener("click", () => nuovoForn());
      S5.corpo.appendChild(nuovo);
    };
    const nuovoForn = () => p._foglio("Nuovo fornitore", (c2) => {
      const nome = h("input", { class: "ct-testo", type: "text", maxlength: "60", placeholder: "Nome (es. Dolomiti Energia)", "aria-label": "Nome" });
      const tipo = h("select", { class: "ct-testo", "aria-label": "Tipo" }, TIPI_ENT.map((t) => h("option", { value: t }, etichetta(t))));
      const alias = h("input", { class: "ct-testo", type: "text", placeholder: "Altri nomi, separati da virgola", "aria-label": "Altri nomi" });
      const salva = h("button", { class: "btn primary" }, "Crea");
      const indietro = h("button", { class: "btn plain", onclick: torna("fornitori") }, "Indietro");
      salva.addEventListener("click", async () => {
        if (!nome.value.trim()) { p._toast("Scrivi il nome."); return; }
        const al = alias.value.split(",").map((x) => x.trim()).filter(Boolean);
        const si = await p._conferma({ titolo: "Creare il fornitore?", conferma: "Crea", testo: "Aggiungo «" + nome.value.trim() + "» all'anagrafica." });
        if (si) p._azione(salva, () => call("anagrafica_crea", { nome: nome.value.trim(), tipo: tipo.value, alias: al, conferma: true }), "Fornitore creato.", torna("fornitori"));
      });
      c2.appendChild(h("div", { class: "ct-card" }, nome, tipo, alias, h("div", { class: "ct-btns" }, salva, indietro)));
    });
    const dettaglio = (e) => p._foglio(e.nome, (c2) => {
      const al = e.alias || [];
      const lista = h("div", { class: "ct-lista" });
      if (!al.length) lista.appendChild(h("div", { class: "ct-vuoto", text: "Nessun altro nome collegato." }));
      for (const a of al) {
        const sc = h("button", { class: "btn plain", style: "flex:none;min-width:96px" }, "Scollega");
        sc.addEventListener("click", async () => {
          const si = await p._conferma({ titolo: "Scollegare il nome?", conferma: "Scollega", pericolo: true, testo: "«" + a + "» non sarà più collegato a " + e.nome + "." });
          if (si) p._azione(sc, () => call("anagrafica_scollega", { id: e.id, alias: a, conferma: true }), "Scollegato.", torna("fornitori"));
        });
        lista.appendChild(h("div", { class: "ct-card" }, h("div", { class: "ct-riga" }, h("div", { class: "m" }, h("div", { class: "ct-t", text: a })), sc)));
      }
      const corr = h("div", { class: "ct-lista" });
      const vedi = h("button", { class: "btn plain" }, "Bollette e movimenti collegati");
      vedi.addEventListener("click", async () => {
        vedi.disabled = true;
        let r;
        try { r = await call("anagrafica_correla", { id: e.id }); } catch (er) { vedi.disabled = false; msg(corr, NON_DISP); return; }
        vedi.disabled = false;
        vuota(corr);
        const l = Array.isArray(r) ? r : (r && r.voci) || [];
        if (!l.length) { msg(corr, "Non trovo ancora bollette collegate a movimenti."); return; }
        for (const x of l) {
          const m = x.mail || {}, mv = x.movimento || {};
          const certo = String(x.certezza || "").toLowerCase() === "certo";
          corr.appendChild(h("div", { class: "ct-card" },
            h("div", { class: "ct-t", text: m.titolo || "Bolletta" }),
            h("div", { class: "ct-s", text: "Mail del " + dataIt(m.data) + (m.importo !== undefined && m.importo !== null ? " · " + eur(m.importo) : "") }),
            h("div", { class: "ct-s", text: "Movimento del " + dataIt(mv.data) + (mv.importo !== undefined && mv.importo !== null ? " · " + eur(mv.importo) : "") + (mv.note ? " · " + mv.note : "") }),
            h("div", { class: "ct-badges" }, x.certezza ? badge(certo ? "Certo" : "Probabile", certo ? "ok" : "warn") : null, x.giorni !== undefined && x.giorni !== null ? badge(x.giorni + (x.giorni === 1 ? " giorno" : " giorni") + " di distanza") : null)));
        }
      });
      c2.appendChild(h("div", { class: "ct-sec" }, h("div", { class: "eyebrow", text: "Altri nomi" }), lista));
      c2.appendChild(h("div", { class: "ct-sec" }, h("div", { class: "ct-btns" }, vedi), corr));
      c2.appendChild(h("button", { class: "btn plain", onclick: torna("fornitori") }, "Torna al Centro"));
    });
    carica5();

    /* 6. Posta */
    const S6 = sezione("Posta");
    cp.appendChild(S6.el);
    const voce = (t, s, fn) => { const b = h("button", { class: "ct-voce" }, h("span", { class: "m" }, h("span", { class: "ct-t", text: t }), h("span", { class: "ct-s", text: s })), h("span", { class: "chev", "aria-hidden": "true", text: "›" })); b.addEventListener("click", fn); return b; };
    S6.corpo.appendChild(voce("Mittenti che non ti interessano", "Quelli che finiscono tra le mail da scartare", () => p._apriMittentiScartati()));
    S6.corpo.appendChild(voce("Accantonamenti", "La parte dello stipendio messa da parte", () => p._apriAccantonamenti()));

    if (sez) { const t = { proposte: S1, controlli: S2, autonomia: S3, ia: S4, fornitori: S5, posta: S6 }[sez]; if (t && t.el.scrollIntoView) setTimeout(() => t.el.scrollIntoView(), 0); }
  });
}

/* Interruttore "Ragiona su piu' aree" per la chat. Ritorna l'elemento da mettere sopra il campo di scrittura. */
export function interruttoreRagiona(p, h) {
  const sw = h("button", { class: "sw", role: "switch", "aria-checked": p._ragiona ? "true" : "false", "aria-label": "Ragiona su più aree" });
  sw.addEventListener("click", () => { p._ragiona = !p._ragiona; sw.setAttribute("aria-checked", p._ragiona ? "true" : "false"); });
  return h("div", { class: "ct-ragiona" }, h("div", { class: "m" }, "Ragiona su più aree", h("span", { class: "ss", text: "Guarda posta, soldi e casa insieme" })), sw);
}

/* Domanda a Lio che ragiona su piu' aree. Ritorna {testo, nota, proposte, errore}. Non lancia mai. */
export async function chiediRagionando(call, testo, chat) {
  const storia = (chat || []).filter((m) => !m.errore).slice(-8, -1).map((m) => ({ ruolo: m.da === "io" ? "utente" : "assistente", testo: m.testo }));
  try {
    const r = await call("lio_chiedi", storia.length ? { testo, storia } : { testo });
    const nomi = [];
    for (const t of (r && r.traccia) || []) { const s = t && t.strumento; if (s && !nomi.includes(s)) nomi.push(s); }
    return { testo: (r && r.risposta) || "Non ho una risposta per questo.", nota: nomi.length ? "Ho guardato: " + nomi.map((s) => String(s).replace(/_/g, " ")).join(", ") : "", proposte: (r && Array.isArray(r.proposte)) ? r.proposte : [] };
  } catch (e) {
    const m = e && e.message ? String(e.message) : "";
    const strano = !m || /unknown|not found|404|sconosciut|non esiste|nessun comando|invalid|undefined/i.test(m);
    return { testo: strano ? NON_DISP : m, nota: "", proposte: [], errore: true };
  }
}
