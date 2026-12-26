/* Idee (pagina Idee): pochi suggerimenti ricavati da dati locali. Un tocco li avvia (chat o Assistente), «Non mi interessa» li toglie per 30 giorni.
   Niente parte da solo e niente esce da qui: la ricerca web, se l'idea la prevede, parte solo dopo il tocco e passa dal Controllo di uscita. */

export const CSS = `
.id-box{display:flex;flex-direction:column;gap:10px;margin:0 0 20px}
.id-scheda{display:flex;gap:12px;padding:var(--sp-4);border-radius:var(--r-card);background:var(--card)}
.id-em{flex:none;width:36px;height:36px;display:flex;align-items:center;justify-content:center;font-size:22px;border-radius:var(--r-pill);background:var(--tint-bg)}
.id-c{flex:1;min-width:0;display:flex;flex-direction:column;gap:6px}
.id-t{font-size:max(15px,calc(16px * var(--ts,1)));line-height:21px;font-weight:600;color:var(--text);overflow-wrap:anywhere}
.id-m{font-size:calc(14px * var(--ts,1));line-height:20px;color:var(--sub);overflow-wrap:anywhere}
.id-az{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.id-az .btn{min-height:44px}
.id-no{min-height:44px;padding:0 12px;border:none;background:none;color:var(--sub);font:inherit;font-size:calc(14px * var(--ts,1));cursor:pointer}
@media (prefers-reduced-motion:reduce){.id-scheda{transition:none}}
`;

export const ETICHETTE = { chat: "Chiedi a Lio", ricerca: "Avvia la ricerca", analisi: "Avvia l'analisi", compito: "Preparalo", acquisto: "Confronta i prezzi", apri: "Apri" };
const MODI_ASSISTENTE = { ricerca: "ricerca_avvia", analisi: "analisi_avvia", compito: "compito_avvia", acquisto: "acquisto_avvia" };

/* Cosa fa il tocco: pura, cosi' si prova senza browser. Mai `conferma` qui: lo chiede il comando se serve. */
export function azioneIdea(idea) {
  const i = idea || {};
  const a = i.args && typeof i.args === "object" ? i.args : {};
  if (i.modo === "chat") return { tipo: "chat", precompila: String(a.precompila || "") };
  if (MODI_ASSISTENTE[i.modo]) return { tipo: "assistente", comando: MODI_ASSISTENTE[i.modo], args: a };
  if (i.modo === "apri") return { tipo: "apri", vista: String(a.vista || "chat") };
  return null;
}
export const ariaIdea = (i) => ((i && i.titolo) || "Idea") + ". " + ((i && i.motivo) || "");

export function monta(p, h, box) {
  const disegna = (idee) => {
    while (box.firstChild) box.removeChild(box.firstChild);
    if (!idee || !idee.length) { vuoto(); return; }
    box.appendChild(h("div", { class: "eyebrow", text: "Idee" }));
    for (const i of idee) {
      const az = azioneIdea(i);
      const scheda = h("div", { class: "id-scheda", role: "group", "aria-label": ariaIdea(i) },
        h("div", { class: "id-em", text: i.emoji || "💡", "aria-hidden": "true" }),
        h("div", { class: "id-c" },
          h("div", { class: "id-t", text: i.titolo }), h("div", { class: "id-m", text: i.motivo }),
          h("div", { class: "id-az" },
            az ? h("button", { class: "btn primaria", onclick: () => usa(i, az) }, ETICHETTE[i.modo] || "Apri") : null,
            i.perche ? h("button", { class: "id-no", "aria-label": "Perché me lo dici: " + i.titolo, onclick: (e) => mostraPerche(e, i) }, "Perché me lo dici?") : null,
            h("button", { class: "id-no", "aria-label": "Non mi interessa: " + i.titolo, onclick: () => p.call("idee_scarta", { id: i.id, tipo: i.tipo }).then((r) => disegna(r && r.idee), () => {}) }, "Non mi interessa"))));
      box.appendChild(scheda);
    }
  };
  /* Nessuna idea del giorno: si mostrano i suggerimenti di Lio (quelli che stavano in "Oggi", con le stesse azioni);
     se non c'e' proprio nulla, uno stato vuoto che dice cosa puo' proporre. */
  const vuoto = () => {
    const sug = h("div", { class: "dec" });
    box.appendChild(sug);
    const stato = () => {
      box.appendChild(h("div", { class: "id-scheda id-vuoto", role: "group", "aria-label": "Nessuna idea per ora" },
        h("div", { class: "id-em", text: "💡", "aria-hidden": "true" }),
        h("div", { class: "id-c" },
          h("div", { class: "id-t", text: "Per ora nessuna idea" }),
          h("div", { class: "id-m", text: "Lio ne propone quando trova qualcosa di utile: una scadenza vicina, una bolletta da controllare, una spesa da verificare, qualcosa che manca in casa." }),
          h("div", { class: "id-az" }, h("button", { class: "btn primaria", onclick: () => p._apriChiedi({ precompila: "Che idee hai per me oggi?" }) }, "Chiedi a Lio")))));
    };
    if (typeof p._lioSchede !== "function") { stato(); return; }
    Promise.resolve(p._lioSchede(sug, "oggi", true)).then((n) => { if (!n) { sug.remove(); stato(); } }, stato);
  };
  /* la fonte dell'idea: compare sotto la scheda, un secondo tocco la richiude (solo con «Memoria che cresce») */
  const mostraPerche = (e, i) => {
    const corpo = e.currentTarget.parentNode.parentNode;
    const gia = corpo.querySelector(".id-fonte");
    if (gia) { corpo.removeChild(gia); return; }
    corpo.appendChild(h("div", { class: "id-fonte id-m", role: "note" }, i.perche.map((t) => h("div", { text: t }))));
  };
  const usa = (i, az) => {
    p.call("idee_usa", { tipo: i.tipo }).catch(() => {});
    if (az.tipo === "chat") p._apriChiedi({ precompila: az.precompila });
    else if (az.tipo === "apri") p._go(az.vista);
    else p.call(az.comando, az.args).then(() => p._apriAssistente(), (e) => p._toast((e && e.message) || "Non riesco ad avviarlo."));
  };
  p.call("idee_elenco", {}).then((r) => disegna(r && r.idee), () => {});
}
