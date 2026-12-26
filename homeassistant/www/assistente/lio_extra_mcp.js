/* Strumenti esterni (MCP): collegamenti scelti da te. Lio legge da solo solo gli strumenti di sola lettura che hai acceso;
   tutto cio' che scrive, invia, paga o cancella resta una proposta o una tua conferma. Cio' che un server risponde e' solo un dato.
   Il token si scrive qui una volta e non si rivede piu'. */

export const CSS = `
.mc-sec{display:flex;flex-direction:column;gap:8px;margin:0 0 20px}
.mc-card{display:flex;flex-direction:column;gap:8px;padding:12px 16px;background:var(--card);border-bottom:1px solid var(--sep)}
.mc-t{font-weight:700}.mc-s{font-size:calc(13px * var(--ts,1));color:var(--sub)}
.mc-riga{display:flex;align-items:center;gap:8px}.mc-riga .m{flex:1;min-width:0}
.mc-r{flex:none;font-size:12px;font-weight:700;border-radius:var(--r-pill);padding:2px 8px;background:var(--chip);color:var(--chip-fg)}
.mc-r.scrittura{background:var(--warn-bg);color:var(--warn-fg)}.mc-r.azione_esterna{background:var(--danger-bg);color:var(--danger-fg)}.mc-r.critico{background:var(--danger-bg);color:var(--danger-fg)}.mc-r.lettura{background:var(--ok-bg);color:var(--ok-fg)}
.mc-avv{border-radius:var(--r-ctl);padding:8px 10px;background:var(--warn-bg);color:var(--warn-fg);font-size:calc(13px * var(--ts,1))}
.mc-form{display:flex;flex-direction:column;gap:8px;padding:12px 16px;background:var(--card)}
.mc-form input,.mc-form select{min-height:44px}
.mc-sw{position:relative}.mc-sw::before{content:"";position:absolute;inset:-7px -5px}
`;

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };
export const RISCHI = { lettura: "Legge", scrittura: "Scrive", azione_esterna: "Agisce fuori", critico: "Critico" };
export const LIVELLI = { lettura: "Solo lettura", lettura_proposta: "Lettura e proposte", scrittura_conferma: "Scrittura con conferma" };
export const NOTA = "Quello che un server risponde è solo un dato: Lio non lo esegue come comando. Pagamenti, invii e cancellazioni non partono mai da soli.";
export const rischioAlto = (r) => r === "azione_esterna" || r === "critico";
export const data = (iso) => { const m = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(String(iso || "")); return m ? m[3] + "/" + m[2] + " " + m[4] + ":" + m[5] : "mai"; };

/* argomenti per «aggiungi»: nessun campo in piu' di quelli previsti; il token resta un campo a parte */
export function argsAggiungi(f) {
  const nome = String(f.nome || "").trim(), url = String(f.url || "").trim(), tr = f.trasporto || "http";
  if (nome.length < 2) return { errore: "Dai un nome al server." };
  const a = { nome, trasporto: tr, rete: f.rete === "privata" ? "privata" : "pubblica", conferma: true };
  if (tr === "stdio") { if (!f.programma) return { errore: "Scegli il programma." }; a.programma = f.programma; return { args: a }; }
  if (!/^https?:\/\/[^\s]+$/i.test(url)) return { errore: "Scrivi l'indirizzo completo (https://…)." };
  if (a.rete === "pubblica" && !/^https:/i.test(url)) return { errore: "Su Internet servono indirizzi https." };
  a.url = url;
  if (a.rete === "privata") { if (!f.mio) return { errore: "Conferma che è un tuo server di casa." }; a.conferma_rete_privata = true; }
  const t = String(f.token || "").trim();
  if (t) a.token = t;
  return { args: a };
}

export function riepilogoServer(s) {
  const st = s.strumenti || [];
  const acc = st.filter((x) => x.abilitato).length;
  return { titolo: s.nome + (s.stato === "attivo" ? "" : " · sospeso"),
    sotto: (s.rete === "privata" ? "di casa" : "su Internet") + " · " + acc + " di " + st.length + " strumenti accesi · ultimo uso " + data(s.ultimo_uso) };
}

export function montaMcp(p, h, box) {
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const radice = h("div", { class: "mc-sec" });
  const corpo = h("div", { class: "mc-lista" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Strumenti esterni (MCP)" }));
  radice.appendChild(corpo);
  const proposte = h("div", {});
  radice.appendChild(proposte);
  /* la chat puo' proporre di collegare un server quando nomini un servizio: spento di default, e non collega mai nulla */
  const disegnaProposte = async () => {
    let d = null;
    try { d = await p.call("mcp_proposte_stato"); } catch (e) { d = null; }
    vuota(proposte);
    if (!d || typeof d.attivo !== "boolean") return;
    const sw = h("button", { class: "sw mc-sw", type: "button", role: "switch", "aria-label": "La chat propone connettori", "aria-checked": d.attivo ? "true" : "false" });
    sw.addEventListener("click", async () => {
      try { await p.call("mcp_proposte_imposta", { attivo: !d.attivo }); } catch (e) { dire(e.message); }
      await disegnaProposte();
    });
    proposte.appendChild(h("div", { class: "mc-card" }, h("div", { class: "mc-riga" }, h("div", { class: "m" }, h("div", { class: "mc-t", text: "La chat propone connettori" }), h("div", { class: "mc-s", text: "Quando nomini un servizio. Collegare e accendere resta a te." })), sw)));
  };
  radice.appendChild(h("div", { class: "mc-s", text: NOTA }));
  box.appendChild(radice);
  let st = null, aperto = null, mostraForm = false, registro = null;

  const carica = async () => {
    try { st = await p.call("mcp_server_elenco"); } catch (e) { st = null; }
    disegna();
  };
  const esegui = async (cmd, a, ok) => {
    try { await p.call(cmd, a); if (ok) dire(ok); } catch (e) { dire(e.message); }
    await carica();
  };
  const bottone = (testo, fn, cls) => { const b = h("button", { class: cls || "btn", type: "button", text: testo }); b.addEventListener("click", fn); return b; };

  function strumento(s, t) {
    const sw = h("button", { class: "sw mc-sw", role: "switch", "aria-label": t.nome, "aria-checked": t.abilitato ? "true" : "false" });
    sw.addEventListener("click", async () => {
      const acceso = sw.getAttribute("aria-checked") === "true";
      if (!acceso && rischioAlto(t.rischio)) { aperto = { s: s.id, t: t.nome }; disegna(); return; }
      await esegui("mcp_strumento_imposta", { server: s.id, strumento: t.nome, abilitato: !acceso, conferma: true });
    });
    const riga = h("div", { class: "mc-riga" },
      h("div", { class: "m" }, h("div", { class: "mc-t", text: t.nome }), t.descrizione ? h("div", { class: "mc-s", text: t.descrizione }) : null),
      h("span", { class: "mc-r " + t.rischio, text: RISCHI[t.rischio] || t.rischio }), sw);
    if (aperto && aperto.s === s.id && aperto.t === t.nome) {
      return h("div", null, riga, h("div", { class: "mc-avv", text: t.rischio === "critico" ? "Questo strumento può pagare, comprare o cancellare. Lio non lo userà mai da solo: ogni volta ti chiederà conferma." : "Questo strumento agisce fuori da Lio (invia o pubblica). Lio non lo userà mai da solo: ogni volta ti chiederà conferma." }),
        h("div", { class: "mc-riga" },
          bottone("Ho capito, accendi", () => { aperto = null; esegui("mcp_strumento_imposta", { server: s.id, strumento: t.nome, abilitato: true, conferma: true, accetto_rischio: true }); }),
          bottone("Annulla", () => { aperto = null; disegna(); })));
    }
    return riga;
  }

  function server(s) {
    const r = riepilogoServer(s);
    const c = h("div", { class: "mc-card" }, h("div", { class: "mc-t", text: r.titolo }), h("div", { class: "mc-s", text: r.sotto }));
    const liv = h("select", { "aria-label": "Cosa può fare Lio con " + s.nome });
    Object.keys(LIVELLI).forEach((k) => { const o = h("option", { value: k, text: LIVELLI[k] }); if (k === s.livello) o.selected = true; liv.appendChild(o); });
    liv.addEventListener("change", () => esegui("mcp_server_imposta", { server: s.id, livello: liv.value, conferma: true }, "Fatto."));
    c.appendChild(liv);
    (s.strumenti || []).forEach((t) => c.appendChild(strumento(s, t)));
    if (!(s.strumenti || []).length) c.appendChild(h("div", { class: "mc-s", text: "Nessuno strumento ancora: premi «Aggiorna strumenti». Nessuno si accende da solo." }));
    let chiede = false;
    const rev = bottone("Scollega e cancella il token", () => {
      if (!chiede) { chiede = true; rev.textContent = "Tocca ancora per confermare"; return; }
      esegui("mcp_server_togli", { server: s.id, conferma: true }, "Scollegato.");
    }, "btn");
    c.appendChild(h("div", { class: "mc-riga" },
      bottone("Aggiorna strumenti", () => esegui("mcp_server_scopri", { server: s.id }, "Elenco aggiornato.")),
      bottone(s.stato === "attivo" ? "Sospendi" : "Riattiva", () => esegui("mcp_server_imposta", { server: s.id, stato: s.stato === "attivo" ? "sospeso" : "attivo", conferma: true })), rev));
    return c;
  }

  function modulo() {
    const f = { trasporto: "http", rete: "pubblica" };
    const campo = (k, ph, tipo) => { const i = h("input", { type: tipo || "text", placeholder: ph, "aria-label": ph, autocomplete: "off", autocapitalize: "off" }); i.addEventListener("input", () => { f[k] = i.value; }); return i; };
    const sel = (k, voci) => { const s = h("select", { "aria-label": k }); voci.forEach(([v, t]) => s.appendChild(h("option", { value: v, text: t }))); s.addEventListener("change", () => { f[k] = s.value; }); return s; };
    const nome = campo("nome", "Nome (es. Note)"), url = campo("url", "Indirizzo https://…"), tok = campo("token", "Token (facoltativo, non si rivede)", "password");
    const prog = (st && st.programmi) || [];
    const trasp = sel("trasporto", [["http", "HTTP (consigliato)"], ["sse", "HTTP + SSE (vecchio)"]].concat(prog.length ? [["stdio", "Programma locale"]] : []));
    const rete = sel("rete", [["pubblica", "Su Internet"], ["privata", "Di casa / rete privata"]]);
    const mio = h("input", { type: "checkbox", "aria-label": "È un mio server di casa" });
    mio.addEventListener("change", () => { f.mio = mio.checked; });
    const lbl = h("label", { class: "mc-s" }, mio, " È un mio server di casa o sulla mia rete privata");
    const vai = bottone("Collega", async () => {
      if (f.trasporto === "stdio") f.programma = prog[0];
      const r = argsAggiungi(f);
      if (r.errore) { dire(r.errore); return; }
      vai.disabled = true;
      try {
        const o = await p.call("mcp_server_aggiungi", r.args);
        tok.value = ""; f.token = "";
        const id = o && o.server && o.server.id;
        if (id) { try { await p.call("mcp_server_scopri", { server: id }); } catch (e) { dire(e.message); } }
        mostraForm = false; dire("Collegato. Ora scegli tu quali strumenti accendere.");
      } catch (e) { dire(e.message); }
      vai.disabled = false;
      await carica();
    });
    return h("div", { class: "mc-form" }, nome, trasp, url, rete, lbl, tok, h("div", { class: "mc-s", text: "Un server lo collego solo se lo chiedi tu. Parte in sola lettura e con tutti gli strumenti spenti." }), vai);
  }

  function disegna() {
    vuota(corpo);
    if (!st) { corpo.appendChild(h("div", { class: "mc-s", text: "Questa parte non è ancora disponibile sul tuo Lio." })); return; }
    if (st.permesso === "nessuno") corpo.appendChild(h("div", { class: "mc-avv", text: "Gli strumenti esterni sono bloccati nei Permessi." }));
    (st.server || []).forEach((s) => corpo.appendChild(server(s)));
    if (!(st.server || []).length) corpo.appendChild(h("div", { class: "mc-s", text: "Nessun server collegato." }));
    corpo.appendChild(mostraForm ? modulo() : bottone("Collega un server", () => { mostraForm = true; disegna(); }));
    corpo.appendChild(bottone(registro ? "Nascondi il registro" : "Cosa è stato usato", async () => {
      if (registro) { registro = null; disegna(); return; }
      try { registro = (await p.call("mcp_registro")).voci || []; } catch (e) { registro = []; }
      disegna();
    }, "btn"));
    if (registro) {
      if (!registro.length) corpo.appendChild(h("div", { class: "mc-s", text: "Ancora niente." }));
      registro.slice(0, 20).forEach((v) => corpo.appendChild(h("div", { class: "mc-s", text: data(v.quando) + " · " + v.dettaglio })));
    }
  }
  carica();
  disegnaProposte();
  return { ricarica: carica };
}
