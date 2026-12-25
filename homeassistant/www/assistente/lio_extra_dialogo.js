/* Chiamata continua (prova): collegamento al browser. Microfono sempre aperto con eliminazione dell'eco, audio di Lio dal TTS di Home Assistant.
   Si usa solo se e' acceso in Impostazioni > Giri automatici e il motore vocale e' scelto; altrimenti la chiamata resta quella di prima. */
import { creaSessioneContinua, HZ } from "./lio_extra_dialogo_core.js";

const prova = (f) => { try { return f(); } catch (e) { return undefined; } };

function aBase64(u8) {
  let out = "";
  for (let i = 0; i < u8.length; i += 0x8000) out += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
  return btoa(out);
}

/* da Float32 a sr Hz a Int16 a 16 kHz (media per finestre) */
export function a16k(f32, sr) {
  const r = sr / HZ, m = Math.floor(f32.length / r), out = new Int16Array(m);
  for (let i = 0; i < m; i += 1) {
    const da = Math.floor(i * r), a2 = Math.max(da + 1, Math.floor((i + 1) * r));
    let somma = 0;
    for (let k = da; k < a2 && k < f32.length; k += 1) somma += f32[k];
    const v = Math.max(-1, Math.min(1, somma / (a2 - da)));
    out[i] = v < 0 ? v * 0x8000 : v * 0x7FFF;
  }
  return out;
}

export function livello(f32) {
  let s = 0;
  for (let i = 0; i < f32.length; i += 1) s += f32[i] * f32[i];
  return Math.sqrt(s / Math.max(1, f32.length));
}

/* microfono: getUserMedia con eco cancellata; ogni pezzo arriva come (livello, PCM 16 kHz) */
export function creaMic(W) {
  let stream = null, ac = null, node = null, cb = null, spento = false;
  return {
    onPezzo(f) { cb = f; },
    async avvia() {
      if (stream && stream.getTracks().some((t) => t.readyState === "live")) { stream.getTracks().forEach((t) => { t.enabled = true; }); spento = false; return true; }
      const md = W.navigator && W.navigator.mediaDevices;
      if (!md || !md.getUserMedia) return false;
      const AC = W.AudioContext || W.webkitAudioContext;
      if (!AC) return false;
      ac = new AC();   // prima di ogni attesa: su iPhone si accende solo dentro il tocco
      if (ac.state === "suspended") prova(() => ac.resume());
      try {
        stream = await md.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      } catch (e) { return false; }
      if (ac.state === "suspended") prova(() => ac.resume());
      const src = ac.createMediaStreamSource(stream);
      node = ac.createScriptProcessor(4096, 1, 1);
      node.onaudioprocess = (ev) => {
        if (spento || !cb) return;
        const f = ev.inputBuffer.getChannelData(0);
        cb(livello(f), a16k(f, ac.sampleRate));
      };
      const muta = ac.createGain(); muta.gain.value = 0;
      src.connect(node); node.connect(muta); muta.connect(ac.destination);
      spento = false;
      return true;
    },
    muto(on) { spento = !!on; if (stream) stream.getTracks().forEach((t) => { t.enabled = !on; }); },
    ferma() {
      spento = true;
      prova(() => { if (node) node.disconnect(); });
      prova(() => { if (stream) stream.getTracks().forEach((t) => t.stop()); });
      prova(() => { if (ac) ac.close(); });
      stream = null; ac = null; node = null;
    },
  };
}

/* riproduzione di un audio alla volta; si ferma subito quando parli sopra */
export function creaPlayer(W) {
  const el = new W.Audio();
  el.preload = "auto";
  let fine = null;
  const chiudi = () => { const f = fine; fine = null; if (f) f(); };
  el.addEventListener("ended", chiudi);
  el.addEventListener("error", chiudi);
  return {
    /* dentro un tocco dell'utente: su iPhone l'audio si sblocca solo cosi' */
    sblocca() {
      prova(() => { const u = new W.SpeechSynthesisUtterance(" "); u.volume = 0; W.speechSynthesis.speak(u); });
      el.src = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";
      prova(() => { const pr = el.play(); if (pr && pr.catch) pr.catch(() => {}); });
    },
    suona(d) {
      return new Promise((risolvi) => {
        fine = risolvi;
        if (d.locale) {   // il motore di casa non ha risposto: parla il telefono
          try {
            const u = new W.SpeechSynthesisUtterance(d.locale);
            u.lang = "it-IT"; u.onend = u.onerror = () => chiudi();
            setTimeout(() => { if (fine === risolvi) chiudi(); }, 4000 + d.locale.length * 90);
            W.speechSynthesis.speak(u);
          } catch (e) { chiudi(); }
          return;
        }
        el.src = "data:" + d.mime + ";base64," + d.audio;
        const pr = prova(() => el.play());
        if (pr && pr.catch) pr.catch(() => chiudi());
      });
    },
    ferma() { prova(() => el.pause()); prova(() => W.speechSynthesis.cancel()); chiudi(); },
  };
}

/* Se la chiamata continua e' pronta ritorna una funzione che crea la sessione, altrimenti null (si usa la chiamata di prima). */
export async function preparaContinua(p, W) {
  W = W || (typeof window !== "undefined" ? window : {});
  let st = null;
  try { st = await p.call("voce_continua_stato", {}); } catch (e) { return null; }
  if (!st || !st.pronta || !W.Audio) return null;
  return (base) => {
    const mic = creaMic(W), player = creaPlayer(W);
    return creaSessioneContinua({
      mic, player,
      trascrivi: async (pcm) => {
        const r = await p.call("voce_trascrivi", { audio: aBase64(new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength)) }, 90000);
        return (r && r.testo) || "";
      },
      parla: (frase) => p.call("voce_parla", { testo: frase }, 60000).catch((e) => {
        if (!W.speechSynthesis || !W.SpeechSynthesisUtterance) throw e;
        return { audio: "telefono", locale: frase };
      }),
      manda: base.manda, onCambio: base.onCambio, onTesto: base.onTesto, onMessaggio: base.onMessaggio,
    });
  };
}
