/* Archivio in rete (SMB) di Lio: la cartella condivisa sul Raspberry (add-on Samba) che Lio LEGGE come archivio.
   Mostra se risponde, lo spazio, la cartella usata e quanti file ha in indice; permette di cercare per nome, sfogliare, leggere il testo
   di UN file (PDF e immagini con il lettore locale, mascherato), aggiornare l'indice e cambiare cartella.
   Lio non scrive nella condivisione. L'unica eccezione è «Salva copie qui» (spento di default, con conferma): copia le copie di
   sicurezza in Lio_copie, senza mai sovrascrivere né cancellare.
   Ogni azione che cambia qualcosa parte solo dopo una conferma esplicita (conferma:true). Nessuna credenziale passa di qui.
   Uso: import { montaSmb } from "./lio_extra_smb.js"; montaSmb(p, h, contenitore)  (p = pannello: call, _conferma, _foglio, _toast) */

export const CSS = `
.sm-sec{display:flex;flex-direction:column;gap:8px;margin:0 0 20px}
.sm-lista{border-radius:var(--r-card);background:var(--card);overflow:hidden;overflow:clip;isolation:isolate}
.sm-card{display:flex;flex-direction:column;gap:8px;padding:12px 16px;background:var(--card);border-bottom:1px solid var(--sep)}
.sm-card:last-child{border-bottom:none}
.sm-t{font-size:max(15px,calc(16px * var(--ts,1)));line-height:21px;font-weight:600;color:var(--text);overflow-wrap:anywhere}
.sm-s{font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--sub);overflow-wrap:anywhere}
.sm-riga{display:flex;align-items:center;gap:12px;min-height:30px}
.sm-riga>.m{flex:1;min-width:0}
.sm-btns{display:flex;flex-wrap:wrap;gap:8px}
.sm-btns .btn{min-height:44px;flex:1 1 110px}
.sm-barra{height:6px;border-radius:3px;background:var(--field);overflow:hidden}
.sm-barra>i{display:block;height:100%;border-radius:3px;background:var(--accent)}
.sm-barra.bassa>i{background:var(--warn-fg)}
.sm-vuoto{padding:var(--sp-5) var(--sp-4);text-align:center;font-size:calc(14px * var(--ts,1));color:var(--sub);background:var(--card);border-radius:var(--r-card)}
.sm-piede{padding:0 16px;font-size:calc(12px * var(--ts,1));line-height:16px;color:var(--sub)}
.sm-campo{width:100%;min-height:44px;box-sizing:border-box;font-size:max(16px,calc(17px * var(--ts,1)));color:var(--text);background:var(--field);border:none;border-radius:var(--r-ctl);padding:10px 12px}
.sm-voce{display:flex;align-items:center;gap:10px;width:100%;min-height:44px;text-align:left;background:none;border:none;font:inherit;color:var(--text);padding:6px 0;cursor:pointer;border-bottom:1px solid var(--sep)}
.sm-voce .m{flex:1;min-width:0;overflow-wrap:anywhere}
.sm-testo{white-space:pre-wrap;overflow-wrap:anywhere;font-size:calc(13px * var(--ts,1));line-height:18px;color:var(--text);background:var(--field);border-radius:var(--r-ctl);padding:10px 12px;max-height:50vh;overflow-y:auto}
.sm-sw{position:relative}
.sm-sw::before{content:"";position:absolute;inset:-7px -5px}
`;

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };
const MESI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];
const LEGGIBILI = /\.(pdf|txt|md|csv|jpe?g|png|tiff?|bmp|webp)$/i;
const MOTIVI = { tempo: "limite di tempo", numero: "troppi file", profondita: "cartelle molto annidate" };

export function bytes(n) {
  const v = Number(n);
  if (!isFinite(v) || v < 0) return "—";
  if (v >= 1024 ** 4) return (v / 1024 ** 4).toFixed(1).replace(".", ",") + " TB";
  if (v >= 1024 ** 3) return (v / 1024 ** 3).toFixed(1).replace(".", ",") + " GB";
  if (v >= 1024 ** 2) return Math.round(v / 1024 ** 2) + " MB";
  return Math.max(1, Math.round(v / 1024)) + " KB";
}

export function data(epoch) {
  const t = Number(epoch);
  if (!isFinite(t) || t <= 0) return "";
  const d = new Date(t * 1000);
  return d.getDate() + " " + MESI[d.getMonth()] + " " + d.getFullYear();
}

/* Riga di stato in parole: cosa vede chi usa Lio. */
export function riassunto(s) {
  s = s || {};
  if (!s.configurato) return { titolo: "Nessuna cartella trovata", sotto: "Quando la condivisione è pronta sul Raspberry, la trovo da sola o la scegli tu." };
  if (!s.raggiungibile) return { titolo: "Non raggiungibile", sotto: "La cartella non risponde adesso. Controlla che il Raspberry e il disco siano accesi." };
  return { titolo: "Raggiungibile", sotto: s.origine === "scelta" ? "Cartella scelta da te." : "Cartella trovata da sola." };
}

export function indiceTesto(s) {
  s = s || {};
  if (!s.ultimo_scan) return "Indice ancora vuoto: tocca «Aggiorna indice».";
  const n = Number(s.indicizzati || 0);
  let t = String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ".") + (n === 1 ? " file indicizzato" : " file indicizzati") + " · aggiornato il " + data(s.ultimo_scan);
  if (s.completo === false) t += " · parziale (" + (MOTIVI[s.motivo] || "limiti raggiunti") + ")";
  return t;
}

export function montaSmb(p, h, box, opz) {
  const o = opz || {};
  const attesa = o.attesa || ((ms) => new Promise((r) => setTimeout(r, ms)));
  const dire = (t) => { try { if (p._toast) p._toast(t); } catch (e) { /* ok */ } };
  const radice = h("div", { class: "sm-sec" });
  const corpo = h("div", { class: "sm-lista" });
  radice.appendChild(h("div", { class: "eyebrow", text: "Archivio in rete (SMB)" }));
  radice.appendChild(corpo);
  radice.appendChild(h("div", { class: "sm-piede", text: "Leggo solo i nomi e, se me lo chiedi, il testo di un file alla volta (con codici, IBAN e contatti mascherati). Non scrivo né cancello niente nella condivisione." }));
  box.appendChild(radice);
  let stato = null;

  const carica = async () => {
    try { stato = await p.call("archivio_smb_stato"); } catch (e) { stato = null; }
    disegna();
    return stato;
  };

  const interruttore = (nome, acceso, onCambia) => {
    const sw = h("button", { class: "sw sm-sw", role: "switch", "aria-label": nome, "aria-checked": acceso ? "true" : "false" });
    sw.addEventListener("click", async () => {
      const nuovo = sw.getAttribute("aria-checked") !== "true";
      sw.disabled = true;
      try { if (await onCambia(nuovo)) sw.setAttribute("aria-checked", nuovo ? "true" : "false"); } catch (e) { dire(e.message); }
      sw.disabled = false;
    });
    return sw;
  };

  function disegna() {
    vuota(corpo);
    if (!stato) { corpo.appendChild(h("div", { class: "sm-vuoto", text: "Questa parte non è ancora disponibile sul tuo Lio." })); return; }
    const s = stato, r = riassunto(s);
    corpo.appendChild(h("div", { class: "sm-card" },
      h("div", { class: "sm-t", text: r.titolo }), h("div", { class: "sm-s", text: r.sotto }),
      s.percorso ? h("div", { class: "sm-s", text: s.percorso }) : null));
    if (s.raggiungibile && s.spazio) {
      const sp = s.spazio;
      const perc = Math.max(0, Math.min(100, 100 - Number(sp.libero_perc || 0)));
      const bassa = Number(sp.libero_perc) < Number(s.soglia_spazio || 10);
      corpo.appendChild(h("div", { class: "sm-card" },
        h("div", { class: "sm-t", text: bytes(sp.libero) + " liberi su " + bytes(sp.totale) }),
        h("div", { class: "sm-barra" + (bassa ? " bassa" : ""), role: "img", "aria-label": "Spazio usato " + Math.round(perc) + "%" }, h("i", { style: "width:" + perc + "%" })),
        bassa ? h("div", { class: "sm-s", text: "Poco spazio libero: ti avviso sotto il " + (s.soglia_spazio || 10) + "%." }) : null));
    }
    const cerca = h("button", { class: "btn plain" }, "Cerca");
    const agg = h("button", { class: "btn plain" }, s.scansione_in_corso ? "Indice in corso…" : "Aggiorna indice");
    const cambia = h("button", { class: "btn plain" }, "Cambia cartella");
    cerca.disabled = !s.configurato;
    agg.disabled = !s.raggiungibile || !!s.scansione_in_corso;
    cerca.addEventListener("click", () => foglioCerca());
    agg.addEventListener("click", () => aggiorna());
    cambia.addEventListener("click", () => foglioCartella());
    corpo.appendChild(h("div", { class: "sm-card" }, h("div", { class: "sm-s", text: indiceTesto(s) }), h("div", { class: "sm-btns" }, cerca, agg, cambia)));
    const sw = interruttore("Salva copie qui", !!s.salva_copie, async (acceso) => {
      if (acceso) {
        const si = await p._conferma({ titolo: "Salvare le copie qui?", conferma: "Sì, salva qui",
          testo: "Ogni notte copio anche le copie di sicurezza di Lio nella cartella Lio_copie dell'archivio. Non sovrascrivo e non cancello mai niente." });
        if (!si) return false;
      }
      stato = await p.call("archivio_smb_copie", { attiva: acceso, conferma: true });
      dire(acceso ? "Le copie verranno salvate anche qui." : "Copie sull'archivio spente.");
      disegna();
      return true;
    });
    sw.disabled = !s.raggiungibile && !s.salva_copie;
    corpo.appendChild(h("div", { class: "sm-card" }, h("div", { class: "sm-riga" },
      h("div", { class: "m" }, h("div", { class: "sm-t", text: "Salva copie qui" }),
        h("div", { class: "sm-s", text: "Spento di default. Copia le copie di sicurezza in Lio_copie, senza toccare altro." })), sw)));
  }

  async function aggiorna() {
    const si = await p._conferma({ titolo: "Aggiornare l'indice?", conferma: "Aggiorna",
      testo: "Leggo i nomi di cartelle e file, senza aprirli. Con tanti file può richiedere qualche minuto." });
    if (!si) return;
    try { await p.call("archivio_smb_scansiona", { conferma: true }); } catch (e) { dire(e.message); return; }
    dire("Aggiorno l'indice…");
    for (let i = 0; i < 40; i++) {
      await attesa(o.intervallo === undefined ? 3000 : o.intervallo);
      const s = await carica();
      if (s && !s.scansione_in_corso) { dire("Indice aggiornato."); return; }
    }
  }

  function riga(v, azioni) {
    const sotto = [v.c ? "cartella" : bytes(v.s), data(v.m)].filter(Boolean).join(" · ");
    return h("div", { class: "sm-voce" }, h("div", { class: "m" }, h("div", { class: "sm-t", text: v.n }),
      h("div", { class: "sm-s", text: (v.p && v.p !== v.n ? v.p.split("/").slice(0, -1).join(" / ") + (v.p.includes("/") ? " · " : "") : "") + sotto })), azioni || null);
  }

  function leggi(v) {
    p._foglio(v.n, (c) => {
      c.appendChild(p._spinner ? p._spinner() : h("div", { class: "sm-s", text: "Leggo…" }));
      p.call("archivio_smb_leggi", { percorso: v.p }).then((d) => {
        vuota(c);
        c.appendChild(d && d.testo ? h("div", { class: "sm-testo", text: d.testo }) : h("div", { class: "sm-vuoto", text: "Non ho trovato testo da leggere." }));
        c.appendChild(h("div", { class: "sm-s", text: (d && d.metodo === "ocr" ? "Letto con il riconoscimento del testo, in locale." : "Letto in locale.") + (d && d.troncato ? " Mostro solo l'inizio." : "") }));
      }, (e) => { vuota(c); c.appendChild(h("div", { class: "sm-vuoto", text: e.message })); });
    });
  }

  function foglioCerca() {
    p._foglio("Cerca nell'archivio", (c) => {
      const q = h("input", { class: "sm-campo", type: "search", placeholder: "Nome del file o della cartella", "aria-label": "Cerca nell'archivio", autocomplete: "off", enterkeyhint: "search" });
      const esiti = h("div");
      const sfoglia = h("button", { class: "btn plain" }, "Sfoglia le cartelle");
      c.appendChild(q); c.appendChild(h("div", { class: "sm-btns" }, sfoglia)); c.appendChild(esiti);
      const lista = (voci, vuoto) => {
        vuota(esiti);
        if (!voci.length) { esiti.appendChild(h("div", { class: "sm-vuoto", text: vuoto })); return; }
        for (const v of voci) {
          let az = null;
          if (!v.c && LEGGIBILI.test(v.n)) { az = h("button", { class: "btn plain", "aria-label": "Leggi il testo di " + v.n }, "Leggi"); az.addEventListener("click", () => leggi(v)); }
          esiti.appendChild(riga(v, az));
        }
      };
      const vai = async () => {
        const t = q.value.trim();
        if (!t) { vuota(esiti); return; }
        try {
          const d = await p.call("archivio_smb_cerca", { q: t });
          lista((d && d.file) || [], (d && d.avviso) || "Non trovo niente con questo nome.");
        } catch (e) { vuota(esiti); esiti.appendChild(h("div", { class: "sm-vuoto", text: e.message })); }
      };
      q.addEventListener("keydown", (ev) => { if (ev.key === "Enter") vai(); });
      q.addEventListener("change", vai);
      const apri = async (perc) => {
        try {
          const d = await p.call("archivio_smb_elenco", { percorso: perc });
          vuota(esiti);
          esiti.appendChild(h("div", { class: "sm-s", text: perc ? "/" + perc : "Cartella principale" }));
          if (perc) { const su = h("button", { class: "btn plain" }, "Su"); su.addEventListener("click", () => apri(perc.split("/").slice(0, -1).join("/"))); esiti.appendChild(su); }
          for (const v of (d && d.voci) || []) {
            if (v.c) { const e = riga(v); e.setAttribute("role", "button"); e.addEventListener("click", () => apri(v.p)); esiti.appendChild(e); continue; }
            let az = null;
            if (LEGGIBILI.test(v.n)) { az = h("button", { class: "btn plain", "aria-label": "Leggi il testo di " + v.n }, "Leggi"); az.addEventListener("click", () => leggi(v)); }
            esiti.appendChild(riga(v, az));
          }
          if (d && d.troncato) esiti.appendChild(h("div", { class: "sm-s", text: "Cartella molto grande: mostro solo i primi elementi. Usa la ricerca." }));
        } catch (e) { vuota(esiti); esiti.appendChild(h("div", { class: "sm-vuoto", text: e.message })); }
      };
      sfoglia.addEventListener("click", () => apri(""));
    });
  }

  function foglioCartella() {
    p._foglio("Cartella dell'archivio", (c, chiudi) => {
      const campo = h("input", { class: "sm-campo", type: "text", placeholder: "/share/archivio", "aria-label": "Percorso della cartella", autocomplete: "off", autocapitalize: "none", spellcheck: "false" });
      campo.value = (stato && stato.origine === "scelta" && stato.percorso) || "";
      c.appendChild(h("div", { class: "sm-s", text: "Scrivi il percorso completo, sotto /share o /media. Lasciando vuoto la cerco da sola." }));
      c.appendChild(campo);
      const usa = h("button", { class: "btn primary" }, "Usa questa cartella");
      usa.addEventListener("click", async () => {
        const perc = campo.value.trim();
        const si = await p._conferma({ titolo: perc ? "Cambiare cartella?" : "Cercarla da sola?", conferma: perc ? "Usa questa" : "Cerca da sola",
          testo: perc ? "Da ora Lio legge l'archivio da:" : "Da ora cerco io la cartella condivisa del Raspberry.", dettagli: perc ? [perc] : undefined });
        if (!si) return;
        usa.disabled = true;
        try { stato = await p.call("archivio_smb_imposta", { percorso: perc, conferma: true }); dire("Cartella aggiornata. Tocca «Aggiorna indice»."); chiudi(); disegna(); }
        catch (e) { dire(e.message); usa.disabled = false; }
      });
      c.appendChild(h("div", { class: "sm-btns" }, usa));
    });
  }

  carica();
  return { ricarica: carica, radice };
}
