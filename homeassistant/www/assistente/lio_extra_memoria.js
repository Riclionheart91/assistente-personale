/* «Cosa so di te»: la memoria di Lio per categorie. Si vede tutto, si corregge, si esporta, si cancella davvero.
   monta(p, h, box): p = pannello (call, _conferma, _toast). Password, PIN e dati sensibili non si salvano;
   i dati personali (contatti, indirizzi) passano da un'anteprima; le proposte non si salvano da sole. */

export const CSS = `
.mm{display:flex;flex-direction:column;gap:12px;margin:0 0 20px}
.mm-intro{font-size:calc(14px * var(--ts,1));color:var(--sub);line-height:20px}
.mm-cerca,.mm-nuovo{display:flex;gap:8px;flex-wrap:wrap}
.mm input,.mm select{flex:1 1 160px;min-width:0;min-height:44px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--card);border:none;border-radius:var(--r-pill);padding:10px 16px;font-family:inherit}
.mm-cat{border-radius:var(--r-card);background:var(--card);overflow:hidden}
.mm-cat>button{width:100%;min-height:48px;display:flex;justify-content:space-between;align-items:center;padding:0 16px;border:none;background:none;color:var(--text);font:inherit;font-weight:600;cursor:pointer}
.mm-voce{display:flex;align-items:center;gap:8px;padding:8px 8px 8px 16px;border-top:1px solid var(--sep)}
.mm-voce .t{flex:1;min-width:0;overflow-wrap:anywhere;font-size:max(15px,calc(16px * var(--ts,1)))}
.mm-voce small{display:block;color:var(--sub)}
.mm-voce button,.mm-az button{min-height:44px;min-width:44px;border:none;border-radius:var(--r-pill);background:none;color:var(--accent);font:inherit;cursor:pointer}
.mm-voce button.pericolo{color:var(--danger,#d33)}
.mm-box{border-radius:var(--r-ctl);background:var(--card);padding:12px 14px;display:flex;flex-direction:column;gap:8px}
.mm-box.avviso{background:var(--warn-bg);color:var(--warn-fg)}
.mm-az{display:flex;flex-wrap:wrap;gap:8px}
.mm-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;border-radius:var(--r-card);background:var(--card);color:var(--sub);font-size:calc(14px * var(--ts,1))}
`;

/* ---------- parti pure (provate da tests/memoria_ui.mjs) ---------- */
export function riassunto(d) {
  const n = Number(d && d.totale) || 0;
  if (!n) return "Ancora non so niente di te. Dimmi cosa ricordare, o accetta le mie proposte.";
  return n === 1 ? "So 1 cosa di te." : "So " + n + " cose di te.";
}

export function filtra(categorie, testo) {
  const q = String(testo || "").trim().toLowerCase();
  const out = [];
  (categorie || []).forEach((c) => {
    const voci = (c.voci || []).filter((v) => !q || String(v.testo).toLowerCase().indexOf(q) >= 0);
    if (voci.length) out.push({ ...c, voci });
  });
  return out;
}

export function testoAnteprima(a) {
  if (!a) return "";
  if (a.esito === "segreto" || a.esito === "escluso" || a.esito === "generica") return a.messaggio || "";
  if (a.esito === "esiste") return "Lo so già.";
  if (a.esito === "corta") return "Scrivi una frase un po' più lunga.";
  if (a.personale) return "Contiene dati personali (contatti o indirizzi). Lo salvo solo se confermi.";
  return "";
}

export function scaricaMarkdown(doc, nome, testo) {
  const url = URL.createObjectURL(new Blob([testo], { type: "text/markdown" }));
  const a = doc.createElement("a"); a.href = url; a.download = nome || "cosa-so-di-te.md";
  doc.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/* «Memoria che cresce»: sotto una risposta, la proposta da salvare con un tocco e «Perché me lo dici?».
   m = messaggio della chat {proposta: {id, testo}, perche: true};
   chiedi(testo) c'e' solo per l'ultima risposta. Niente si salva senza il tocco. */
export function cartaRisposta(p, h, box, m, chiedi) {
  if (m.proposta) {
    const pr = m.proposta, stato = h("div", { class: "mm-intro", role: "status" }), az = h("div", { class: "mm-az" });
    const carta = h("div", { class: "mm-box" }, h("div", { text: "Posso ricordare: «" + pr.testo + "»" }), stato, az);
    const chiudi = (testo) => { m.proposta = null; m.esito = testo; while (carta.firstChild) carta.removeChild(carta.firstChild); carta.appendChild(h("div", { class: "mm-intro", text: testo })); };
    const scegli = async (cmd, args, ok) => {
      try { await p.call(cmd, args); chiudi(ok); } catch (e) { stato.textContent = (e && e.message) || "Non è andata."; }
    };
    az.appendChild(h("button", { class: "btn primary", onclick: () => scegli("memoria_proposta_accetta", { id: pr.id, conferma: true }, "Me lo ricordo. Lo trovi in Impostazioni › Cosa so di te.") }, "Sì, ricordalo"));
    az.appendChild(h("button", { class: "btn", onclick: () => scegli("memoria_proposta_ignora", { id: pr.id }, "Va bene, non lo ricordo.") }, "No"));
    box.appendChild(carta);
  } else if (m.esito) box.appendChild(h("div", { class: "mm-intro", text: m.esito }));
  if (m.perche && chiedi) box.appendChild(h("div", { class: "mm-az" }, h("button", { class: "btn plain", style: "min-height:44px", onclick: () => chiedi("Perché me lo dici?") }, "Perché me lo dici?")));
}

/* ---------- vista ---------- */
export function monta(p, h, box, opz) {
  const o = opz || {};
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const radice = h("div", { class: "mm" });
  box.appendChild(radice);
  let dati = null, ricerca = "", aperte = {};
  const vuota = (n) => { while (n.firstChild) n.removeChild(n.firstChild); };

  async function ricarica() {
    try { dati = await p.call("memoria_elenco", {}); } catch (e) { dati = null; vuota(radice); radice.appendChild(h("div", { class: "mm-vuoto", role: "alert" }, "Non riesco a leggere la memoria: " + (e.message || "riprova"))); return; }
    disegna();
  }
  const agisci = async (cmd, args, ok) => {
    try { await p.call(cmd, { ...args, conferma: true }); if (ok) dire(ok); } catch (e) { dire(e.message || "Non è andata."); }
    return ricarica();
  };

  function formNuovo() {
    const campo = h("input", { type: "text", maxlength: "200", placeholder: "Es. Mio fratello si chiama Luca", "aria-label": "Cosa devo ricordare" });
    const sel = h("select", { "aria-label": "Categoria" }, (dati.tutte_le_categorie || []).map((c) => h("option", { value: c.cat }, c.nome)));
    const vai = h("button", { class: "btn primary", "aria-label": "Guarda l'anteprima" }, "Anteprima");
    const anteprima = h("div");
    vai.addEventListener("click", async () => {
      vuota(anteprima);
      const testo = campo.value.trim();
      if (testo.length < 4) { dire("Scrivi una frase un po' più lunga."); return; }
      let a;
      try { a = (await p.call("memoria_aggiungi", { testo, cat: sel.value, anteprima: true })).anteprima; } catch (e) { dire(e.message); return; }
      const msg = testoAnteprima(a);
      const az = h("div", { class: "mm-az" });
      const b = h("div", { class: "mm-box" + (a.esito === "ok" && !a.personale ? "" : " avviso") },
        h("div", { text: a.esito === "generica" ? "Salverei solo: «" + a.testo + "»" : "«" + a.testo + "»" }), msg ? h("div", { text: msg }) : null, az);
      if (a.esito === "ok") az.appendChild(h("button", { class: "btn primary", onclick: () => agisci("memoria_aggiungi", { testo, cat: sel.value, personale_ok: true }, "Me lo ricordo.") }, "Salva"));
      if (a.esito === "generica") az.appendChild(h("button", { class: "btn primary", onclick: () => agisci("memoria_aggiungi", { testo, cat: sel.value, solo_generica: true }, "Salvata la nota generica.") }, "Salva la nota generica"));
      az.appendChild(h("button", { class: "btn", onclick: () => vuota(anteprima) }, "Annulla"));
      anteprima.appendChild(b);
    });
    return h("div", { class: "mm" }, h("div", { class: "mm-nuovo" }, campo, sel, vai), anteprima);
  }

  function categoria(c) {
    const aperta = ricerca ? true : !!aperte[c.cat];
    const intest = h("button", { "aria-expanded": aperta ? "true" : "false", "aria-label": c.nome + ", " + c.voci.length }, h("span", { text: c.nome }), h("span", { text: c.voci.length + (aperta ? " ▴" : " ▾") }));
    intest.addEventListener("click", () => { aperte[c.cat] = !aperta; disegna(); });
    const el = h("div", { class: "mm-cat" }, intest);
    if (aperta) c.voci.forEach((v) => {
      const riga = h("div", { class: "mm-voce" }, h("div", { class: "t" }, h("span", { text: v.testo }), v.fonte && v.fonte !== "tu" ? h("small", { text: "da: " + v.fonte }) : null));
      if (!v.sola_lettura) {
        riga.appendChild(h("button", { "aria-label": "Correggi: " + v.testo, onclick: async () => {
          const nuovo = (o.chiedi || ((t, d) => Promise.resolve(window.prompt(t, d))))("Correggi", v.testo);
          const t = await nuovo;
          if (t && t.trim() && t.trim() !== v.testo) agisci("memoria_modifica", { id: v.id, testo: t.trim() }, "Corretto.");
        } }, "Correggi"));
        riga.appendChild(h("button", { class: "pericolo", "aria-label": "Dimentica: " + v.testo, onclick: async () => {
          const si = await p._conferma({ titolo: "Dimenticarlo?", conferma: "Dimentica", pericolo: true, testo: "Lo tolgo anche da ciò che ne ho ricavato, come la cronologia della chat.", dettagli: [v.testo] });
          if (si) agisci("memoria_dimentica", { id: v.id }, "Dimenticato.");
        } }, "Dimentica"));
      }
      el.appendChild(riga);
    });
    return el;
  }

  function disegna() {
    vuota(radice);
    radice.appendChild(h("div", { class: "mm-intro", text: riassunto(dati) + " Va ai modelli solo mascherato, e mai password, PIN o dati sanitari e bancari." }));
    (dati.proposte || []).forEach((pr) => radice.appendChild(h("div", { class: "mm-box" },
      h("div", { text: "Posso ricordare: «" + pr.testo + "»" }), pr.motivo ? h("div", { class: "mm-intro", text: pr.motivo }) : null,
      h("div", { class: "mm-az" },
        h("button", { class: "btn primary", onclick: () => agisci("memoria_proposta_accetta", { id: pr.id }, "Me lo ricordo.") }, "Sì, ricordalo"),
        h("button", { class: "btn", onclick: () => agisci("memoria_proposta_ignora", { id: pr.id }) }, "No")))));
    radice.appendChild(formNuovo());
    if ((dati.totale || 0) > 3) {
      const c = h("input", { type: "search", placeholder: "Cerca tra le cose che so", "aria-label": "Cerca", value: ricerca });
      c.addEventListener("input", () => { ricerca = c.value; const pos = c.selectionStart; disegna(); const n = radice.querySelector("input[type=search]"); if (n) { n.focus(); try { n.setSelectionRange(pos, pos); } catch (e) { /* ok */ } } });
      radice.appendChild(h("div", { class: "mm-cerca" }, c));
    }
    const cats = filtra(dati.categorie, ricerca);
    if (!cats.length) radice.appendChild(h("div", { class: "mm-vuoto", text: ricerca ? "Niente con questa parola." : "Ancora niente." }));
    cats.forEach((c) => radice.appendChild(categoria(c)));

    const escl = h("input", { type: "text", maxlength: "80", placeholder: "Non ricordare mai… (es. un nome)", "aria-label": "Non ricordare mai" });
    const bEscl = h("button", { class: "btn", "aria-label": "Aggiungi divieto" }, "Non ricordare");
    bEscl.addEventListener("click", async () => {
      const cosa = escl.value.trim();
      if (cosa.length < 3) { dire("Scrivi almeno 3 lettere."); return; }
      const si = await p._conferma({ titolo: "Non ricordare mai «" + cosa + "»?", conferma: "Non ricordare", pericolo: true, testo: "Tolgo anche ciò che so già su questo, anche dalla cronologia della chat." });
      if (si) agisci("memoria_escludi", { cosa }, "Non lo ricorderò mai.");
    });
    radice.appendChild(h("div", { class: "mm-box" }, h("div", { text: "Cose da non ricordare mai" }), h("div", { class: "mm-nuovo" }, escl, bEscl),
      ...(dati.esclusi || []).map((e) => h("div", { class: "mm-voce" }, h("div", { class: "t", text: e }),
        h("button", { "aria-label": "Togli il divieto: " + e, onclick: async () => { if (await p._conferma({ titolo: "Togliere il divieto?", conferma: "Togli", testo: "Potrò di nuovo ricordare «" + e + "»." })) agisci("memoria_escludi_togli", { cosa: e }); } }, "Togli")))));

    radice.appendChild(h("div", { class: "mm-az" },
      h("button", { class: "btn", onclick: async () => { try { const r = await p.call("memoria_esporta", {}); scaricaMarkdown(document, r.nome, r.testo); } catch (e) { dire(e.message); } } }, "Esporta tutto"),
      h("button", { class: "btn danger", onclick: async () => {
        if (!(dati.totale > 0)) { dire("Non c'è niente da dimenticare."); return; }
        const a = await p._conferma({ titolo: "Dimenticare tutto?", conferma: "Continua", pericolo: true, testo: "Cancello ciò che so di te. Prima esporta, se vuoi tenerne una copia." });
        if (!a) return;
        const b = await p._conferma({ titolo: "Ne sei sicuro?", conferma: "Dimentica tutto", pericolo: true, testo: "Non si può annullare." });
        if (b) agisci("memoria_dimentica_tutto", { conferma2: true }, "Ho dimenticato tutto.");
      } }, "Dimentica tutto")));
  }
  ricarica();
  return { ricarica, ferma() {} };
}
