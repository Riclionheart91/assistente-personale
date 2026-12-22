/* Controllore di sicurezza di Lio: un secondo modello rilegge ogni azione con effetti prima che parta.
   Qui: l'interruttore Acceso/Spento (predefinito: acceso), il registro «Controlli recenti» (azione, verdetto, motivo, dati gia' mascherati)
   e la finestra di conferma quando il controllore chiede «sei sicuro?». Nessun segreto passa da qui: il server maschera tutto prima. */

export const CSS = `
.ct-sec{display:flex;flex-direction:column;gap:10px}
.ct-card{border-radius:var(--r-card);background:var(--card);padding:var(--sp-4);display:flex;flex-direction:column;gap:6px}
.ct-riga{display:flex;align-items:center;gap:10px}.ct-riga .m{flex:1;min-width:0}
.ct-t{font-weight:650}.ct-s{font-size:calc(13px * var(--ts,1));color:var(--sub)}
.ct-v{display:inline-block;border-radius:var(--r-pill,999px);padding:2px 10px;font-size:calc(12px * var(--ts,1));font-weight:700;background:var(--chip);color:var(--chip-fg)}
.ct-v.chiedi{background:var(--warn-bg);color:var(--warn-fg)}.ct-v.blocca{background:var(--danger-bg,var(--warn-bg));color:var(--danger-fg)}
.ct-v.consenti{background:var(--ok-bg,var(--chip));color:var(--ok-fg,var(--chip-fg))}
.ct-dati{font-size:calc(12px * var(--ts,1));color:var(--sub);overflow-wrap:anywhere}
`;

export const NOTA = "È un modello, non è infallibile: non sostituisce i permessi né le tue conferme. Può solo rendere Lio più prudente, mai meno.";
export const VERDETTI = { consenti: "Consentita", chiedi: "Chiede conferma", blocca: "Fermata" };
export const RISCHI = { basso: "rischio basso", medio: "rischio medio", alto: "rischio alto" };

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

export function etichettaVerdetto(v) { return VERDETTI[v] || "Da controllare"; }
export function etichettaRischio(r) { return RISCHI[r] || RISCHI.medio; }

/* nome leggibile di un comando: «bozza_invia» -> «bozza invia» */
export function nomeAzione(c) { return String(c || "").replace(/_/g, " ").slice(0, 40); }

/* riga del registro come testo breve (il server ha gia' mascherato i dati) */
export function descriviVoce(v) {
  const x = v || {};
  return { titolo: nomeAzione(x.comando), verdetto: VERDETTI[x.verdetto] ? x.verdetto : "chiedi", etichetta: etichettaVerdetto(x.verdetto),
    sotto: [String(x.quando || "").replace("T", " ").slice(0, 16), etichettaRischio(x.rischio), String(x.motivo || "")].filter(Boolean).join(" · "),
    dati: String(x.dati || "").slice(0, 160) };
}

/* risposta del server a un comando fermato dal controllore: {verdetto, motivo, serveConferma} oppure null */
export function datiControllo(errore) {
  const d = errore && errore.dati;
  if (!d || typeof d !== "object" || !["chiedi", "blocca"].includes(d.controllore)) return null;
  return { verdetto: d.controllore, motivo: String(d.motivo || ""), rischio: d.rischio || "medio", serveConferma: d.controllore === "chiedi" && d.serve_conferma === true };
}

/* Il pannello chiama i comandi con p.call: se il controllore chiede conferma si apre una finestra e, solo se dici di si', si riprova
   con la tua conferma. «Fermata» non si aggira. La conferma la da' sempre la persona, mai Lio. */
export function installa(p, W) {
  if (!p || typeof p.call !== "function" || p._ctlInstallato) return;
  p._ctlInstallato = true;
  const orig = p.call.bind(p);
  p.call = async (cmd, args, attesaMs) => {
    try { return await orig(cmd, args, attesaMs); } catch (e) {
      const c = datiControllo(e);
      if (!c || !c.serveConferma || !p._conferma) throw e;
      const si = await p._conferma({ titolo: "Controllo di sicurezza", conferma: "Procedi", testo: (c.motivo || "Meglio una conferma in più.") + " Vuoi procedere?" });
      if (!si) throw e;
      return orig(cmd, Object.assign({}, args || {}, { conferma_controllore: true }), attesaMs);
    }
  };
}

export function montaControllore(p, h, box, opz) {
  const dire = (opz && opz.dire) || (() => {});
  const radice = h("div", { class: "ct-sec" });
  const stato = h("div", { class: "ct-sec" });
  const reg = h("div", { class: "ct-sec" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Controllore di sicurezza" }));
  radice.appendChild(stato);
  radice.appendChild(h("div", { class: "eyebrow", text: "Controlli recenti" }));
  radice.appendChild(reg);
  box.appendChild(radice);

  const disegnaStato = (st) => {
    vuota(stato);
    if (!st) { stato.appendChild(h("div", { class: "ct-s", text: "Controllore non disponibile." })); return; }
    const sw = h("button", { class: "sw ag-sw", role: "switch", "aria-label": "Controllore di sicurezza", "aria-checked": st.acceso ? "true" : "false" });
    sw.addEventListener("click", async () => {
      const nuovo = sw.getAttribute("aria-checked") !== "true";
      if (!nuovo) {
        const si = await p._conferma({ titolo: "Spegnere il controllore?", conferma: "Spegni", pericolo: true, testo: "Le azioni non saranno più riviste da un secondo modello. Permessi e conferme restano." });
        if (!si) return;
      }
      sw.disabled = true;
      try { await p.call("controllore_imposta", { acceso: nuovo, conferma: true }); await carica(); } catch (e) { dire(e.message); }
      sw.disabled = false;
    });
    stato.appendChild(h("div", { class: "ct-card" },
      h("div", { class: "ct-riga" }, h("div", { class: "m" }, h("div", { class: "ct-t", text: "Controllore " + (st.acceso ? "acceso" : "spento") }),
        h("div", { class: "ct-s", text: "Un secondo modello rilegge ogni azione con effetti prima che parta." })), sw),
      h("div", { class: "ct-s", text: NOTA })));
  };

  const disegnaRegistro = (voci) => {
    vuota(reg);
    if (!voci.length) { reg.appendChild(h("div", { class: "ct-s", text: "Ancora nessun controllo." })); return; }
    voci.slice(0, 30).forEach((v) => {
      const d = descriviVoce(v);
      reg.appendChild(h("div", { class: "ct-card" },
        h("div", { class: "ct-riga" }, h("div", { class: "ct-t m", text: d.titolo }), h("span", { class: "ct-v " + d.verdetto, text: d.etichetta })),
        h("div", { class: "ct-s", text: d.sotto }), d.dati ? h("div", { class: "ct-dati", text: d.dati }) : null));
    });
  };

  async function carica() {
    try { disegnaStato(await p.call("controllore_stato")); } catch (e) { disegnaStato(null); }
    try { disegnaRegistro(((await p.call("controllore_registro", { limite: 30 })) || {}).voci || []); } catch (e) { disegnaRegistro([]); }
  }
  carica();
  return { ricarica: carica };
}
