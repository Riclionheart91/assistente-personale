/* Chiamata continua (prova): logica pura, senza DOM. Il microfono resta aperto e la voce di Lio e' audio vero (TTS di Home Assistant),
   cosi' si puo' parlare sopra Lio come al telefono. Testabile con microfono, trascrizione e riproduzione finti.
   Ha la stessa interfaccia di creaSessione (lio_extra_voce_core.js), quindi la schermata di chiamata non cambia. */
import { MSG, transizione, pulisciPerVoce, segmentaFrasi, richiedeCodice, filtraSensibile, eEco, faseLavoro, annunciaLavori, codaRisposta } from "./lio_extra_voce_core.js";

export const HZ = 16000;

/* ---------- rilevatore di voce: da rumore e livello dei pezzi audio a «ha iniziato» / «ha finito» ---------- */
/* o: { sogliaMin, avvioMs, fineMs, minMs, maxMs, prerollMs, fattoreMentreParla, parlando(), onInizio(), onFine(pcm), onScarto() }
   alimenta(rms, pcm): un pezzo audio (Int16Array a 16 kHz) e il suo livello (0..1). */
export function creaVad(o) {
  const sogliaMin = o.sogliaMin == null ? 0.015 : o.sogliaMin, avvioMs = o.avvioMs == null ? 180 : o.avvioMs, fineMs = o.fineMs == null ? 850 : o.fineMs;
  const minMs = o.minMs == null ? 350 : o.minMs, maxMs = o.maxMs == null ? 25000 : o.maxMs, prerollMs = o.prerollMs == null ? 400 : o.prerollMs;
  const fattore = o.fattoreMentreParla == null ? 2 : o.fattoreMentreParla;
  let rumore = 0.004, inVoce = false, voceMs = 0, silMs = 0, totMs = 0, buf = [], pre = [], preMs = 0;
  const ms = (pcm) => (pcm.length / HZ) * 1000;
  const unisci = (parti) => { const n = parti.reduce((a, p) => a + p.length, 0), out = new Int16Array(n); let i = 0; for (const p of parti) { out.set(p, i); i += p.length; } return out; };
  const azzera = () => { inVoce = false; voceMs = 0; silMs = 0; totMs = 0; buf = []; pre = []; preMs = 0; };
  return {
    alimenta(rms, pcm) {
      const dur = ms(pcm);
      const soglia = Math.max(sogliaMin, rumore * 3) * ((o.parlando && o.parlando()) ? fattore : 1);
      const sopra = rms > soglia;
      if (!inVoce) {
        if (sopra) {
          voceMs += dur; buf.push(pcm);
          if (voceMs >= avvioMs) {
            inVoce = true; totMs = voceMs; silMs = 0; buf = pre.concat(buf);
            if (o.onInizio) o.onInizio();
          }
        } else {
          rumore = rumore * 0.95 + rms * 0.05;
          voceMs = 0; buf = [];
          pre.push(pcm); preMs += dur;
          while (preMs > prerollMs && pre.length > 1) { preMs -= ms(pre[0]); pre.shift(); }
        }
        return;
      }
      buf.push(pcm); totMs += dur;
      silMs = sopra ? 0 : silMs + dur;
      if (silMs >= fineMs || totMs >= maxMs) {
        const parlato = totMs - silMs, audio = unisci(buf);
        azzera();
        if (parlato >= minMs) { if (o.onFine) o.onFine(audio); } else if (o.onScarto) o.onScarto();
      }
    },
    inVoce: () => inVoce,
    azzera,
  };
}

/* ---------- sessione continua ---------- */
/* o: { mic: {avvia():Promise<bool>, ferma(), muto(bool), onPezzo(cb(rms, pcm))}, trascrivi(pcm)->Promise<string>,
        parla(frase)->Promise<{mime,audio}>, player: {sblocca(), suona(dati)->Promise, ferma()}, manda(testo)->Promise,
        onCambio(snap), onTesto(t), onMessaggio(m), vad:{...} } */
export function creaSessioneContinua(o) {
  const s = { stato: "fermo", muto: false, fase: "", attiva: false, micAcceso: false, messaggio: "", interim: "" };
  let chiestoCodice = false, ultimoParlato = "", prima = null, gen = 0, inRiproduzione = false, coda = [], inElaborazione = false, inAttesa = false;
  const cambia = () => { if (o.onCambio) o.onCambio(Object.assign({}, s)); };
  const msg = (m) => { s.messaggio = m || ""; if (m && o.onMessaggio) o.onMessaggio(m); };

  const fermaVoce = () => { gen += 1; coda = []; inRiproduzione = false; try { o.player.ferma(); } catch (e) { /* ok */ } };
  const tornaAscolto = () => { if (s.attiva && s.stato !== "penso") { s.stato = s.micAcceso && !s.muto ? "ascolto" : "fermo"; cambia(); } };

  /* una frase alla volta: la prossima si prepara mentre la precedente suona, cosi' non ci sono pause */
  async function riproduci(frasi) {
    const mia = gen;
    inRiproduzione = true;
    if (s.attiva) { s.stato = "parlo"; cambia(); }
    let pronta = frasi.length ? o.parla(frasi[0]) : null;
    for (let i = 0; i < frasi.length; i += 1) {
      let d = null;
      try { d = await pronta; } catch (e) { d = null; }
      if (mia !== gen) return;
      pronta = i + 1 < frasi.length ? o.parla(frasi[i + 1]) : null;
      if (pronta) pronta.catch(() => {});
      if (!d || !d.audio) { msg(MSG.vocePersa || "Non riesco a usare la voce adesso: leggi la risposta a schermo."); break; }
      ultimoParlato = (ultimoParlato + " " + frasi[i]).slice(-600);
      try { await o.player.suona(d); } catch (e) { /* una frase persa non ferma la chiamata */ }
      if (mia !== gen) return;
    }
    if (mia !== gen) return;
    inRiproduzione = false;
    tornaAscolto();
  }

  const vad = creaVad(Object.assign({}, o.vad || {}, {
    parlando: () => inRiproduzione,
    onInizio: () => {
      if (!s.attiva || s.muto) return;
      if (inRiproduzione) { fermaVoce(); ultimoParlato = ""; s.stato = "ascolto"; cambia(); }   // parli sopra Lio: si ferma subito
      s.interim = "…"; cambia();
    },
    onScarto: () => { s.interim = ""; cambia(); },
    onFine: (pcm) => { s.interim = ""; elabora(pcm); },
  }));

  async function elabora(pcm) {
    if (!s.attiva || s.muto) return;
    const mia = gen;
    s.stato = "penso"; cambia();
    let t = "";
    try { t = String(await o.trascrivi(pcm) || "").trim(); } catch (e) { t = ""; msg(MSG.instabile); }
    if (!s.attiva) return;
    if (!t || t.length < 2) { s.stato = "ascolto"; cambia(); return; }
    if (ultimoParlato && eEco(ultimoParlato, t) && mia === gen) { s.stato = "ascolto"; cambia(); return; }
    if (o.onTesto) o.onTesto(t);
    const f = filtraSensibile(t, { chiestoCodice });
    if (f.blocca) {
      msg(MSG.sensibile);
      riproduci([MSG.sensibile]);
      return;
    }
    inAttesa = true;
    try { await Promise.resolve(o.manda(t)); } catch (e) { /* la risposta non e' arrivata */ }
    inAttesa = false;
    if (s.stato === "penso" && !inRiproduzione) { s.stato = s.micAcceso ? "ascolto" : "fermo"; cambia(); }
  }

  /* frase breve mentre si aspetta la risposta: si resta in «penso»; la risposta vera la taglia (fermaVoce cambia gen) */
  async function annuncia(frase) {
    const mia = gen;
    inRiproduzione = true;
    let d = null;
    try { d = await o.parla(frase); } catch (e) { d = null; }
    if (mia !== gen) return;
    if (d && d.audio) {
      ultimoParlato = (ultimoParlato + " " + frase).slice(-600);
      try { await o.player.suona(d); } catch (e) { /* non ferma la chiamata */ }
      if (mia !== gen) return;
    }
    inRiproduzione = false;
    if (!inAttesa) tornaDopoAnnuncio();
  }
  const tornaDopoAnnuncio = () => { if (s.attiva && s.stato === "penso") { s.stato = s.micAcceso && !s.muto ? "ascolto" : "fermo"; cambia(); } };

  o.mic.onPezzo((rms, pcm) => { if (s.attiva && !s.muto) vad.alimenta(rms, pcm); });

  return {
    stato: () => Object.assign({}, s),
    /* da un tocco dell'utente (serve a sbloccare l'audio su iPhone) */
    avvia() {
      s.attiva = true; s.messaggio = "";
      try { o.player.sblocca(); } catch (e) { /* ok */ }
      s.stato = "ascolto"; cambia();
      Promise.resolve(o.mic.avvia()).then((ok) => {
        s.micAcceso = !!ok;
        if (!ok) { s.stato = "fermo"; msg(MSG.negato || MSG.instabile); }
        cambia();
      }, () => { s.micAcceso = false; s.stato = "fermo"; msg(MSG.negato || MSG.instabile); cambia(); });
      return true;
    },
    riprendi() { s.muto = false; s.messaggio = ""; o.mic.muto(false); s.stato = "ascolto"; return Promise.resolve(o.mic.avvia()).then((ok) => { s.micAcceso = !!ok; if (!ok) s.stato = "fermo"; cambia(); return ok; }); },
    muto(on) {
      s.muto = !!on;
      o.mic.muto(s.muto);
      if (s.muto) { fermaVoce(); vad.azzera(); s.interim = ""; s.stato = "fermo"; } else if (s.attiva) { s.stato = "ascolto"; }
      cambia();
    },
    interrompi() { const era = inRiproduzione; fermaVoce(); ultimoParlato = ""; s.stato = transizione(s.stato, "interrompi"); cambia(); return era; },
    risposta(r) {
      if (!s.attiva) return;
      const testo = (r && r.testo) || "";
      chiestoCodice = richiedeCodice(testo);
      fermaVoce();
      const frasi = segmentaFrasi(pulisciPerVoce(testo));
      const cr = codaRisposta(r);
      if (cr) segmentaFrasi(pulisciPerVoce(cr)).forEach((f) => frasi.push(f));
      if (!frasi.length) { s.stato = s.micAcceso ? "ascolto" : "fermo"; cambia(); return; }
      riproduci(frasi);
    },
    avanzamento(frase) { if (s.attiva && s.stato === "penso" && !inRiproduzione) annuncia(frase); },
    lavori(lista) {
      const l = Array.isArray(lista) ? lista : [];
      s.fase = faseLavoro(l);
      const frase = annunciaLavori(prima, l);
      prima = l.map((j) => ({ id: j.id, stato: j.stato, tipo: j.tipo }));
      if (frase && s.attiva && s.stato === "ascolto" && !inRiproduzione) riproduci([frase]);
      cambia();
    },
    sfondo() { fermaVoce(); o.mic.ferma(); s.micAcceso = false; s.stato = "fermo"; msg(MSG.sfondo); cambia(); },
    termina() { fermaVoce(); o.mic.ferma(); s.attiva = false; s.micAcceso = false; s.stato = "fermo"; s.messaggio = ""; cambia(); },
  };
}
