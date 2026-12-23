/* Emoji sui pulsanti di testo, in tutta l'app: un'unica tabella, applicata a ogni schermata (anche quelle dei moduli extra).
   Tocca solo i pulsanti il cui testo e' esattamente una voce della tabella e che non hanno gia' un'icona. Non cambia cosa fanno. */
const E = {
  "archivia": "📥", "salva": "!💾", "salva la regola": "💾", "salva a mano": "💾", "fai una copia adesso": "💾",
  "annulla": "!✖️", "annulla l'ultimo spostamento": "↩️", "elimina": "!🗑️", "cestina": "!🗑️", "dimentica": "!🧹", "scarta": "!🗑️", "smetti": "🛑",
  "aggiungi": "!➕", "aggiungi una pagina": "!➕", "mostra altre": "➕", "modifica": "!✏️", "invia": "!📤", "invia a mega": "☁️",
  "copia": "!📋", "copia il codice": "!📋", "ignora": "🙈", "non mi interessa": "🙈", "no grazie": "🙅", "togli": "✅",
  "apri": "📂", "apri in mail": "!✉️", "apri microsoft": "🔗", "ricollega": "🔗", "sfoglia": "!📁", "usa questa cartella": "📁", "consenti questa cartella": "📁",
  "scegli foto o file": "🖼️", "da foto o file": "🖼️", "scatta una foto": "!📷", "vedi anteprima": "!👁️", "tieni d'occhio questa offerta": "👁️",
  "rivedi una per una": "👀", "riprendi": "!▶️", "rileggi dalle mail": "🔄", "aggiorna elenco": "!🔄", "aggiorna": "!🔄", "nuovo codice": "🔑",
  "cerca nelle bollette": "!🔎", "calcola": "!🧮", "confronta con il mercato": "⚖️", "archivia allegati": "📎", "chiedi all'assistente": "💬",
  "rimanda": "!⏰", "dopo": "!⏰", "conferma": "!✔️", "chiudi la pratica": "✅", "sposta": "📁", "rispondi": "💬",
  "ricerca": "🔎", "richiami": "🔔", "contratti": "📑", "documenti": "📄", "foto": "🖼️", "appunti": "📝", "spese": "💶", "bollette": "🧾", "casa": "🏠", "posta": "✉️"
};
const PRESO = "emoUsata";
const voce = (t) => E[String(t || "").replace(/\s+/g, " ").trim().toLowerCase()] || "";

export function decora(radice) {
  if (!radice || !radice.querySelectorAll) return 0;
  let n = 0;
  for (const b of radice.querySelectorAll("button, .pill, .chip")) {
    if (b.dataset && b.dataset[PRESO]) continue;
    if (b.querySelector && b.querySelector("svg, .emo")) continue;
    if (b.children && b.children.length) continue;            // solo pulsanti con un solo testo
    const v = voce(b.textContent);
    if (!v) continue;
    const solo = v.charAt(0) === "!", e = solo ? v.slice(1) : v, testo = b.textContent.trim();
    if (b.dataset) b.dataset[PRESO] = "1";
    if (!b.getAttribute("aria-label")) b.setAttribute("aria-label", testo);
    if (!b.getAttribute("title")) b.setAttribute("title", testo);
    if (solo && !(b.getAttribute("role") === "tab")) {
      b.textContent = e; b.classList.add("emo-solo");
      const pari = b.parentElement && Array.from(b.parentElement.children).some((x) => x !== b && x.classList.contains("emo-solo") && x.textContent === e);
      if (pari) b.hidden = true;   // due pulsanti con la stessa emoji nella stessa riga: ne basta uno
    }   // emoji molto chiara: niente testo
    else b.textContent = e + " " + testo;
    n++;
  }
  return n;
}

export const CSS = ".emo-solo{min-width:44px;padding-left:12px!important;padding-right:12px!important;font-size:calc(20px * var(--ts,1));line-height:1;display:inline-flex;align-items:center;justify-content:center}";

export function installa(p, W) {
  const rad = p && p.shadowRoot;
  if (!rad || !W || typeof W.MutationObserver !== "function") return;
  let atteso = false;
  const giro = () => { atteso = false; try { decora(rad); } catch (e) { /* ok */ } };
  const pianifica = () => { if (atteso) return; atteso = true; (W.requestAnimationFrame || ((f) => W.setTimeout(f, 30)))(giro); };
  new W.MutationObserver(pianifica).observe(rad, { childList: true, subtree: true });
  giro();
}
