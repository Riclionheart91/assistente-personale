/* Esporta e Podcast: PDF/Excel/Word/Markdown dai risultati di Lio, e il podcast del giorno o della settimana.
   Tutto finisce in Libreria; Lio non invia niente: scarichi o condividi tu. Gli altoparlanti di casa sono spenti di default. */
export const CSS = `
.ex-riga{display:flex;flex-wrap:wrap;gap:8px}
.ex-riga .btn{min-height:44px}
.ex-audio{width:100%;min-height:44px}
`;

export function blobDa(f) {
  if (f && f.b64) { const bin = atob(f.b64), a = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i); return new Blob([a], { type: f.mime || "application/octet-stream" }); }
  return new Blob([(f && f.testo) || ""], { type: "text/plain" });
}
export function scaricaFile(f) {
  const url = URL.createObjectURL(blobDa(f)), a = document.createElement("a");
  a.href = url; a.download = f.nome || "lio"; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/* Bottoni «Crea PDF / Excel / Word» per un file di Libreria. */
export function bottoniEsporta(p, h, voce, dire, dopo) {
  const riga = h("div", { class: "ex-riga" });
  [["pdf", "PDF"], ["xlsx", "Excel"], ["docx", "Word"]].forEach(([f, n]) => {
    const b = h("button", { class: "btn plain" }, "Crea " + n);
    b.addEventListener("click", async () => {
      const si = await p._conferma({ titolo: "Creare il file " + n + "?", conferma: "Crea", testo: "Lo salvo nella Libreria. Non lo invio a nessuno." });
      if (!si) return;
      try { const r = await p.call("esporta_crea", { id: voce.id, formato: f, conferma: true }); const v = r && r.voce; if (v) { const x = await p.call("libreria_scarica", { id: v.id }); scaricaFile(x); } if (dopo) dopo(); } catch (e) { dire(e.message); }
    });
    riga.appendChild(b);
  });
  return riga;
}

/* Sezione Podcast. */
export function montaPodcast(p, h, box) {
  const dire = (m) => { if (p._toast) p._toast(m); };
  const area = h("div", { class: "ag-sec" });
  box.appendChild(area);
  async function disegna() {
    while (area.firstChild) area.removeChild(area.firstChild);
    try { const M = await import("./lio_extra_muse.js" + (new URL(import.meta.url).search || "")); await M.leggiGiri(p); if (M.giroSpento(p, "podcast")) return; } catch (e) { /* senza il modulo il blocco resta com'era */ }
    let pr = {}; try { pr = (await p.call("podcast_prefs", {})) || {}; } catch (e) { pr = {}; }
    area.appendChild(h("div", { class: "ag-t", text: "Podcast di Lio" }));
    area.appendChild(h("div", { class: "ag-s", text: "Un riepilogo da ascoltare. Si crea solo quando lo chiedi" + (pr.programmato ? " o all'ora programmata." : ".") }));
    const riga = h("div", { class: "ex-riga" });
    [["giorno", "Podcast di oggi"], ["settimana", "Della settimana"]].forEach(([t, n]) => {
      const b = h("button", { class: "btn" }, n);
      b.addEventListener("click", async () => {
        const si = await p._conferma({ titolo: n + "?", conferma: "Crea", testo: "Preparo testo e audio e li salvo nella Libreria." });
        if (!si) return;
        try {
          const r = await p.call("podcast_crea", { tipo: t, conferma: true });
          dire(r && r.audio_ok ? "Podcast pronto." : "Testo pronto. L'audio non è disponibile ora.");
          const voce = r && (r.audio || r.testo);
          if (voce) { const f = await p.call("libreria_scarica", { id: voce.id }); if (f.b64 && f.mime && f.mime.indexOf("audio") === 0) { const au = h("audio", { class: "ex-audio", controls: "", src: URL.createObjectURL(blobDa(f)) }); area.appendChild(au); } }
        } catch (e) { dire(e.message); }
      });
      riga.appendChild(b);
    });
    area.appendChild(riga);
    const spk = h("button", { class: "btn plain", "aria-pressed": pr.altoparlanti ? "true" : "false" }, pr.altoparlanti ? "Altoparlanti: accesi" : "Altoparlanti: spenti");
    spk.addEventListener("click", async () => {
      try { await p.call("podcast_imposta", { altoparlanti: !pr.altoparlanti }); await disegna(); } catch (e) { dire(e.message); }
    });
    const prg = h("button", { class: "btn plain", "aria-pressed": pr.programmato ? "true" : "false" }, pr.programmato ? "Programmato: sì" : "Programmato: no");
    prg.addEventListener("click", async () => {
      try { await p.call("podcast_imposta", { programmato: !pr.programmato }); await disegna(); } catch (e) { dire(e.message); }
    });
    area.appendChild(h("div", { class: "ex-riga" }, [prg, spk]));
    area.appendChild(h("div", { class: "ag-s", text: "Negli altoparlanti leggo solo una versione senza importi né nomi, e solo se sei in casa e non è silenzio." }));
  }
  disegna();
}
