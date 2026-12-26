/* «Iniziativa e routine»: interruttore (spento di default), quante notifiche al giorno, routine con pausa/elimina e
   cose rimaste per il riepilogo. Se questo modulo manca, il resto di Lio funziona lo stesso. */

export const CSS = `
.pr-sec{display:flex;flex-direction:column;gap:10px}
.pr-nota{font-size:calc(12px * var(--ts,1));line-height:16px;color:var(--sub)}
.pr-voce{display:flex;flex-direction:column;gap:6px;padding:10px 0;border-top:1px solid var(--sep)}
.pr-t{font-weight:650;overflow-wrap:anywhere}
.pr-s{font-size:calc(13px * var(--ts,1));color:var(--sub);overflow-wrap:anywhere}
`;

export const NOTA = "Una routine legge, ricorda o propone: non invia, non scrive e non paga da sola. Di notte non suona (vale il silenzio delle notifiche).";
export const ESEMPIO = "ogni lunedì alle 8 fammi il punto";

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

export function tettoTesto(d) {
  return "Al massimo " + d.tetto + " notifiche al giorno (oggi " + (d.oggi || 0) + "). Il resto va nel riepilogo.";
}

export function voceTesto(r) {
  return r.quando + (r.stato === "pausa" ? " · in pausa" : "");
}

export function monta(p, h, box) {
  const dire = (m) => { if (p._toast) p._toast(m); };
  const corpo = h("div", { class: "pr-sec" });
  box.appendChild(corpo);
  const bottone = (testo, fn, cls) => {
    const b = h("button", { class: cls || "btn plain" }, testo);
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { await fn(); } catch (e) { dire((e && e.message) || "Non riesco."); }
      b.disabled = false;
    });
    return b;
  };

  async function imposta(args) { await p.call("iniziativa_imposta", { ...args, conferma: true }); await disegna(); }

  async function disegna() {
    let d;
    try { d = await p.call("iniziativa_stato"); } catch (e) {
      vuota(corpo);
      corpo.appendChild(h("div", { class: "pr-s", text: "Non disponibile adesso." }));
      return;
    }
    vuota(corpo);
    corpo.appendChild(h("div", { class: "pr-s", text: d.attiva ? "Accesa." : "Spenta." }));
    corpo.appendChild(h("div", { class: "ag-btns" }, bottone(d.attiva ? "Spegni" : "Accendi", () => imposta({ attiva: !d.attiva }), d.attiva ? "btn plain" : "btn")));
    corpo.appendChild(h("div", { class: "pr-nota", text: NOTA }));
    if (!d.attiva) return;

    corpo.appendChild(h("div", { class: "pr-s", text: tettoTesto(d) }));
    corpo.appendChild(h("div", { class: "ag-btns" },
      bottone("Meno spesso", () => imposta({ frequenza: "meno" })), bottone("Più spesso", () => imposta({ frequenza: "piu" }))));

    const campo = h("input", { class: "ag-campo search", type: "text", "aria-label": "Nuova routine", placeholder: ESEMPIO, autocomplete: "off" });
    corpo.appendChild(campo);
    corpo.appendChild(h("div", { class: "ag-btns" }, bottone("Aggiungi routine", async () => {
      const frase = String(campo.value || "").trim();
      if (!frase) { dire("Scrivi cosa devo ripetere e quando."); return; }
      const a = await p.call("routine_crea", { frase, anteprima: true });
      if (!(await p._conferma({ titolo: "Creare la routine?", conferma: "Crea", testo: a.frase }))) return;
      await p.call("routine_crea", { frase, conferma: true });
      await disegna();
    }, "btn")));

    if (!(d.routine || []).length) corpo.appendChild(h("div", { class: "pr-s", text: "Nessuna routine." }));
    for (const r of d.routine || []) {
      const pausa = r.stato === "pausa";
      corpo.appendChild(h("div", { class: "pr-voce" },
        h("div", { class: "pr-t", text: r.azione }),
        h("div", { class: "pr-s", text: voceTesto(r) }),
        h("div", { class: "pr-s", text: r.effetto || "" }),
        h("div", { class: "ag-btns" },
          bottone(pausa ? "Riprendi" : "Pausa", async () => { await p.call(pausa ? "routine_riprendi" : "routine_pausa", { id: r.id }); await disegna(); }),
          bottone("Elimina", async () => {
            if (!(await p._conferma({ titolo: "Eliminare la routine?", conferma: "Elimina", pericolo: true, testo: r.azione }))) return;
            await p.call("routine_elimina", { id: r.id, conferma: true });
            await disegna();
          }))));
    }

    if ((d.riepilogo || []).length) {
      corpo.appendChild(h("div", { class: "pr-t", text: "Per il riepilogo" }));
      for (const v of d.riepilogo) corpo.appendChild(h("div", { class: "pr-s", text: v.titolo + (v.testo ? ": " + v.testo : "") }));
    }
  }

  return disegna();
}
