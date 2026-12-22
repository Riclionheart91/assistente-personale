/* Richiami di Lio: cose che Lio tiene d'occhio nel tempo (anche ad app chiusa) e ti segnala quando cambiano.
   Esempi: «avvisami se il prezzo di X scende sotto 40 €», «dimmi quando arriva il pacco», «avvisami se la bolletta non è pagata entro il 10».
   Un richiamo LEGGE soltanto: non compra, non paga, non scrive. Se questo modulo manca, il resto di Lio funziona lo stesso.
   Due ingressi: moduloRichiami(p, h, box, opz) = scheda «Richiami» dell'Assistente;  installa(p, W) = badge in Chat per i richiami scattati. */

export const CSS = `
.ri-nota{font-size:calc(12px * var(--ts,1));line-height:16px;color:var(--sub);padding:0 4px}
.ri-stato{display:inline-block;font-size:12px;font-weight:700;border-radius:var(--r-pill);padding:2px 8px;background:var(--chip);color:var(--chip-fg)}
.ri-stato.attivo{background:var(--ok-bg);color:var(--ok-fg)}
.ri-stato.scattato{background:var(--accent);color:var(--on-accent,#fff)}
.ri-stato.pausa,.ri-stato.scaduto{background:var(--warn-bg);color:var(--warn-fg)}
.ri-nuovo{display:flex;flex-direction:column;gap:8px;padding:12px 16px;background:var(--card);border-radius:var(--r-card)}
.ri-lista{display:flex;flex-direction:column;border-radius:var(--r-card);background:var(--card);overflow:hidden;overflow:clip}
.ri-card{display:flex;flex-direction:column;gap:6px;padding:12px 16px;border-bottom:1px solid var(--sep)}
.ri-card:last-child{border-bottom:none}
.ri-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;font-size:calc(14px * var(--ts,1));color:var(--sub);background:var(--card);border-radius:var(--r-card)}
.ri-badge{position:absolute;left:14px;right:14px;top:calc(env(safe-area-inset-top,0px) + 52px);z-index:8;display:flex;align-items:center;gap:10px;min-height:44px;border:none;border-radius:var(--r-ctl);padding:8px 14px;background:var(--accent);color:var(--on-accent,#fff);font:inherit;font-weight:650;text-align:left;box-shadow:0 4px 16px rgba(0,0,0,.3)}
.ri-badge[hidden]{display:none}
`;

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

export const STATI = { attivo: "Attivo", pausa: "In pausa", scattato: "Scattato", scaduto: "Scaduto" };
export const NOTA = "Lio guarda per te e ti richiama quando cambia qualcosa, anche ad app chiusa. Legge soltanto: non compra, non paga e non scrive. Al massimo 20 richiami attivi, mai più spesso di ogni 30 minuti.";
export const ESEMPIO = "avvisami se il prezzo di cuffie scende sotto 40 € https://…";
const CARTA = /\d[\d\s-]{11,}\d/;

export function frequenza(min) {
  const m = Number(min) || 0;
  if (m < 120) return "ogni " + m + " min";
  if (m < 2880) return "ogni " + Math.round(m / 60) + " ore";
  return "ogni " + Math.round(m / 1440) + " giorni";
}

export function quando(iso, ora) {
  if (!iso) return "mai";
  const d = new Date(iso), n = ora ? new Date(ora) : new Date();
  if (isNaN(d)) return "mai";
  const hh = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  const g = (x) => x.getFullYear() * 400 + x.getMonth() * 32 + x.getDate();
  if (g(d) === g(n)) return "oggi alle " + hh;
  if (g(d) === g(n) - 1) return "ieri alle " + hh;
  return d.getDate() + "/" + (d.getMonth() + 1) + " " + hh;
}

const euro = (x) => x.toFixed(2).replace(".", ",") + " €";
/* «38,90 €» per prezzi, saldi e bollette; numero semplice per il resto; testo breve com'è */
export function valoreTesto(v) {
  const x = v && v.ultimo_valore;
  if (x === null || x === undefined || x === "") return "";
  if (typeof x === "number") return ["web", "wallet", "bolletta"].includes(v.fonte) ? euro(x) : String(x).replace(".", ",");
  return String(x).slice(0, 40);
}

export function ultimaLettura(v, ora) {
  if (!v.ultimo_controllo) return "Non ancora controllato";
  const val = valoreTesto(v);
  return "Ultima lettura " + quando(v.ultimo_controllo, ora) + (val ? " · " + val : "") + (v.ultimo_esito ? " · " + v.ultimo_esito : "");
}

/* la frase scritta dall'utente: mai con numeri lunghi (carte, IBAN) */
export function fraseValida(t) {
  const s = String(t || "").trim();
  return s.length >= 8 && s.length <= 220 && !CARTA.test(s) && !/\biban\b|\bcvv\b|password/i.test(s);
}

export const argsFrase = (t) => ({ frase: String(t || "").trim() });

/* la frase in chat suona come un richiamo? (usata dalla chat per proporre la carta «Tieni d'occhio») */
export function sembraRichiamo(t) {
  const s = String(t || "");
  return /\b(?:avvisami|dimmi|fammi sapere|tienimi aggiornato)\b/i.test(s) && /\b(?:prezzo|scende|sotto|pacco|spedizione|bolletta|entro il|non è pagat|manca|finisce)\b/i.test(s);
}

/* carta nella chat quando scrivi «avvisami se il prezzo... / dimmi quando arriva il pacco»: anteprima e conferma, poi crea. Ritorna true se ha proposto. */
export function proponiRichiamo(p, h, slot, testo, dire, dopo) {
  vuota(slot);
  if (!sembraRichiamo(testo) || !fraseValida(testo)) return false;
  const ck = h("span", { class: "ck", "aria-hidden": "true", text: "✓" });
  const c = h("button", { class: "ch-card", "aria-pressed": "false", "aria-label": "Tieni d'occhio nel tempo" }, ck,
    h("span", { class: "m" }, h("span", { class: "tt", text: "🔔 Richiamami quando cambia" }),
      h("span", { class: "ss", text: "Ti mostro cosa controllerei, poi confermi tu. Leggo soltanto." })));
  c.addEventListener("click", async () => {
    if (c.getAttribute("aria-pressed") === "true") return;
    c.setAttribute("aria-pressed", "true");
    try {
      const a = await p.call("osservatori_crea", { ...argsFrase(testo), anteprima: true });
      const avvisi = ((a && a.avvisi) || []).join(" ");
      const si = await p._conferma({ titolo: "Tenere d'occhio?", conferma: "Sì, richiamami", testo: ((a && a.frase) || "Controllo e ti richiamo.") + (avvisi ? " " + avvisi : "") });
      if (si) { const r = await p.call("osservatori_crea", { ...argsFrase(testo), conferma: true }); if (dire) dire("Fatto. " + ((r && r.frase) || "")); if (dopo) dopo(); }
    } catch (e) { if (dire) dire((e && e.message) || "Non riesco."); }
    c.setAttribute("aria-pressed", "false");
  });
  slot.appendChild(c);
  return true;
}

export function moduloRichiami(p, h, box, opz) {
  opz = opz || {};
  const dire = opz.dire || (() => {});
  const radice = h("div", { class: "ag-sec" });
  const nuovo = h("div", { class: "ri-nuovo" });
  const corpo = h("div", { class: "ri-corpo" });
  radice.appendChild(nuovo); radice.appendChild(corpo);
  radice.appendChild(h("div", { class: "ri-nota", text: NOTA }));
  box.appendChild(radice);

  const campo = h("input", { class: "ag-campo", type: "text", "aria-label": "Cosa vuoi tenere d'occhio", placeholder: ESEMPIO, autocomplete: "off" });
  const crea = h("button", { class: "btn" }, "Crea da frase");
  crea.addEventListener("click", async () => {
    const f = campo.value;
    if (!fraseValida(f)) { dire("Scrivi cosa vuoi tenere d'occhio, senza dati di carte o password."); return; }
    crea.disabled = true;
    try {
      const a = await p.call("osservatori_crea", { ...argsFrase(f), anteprima: true });
      const avvisi = ((a && a.avvisi) || []).join(" ");
      const si = await p._conferma({ titolo: "Tenere d'occhio?", conferma: "Sì, richiamami", testo: ((a && a.frase) || "Controllo e ti richiamo.") + (avvisi ? " " + avvisi : "") });
      if (si) {
        const r = await p.call("osservatori_crea", { ...argsFrase(f), conferma: true });
        campo.value = "";
        dire("Fatto. " + ((r && r.frase) || ""));
        disegna();
      }
    } catch (e) { dire((e && e.message) || "Non riesco a crearlo."); }
    crea.disabled = false;
  });
  nuovo.appendChild(h("div", { class: "ag-t", text: "Cosa devo tenere d'occhio?" }));
  nuovo.appendChild(campo);
  nuovo.appendChild(h("div", { class: "ag-btns" }, crea));

  async function disegna() {
    vuota(corpo);
    let d;
    try { d = await p.call("osservatori_elenca"); } catch (e) {
      corpo.appendChild(h("div", { class: "ri-vuoto", text: "Non riesco a leggere i richiami adesso." }));
      const r = h("button", { class: "btn plain" }, "Riprova");
      r.addEventListener("click", () => disegna());
      corpo.appendChild(h("div", { class: "ag-btns" }, r));
      return;
    }
    const voci = (d && d.richiami) || [];
    if (!voci.length) {
      corpo.appendChild(h("div", { class: "ri-vuoto", text: "Nessun richiamo. Scrivi qui sopra cosa vuoi tenere d'occhio, per esempio «avvisami se la bolletta della luce non è pagata entro il 10»." }));
      return;
    }
    const lista = h("div", { class: "ri-lista" });
    voci.forEach((v) => {
      const bt = [];
      if (v.stato !== "scaduto") {
        const ora = h("button", { class: "btn plain" }, "Controlla ora");
        ora.addEventListener("click", async () => {
          ora.disabled = true;
          try { const r = await p.call("osservatori_esegui_ora", { id: v.id }); dire((r && r.esito) || "Fatto."); disegna(); } catch (e) { dire((e && e.message) || "Non riesco."); ora.disabled = false; }
        });
        bt.push(ora);
        const att = v.stato === "attivo";
        const pr = h("button", { class: "btn plain" }, att ? "Pausa" : "Riprendi");
        pr.addEventListener("click", async () => {
          try { await p.call(att ? "osservatori_pausa" : "osservatori_riprendi", { id: v.id }); disegna(); } catch (e) { dire((e && e.message) || "Non riesco."); }
        });
        bt.push(pr);
      }
      const el = h("button", { class: "btn plain" }, "Elimina");
      el.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: "Togliere il richiamo?", conferma: "Elimina", pericolo: true, testo: v.titolo });
        if (si) try { await p.call("osservatori_elimina", { id: v.id, conferma: true }); disegna(); } catch (e) { dire((e && e.message) || "Non riesco."); }
      });
      bt.push(el);
      lista.appendChild(h("div", { class: "ri-card" },
        h("div", { class: "ag-t", text: v.titolo }),
        h("div", { class: "ag-s" }, h("span", { class: "ri-stato " + v.stato, text: STATI[v.stato] || v.stato }), " " + (v.fonte_nome || "") + " · " + frequenza(v.ogni_min)),
        h("div", { class: "ag-s", text: v.descrizione || "" }),
        h("div", { class: "ag-s", text: ultimaLettura(v, d.ora) }),
        h("div", { class: "ag-btns" }, bt)));
    });
    corpo.appendChild(lista);
    if (d.da_vedere) p.call("osservatori_visti", {}).catch(() => {});      // aperta la scheda: il badge in Chat si spegne
  }

  disegna();
  return disegna;
}

/* ---- badge in Chat: «N richiami scattati». Ogni pezzo e' isolato: se qualcosa va storto, Lio funziona lo stesso. ---- */
export function testoBadge(n) { return n === 1 ? "1 richiamo scattato" : n + " richiami scattati"; }

export function installa(p, W) {
  if (!p || !p._app || !W || !W.document) return;
  const doc = W.document;
  const b = doc.createElement("button");
  b.className = "ri-badge"; b.hidden = true; b.setAttribute("aria-label", "Apri i richiami scattati");
  b.addEventListener("click", () => { p._agTipo = "richiami"; if (p._apriAssistente) p._apriAssistente(); });
  p._app.appendChild(b);
  let n = 0;
  const mostra = () => { b.hidden = !(n > 0 && p._tab === "chat" && !p._showSettings); if (!b.hidden) b.textContent = "🔔 " + testoBadge(n); };
  const leggi = async () => {
    try {
      if (doc.visibilityState === "hidden") return;
      const d = await p.call("osservatori_elenca");
      n = (d && d.da_vedere) || 0;
    } catch (e) { n = 0; }
    mostra();
  };
  if (typeof p._go === "function") {
    const orig = p._go.bind(p);
    p._go = (t) => { const r = orig(t); try { mostra(); } catch (e) { /* ok */ } return r; };
  }
  setTimeout(leggi, 4000);
  W.setInterval(leggi, 120000);
}
