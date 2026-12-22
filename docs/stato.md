# Stato a livelli e narrazione dei lavori

Ogni lavoro dell'Assistente (ricerca, analisi, compito, confronto prezzi, naviga, spesa assistita) si racconta a **tre livelli**: chi vuole poco guarda
la riga, chi vuole tutto apre i dettagli. Design originale di Lio.

| Livello | Cosa | Esempio |
|---|---|---|
| 1 | emoji + 2-4 parole | `🛒 Cerco le offerte` |
| 2 | frase breve (max 80 car.) con il progresso | `Controllo 4 prodotti su 12 · totale parziale 62,40 €` |
| 3 | passi eseguiti / in corso (max 12) | `✓ Leggo l'inventario` · `• Confronto i prezzi` |

Stati: `coda`, `lavoro`, `attesa` (in attesa di te: scelta/conferma/login), `pausa`, `finito`, `errore`. Dal lavoro grezzo:
`in_coda→coda`, `in_corso→lavoro`, `serve_te→attesa`, `in_pausa→pausa`, `finito→finito`, `errore→errore`, `annullato→finito` («Fermato»).

## Sicurezza del log
Tutto il testo passa da `maschera()`: URL ridotti al dominio (`shop.it/…`, niente percorso né query), e-mail, IBAN, numeri lunghi, codici/token e
`password: …` sostituiti da segnaposto; mai testo di pagine. Il server maschera, la UI ri-maschera (cio' che arriva dal server non e' mai fidato).
Nessuna modifica a permessi, consensi o uscite: la narrazione e' solo lettura/presentazione.

## Python (`appdaemon/apps/mail_assistant/stato_lavoro.py`, logica pura)
- `livelli(job)` → `{stato, l1, l2, l3:[{t,s}], azioni:[{id,testo}], progresso}`; `s` ∈ `fatto|corso|attesa|errore`.
- `narra(job, evento, **dati)` → frase ≤ 80 car. Eventi: `inizio`, `avanzamento` (passo, pct), `scelta`, `pausa`, `fine`, `errore` (motivo).
- `Narratore(orologio, intervallo=2.0)`: al massimo una voce di log ogni 2 s, i passi rapidi si accorpano (vale l'ultimo), tetto 30 voci. `chiudi()` scrive il sospeso.
- `da_spesa(vista)` → la sessione della spesa come lavoro (stessi livelli).
- Aggancio (minimo): `Contesto.avanza()` in `agente.py` salva `narrazione` nel lavoro; `_scheda()` (`agente_lavori`, stato dei compiti) aggiunge `stato_lavoro`;
  `acquisti_spesa_stato` aggiunge `stato_lavoro`. Il progresso numerico non e' mai limitato, solo il log narrato.

## JavaScript
- `lio_extra_stato_core.js` (puro, testabile): `maschera`, `livelli` (usa `job.stato_lavoro` del server se c'e', altrimenti calcola), `narra`, `daSpesa`,
  `sceglilavoro` (attivo, altrimenti esito degli ultimi 2 minuti), `creaLimitatore` (1 aggiornamento visibile ogni 2 s; i cambi di stato passano subito).
- `lio_extra_stato.js`: CSS (token `--r-card`, `--card`, `--accent`…; `prefers-reduced-motion` rispettato), `window.LioStato`, `montaChat()`.
  Caricato da `lio_extra_integra.js`; la Chat (`lio_extra_chat.js`) monta la card al posto della pillola (la pillola resta come ripiego e alimenta
  l'intestazione Muse) e la aggiorna a ogni giro di stato.
- UI: riga compatta sotto l'intestazione della Chat (livello 1). **Tocco** = apre livelli 2 e 3 e le azioni. **Tieni premuto** (550 ms) = apre le azioni
  (Pausa/Annulla; da tastiera le stesse azioni stanno nei dettagli). **In attesa di te** si apre da sola con pulsanti chiari («Apri e scegli», «Annulla»).
  A fine lavoro «Ok» chiude la card. Una sola card che si aggiorna: niente bolle ripetute. Stato vuoto: la riga sparisce. Errore: motivo mascherato.
  Un `aria-live="polite"` annuncia solo i cambi di frase, mai ogni tick.

## API per avatar e voce
```js
window.LioStato.set(job)      // job grezzo di agente_lavori / acquisti_spesa (o null = nessun lavoro); ritorna i livelli
window.LioStato.get()         // ultimi livelli mostrati (o null)
window.LioStato.lavoro()      // ultimo job grezzo
window.LioStato.ascolta(fn)   // fn(livelli, dettaglio) -> funzione per smettere
window.addEventListener("lio:stato", (e) => { /* e.detail */ });
```
`e.detail`: `{ id, tipo, stato, l1, l2, l3, progresso, azioni:[ids], ts }`. `stato` e' `null` quando non c'e' nessun lavoro (torna a riposo).
Frequenza: al massimo un evento ogni 2 s, tranne i cambi di stato (arrivano subito). Esempi: l'avatar puo' muoversi diversamente in `lavoro`, `attesa`,
`finito`; la voce puo' leggere `l2` solo quando `stato` passa a `attesa` o `finito`. Il testo e' gia' mascherato: e' sicuro da leggere ad alta voce.

## Test
`pytest tests/test_stato_lavoro.py` · `node tests/stato_ui.mjs`
