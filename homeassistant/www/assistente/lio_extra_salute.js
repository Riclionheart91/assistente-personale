/* Benessere (salute e sonno), luoghi e timer. Impostazioni › Assistente › Benessere.
   Spento di default. I dati restano sul Raspberry: non vanno a IA esterne, altoparlanti, pagine condivise o memoria. p = pannello. */

export const AVVISO = "Questo non è un consiglio medico e Lio non fa diagnosi: per qualsiasi dubbio sulla salute parla con il tuo medico.";
export const CATEGORIE = [["sonno", "Sonno"], ["attivita", "Attività (passi, allenamenti)"], ["cuore", "Frequenza cardiaca a riposo"]];
export const DURATE = [30, 90, 180, 365];

export const CSS = `
.bn-sec{display:flex;flex-direction:column;gap:8px;margin:0 0 20px}
.bn-card{display:flex;flex-direction:column;gap:8px;padding:var(--sp-4);background:var(--card);border-radius:var(--r-card)}
.bn-t{font-size:max(15px,calc(16px * var(--ts,1)));font-weight:600;color:var(--text);overflow-wrap:anywhere}
.bn-s{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub);overflow-wrap:anywhere}
.bn-riga{display:flex;align-items:center;gap:12px;min-height:44px}.bn-riga>.m{flex:1;min-width:0}
.bn-btns{display:flex;flex-wrap:wrap;gap:8px}.bn-btns .btn{min-height:44px;flex:1 1 110px}
.bn-barre{display:flex;align-items:flex-end;gap:3px;height:56px}.bn-barre i{flex:1;background:var(--accent);border-radius:3px 3px 0 0;min-height:2px}
.bn-codice{font-family:ui-monospace,Menlo,monospace;font-size:13px;word-break:break-all;background:var(--field);border-radius:var(--r-ctl);padding:10px;user-select:all}
`;

/* testo del consiglio senza mai mostrare numeri inventati: solo ciò che arriva dal motore */
export const durataTesto = (g) => (g >= 365 ? "1 anno" : g >= 180 ? "6 mesi" : g + " giorni");
export function barre(serie, campo) {
  const v = (serie || []).map((x) => (typeof x[campo] === "number" ? x[campo] : 0));
  const m = Math.max(1, ...v);
  return v.map((x) => Math.round((x / m) * 100));
}
export function consensiTutti(st) { return CATEGORIE.some(([k]) => st && st.consensi && st.consensi[k]); }
export function istruzioniComando(url, token) {
  return ["Comandi rapidi › Automazione personale › Ogni giorno alle 07:30 (o «Quando finisce la sveglia»).",
    "Azione «Trova campioni Salute» (sonno, passi…) › «Ottieni contenuti dell'URL»: POST, JSON.",
    "URL: " + url, "Campi: token = " + (token ? "(il codice qui sopra)" : "(crea prima il codice)") + ", sonno_ore, passi, …"].join("\n");
}

export function montaBenessere(p, h, box) {
  const dire = (t) => { try { p._toast(t); } catch (e) { /* ok */ } };
  const radice = h("div", { class: "bn-sec" });
  box.appendChild(radice);
  const svuota = (n) => { while (n.firstChild) n.removeChild(n.firstChild); };
  let codiceMostrato = null;

  const disegna = async () => {
    let st = null;
    try { st = await p.call("salute_stato"); } catch (e) { st = null; }
    svuota(radice);
    radice.appendChild(h("div", { class: "eyebrow", text: "Benessere" }));
    if (!st) { radice.appendChild(h("div", { class: "bn-card" }, h("div", { class: "bn-s", text: "Non riesco a leggere lo stato." }))); return; }
    const sw = h("button", { class: "sw", role: "switch", "aria-label": "Benessere", "aria-checked": st.attivo ? "true" : "false" });
    sw.addEventListener("click", async () => {
      if (!st.attivo) {
        const si = await p._conferma({ titolo: "Accendere Benessere?", conferma: "Accendi",
          testo: "I dati di salute e sonno restano solo sul Raspberry. Non vanno a servizi esterni, altoparlanti, pagine condivise né alla memoria. Scegli tu quali categorie. " + AVVISO });
        if (!si) return;
      }
      try { await p.call("salute_imposta", { attivo: !st.attivo, conferma: true }); disegna(); } catch (e) { dire(e.message); }
    });
    radice.appendChild(h("div", { class: "bn-card" },
      h("div", { class: "bn-riga" }, h("div", { class: "m" }, h("div", { class: "bn-t", text: "Salute e sonno" }),
        h("div", { class: "bn-s", text: st.attivo ? "Acceso: ricevo solo le categorie che autorizzi." : "Spento: Lio non riceve né conserva niente." })), sw),
      h("div", { class: "bn-s", text: AVVISO })));
    if (!st.attivo) return;

    // consensi per categoria
    const cons = h("div", { class: "bn-card" }, h("div", { class: "bn-t", text: "Cosa posso ricevere" }));
    CATEGORIE.forEach(([k, nome]) => {
      const s = h("button", { class: "sw", role: "switch", "aria-label": nome, "aria-checked": st.consensi[k] ? "true" : "false" });
      s.addEventListener("click", async () => {
        if (st.consensi[k]) {
          const si = await p._conferma({ titolo: "Togliere «" + nome + "»?", conferma: "Togli", pericolo: true, testo: "Cancello subito i dati già ricevuti di questa categoria." });
          if (!si) return;
        }
        try { await p.call("salute_imposta", { consensi: { [k]: !st.consensi[k] }, conferma: true }); disegna(); } catch (e) { dire(e.message); }
      });
      cons.appendChild(h("div", { class: "bn-riga" }, h("div", { class: "m" }, h("div", { class: "bn-t", text: nome })), s));
    });
    radice.appendChild(cons);

    // andamento
    if (consensiTutti(st)) {
      let r = null;
      try { r = await p.call("salute_riepilogo"); } catch (e) { r = null; }
      if (r) {
        const c = h("div", { class: "bn-card" }, h("div", { class: "bn-t", text: "Ultimi 14 giorni" }));
        [["sonno_ore", "Sonno (ore)"], ["passi", "Passi"], ["fc_riposo", "Battito a riposo"]].forEach(([campo, nome]) => {
          const m = r[campo]; if (!m) return;
          c.appendChild(h("div", { class: "bn-s", text: nome + ": media settimana " + String(m.media7).replace(".", ",") }));
          const b = h("div", { class: "bn-barre", "aria-hidden": "true" });
          barre(r.serie, campo).forEach((x) => b.appendChild(h("i", { style: "height:" + x + "%" })));
          c.appendChild(b);
        });
        (r.suggerimenti || []).forEach((s) => c.appendChild(h("div", { class: "bn-s", text: "💡 " + s.testo })));
        if (!st.giorni) c.appendChild(h("div", { class: "bn-s", text: "Ancora nessun dato: collega il Comando rapido qui sotto." }));
        c.appendChild(h("div", { class: "bn-s", text: AVVISO }));
        radice.appendChild(c);
      }
    }

    // conservazione
    const dur = h("div", { class: "bn-btns" });
    DURATE.forEach((g) => {
      const b = h("button", { class: "chip", "aria-pressed": st.ritenzione === g ? "true" : "false" }, durataTesto(g));
      b.addEventListener("click", async () => { try { await p.call("salute_imposta", { ritenzione: g, conferma: true }); disegna(); } catch (e) { dire(e.message); } });
      dur.appendChild(b);
    });
    radice.appendChild(h("div", { class: "bn-card" }, h("div", { class: "bn-t", text: "Per quanto tempo li tengo" }), dur,
      h("div", { class: "bn-s", text: "Passato questo tempo i giorni più vecchi si cancellano da soli." })));

    // dispositivi e Comandi rapidi
    const dev = h("div", { class: "bn-card" }, h("div", { class: "bn-t", text: "Comando rapido (iPhone)" }),
      h("div", { class: "bn-s", text: "Da una web app non si legge l'app Salute: la legge un Comando rapido e lo manda qui, solo dalla tua rete privata (Tailscale)." }));
    st.dispositivi.forEach((d) => {
      const t = h("button", { class: "btn plain" }, "Scollega");
      t.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: "Scollegare «" + d.nome + "»?", conferma: "Scollega", pericolo: true, testo: "Il suo codice smette di funzionare." });
        if (si) try { await p.call("salute_dispositivo_togli", { id: d.id, conferma: true }); disegna(); } catch (e) { dire(e.message); }
      });
      dev.appendChild(h("div", { class: "bn-riga" }, h("div", { class: "m" }, h("div", { class: "bn-t", text: d.nome }),
        h("div", { class: "bn-s", text: d.ultimo ? "Ultimo invio " + d.ultimo.replace("T", " ") : "Nessun invio ancora" })), t));
    });
    if (codiceMostrato) {
      dev.appendChild(h("div", { class: "bn-s", text: "Codice (si vede solo adesso: copialo nel Comando rapido):" }));
      dev.appendChild(h("div", { class: "bn-codice", text: codiceMostrato }));
      const ok = h("button", { class: "btn plain" }, "Fatto, nascondi");
      ok.addEventListener("click", () => { codiceMostrato = null; disegna(); });
      dev.appendChild(ok);
    }
    const nuovo = h("button", { class: "btn" }, st.dispositivi.length ? "Nuovo codice (sostituisce il vecchio)" : "Crea codice per il Comando rapido");
    nuovo.addEventListener("click", async () => {
      try { const r = await p.call("salute_dispositivo_nuovo", { nome: "iPhone", conferma: true }); codiceMostrato = r.token; disegna(); } catch (e) { dire(e.message); }
    });
    dev.appendChild(nuovo);
    radice.appendChild(dev);

    // cancella tutto
    const canc = h("button", { class: "btn plain", style: "color:var(--danger,#ff453a)" }, "Cancella tutti i dati di Benessere");
    canc.addEventListener("click", async () => {
      const si = await p._conferma({ titolo: "Cancellare tutto?", conferma: "Cancella tutto", pericolo: true, testo: "Misure, consensi e codici spariscono dal Raspberry. Non si torna indietro." });
      if (si) try { await p.call("salute_cancella_tutto", { conferma: true }); codiceMostrato = null; disegna(); dire("Cancellato."); } catch (e) { dire(e.message); }
    });
    radice.appendChild(h("div", { class: "bn-card" }, canc));
  };
  disegna();
}

/* Luoghi, promemoria di luogo e timer */
export function montaLuoghi(p, h, box) {
  const dire = (t) => { try { p._toast(t); } catch (e) { /* ok */ } };
  const radice = h("div", { class: "bn-sec" });
  box.appendChild(radice);
  const svuota = (n) => { while (n.firstChild) n.removeChild(n.firstChild); };
  const disegna = async () => {
    let d = null;
    try { d = await p.call("luoghi_stato"); } catch (e) { d = null; }
    svuota(radice);
    radice.appendChild(h("div", { class: "eyebrow", text: "Luoghi e timer" }));
    if (!d) return;
    const c = h("div", { class: "bn-card" });
    c.appendChild(h("div", { class: "bn-t", text: "Promemoria di luogo" }));
    c.appendChild(h("div", { class: "bn-s", text: "Scrivi in chat «quando arrivo a casa ricordami di…». Tengo solo il promemoria: non salvo i tuoi spostamenti." }));
    (d.promemoria || []).forEach((x) => {
      const t = h("button", { class: "btn plain" }, "Togli");
      t.addEventListener("click", async () => { try { await p.call("promemoria_luogo_togli", { id: x.id }); disegna(); } catch (e) { dire(e.message); } });
      c.appendChild(h("div", { class: "bn-riga" }, h("div", { class: "m" }, h("div", { class: "bn-t", text: x.testo }),
        h("div", { class: "bn-s", text: (x.evento === "partenza" ? "Quando esci da " : "Quando arrivi a ") + x.luogo })), t));
    });
    (d.zone || []).forEach((z) => c.appendChild(h("div", { class: "bn-s", text: "📍 " + z.nome + " (" + z.zona + ")" })));
    if (!d.tracker) c.appendChild(h("div", { class: "bn-s", text: "Per attivarli serve scegliere la persona di Home Assistant da seguire (person.…)." }));
    const campo = h("input", { class: "ag-campo", placeholder: "person.il_tuo_nome", value: d.tracker || "", "aria-label": "Persona di Home Assistant" });
    const salva = h("button", { class: "btn plain" }, "Salva persona");
    salva.addEventListener("click", async () => { try { await p.call("luoghi_tracker_imposta", { entita: campo.value.trim(), conferma: true }); disegna(); } catch (e) { dire(e.message); } });
    c.appendChild(campo); c.appendChild(salva);
    radice.appendChild(c);

    const tm = h("div", { class: "bn-card" }, h("div", { class: "bn-t", text: "Timer attivi" }),
      h("div", { class: "bn-s", text: "In chat: «imposta un timer di 10 minuti». Alla fine ti arriva una notifica con «Tra 10 minuti». Per una sveglia vera di iOS vedi docs/salute.md." }));
    (d.timer || []).forEach((x) => {
      const t = h("button", { class: "btn plain" }, "Ferma");
      t.addEventListener("click", async () => { try { await p.call("timer_togli", { id: x.id }); disegna(); } catch (e) { dire(e.message); } });
      tm.appendChild(h("div", { class: "bn-riga" }, h("div", { class: "m" }, h("div", { class: "bn-t", text: x.etichetta }), h("div", { class: "bn-s", text: "Scade alle " + x.scade.slice(11, 16) })), t));
    });
    radice.appendChild(tm);
  };
  disegna();
}
