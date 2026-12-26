/* Lavori partiti dalla chat (interruttore `lavori_chat`): schede da approvare nel thread e risultati nella stessa conversazione.
   L'avanzamento lo mostra gia' la card di stato (lio_extra_stato.js): qui non si ripete.
   monta(p, h, opz): opz = { log, lista(), tid(), vivo(), ridisegna(), intervallo }. Con l'interruttore spento non fa niente. */

export const CSS = `
.lv-box{display:flex;flex-direction:column;gap:8px;margin:6px 14px}
.lv-box:empty{display:none}
.lv-card{border:1px solid var(--accent);border-radius:var(--r-card,24px);background:var(--card);color:var(--text);padding:12px 14px;display:flex;flex-direction:column;gap:6px}
.lv-card p{margin:0;font-size:calc(14px * var(--ts,1));line-height:20px;white-space:pre-wrap;overflow-wrap:anywhere}
.lv-card p.lv-t{font-weight:700}
.lv-card p.lv-s{color:var(--sub);font-size:calc(13px * var(--ts,1))}
.lv-card textarea{min-height:64px;width:100%;box-sizing:border-box}
.lv-az{display:flex;flex-wrap:wrap;gap:8px}
`;

/* Aggiunge ai messaggi mostrati i risultati non ancora presenti (con la richiesta, se l'app era stata chiusa). */
export function unisciConsegne(lista, consegne) {
  let nuovi = 0;
  for (const c of consegne || []) {
    if (!c || !c.lavoro || lista.some((m) => m.lavoro === c.lavoro)) continue;
    if (c.richiesta && !lista.some((m) => m.da === "io" && m.testo === c.richiesta)) lista.push({ da: "io", testo: c.richiesta });
    lista.push({ da: "ai", testo: c.testo, lavoro: c.lavoro });
    nuovi++;
  }
  return nuovi;
}

export function scheda(p, h, s, dopo) {
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const box = h("div", { class: "lv-card", role: "group", "aria-label": "Da approvare: " + s.cosa },
    h("p", { class: "lv-t", text: s.cosa }),
    h("p", { class: "lv-s", text: "Verso: " + s.verso }),
    h("p", { text: s.contenuto }),
    s.nota ? h("p", { class: "lv-s", text: s.nota }) : null);
  const az = h("div", { class: "lv-az" });
  box.appendChild(az);
  const bottone = (t, fn, cls) => {
    const b = h("button", { type: "button", class: "btn " + (cls || "plain") }, t);
    b.addEventListener("click", async () => {
      b.disabled = true;
      try { await fn(); } catch (e) { dire((e && e.message) || "Non riesco adesso."); }
      b.disabled = false;
    });
    az.appendChild(b);
    return b;
  };

  if (s.tipo === "lavoro") {
    const rispondi = async (risposta, extra) => {
      const r = await p.call("lavori_chat_rispondi", Object.assign({ id: s.id, risposta, conferma: true }, extra || {}));
      if (r && r.testo) dire(r.testo);
      await dopo(risposta === "approva" && r && r.testo);
    };
    bottone("Approva", () => rispondi("approva"), "primary");
    let campo = null;
    bottone("Modifica", async () => {
      if (!campo) { campo = h("textarea", { class: "field", "aria-label": "Testo del lavoro" }); campo.value = s.testo; box.insertBefore(campo, az); return; }
      await rispondi("modifica", { testo: campo.value });
    });
    bottone("No", () => rispondi("no"));
    return box;
  }

  /* proposta nata da un compito: si approva con i comandi di sempre, e si esegue solo quello che vedi */
  const no = async () => { await p.call("proposta_rifiuta", { id: s.id, conferma: true }); await dopo(); };
  if (!s.solo_no) {
    const campi = {};
    const approva = async () => {
      const mie = {};
      for (const k of Object.keys(campi)) mie[k] = typeof s.args[k] === "number" ? Number(String(campi[k].value).replace(",", ".")) : campi[k].value;
      if (Object.values(mie).some((v) => typeof v === "number" && !Number.isFinite(v))) throw new Error("Controlla i numeri.");
      const r = await p.call("proposta_approva", { id: s.id, conferma: true });
      const d = r && r.da_eseguire;
      if (d && d.comando) { await p.call(d.comando, Object.assign({}, d.args || {}, mie, { conferma: true })); dire("Fatto."); }
      else dire("Approvata.");
      await dopo();
    };
    bottone("Approva", approva, "primary");
    const modificabili = Object.keys(s.args || {}).filter((k) => ["string", "number"].includes(typeof s.args[k]));
    if (modificabili.length) {
      const b = bottone("Modifica", async () => {
        for (const k of modificabili) {
          const c = h("input", { class: "field", "aria-label": k });
          c.value = String(s.args[k]);
          campi[k] = c;
          box.insertBefore(h("label", {}, h("p", { class: "lv-s", text: k }), c), az);
        }
        b.hidden = true;
      });
    }
  }
  bottone("No", no);
  return box;
}

export function monta(p, h, o) {
  const box = h("div", { class: "lv-box" });
  o.log.appendChild(box);
  let timer = null, firma = "", fermo = false;
  const svuota = () => { while (box.firstChild) box.removeChild(box.firstChild); };
  const attendi = () => { clearTimeout(timer); if (!fermo) timer = setTimeout(giro, o.intervallo || 4000); };
  const dopo = async (testo) => {
    if (testo) o.lista().push({ da: "ai", testo });
    firma = "";
    await giro();
    o.ridisegna();
  };
  async function giro() {
    if (fermo || !o.vivo()) { fermo = true; clearTimeout(timer); return; }
    const tid = o.tid();
    let d = null;
    try { d = await p.call("lavori_chat_stato", { thread: tid }); } catch (e) { d = null; }
    if (d && d.attivo === false) { fermo = true; svuota(); clearTimeout(timer); return; }
    if (d && tid === o.tid()) {
      const nuovi = unisciConsegne(o.lista(), d.consegne);
      const f = JSON.stringify([tid, d.schede, d.uscite]);
      if (f !== firma) {      // ridisegno solo se cambia: cosi' non perdi cio' che stai modificando
        firma = f;
        svuota();
        for (const s of d.schede || []) box.appendChild(scheda(p, h, s, dopo));
        if (o.consenso) for (const u of d.uscite || []) box.appendChild(o.consenso(u, dopo));
      }
      if (nuovi) o.ridisegna();
    }
    attendi();
  }
  giro();
  return { giro, ferma() { fermo = true; clearTimeout(timer); } };
}
