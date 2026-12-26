/* Browser integrato di Lio: Lio apre, legge e cerca nelle pagine web in un browser isolato (worker separato dalla Pi).
   Qui non c'e' nessun campo per password o carte e nessun pulsante «paga» o «accedi»: se un sito li chiede, li inserisci tu.
   Ogni sito nuovo chiede il tuo ok (Controllo di uscita). La miniatura e' un'immagine piccola della pagina, non la pagina vera. */

export const CSS = `
.br-box{display:flex;flex-direction:column;gap:10px}
.br-live{border-radius:var(--r-card);background:var(--card);padding:var(--sp-4);display:flex;flex-direction:column;gap:8px}
.br-top{display:flex;align-items:center;gap:8px}
.br-dot{width:10px;height:10px;border-radius:50%;background:var(--ok-fg);flex:none}.br-dot.off{background:var(--sub,#888)}
.br-url{flex:1;min-width:0;font-weight:650;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.br-thumb{width:100%;border-radius:var(--r-ctl);background:var(--field);aspect-ratio:4/3;object-fit:cover;object-position:top}
.br-avv{border-radius:var(--r-ctl);padding:8px 10px;background:var(--warn-bg);color:var(--warn-fg);font-size:calc(13px * var(--ts,1))}
.br-nota{font-size:calc(12px * var(--ts,1));color:var(--sub)}
.br-campo{display:flex;flex-direction:column;gap:8px}
`;

export const NOTA = "Lio guarda e legge. Non accede ai tuoi account, non paga, non invia moduli e non accetta condizioni: quando serve, continui tu.";

const vuota = (n) => { while (n && n.firstChild) n.removeChild(n.firstChild); };

/* indirizzo da aprire: solo http/https, senza credenziali; aggiunge https:// se manca (il controllo vero lo fa Lio sulla Pi) */
export function indirizzo(s) {
  let t = String(s || "").trim();
  if (!t || /\s/.test(t) || t.length > 2000) return null;
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(t)) t = "https://" + t;
  let u; try { u = new URL(t); } catch (e) { return null; }
  if (!/^https?:$/.test(u.protocol) || u.username || u.password || !u.hostname.includes(".")) return null;
  return u.href;
}

export function etichettaStato(st) {
  if (!st) return "Browser non disponibile";
  if (st.configurato === false) return "Browser non collegato";
  if (st.acceso === false) return "Browser spento";
  if (st.raggiungibile === false) return "Il browser non risponde";
  if (!st.attivo) return "Nessuna pagina aperta";
  return "Sto guardando " + (st.dominio || "una pagina");
}

export function immagine(b64) { return /^[A-Za-z0-9+/=]{20,}$/.test(String(b64 || "")) ? "data:image/jpeg;base64," + b64 : ""; }

export function moduloBrowser(p, h, box, opz) {
  const dire = (opz && opz.dire) || (() => {});
  const radice = h("div", { class: "br-box" });
  const live = h("div", { class: "br-live" });
  const campo = h("div", { class: "br-campo" });
  radice.appendChild(live); radice.appendChild(campo);
  radice.appendChild(h("div", { class: "br-nota", text: NOTA }));
  box.appendChild(radice);
  let vivo = true, timer = null;

  const url = h("input", { class: "ag-campo", type: "url", inputmode: "url", "aria-label": "Indirizzo della pagina", placeholder: "Indirizzo, es. www.sito.it/offerte", autocomplete: "off" });
  const dom = h("input", { class: "ag-campo", type: "text", "aria-label": "Cosa vuoi sapere", placeholder: "Cosa devo cercare nella pagina? (facoltativo)", autocomplete: "off" });
  const via = h("button", { class: "btn primary" }, "Leggi e riassumi");
  via.addEventListener("click", async () => {
    const u = indirizzo(url.value);
    if (!u) { dire("Scrivi un indirizzo valido (http o https)."); return; }
    const q = conRicerca ? String(cerca.value || "").trim() : "";
    if (q) {
      const ok = p._conferma ? await p._conferma({ titolo: "Cercare nel sito?", conferma: "Cerca",
        testo: "Lio scriverà «" + q + "» nel campo di ricerca di questo sito, leggerà i risultati e si fermerà. Non accede, non paga e non invia altro." }) : false;
      if (!ok) return;
    }
    via.disabled = true;
    try { const j = q ? await p.call("naviga_cerca_avvia", { url: u, domanda: dom.value, cerca: q, conferma: true }) : await p.call("naviga_avvia", { url: u, domanda: dom.value }); dire("Apro la pagina e la leggo. Ti avviso quando ho finito."); url.value = ""; dom.value = ""; cerca.value = ""; if (opz && opz.segui && j && j.id) opz.segui(j.id); }
    catch (e) { dire(e.message || "Non riesco ad avviare."); }
    via.disabled = false;
  });
  /* ricerca dentro il sito: campo e interruttore compaiono solo se il browser e' acceso; spenta di default */
  const cerca = h("input", { class: "ag-campo", type: "text", "aria-label": "Cosa cercare dentro il sito", placeholder: "Cosa cercare nel sito? (poi mi fermo)", autocomplete: "off" });
  const percorsi = h("div", {});
  let conRicerca = false;
  campo.appendChild(url); campo.appendChild(dom); campo.appendChild(percorsi); campo.appendChild(via);

  function disegnaPercorsi(st) {
    const acceso = !!(st && st.acceso && typeof st.percorsi === "boolean");
    conRicerca = !!(acceso && st.percorsi);
    vuota(percorsi);
    if (!acceso) return;
    const b = h("button", { class: "btn plain" }, st.percorsi ? "Spegni la ricerca nel sito" : "Accendi la ricerca nel sito");
    b.addEventListener("click", async () => {
      try { await p.call("browser_config", { percorsi: !st.percorsi, conferma: true }); } catch (e) { dire(e.message); }
      aggiorna();
    });
    if (st.percorsi) percorsi.appendChild(cerca);
    percorsi.appendChild(b);
  }

  async function aggiorna() {
    if (!vivo) return;
    let st = null;
    try { st = await p.call("browser_stato"); } catch (e) { st = null; }
    disegnaPercorsi(st);
    vuota(live);
    const acceso = !!(st && st.acceso);
    live.appendChild(h("div", { class: "br-top" }, h("span", { class: "br-dot" + (st && st.attivo ? "" : " off") }), h("div", { class: "br-url", text: st && st.attivo ? (st.titolo || st.dominio || st.url) : etichettaStato(st) })));
    if (st && st.attivo) {
      (st.avvisi || []).forEach((a) => live.appendChild(h("div", { class: "br-avv", text: a })));
      p.call("browser_schermata").then((s) => { const src = immagine(s && s.jpeg_base64); if (src && vivo) { const im = h("img", { class: "br-thumb", alt: "Anteprima della pagina" }); im.src = src; live.insertBefore(im, live.children[1] || null); } }).catch(() => {});
      const ferma = h("button", { class: "btn plain" }, "Ferma");
      ferma.addEventListener("click", async () => { try { await p.call("browser_chiudi"); } catch (e) { /* ok */ } aggiorna(); });
      const tu = h("button", { class: "btn plain" }, "Riprendi tu");
      tu.addEventListener("click", async () => {
        try { const r = await p.call("browser_riprendi_tu"); const u = indirizzo(r && r.url); if (u) window.open(u, "_blank", "noopener,noreferrer"); } catch (e) { dire(e.message); }
        aggiorna();
      });
      live.appendChild(h("div", { class: "ag-btns" }, ferma, tu));
    } else if (st && st.configurato !== false) {
      const sw = h("button", { class: "btn plain" }, acceso ? "Spegni il browser" : "Accendi il browser");
      sw.addEventListener("click", async () => {
        const ok = p._conferma ? await p._conferma({ titolo: acceso ? "Spegnere il browser?" : "Accendere il browser?", conferma: acceso ? "Spegni" : "Accendi",
          testo: acceso ? "Lio non potrà più aprire pagine." : "Lio potrà aprire e leggere pagine web in un browser isolato, sempre con il tuo ok per ogni sito. Ricordati anche di dargli il permesso in Impostazioni › Permessi." }) : true;
        if (!ok) return;
        try { await p.call("browser_config", { attivo: !acceso, conferma: true }); } catch (e) { dire(e.message); }
        aggiorna();
      });
      live.appendChild(sw);
    }
    clearTimeout(timer);
    if (vivo && st && st.attivo) timer = setTimeout(aggiorna, 5000);
  }
  aggiorna();
  return { chiudi() { vivo = false; clearTimeout(timer); } };
}
