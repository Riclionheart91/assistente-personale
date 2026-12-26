/* Spesa assistita (Esselunga): lista a spunte dall'inventario, scelta tra le opzioni A/B/C, carrello preparato e riepilogo.
   Lio legge l'inventario, cerca, confronta e aggiunge al carrello; poi SI FERMA: il login e il pagamento li fai tu.
   Qui non c'e' nessun campo per password, codici o carte e nessun pulsante «paga» o «ordina». Testi corti, in italiano. */

export const CSS = `
.sp-box{display:flex;flex-direction:column;gap:12px;margin:6px 0}
.sp-box .eyebrow{font-weight:700}
.sp-testa{display:flex;align-items:center;gap:14px}
.sp-testa .av{flex:none;width:56px;height:56px}
.sp-testa .av svg{display:block;width:56px;height:56px}
.sp-testa .av .anello{transform-origin:48px 48px;animation:spG 2.4s linear infinite}
@keyframes spG{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion: reduce){.sp-testa .av .anello{animation:none}}
.sp-testa .t{flex:1;min-width:0}.sp-testa .t b{display:block;font-size:calc(17px * var(--ts,1));font-weight:600}
.sp-testa .t span{display:block;margin-top:3px;font-size:calc(14px * var(--ts,1));color:var(--sub)}
.sp-prog{height:6px;border-radius:3px;background:var(--card);overflow:hidden}
.sp-prog i{display:block;height:100%;border-radius:3px;background:var(--accent)}
.sp-voce{display:flex;flex-direction:column;gap:8px;padding:16px;border-radius:var(--r-card,24px);background:var(--card);border:none}
.sp-voce .tt{font-size:calc(12px * var(--ts,1));font-weight:600;letter-spacing:.1em;text-transform:uppercase;color:var(--accent)}
.sp-opz{display:flex;align-items:center;gap:12px;width:100%;min-height:56px;box-sizing:border-box;text-align:left;padding:8px 14px;border-radius:18px;border:1.5px solid transparent;background:var(--chip);color:var(--text)}
.sp-opz[aria-pressed="true"]{border-color:var(--accent);background:var(--tint-bg,var(--chip))}
.sp-opz .l{flex:none;width:26px;height:26px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-weight:750;background:var(--card);color:var(--text)}
.sp-opz[aria-pressed="true"] .l{background:var(--accent);color:var(--on-accent,#fff)}
.sp-opz .m{flex:1;min-width:0}.sp-opz .n{display:block;font-size:calc(15px * var(--ts,1));font-weight:600}.sp-opz .e{display:block;margin-top:2px;font-size:calc(13px * var(--ts,1));color:var(--sub)}
.sp-opz .p{flex:none;font-size:calc(16px * var(--ts,1));font-weight:600;white-space:nowrap}
.sp-voce .sp-riga .btn{min-height:48px;border-radius:24px}
.sp-tot{display:flex;flex-direction:row;align-items:center;gap:12px;min-height:56px;padding:0 16px;border-radius:20px;box-shadow:none;background:var(--card)}
.sp-tot .g{order:2;margin-left:auto;flex:none;white-space:nowrap;font-size:calc(16px * var(--ts,1));font-weight:600}
.sp-tot .sp-nota{order:1;font-size:calc(15px * var(--ts,1));color:var(--text)}
.sp-fin{font-weight:700}
.sp-avv{border-radius:var(--r-ctl,12px);padding:8px 10px;background:var(--warn-bg);color:var(--warn-fg);font-size:calc(13px * var(--ts,1))}
.sp-nota{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub)}
.sp-riga{display:flex;gap:8px;flex-wrap:wrap}
.sp-riga input{flex:1;min-width:0}
`;

export const NOTA = "Lio cerca e aggiunge al carrello. Non paga e non inserisce password o codici: il login e il pagamento li fai tu.";
export const TESTO_FINALE = "Apri il carrello e paga tu.";
const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

export const eur = (c) => { const n = Math.round(Number(c) || 0); return (n < 0 ? "-" : "") + Math.floor(Math.abs(n) / 100) + "," + String(Math.abs(n) % 100).padStart(2, "0") + " €"; };

/* testa della spesa in corso: avatar con anello che gira, frase, passo N di M e barra (dati gia' nello stato) */
export function testaSpesa(h, st) {
  const n = Number(st && st.fase_n) || 0, tot = Number(st && st.fasi_tot) || 5;
  const frase = String((st && st.riga_stato) || "").split("\u00b7")[0].trim() || "Preparo la spesa";
  const NS = "http://www.w3.org/2000/svg";
  const el = (nome, a) => { const e = document.createElementNS(NS, nome); for (const k in a) e.setAttribute(k, a[k]); return e; };
  const sv = el("svg", { viewBox: "0 0 96 96", role: "img", "aria-label": "Lio al lavoro" });
  sv.appendChild(el("circle", { class: "anello", cx: "48", cy: "48", r: "45", fill: "var(--av-bg,#143B38)", stroke: "var(--accent,#4FB8A8)", "stroke-width": "4", "stroke-dasharray": "70 30" }));
  sv.appendChild(el("circle", { cx: "48", cy: "48", r: "38", fill: "var(--av-mid,#2C6B64)" }));
  sv.appendChild(el("path", { d: "M38 30v34h22", fill: "none", stroke: "#F4FBFA", "stroke-width": "7", "stroke-linecap": "round", "stroke-linejoin": "round" }));
  sv.appendChild(el("circle", { cx: "63", cy: "33", r: "4", fill: "#F4FBFA" }));
  const av = h("div", { class: "av" }); av.appendChild(sv);
  const t = h("div", { class: "t" }, h("b", { text: frase }), h("span", { text: (n ? "Passo " + n + " di " + tot + " \u00b7 " : "") + "lo faccio io, tu intanto vai pure" }));
  const barra = h("div", { class: "sp-prog", role: "progressbar", "aria-label": "Avanzamento della spesa", "aria-valuemin": "0", "aria-valuemax": String(tot), "aria-valuenow": String(n) },
    h("i", { style: "width:" + Math.round((n / tot) * 100) + "%" }));
  return [h("div", { class: "sp-testa", role: "status" }, av, t), barra];
}

/* riga di stato dell'Assistente: «🛒 Cerco le offerte · 2/5» (vuota se non c'e' una spesa attiva) */
export function testoPillSpesa(st) {
  const t = st && typeof st.riga_stato === "string" ? st.riga_stato.trim() : "";
  return t ? "🛒 " + t.slice(0, 60) : "";
}

/* «fai la spesa», «spesa assistita», «cosa devo comprare da Esselunga» */
export function rilevaSpesa(testo) {
  const t = String(testo || "").trim();
  if (t.length < 6 || t.length > 120 || /\d[\d\s-]{11,}\d/.test(t)) return false;
  return /\b(?:spesa\s+assistita|(?:facciamo|fai|fammi|prepara\w*|organizza\w*)\s+(?:la\s+)?spesa|lista\s+della\s+spesa\s+(?:dall.|da\s+)inventario|spesa\s+(?:da|dall.)\s*inventario|spesa\s+(?:da|su)\s+esselunga)\b/i.test(t);
}

/* frasi per correggere la spesa gia' avviata: «togli X», «sostituisci X con Y», «dammi le opzioni per X», «aggiungi X», «fatto», criteri */
export function rilevaCorrezione(testo) {
  const t = String(testo || "").trim();
  if (t.length < 4 || t.length > 160 || /\d[\d\s-]{11,}\d/.test(t)) return false;
  return /^(?:lio[,:]?\s*)?(?:togli|rimuovi|elimina|sostituisci|cambia|dammi\s+(?:le\s+)?(?:altre\s+)?opzioni|mostrami\s+(?:le\s+)?opzioni|aggiungi|metti|fatto$|riepilogo$|solo\s+offerte|ordina\s+per|preferisco|niente\s+|senza\s+)/i.test(t);
}

/* prodotti spuntati (nomi) dalla lista da inventario + eventuali aggiunte scritte a mano */
export function nomiSelezionati(voci, spunte, extra) {
  const out = [];
  (voci || []).forEach((v) => { if (spunte && spunte.has(v.id) && v.nome) out.push(String(v.nome)); });
  String(extra || "").split(/[,;\n]/).map((x) => x.trim()).filter((x) => x.length >= 2).forEach((x) => { if (!out.some((o) => o.toLowerCase() === x.toLowerCase())) out.push(x); });
  return out.slice(0, 40);
}

export const ETICHETTA_MOTIVO = { "finito": "finito", "sotto scorta": "sotto scorta" };

/* «Da inventario: cosa aggiungo?» — card a spunte; Conferma (o «fatto») avvia. opz.dopo(vista) riceve la spesa preparata. */
export function schedaInventario(p, h, box, d, opz) {
  const dire = (opz && opz.dire) || (() => {});
  const voci = (d && d.voci) || [];
  const spunte = new Set(voci.filter((v) => v.selezionato).map((v) => v.id));
  const radice = h("div", { class: "sp-box" });
  radice.appendChild(h("div", { class: "eyebrow", text: (d && d.titolo) || "Da inventario: cosa aggiungo?" }));
  if (d && d.testo) radice.appendChild(h("div", { class: "sp-nota", text: d.testo }));
  const extra = h("input", { class: "ag-campo", type: "text", "aria-label": "Aggiungi altro alla spesa", placeholder: "Altro da aggiungere (separa con la virgola)", autocomplete: "off" });
  const conferma = h("button", { class: "btn primary" }, "Conferma");
  const quante = new Map();   // id -> quantita' (1 se non tocchi - e +)
  const righe = voci.map((v) => {
    const r = h("button", { class: "ch-card", "aria-pressed": spunte.has(v.id) ? "true" : "false", "aria-label": v.nome + ", " + (v.motivo || "") },
      h("span", { class: "ck", "aria-hidden": "true", text: "✓" }),
      h("span", { class: "m" }, h("span", { class: "tt", text: v.nome }), h("span", { class: "ss", text: ETICHETTA_MOTIVO[v.motivo] || v.motivo || "" })));
    r.addEventListener("click", () => { if (spunte.has(v.id)) spunte.delete(v.id); else spunte.add(v.id); r.setAttribute("aria-pressed", spunte.has(v.id) ? "true" : "false"); });
    const num = h("span", { class: "n", "aria-live": "polite", text: "1" });
    const cambia = (d) => {
      const q = Math.min(20, Math.max(1, (quante.get(v.id) || 1) + d));
      quante.set(v.id, q); num.textContent = String(q);
      spunte.add(v.id); r.setAttribute("aria-pressed", "true");
    };
    const meno = h("button", { class: "btn plain", type: "button", "aria-label": "Uno in meno: " + v.nome, onclick: () => cambia(-1) }, "\u2212");
    const piu = h("button", { class: "btn plain", type: "button", "aria-label": "Uno in pi\u00f9: " + v.nome, onclick: () => cambia(1) }, "+");
    radice.appendChild(h("div", { class: "sp-qta", style: "display:flex;align-items:center;gap:8px" }, r, meno, num, piu));
    r.style && (r.style.flex = "1");
    return r;
  });
  radice.appendChild(extra);
  const via = async () => {
    const nomi = nomiSelezionati(voci, spunte, extra.value);
    if (!nomi.length) { dire("Spunta almeno un prodotto."); return; }
    conferma.disabled = true;
    const qta = {};
    voci.forEach((v) => { if (spunte.has(v.id) && quante.get(v.id) > 1) qta[v.nome] = quante.get(v.id); });
    try { const st = await p.call("acquisti_spesa_avvia", Object.keys(qta).length ? { nomi, qta } : { nomi }); if (opz && opz.dopo) opz.dopo(st); }
    catch (e) { dire((e && e.message) || "Non riesco ad avviare la spesa."); }
    conferma.disabled = false;
  };
  conferma.addEventListener("click", via);
  radice.appendChild(h("div", { class: "sp-riga" }, conferma));
  radice.appendChild(h("div", { class: "sp-nota", text: NOTA }));
  box.appendChild(radice);
  return { radice, righe, spunte, conferma: via };
}

/* «Scegli: A / B / C» per un prodotto */
export function schedaScelta(p, h, box, v, opz) {
  const dire = (opz && opz.dire) || (() => {});
  const c = h("div", { class: "sp-voce" }, h("div", { class: "tt", text: v.nome }));
  if (v.stato === "senza_risultati" || !(v.opzioni || []).length) c.appendChild(h("div", { class: "sp-nota", text: "Non trovo niente per questo criterio." }));
  (v.opzioni || []).forEach((o) => {
    const scelta = v.scelta === o.id;
    const b = h("button", { class: "sp-opz", "aria-pressed": scelta ? "true" : "false", "aria-label": "Scegli " + o.lettera + ": " + o.nome + ", " + eur(o.prezzo) },
      h("span", { class: "l", text: o.lettera }),
      h("span", { class: "m" }, h("span", { class: "n", text: o.nome + (o.quantita_txt ? " · " + o.quantita_txt : "") }), h("span", { class: "e", text: o.spiegazione || "" })),
      h("span", { class: "p", text: eur(o.prezzo) }));
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { const st = await p.call("acquisti_spesa_scegli", { voce: v.id, opzione: o.lettera }); if (opz && opz.dopo) opz.dopo(st); }
      catch (e) { dire((e && e.message) || "Non riesco ad aggiungerlo."); }
      b.disabled = false;
    });
    c.appendChild(b);
  });
  const altri = h("button", { class: "btn plain" }, "Altre opzioni");
  altri.addEventListener("click", async () => {
    try { const st = await p.call("acquisti_spesa_opzioni", { voce: v.id, altri: true }); if (opz && opz.dopo) opz.dopo(st); }
    catch (e) { dire((e && e.message) || "Non ho altre opzioni."); }
  });
  const togli = h("button", { class: "btn plain" }, "Togli");
  togli.addEventListener("click", async () => {
    try { const st = await p.call("acquisti_spesa_togli", { voce: v.id }); if (opz && opz.dopo) opz.dopo(st); }
    catch (e) { dire((e && e.message) || "Non riesco a toglierlo."); }
  });
  c.appendChild(h("div", { class: "sp-riga" }, altri, togli));
  box.appendChild(c);
  return c;
}

/* carrello preparato: totale parziale e pezzi (si aggiorna a ogni modifica), poi riepilogo finale */
export function schedaCarrello(p, h, box, st, opz) {
  const dire = (opz && opz.dire) || (() => {});
  const c = (st && st.carrello) || { pezzi: 0, totale: 0, risparmio: 0, righe: [] };
  const t = h("div", { class: "sp-tot", role: "status", "aria-live": "polite" },
    h("div", { class: "g", text: eur(c.totale) }),
    h("div", { class: "sp-nota", text: c.pezzi + (c.pezzi === 1 ? " pezzo" : " pezzi") + " nel carrello · totale parziale" + (c.risparmio ? " · risparmio " + eur(c.risparmio) : "") }));
  (c.righe || []).forEach((r) => t.appendChild(h("div", { class: "sp-nota", text: r.qta + " × " + r.nome + " · " + eur(r.importo) })));
  box.appendChild(t);
  (st && st.avvisi || []).forEach((a) => box.appendChild(h("div", { class: "sp-avv", text: a })));
  if (st && st.errore) box.appendChild(h("div", { class: "sp-avv", text: st.errore }));
  if (st && st.stato === "riepilogo") {
    box.appendChild(h("div", { class: "sp-fin", text: st.testo_finale || TESTO_FINALE }));
  } else if (c.pezzi > 0) {
    const r = h("button", { class: "btn primary" }, "Fatto: mostra il riepilogo");
    r.addEventListener("click", async () => {
      r.disabled = true;
      try { const s2 = await p.call("acquisti_spesa_riepilogo"); if (opz && opz.dopo) opz.dopo(s2); }
      catch (e) { dire((e && e.message) || "Non riesco a verificare il carrello."); }
      r.disabled = false;
    });
    box.appendChild(h("div", { class: "sp-riga" }, r));
  }
  return t;
}

/* L'insieme: se non c'e' una spesa in corso propone la lista da inventario; altrimenti opzioni, carrello e criteri. */
export function montaSpesa(p, h, box, opz) {
  const dire = (opz && opz.dire) || (() => {});
  const radice = h("div", { class: "sp-box" });
  box.appendChild(radice);
  const disegna = (st) => {
    vuota(radice);
    const o = { dire, dopo: (s2) => { if (s2 && typeof s2 === "object") disegna(s2); else ricarica(); } };
    radice.appendChild(h("div", { class: "eyebrow", text: "Spesa Esselunga" }));
    if (st.stato === "lavoro") testaSpesa(h, st).forEach((x) => radice.appendChild(x));
    (st.voci || []).forEach((v) => schedaScelta(p, h, radice, v, o));
    schedaCarrello(p, h, radice, st, o);
    if (st.stato !== "riepilogo") {
      const crit = h("div", { class: "sp-riga" });
      [["Prezzo al chilo", "prezzo al chilo"], ["Solo offerte", "solo offerte"]].forEach(([et, frase]) => {
        const b = h("button", { class: "btn plain" }, et);
        b.addEventListener("click", async () => { try { disegna(await p.call("acquisti_spesa_criterio", { frase })); } catch (e) { dire((e && e.message) || "Non riesco a cambiare il criterio."); } });
        crit.appendChild(b);
      });
      radice.appendChild(crit);
      radice.appendChild(h("div", { class: "sp-nota", text: "Criterio: " + (st.criterio_txt || "prezzo al chilo") }));
    }
    const frase = h("input", { class: "ag-campo", type: "text", "aria-label": "Correggi la spesa", placeholder: "Es. togli le vitasnelle · aggiungi detergente intimo", autocomplete: "off" });
    const ok = h("button", { class: "btn plain" }, "Applica");
    ok.addEventListener("click", async () => {
      const f = String(frase.value || "").trim();
      if (!f) return;
      try { const r = await p.call("acquisti_spesa_frase", { frase: f }); frase.value = ""; if (r && r.spesa) disegna(r.spesa); else dire((r && r.messaggio) || "Fatto."); }
      catch (e) { dire((e && e.message) || "Non riesco ad applicarlo."); }
    });
    radice.appendChild(h("div", { class: "sp-riga" }, frase, ok));
    const chiudi = h("button", { class: "btn plain" }, "Chiudi la spesa");
    chiudi.addEventListener("click", async () => {
      const si = p._conferma ? await p._conferma({ titolo: "Chiudere la spesa?", conferma: "Chiudi", pericolo: true, testo: "Scarto la lista. Il carrello nel negozio non lo tocco." }) : true;
      if (si) try { await p.call("acquisti_spesa_chiudi", { conferma: true }); ricarica(); } catch (e) { dire((e && e.message) || "Non riesco a chiuderla."); }
    });
    radice.appendChild(h("div", { class: "sp-riga" }, chiudi));
    radice.appendChild(h("div", { class: "sp-nota", text: NOTA }));
  };
  const proponi = async () => {
    vuota(radice);
    let d = null;
    try { d = await p.call("acquisti_spesa_inventario"); } catch (e) { dire((e && e.message) || "L'inventario non risponde adesso."); return; }
    schedaInventario(p, h, radice, d, { dire, dopo: (s2) => { if (s2 && typeof s2 === "object") disegna(s2); } });
  };
  const ricarica = async () => {
    let st = null;
    try { st = await p.call("acquisti_spesa_stato"); } catch (e) { st = null; }
    if (st && ["lavoro", "scelta", "riepilogo"].includes(st.stato) && (st.voci || []).length) disegna(st);
    else { if (st && st.errore) dire(st.errore); proponi(); }
  };
  ricarica();
  return { radice, ricarica };
}
