/* Avatar animato di Lio. Uso: LioAvatar.mount(elemento, { dimensione, modo }) -> { setStato, setAmpiezza, setEmoji, setModo, collegaAnalyser, collegaSintesi, destroy }.
   Disegno SVG con soli transform/opacity; un solo requestAnimationFrame che si ferma quando la pagina o l'elemento non si vedono. */
const sfx = (() => { try { return new URL(import.meta.url).search; } catch (e) { return ""; } })();
const CORE = await import("./lio_extra_avatar_core.js" + sfx);
const { STATI, MODI, FRASI, creaMotore, percorsoBocca, leggiModo, salvaModo, modoValido, ampiezzaDaCampioni, limita } = CORE;

const NS = "http://www.w3.org/2000/svg";
const AC = "var(--accent,#0F6E64)", ON = "var(--on-accent,#FFFFFF)";
const n1 = (x) => Math.round(x * 10) / 10;

/* env: { doc, win, storage } iniettabili per le prove */
export function creaAvatar(env, host, opz) {
  const o = opz || {}, doc = env.doc, win = env.win;
  const storage = env.storage !== undefined ? env.storage : (() => { try { return win.localStorage; } catch (e) { return null; } })();
  let modo = o.modo ? modoValido(o.modo) : leggiModo(storage);
  let dim = Number(o.dimensione) > 0 ? Number(o.dimensione) : 0;
  const el = (nome, att, padre) => { const e = doc.createElementNS(NS, nome); for (const k in att || {}) e.setAttribute(k, att[k]); if (padre) padre.appendChild(e); return e; };

  const radice = doc.createElement("div");
  radice.setAttribute("role", "img"); radice.setAttribute("data-lio-avatar", "");
  radice.style.cssText = "display:inline-block;line-height:0;contain:layout paint;";
  /* disegno */
  const svg = el("svg", { viewBox: "0 0 200 200", "aria-hidden": "true", focusable: "false" });
  svg.style.cssText = "width:100%;height:100%;display:block;overflow:visible";
  const dot = el("g", {}, svg), dotC = el("circle", { cx: 190, cy: 100, r: 7, fill: AC }, dot);
  const testa = el("g", {}, svg);
  el("circle", { cx: 100, cy: 100, r: 80, fill: AC }, testa);
  el("circle", { cx: 100, cy: 100, r: 66, fill: "none", stroke: ON, "stroke-width": 4, opacity: 0.9 }, testa);
  const facce = el("g", {}, testa);
  const guanceG = el("g", { opacity: 0 }, facce); el("ellipse", { cx: 60, cy: 118, rx: 9, ry: 5, fill: ON, opacity: 0.35 }, guanceG); el("ellipse", { cx: 140, cy: 118, rx: 9, ry: 5, fill: ON, opacity: 0.35 }, guanceG);
  const occhio = (cx) => { const g = el("g", {}, facce); el("ellipse", { cx: 0, cy: 0, rx: 12, ry: 14, fill: ON }, g); const pu = el("circle", { cx: 0, cy: 0, r: 6, fill: AC }, g); return { g, pu, cx }; };
  const oS = occhio(72), oD = occhio(128);
  const sopra = (cx) => { const g = el("g", {}, facce); el("path", { d: "M-12 0L12 0", stroke: ON, "stroke-width": 4.5, "stroke-linecap": "round" }, g); return { g, cx }; };
  const sS = sopra(72), sD = sopra(128);
  const bocca = el("path", { d: percorsoBocca(0, 0.25), fill: ON, stroke: ON, "stroke-width": 5, "stroke-linecap": "round", "stroke-linejoin": "round" }, facce);
  const tasti = el("g", { opacity: 0 }, facce); const tp = [0, 1, 2].map((i) => el("circle", { cx: 84 + i * 16, cy: 158, r: 3.5, fill: ON }, tasti));
  const emojiT = el("text", { x: 150, y: 52, "font-size": 34, "text-anchor": "middle", opacity: 0, "aria-hidden": "true" }, svg);
  radice.appendChild(svg);
  /* indicatore per "solo-voce" */
  const ind = doc.createElement("div"); ind.setAttribute("aria-hidden", "true");
  ind.style.cssText = "width:14px;height:14px;border-radius:50%;background:" + AC + ";will-change:transform,opacity;display:none";
  radice.appendChild(ind);
  host.appendChild(radice);

  function misura() {
    if (modo === "solo-voce") { radice.style.width = radice.style.height = "auto"; svg.style.display = "none"; ind.style.display = "block"; return; }
    svg.style.display = "block"; ind.style.display = "none";
    const px = modo === "schermo-intero" ? Math.max(dim, Math.max(160, Math.min(420, Math.round(Math.min(win.innerWidth || 400, win.innerHeight || 600) * 0.6)))) : Math.min(dim || 72, 160);
    radice.style.width = radice.style.height = px + "px";
  }
  misura();

  /* motore e ciclo */
  const mq = win.matchMedia ? win.matchMedia("(prefers-reduced-motion: reduce)") : null;
  const motore = creaMotore({ ridotto: !!(mq && mq.matches), onCambio: () => etichetta() });
  let vivo = true, rafId = 0, ultimoDisegno = -1e9, nascostaPagina = !!(doc.hidden), fuoriVista = false, io = null, analyser = null, bufA = null, sintesi = null;
  const ascoltatori = [];
  const ascolta = (t, ev, f) => { if (t && t.addEventListener) { t.addEventListener(ev, f); ascoltatori.push([t, ev, f]); } };
  function etichetta() { radice.setAttribute("aria-label", FRASI[motore.stato] || FRASI.inattivo); }
  etichetta();

  let ultimoT = "";
  function disegna(f) {
    const r = (v) => n1(v);
    testa.setAttribute("transform", "translate(" + r(100 + f.testaX) + " " + r(100 + f.testaY) + ") rotate(" + r(f.inclina) + ") scale(" + (Math.round(f.scala * 1000) / 1000) + ") translate(-100 -100)");
    facce.setAttribute("transform", "translate(" + r(f.sguX * 4) + " " + r(f.sguY * 3) + ")");
    for (const e of [oS, oD]) {
      e.g.setAttribute("transform", "translate(" + e.cx + " 90) scale(1 " + (Math.round(Math.max(0.06, f.occhi) * 100) / 100) + ")");
      e.pu.setAttribute("transform", "translate(" + r(f.sguX * 5) + " " + r(f.sguY * 5 / Math.max(0.5, f.occhi)) + ")");
    }
    const sy = 66 - f.sopY * 6 - (f.occhi > 1 ? 2 : 0);
    sS.g.setAttribute("transform", "translate(72 " + r(sy) + ") rotate(" + r(-f.sopInc * 14) + ")");
    sD.g.setAttribute("transform", "translate(128 " + r(sy) + ") rotate(" + r(f.sopInc * 14) + ")");
    bocca.setAttribute("d", percorsoBocca(f.bocca, f.sorriso));
    guanceG.setAttribute("opacity", r(f.guance));
    tasti.setAttribute("opacity", r(f.tasti));
    if (f.tasti > 0.02) tp.forEach((c, i) => c.setAttribute("transform", "translate(0 " + r(-4 * Math.max(0, Math.sin(f.fase * 8 - i * 1.1)) * f.tasti) + ")"));
    dot.setAttribute("transform", "rotate(" + r(f.dotAng) + " 100 100)");
    dotC.setAttribute("transform", "translate(190 100) scale(" + (Math.round((1 + 0.35 * f.dotPulse) * 100) / 100) + ") translate(-190 -100)");
    emojiT.setAttribute("opacity", r(f.emoji));
    ind.style.opacity = String(Math.round((0.45 + 0.55 * Math.max(f.bocca, f.dotPulse, f.tasti * 0.6)) * 100) / 100);
    ind.style.transform = "scale(" + (Math.round((1 + 0.7 * f.bocca + 0.2 * f.dotPulse) * 100) / 100) + ")";
  }

  const attivoDaVedere = () => vivo && !nascostaPagina && !fuoriVista;
  function ciclo(ora) {
    rafId = 0;
    if (!attivoDaVedere()) return;
    const dtMin = (doc.hasFocus ? doc.hasFocus() : true) ? 15 : 32;   // ~60 fps in primo piano, 30 altrimenti
    if (ora - ultimoDisegno >= dtMin) {
      ultimoDisegno = ora;
      disegna(motore.passo(ora));
      if (motore.inQuiete()) return;   // movimento ridotto: tutto fermo finche' non cambia qualcosa
    }
    pianifica();
  }
  function pianifica() { if (!rafId && attivoDaVedere()) rafId = win.requestAnimationFrame(ciclo); }
  function ferma() { if (rafId) { win.cancelAnimationFrame(rafId); rafId = 0; } }
  function leggiAnalyser() {
    if (!analyser) return null;
    try { if (!bufA) bufA = new Uint8Array(analyser.fftSize || 1024); analyser.getByteTimeDomainData(bufA); return ampiezzaDaCampioni(bufA); } catch (e) { return null; }
  }

  ascolta(doc, "visibilitychange", () => { nascostaPagina = !!doc.hidden; if (nascostaPagina) ferma(); else pianifica(); });
  if (mq) ascolta(mq, "change", () => { motore.setRidotto(mq.matches); pianifica(); });
  if (typeof win.IntersectionObserver === "function") {
    io = new win.IntersectionObserver((voci) => { const v = voci[voci.length - 1]; fuoriVista = !!v && !v.isIntersecting; if (fuoriVista) ferma(); else pianifica(); });
    io.observe(radice);
  }
  pianifica();

  const api = {
    setStato(s) { if (!vivo || !STATI.includes(s)) return false; const ok = motore.setStato(s, win.performance ? win.performance.now() : undefined); pianifica(); return ok; },
    get stato() { return motore.stato; },
    setAmpiezza(a) { if (!vivo) return; motore.setAmpiezza(a, win.performance ? win.performance.now() : undefined); pianifica(); },
    setEmoji(e) { if (!vivo) return; motore.setEmoji(e); emojiT.textContent = e ? String(e).slice(0, 8) : ""; pianifica(); },
    setModo(m) { if (!vivo || !MODI.includes(m)) return false; modo = m; salvaModo(m, storage); misura(); pianifica(); return true; },
    get modo() { return modo; },
    /* sorgente piu' precisa: un AnalyserNode della Web Audio (se si passa null torna alle altre fonti) */
    collegaAnalyser(an) { analyser = an || null; bufA = null; motore.setAnalyser(an ? leggiAnalyser : null); pianifica(); },
    /* sintesi vocale del browser: ogni confine di parola muove la bocca; scollega con null */
    collegaSintesi(utt) {
      if (sintesi) { try { sintesi.removeEventListener("boundary", sintesi._b); } catch (e) {} sintesi = null; }
      if (!utt || !utt.addEventListener) return;
      utt._b = () => { if (vivo) { motore.impulso(win.performance ? win.performance.now() : undefined, 0.85); pianifica(); } };
      utt.addEventListener("boundary", utt._b); sintesi = utt;
    },
    get elemento() { return radice; },
    destroy() {
      if (!vivo) return; vivo = false; ferma();
      for (const [t, ev, f] of ascoltatori) { try { t.removeEventListener(ev, f); } catch (e) {} }
      ascoltatori.length = 0;
      if (io) { try { io.disconnect(); } catch (e) {} io = null; }
      if (sintesi) { try { sintesi.removeEventListener("boundary", sintesi._b); } catch (e) {} sintesi = null; }
      analyser = null; bufA = null;
      if (radice.parentNode) radice.parentNode.removeChild(radice);
    },
  };
  return api;
}

export function mount(elemento, opz) { return creaAvatar({ doc: elemento.ownerDocument || document, win: (elemento.ownerDocument && elemento.ownerDocument.defaultView) || window }, elemento, opz); }
export { STATI, MODI };
try { if (typeof window !== "undefined") window.LioAvatar = { mount, STATI, MODI }; } catch (e) { /* nessun browser */ }
