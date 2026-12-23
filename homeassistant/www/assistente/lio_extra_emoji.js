/* Emoji sui pulsanti di testo, in tutta l'app: un'unica tabella, applicata a ogni schermata (anche quelle dei moduli extra).
   Tocca solo i pulsanti il cui testo e' esattamente una voce della tabella e che non hanno gia' un'icona. Non cambia cosa fanno. */
const E = {
  "archivia": "📥", "salva": "💾", "salva la regola": "💾", "salva a mano": "💾", "fai una copia adesso": "💾",
  "annulla": "✖️", "annulla l'ultimo spostamento": "↩️", "elimina": "🗑️", "cestina": "🗑️", "dimentica": "🧹", "scarta": "🗑️", "smetti": "🛑",
  "aggiungi": "➕", "aggiungi una pagina": "➕", "mostra altre": "➕", "modifica": "✏️", "invia": "📤", "invia a mega": "☁️",
  "copia": "📋", "copia il codice": "📋", "ignora": "🙈", "non mi interessa": "🙈", "no grazie": "🙅", "togli": "✅",
  "apri": "📂", "apri in mail": "✉️", "apri microsoft": "🔗", "ricollega": "🔗", "sfoglia": "📁", "usa questa cartella": "📁", "consenti questa cartella": "📁",
  "scegli foto o file": "🖼️", "da foto o file": "🖼️", "scatta una foto": "📷", "vedi anteprima": "👁️", "tieni d'occhio questa offerta": "👁️",
  "rivedi una per una": "👀", "riprendi": "▶️", "rileggi dalle mail": "🔄", "aggiorna elenco": "🔄", "aggiorna": "🔄", "nuovo codice": "🔑",
  "cerca nelle bollette": "🔎", "calcola": "🧮", "confronta con il mercato": "⚖️", "archivia allegati": "📎", "chiedi all'assistente": "💬",
  "rimanda": "⏰", "dopo": "⏰", "conferma": "✔️", "chiudi la pratica": "✅", "sposta": "📁", "rispondi": "💬",
  "ricerca": "🔎", "richiami": "🔔", "contratti": "📑", "documenti": "📄", "foto": "🖼️", "appunti": "📝", "spese": "💶", "bollette": "🧾", "casa": "🏠", "posta": "✉️"
};
const PRESO = "emoUsata";
const emoji = (t) => E[String(t || "").replace(/\s+/g, " ").trim().toLowerCase()] || "";

export function decora(radice) {
  if (!radice || !radice.querySelectorAll) return 0;
  let n = 0;
  for (const b of radice.querySelectorAll("button, .pill, .chip")) {
    if (b.dataset && b.dataset[PRESO]) continue;
    if (b.querySelector && b.querySelector("svg, .emo")) continue;
    if (b.children && b.children.length) continue;            // solo pulsanti con un solo testo
    const e = emoji(b.textContent);
    if (!e) continue;
    if (b.dataset) b.dataset[PRESO] = "1";
    if (!b.getAttribute("aria-label")) b.setAttribute("aria-label", b.textContent.trim());
    b.textContent = e + " " + b.textContent.trim();
    n++;
  }
  return n;
}

export const CSS = "";

export function installa(p, W) {
  const rad = p && p.shadowRoot;
  if (!rad || !W || typeof W.MutationObserver !== "function") return;
  let atteso = false;
  const giro = () => { atteso = false; try { decora(rad); } catch (e) { /* ok */ } };
  const pianifica = () => { if (atteso) return; atteso = true; (W.requestAnimationFrame || ((f) => W.setTimeout(f, 30)))(giro); };
  new W.MutationObserver(pianifica).observe(rad, { childList: true, subtree: true });
  giro();
}
