/* Chat a thread di Lio: elenco delle chat (principale + laterali) e dei lavori dell'Assistente in corso, con lo stato in diretta.
   apriElenco(p, h, opz): foglio con le chat e i lavori. opz = { tid, cambia(tid), apriLavori(), intervallo }.
   Le chat laterali condividono con la principale il contesto (cosa si e' detto, a quali pratiche ci si riferisce);
   i lavori dell'Assistente girano in parallelo e si possono riprendere in mano o annullare in qualsiasi momento. */

export const STATO_LAVORO = { in_corso: "In corso", serve_te: "Serve te", finito: "Finito", errore: "Non riuscito", in_pausa: "In pausa", annullato: "Annullato" };
export const ETICHETTA_TIPO = { ricerca: "Ricerca", analisi: "Analisi", compito: "Compito" };

/* Dai messaggi del server a quelli del pannello. */
export function messaggiDaServer(lista) {
  return (lista || []).map((m) => ({ da: m.ruolo === "utente" ? "io" : "ai", testo: m.testo, ...(m.lavoro ? { lavoro: m.lavoro } : {}) }));
}

export function riassuntoLavori(lavori) {
  const l = lavori || [];
  return { inCorso: l.filter((x) => x.stato === "in_corso").length, serveTe: l.filter((x) => x.stato === "serve_te").length };
}

export function apriElenco(p, h, opz) {
  const o = opz || {};
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  let vivo = true, timer = null;
  p._foglio("Le tue chat", (corpo) => {
    const chat = h("div", { class: "ag-lista" });
    const lav = h("div", { class: "ag-lista" });
    corpo.appendChild(chat);
    const nuova = h("button", { class: "btn primary" }, "Nuova chat");
    nuova.addEventListener("click", async () => {
      try { const t = await p.call("thread_crea", {}); if (o.cambia) await o.cambia(t.id); } catch (e) { dire(e.message); }
    });
    corpo.appendChild(h("div", { class: "ag-btns", style: "margin:8px 0" }, nuova));
    corpo.appendChild(h("div", { class: "eyebrow", text: "Lavori dell'Assistente" }));
    corpo.appendChild(lav);

    const disegna = (d) => {
      while (chat.firstChild) chat.removeChild(chat.firstChild);
      while (lav.firstChild) lav.removeChild(lav.firstChild);
      (d.chat || []).forEach((t) => {
        const riga = h("div", { class: "ag-card" });
        const vai = h("button", { class: "ag-voce", "aria-label": "Apri la chat " + t.titolo, "aria-current": t.id === o.tid ? "true" : "false" },
          h("div", { class: "m" }, h("div", { class: "ag-t", text: t.titolo + (t.id === o.tid ? " · aperta" : "") })));
        vai.addEventListener("click", () => { if (o.cambia) o.cambia(t.id); });
        riga.appendChild(vai);
        if (!t.principale) {
          const bt = h("div", { class: "ag-btns" });
          const ri = h("button", { class: "btn plain" }, "Rinomina");
          ri.addEventListener("click", async () => {
            const nome = (typeof prompt === "function" ? prompt("Nome della chat", t.titolo) : "") || "";
            if (!nome.trim()) return;
            try { await p.call("thread_rinomina", { id: t.id, titolo: nome.trim() }); aggiorna(); } catch (e) { dire(e.message); }
          });
          const el = h("button", { class: "btn plain" }, "Elimina");
          el.addEventListener("click", async () => {
            const si = await p._conferma({ titolo: "Eliminare la chat?", conferma: "Elimina", pericolo: true, testo: "Sparisce con i suoi messaggi. La chat principale e il resto non cambiano." });
            if (!si) { if (o.riapri) o.riapri(); return; }
            try { await p.call("thread_elimina", { id: t.id, conferma: true }); if (t.id === o.tid && o.cambia) await o.cambia("main"); else if (o.riapri) o.riapri(); } catch (e) { dire(e.message); }
          });
          bt.appendChild(ri); bt.appendChild(el); riga.appendChild(bt);
        }
        chat.appendChild(riga);
      });
      const lavori = d.lavori || [];
      if (!lavori.length) lav.appendChild(h("div", { class: "ag-vuoto", text: "Nessun lavoro: quando chiedo a Lio una ricerca o un compito lungo, compare qui." }));
      lavori.forEach((j) => {
        const b = h("button", { class: "ag-voce", "aria-label": "Apri il lavoro " + j.titolo },
          h("div", { class: "m" }, h("div", { class: "ag-t", text: (ETICHETTA_TIPO[j.tipo] || "Lavoro") + ": " + j.titolo }),
            h("div", { class: "ag-s", text: (STATO_LAVORO[j.stato] || "") + (j.stato === "in_corso" ? " · " + (j.passo ? j.passo + " · " : "") + j.progresso + "%" : "") })));
        b.addEventListener("click", () => { if (o.apriLavori) o.apriLavori(); });
        lav.appendChild(b);
      });
    };
    const aggiorna = async () => {
      if (!vivo) return;
      try { disegna(await p.call("thread_elenco")); } catch (e) { /* riprovo al prossimo giro */ }
      if (vivo) timer = setTimeout(aggiorna, o.intervallo || 4000);
    };
    aggiorna();
  });
  return { ferma: () => { vivo = false; if (timer) clearTimeout(timer); } };
}
