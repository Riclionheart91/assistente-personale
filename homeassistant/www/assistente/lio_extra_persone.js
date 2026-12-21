/* Impostazioni › Persone (solo Riccardo): chi puo' entrare in Lio con un codice personale, senza account di Home Assistant.
 * Il codice si vede UNA volta sola, subito dopo averlo creato: sul telefono resta solo finche' questo foglio e' aperto. */

export const CSS = `
.pe-lista{display:flex;flex-direction:column;gap:10px;padding:4px 0}
.pe-card{display:flex;flex-direction:column;gap:8px;padding:var(--sp-4);border-radius:var(--r-card);background:var(--bg)}
.pe-t{font-size:max(16px,calc(17px * var(--ts,1)));font-weight:650;color:var(--text);overflow-wrap:anywhere}
.pe-s{font-size:calc(14px * var(--ts,1));line-height:19px;color:var(--sub);overflow-wrap:anywhere}
.pe-btns{display:flex;flex-wrap:wrap;gap:8px}.pe-btns .btn{min-height:44px;flex:1 1 130px}
.pe-campo{box-sizing:border-box;width:100%;min-height:44px;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:0 12px}
.pe-codice{font:600 calc(20px * var(--ts,1))/28px ui-monospace,Menlo,monospace;letter-spacing:1px;text-align:center;padding:14px 8px;border-radius:var(--r-ctl);background:var(--field);color:var(--text);user-select:all;-webkit-user-select:all;overflow-wrap:anywhere}
.pe-avviso{padding:10px 12px;border-radius:var(--r-ctl);background:var(--field);color:var(--text);font-size:calc(14px * var(--ts,1));line-height:19px}
.pe-riga{display:flex;align-items:center;gap:12px;min-height:44px}.pe-riga .m{flex:1;min-width:0}
`;

const due = (n) => String(n).padStart(2, "0");
export function quando(iso) {
  const t = new Date(iso);
  return !iso || isNaN(t) ? "mai" : due(t.getDate()) + "/" + due(t.getMonth() + 1) + " " + due(t.getHours()) + ":" + due(t.getMinutes());
}
export const ETICHETTE = { casa: "Casa", clima: "Clima", elettrodomestici: "Elettrodomestici", sicurezza: "Sicurezza", gatto: "Gatto", personale: "Le sue cose" };

export async function copiaTesto(testo, W = globalThis) {
  try { await W.navigator.clipboard.writeText(testo); return true; } catch (e) { /* ripiego sotto */ }
  try {
    const d = W.document, t = d.createElement("textarea");
    t.value = testo; t.style.cssText = "position:fixed;opacity:0;top:0"; d.body.appendChild(t); t.select();
    const ok = d.execCommand("copy"); d.body.removeChild(t); return !!ok;
  } catch (e) { return false; }
}

export function apriPersone(p, h) {
  const call = (c, a) => p.call(c, a);
  const interruttore = (nome, on, fn) => {
    const sw = h("button", { class: "sw", role: "switch", "aria-checked": on ? "true" : "false", "aria-label": nome });
    sw.addEventListener("click", () => { const nuovo = sw.getAttribute("aria-checked") !== "true"; sw.setAttribute("aria-checked", nuovo ? "true" : "false"); if (fn) fn(nuovo); });
    return sw;
  };
  const sw = (sw0) => sw0.getAttribute("aria-checked") === "true";
  return p._foglio("Persone", (cp, chiudi) => {
    const corpo = h("div", { class: "pe-lista" });
    cp.appendChild(corpo);
    let cat = [], pred = [];

    const mostraCodice = (persona, codice, rigenerato) => {
      corpo.replaceChildren();
      const cod = h("div", { class: "pe-codice", "data-codice": "1", text: codice });
      const copia = h("button", { class: "btn primary" }, "Copia il codice");
      copia.addEventListener("click", async () => { p._toast((await copiaTesto(codice)) ? "Codice copiato." : "Non riesco a copiarlo: selezionalo e copialo a mano."); });
      corpo.append(
        h("div", { class: "pe-t", text: (rigenerato ? "Nuovo codice per " : "Codice di ") + persona.nome }),
        cod,
        h("div", { class: "pe-btns" }, copia),
        h("div", { class: "pe-avviso", text: "Lo vedi solo adesso: dopo non si può più rileggere (se lo perde, ne crei uno nuovo). Mandaglielo in un messaggio privato." }),
        h("div", { class: "pe-s", text: "Come lo usa: apre Lio dal telefono, tocca «Ho un codice personale», scrive l'indirizzo di Lio e questo codice. Poi può aggiungere Lio alla Home." }),
        h("div", { class: "pe-btns" }, h("button", { class: "btn plain", onclick: () => { cod.textContent = "•••• •••• •••• ••••"; elenco(); } }, "Fatto, torna all'elenco")));
    };

    const nuova = () => {
      corpo.replaceChildren();
      const nome = h("input", { class: "pe-campo", type: "text", placeholder: "Nome (per esempio Giulia)", "aria-label": "Nome", maxlength: "40" });
      const att = new Set(pred);
      const righe = cat.map((c) => {
        const s = interruttore(c.nome, att.has(c.id), (on) => { if (on) att.add(c.id); else att.delete(c.id); });
        return h("div", { class: "pe-riga" }, h("div", { class: "m" }, h("div", { class: "pe-t", text: c.nome }),
          c.id === "sicurezza" ? h("div", { class: "pe-s", text: "Allarme, porte, telecamere: spenta di default." }) : null), s);
      });
      const tele = interruttore("Può comandare luci, clima e tapparelle", true);
      const proprio = interruttore("Ha il suo Lio con dati propri", false);
      const crea = h("button", { class: "btn primary" }, "Crea e mostra il codice");
      crea.addEventListener("click", async () => {
        if (!nome.value.trim()) { p._toast("Scrivi il nome."); return; }
        crea.disabled = true;
        try {
          const r = await call("persone_aggiungi", { nome: nome.value.trim(), categorie: Array.from(att), telecomando: sw(tele), ruolo: sw(proprio) ? "membro" : "partner" });
          mostraCodice(r.persona, r.codice, false);
        } catch (e) { p._toast(e.message); crea.disabled = false; }
      });
      corpo.append(h("div", { class: "pe-t", text: "Aggiungi una persona" }), nome,
        h("div", { class: "pe-s", text: "Vede tutta la Casa e le automazioni (in sola lettura). Non vede mai posta, soldi, promemoria o la tua chat. Non può toccare allarmi, telecamere, serrature e porte." }),
        h("div", { class: "pe-t", text: "Quali avvisi le arrivano" }), ...righe,
        h("div", { class: "pe-riga" }, h("div", { class: "m" }, h("div", { class: "pe-t", text: "Può comandare la casa" }), h("div", { class: "pe-s", text: "Luci, clima, tapparelle, elettrodomestici, musica." })), tele),
        h("div", { class: "pe-riga" }, h("div", { class: "m" }, h("div", { class: "pe-t", text: "Ha il suo Lio" }), h("div", { class: "pe-s", text: "Mail, Drive, calendario, soldi e documenti suoi, separati dai tuoi. Serve l'istanza personale attiva (docs/PERSONE.md). La Casa e il calendario Home restano condivisi." })), proprio),
        h("div", { class: "pe-btns" }, crea, h("button", { class: "btn plain", onclick: () => elenco() }, "Annulla")));
    };

    const scheda = (x) => {
      const rev = !!x.revocata;
      const c = h("div", { class: "pe-card" },
        h("div", { class: "pe-t", text: x.nome + (rev ? " (accesso tolto)" : "") }),
        h("div", { class: "pe-s", text: "Ultimo accesso: " + quando(x.ultimo_accesso) + " · notifiche su " + (x.dispositivi || 0) + (x.dispositivi === 1 ? " telefono" : " telefoni") }),
        h("div", { class: "pe-s", text: "Avvisi: " + ((x.categorie || []).map((k) => ETICHETTE[k] || k).join(", ") || "nessuno") + " · telecomando " + (x.telecomando ? "sì" : "no") }));
      if (x.ruolo === "membro" && !rev) {
        const st = h("div", { class: "pe-s", text: "Il suo Lio personale: controllo in corso…" });
        c.appendChild(st);
        call("istanza_stato").then((d) => {
          if (!d || !d.configurata) { st.textContent = "Il suo Lio personale non è configurato: segui docs/PERSONE.md (seconda app in apps.yaml)."; return; }
          st.textContent = "Il suo Lio personale: " + (d.attiva ? "attivo" : "non risponde") + (d.attiva ? " · posta " + (d.mail ? "collegata" : "da collegare") + " · cloud " + (d.cloud ? "collegato" : "da collegare") : "");
        }, () => { st.textContent = "Non riesco a leggere lo stato del suo Lio personale."; });
        const ib = h("div", { class: "pe-btns" });
        const az = (azione, titolo, testo, etichetta) => h("button", { class: "btn plain", onclick: async () => {
          const si = await p._conferma({ titolo, pericolo: true, conferma: etichetta, testo });
          if (!si) return;
          try { await call("istanza_azione", { azione, conferma: true }); p._toast("Fatto."); elenco(); } catch (e) { p._toast(e.message); }
        } }, etichetta);
        ib.append(az("scollega_mail", "Scollegare la sua posta?", "Toglie il collegamento della posta di " + x.nome + ". I suoi dati restano nel suo Lio; può ricollegarla.", "Scollega posta"),
          az("scollega_cloud", "Scollegare il suo Drive?", "Toglie i collegamenti Drive/OneDrive di " + x.nome + ". Può ricollegarli.", "Scollega Drive"),
          az("reset", "Riparti da zero?", "Toglie tutti i suoi collegamenti e i segnalibri della posta. Per cancellare anche i dati vedi docs/PERSONE.md.", "Riparti da zero"));
        c.appendChild(ib);
      }
      for (const k of (x.ultimi_comandi || [])) c.appendChild(h("div", { class: "pe-s", text: quando(k.quando) + " · " + (k.evento === "rifiutato" ? "rifiutato: " : "") + k.dettaglio }));
      if (!rev) {
        const b = h("div", { class: "pe-btns" });
        b.appendChild(h("button", { class: "btn plain", onclick: () => modifica(x) }, "Modifica"));
        b.appendChild(h("button", { class: "btn plain", onclick: async () => {
          const si = await p._conferma({ titolo: "Nuovo codice per " + x.nome + "?", conferma: "Crea nuovo codice", testo: "Il codice di adesso smette di funzionare subito." });
          if (!si) return;
          try { const r = await call("persone_rigenera", { id: x.id, conferma: true }); mostraCodice(r.persona, r.codice, true); } catch (e) { p._toast(e.message); }
        } }, "Nuovo codice"));
        b.appendChild(h("button", { class: "btn danger", onclick: async () => {
          const si = await p._conferma({ titolo: "Togliere l'accesso a " + x.nome + "?", pericolo: true, conferma: "Togli accesso", testo: "Da questo momento non entra più in Lio e non riceve più avvisi. Puoi crearle un nuovo codice quando vuoi." });
          if (!si) return;
          try { await call("persone_revoca", { id: x.id, conferma: true }); p._toast("Accesso tolto."); elenco(); } catch (e) { p._toast(e.message); }
        } }, "Togli accesso"));
        c.appendChild(b);
      }
      return c;
    };

    const modifica = (x) => {
      corpo.replaceChildren();
      const att = new Set(x.categorie || []);
      const nome = h("input", { class: "pe-campo", type: "text", value: x.nome, "aria-label": "Nome", maxlength: "40" });
      const righe = cat.map((c) => h("div", { class: "pe-riga" }, h("div", { class: "m" }, h("div", { class: "pe-t", text: c.nome })),
        interruttore(c.nome, att.has(c.id), (on) => { if (on) att.add(c.id); else att.delete(c.id); })));
      const tele = interruttore("Può comandare la casa", x.telecomando);
      const salva = h("button", { class: "btn primary" }, "Salva");
      salva.addEventListener("click", async () => {
        salva.disabled = true;
        try { await call("persone_imposta", { id: x.id, nome: nome.value, categorie: Array.from(att), telecomando: sw(tele) }); p._toast("Salvato."); elenco(); }
        catch (e) { p._toast(e.message); salva.disabled = false; }
      });
      corpo.append(h("div", { class: "pe-t", text: "Modifica " + x.nome }), nome, ...righe,
        h("div", { class: "pe-riga" }, h("div", { class: "m" }, h("div", { class: "pe-t", text: "Può comandare la casa" })), tele),
        h("div", { class: "pe-btns" }, salva, h("button", { class: "btn plain", onclick: () => elenco() }, "Annulla")));
    };

    const elenco = () => {
      corpo.replaceChildren(h("div", { class: "spin", role: "status", "aria-label": "Caricamento" }, h("i")));
      call("persone_elenco").then((d) => {
        cat = (d && d.categorie) || []; pred = (d && d.predefinite) || [];
        corpo.replaceChildren();
        const lista = (d && d.persone) || [];
        if (!lista.length) corpo.appendChild(h("div", { class: "pe-avviso", text: "Nessuna persona ancora. Con «Aggiungi persona» crei un codice personale: chi lo usa entra in Lio senza account di Home Assistant e vede solo la Casa." }));
        for (const x of lista) corpo.appendChild(scheda(x));
        corpo.appendChild(h("div", { class: "pe-btns" }, h("button", { class: "btn primary", onclick: nuova }, "Aggiungi persona")));
      }, (e) => { corpo.replaceChildren(h("div", { class: "pe-avviso", role: "alert", text: e.message || "Non riesco a leggere le persone adesso." })); });
    };
    elenco();
  });
}
