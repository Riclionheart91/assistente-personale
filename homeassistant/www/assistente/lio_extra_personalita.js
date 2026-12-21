/* Personalita' di Lio: nome, tono, lingua, proattivita'. Cambia solo il modo di parlare: conferme, permessi e privacy restano uguali. */

export const CSS = `
.pe-box{display:flex;flex-direction:column;gap:10px}
.pe-box label{display:flex;flex-direction:column;gap:4px;font-size:calc(13px * var(--ts,1));color:var(--sub)}
.pe-box input,.pe-box select{min-height:44px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:0 12px}
.pe-an{border-radius:var(--r-ctl);background:var(--field);padding:10px 12px;font-size:calc(14px * var(--ts,1));line-height:20px;color:var(--text);overflow-wrap:anywhere}
.pe-az{display:flex;flex-wrap:wrap;gap:8px}.pe-az .btn{min-height:44px}
`;

export const TONI = { breve: "Breve", discorsivo: "Discorsivo", formale: "Formale", amichevole: "Amichevole" };
export const PROATTIVITA = { silenzioso: "Silenzioso", normale: "Normale", proattivo: "Proattivo" };

/* il saluto personalizzato: se il server non risponde si usa quello di sempre */
export function saluto(cfg, base, nomeUtente) {
  const c = cfg || {};
  const n = c.soprannome || nomeUtente || "";
  return (c.saluto || base) + (n ? ", " + n : "");
}

/* valori da inviare: solo i campi della personalita', mai altro */
export function campi(v) {
  const o = {};
  for (const k of ["nome", "tono", "lingua", "proattivita", "saluto", "soprannome"]) if (v && v[k] !== undefined) o[k] = String(v[k]);
  return o;
}

export function monta(p, h, box) {
  p.call("personalita_stato", {}).then((s) => {
    const cfg = Object.assign({}, s.config);
    const an = h("div", { class: "pe-an", "aria-live": "polite" });
    const campo = (k, etichetta, el) => h("label", {}, etichetta, el);
    const testo = (k, max) => { const e = h("input", { type: "text", maxlength: String(max), value: cfg[k] || "" }); e.addEventListener("input", () => { cfg[k] = e.value; }); return e; };
    const scelta = (k, voci) => { const e = h("select", {}, ...Object.entries(voci).map(([v, t]) => h("option", { value: v, text: t }))); e.value = cfg[k]; e.addEventListener("change", () => { cfg[k] = e.value; }); return e; };
    const lingue = Object.fromEntries(Object.entries(s.lingue || {}).map(([k, v]) => [k, v[0].toUpperCase() + v.slice(1)]));
    const anteprima = () => p.call("personalita_anteprima", campi(cfg)).then((r) => { an.textContent = r.saluto + " · " + r.esempio; }, (e) => { an.textContent = (e && e.message) || "Valore non valido."; });
    box.appendChild(h("div", { class: "pe-box" },
      campo("nome", "Nome di Lio", testo("nome", 20)), campo("soprannome", "Come ti chiama", testo("soprannome", 20)),
      campo("saluto", "Saluto (vuoto = quello normale)", testo("saluto", 40)),
      campo("tono", "Tono", scelta("tono", TONI)), campo("lingua", "Lingua delle risposte dell'IA", scelta("lingua", lingue)),
      campo("proattivita", "Proattività", scelta("proattivita", PROATTIVITA)), an,
      h("div", { class: "pe-az" },
        h("button", { class: "btn", onclick: anteprima }, "Anteprima"),
        h("button", { class: "btn primaria", onclick: async () => { if (await p._conferma({ titolo: "Salvare la personalità?", conferma: "Salva", testo: "Cambia solo il modo di parlare: conferme, permessi e privacy restano uguali." })) p.call("personalita_imposta", Object.assign(campi(cfg), { conferma: true })).then(() => p._toast("Salvato."), (e) => p._toast((e && e.message) || "Non salvato.")); } }, "Salva"),
        h("button", { class: "btn", onclick: async () => { if (await p._conferma({ titolo: "Tornare alla personalità predefinita?", conferma: "Ripristina" })) p.call("personalita_ripristina", { conferma: true }).then(() => p._toast("Ripristinata."), () => {}); } }, "Ripristina"))));
    anteprima();
  }, () => {});
}
