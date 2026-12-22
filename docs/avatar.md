# Avatar animato di Lio

Modulo indipendente: `lio_extra_avatar.js` (disegno SVG + ciclo di animazione) e `lio_extra_avatar_core.js` (parti pure, provabili con node).
Design originale di Lio: disco in tinta `--accent` con anello e satellite che richiamano il logo "L"; occhi, sopracciglia e bocca in `--on-accent` (contrasto garantito in chiaro e scuro). Nessuna libreria, nessuna immagine.

## API
Caricamento: `const m = await caricaAvatar()` da `lio_extra_integra.js` (oppure `import("./lio_extra_avatar.js")`); espone anche `window.LioAvatar`.

```js
const av = LioAvatar.mount(elemento, { dimensione: 72, modo: "accanto" });
av.setStato("ascolto");     // inattivo | ascolto | penso | parlo | lavoro | errore | contento  -> true/false
av.setAmpiezza(0.6);        // 0..1, durante "parlo": apre la bocca
av.setEmoji("✨");          // piccola emoji vicino al viso; "" per toglierla
av.setModo("schermo-intero"); // solo-voce | accanto | schermo-intero (salvato in localStorage, chiave lio_avatar_modo)
av.collegaAnalyser(analyserNode); // fonte piu' precisa (Web Audio); null per scollegare
av.collegaSintesi(utterance);     // confini di parola di speechSynthesis
av.destroy();               // ferma rAF, toglie listener e osservatori, rimuove il nodo
```
`modo` omesso = preferenza salvata (predefinito `accanto`, max 160 px; `schermo-intero` 160–420 px in base alla finestra; `solo-voce` = solo un puntino che pulsa).

## Stati
| stato | aspetto |
|---|---|
| inattivo | respiro lento, battito di ciglia casuale, piccoli movimenti di testa e occhi |
| ascolto | occhi larghi verso l'utente, sopracciglia alzate, testa inclinata, satellite che pulsa |
| penso | sguardo in alto a lato, satellite in orbita lenta |
| parlo | bocca guidata dall'ampiezza |
| lavoro | sguardo in basso, puntini di "digitazione", satellite in orbita veloce |
| errore | sopracciglia preoccupate, bocca giu', breve tremolio; torna a inattivo dopo 3,2 s |
| contento | occhi socchiusi, sorriso, guance, saltello; torna a inattivo dopo 2,6 s |

Transizioni: tutte tra stati noti, tranne errore<->contento diretti (si passa da uno stato neutro). Nomi ignoti o stesso stato: `setStato` ritorna `false`. Tutti i valori passano per easing esponenziale: nessuno scatto.

## Sorgente dell'ampiezza (in ordine)
1. `collegaAnalyser` (RMS dei campioni time-domain);
2. `setAmpiezza` chiamato negli ultimi 300 ms;
3. eventi `boundary` di `collegaSintesi` (colpo di bocca che decade);
4. ritmo sintetico (sillabe ~5 Hz).

## Collegarlo alla voce continua e allo stato a livelli (lo fa il coordinatore)
- Voce continua: `av.setStato("ascolto")` quando il microfono e' aperto, `"penso"` tra fine frase utente e risposta, `"parlo"` durante il TTS (con `collegaAnalyser(analyser)` se l'audio passa da Web Audio, altrimenti `collegaSintesi(utt)` o `setAmpiezza(...)` a ogni frame), poi `"inattivo"`. Esito: `"contento"` / `"errore"`.
- Stato a livelli: mappare il livello "al lavoro" su `"lavoro"` e l'attesa di conferma su `"ascolto"`/`"penso"`; il livello a riposo su `"inattivo"`.
- Per il solo header basta un `mount` con `dimensione: 44` e `setStato("inattivo"|"lavoro")`; il modulo non tocca ne' la voce ne' la chat.

## Accessibilita' e prestazioni
- `prefers-reduced-motion`: niente movimento continuo, la posa cambia solo col cambio di stato, bocca a meta' in "parlo"; il ciclo si ferma da solo.
- `role="img"` con `aria-label` testuale ("Lio sta ascoltando"), aggiornato a ogni cambio di stato. Nessun lampeggio.
- Un solo `requestAnimationFrame`, ~60 fps in primo piano e ~30 fps se la finestra non ha il focus; si ferma con `visibilitychange` nascosto o quando l'elemento esce dalla vista (IntersectionObserver). Solo `transform`/`opacity` (e il path della bocca, dentro l'SVG): nessun re-layout continuo.
- `destroy()` annulla il rAF e toglie ogni listener/osservatore (provato in `tests/avatar_ui.mjs`).

## Provare
`node tests/avatar_ui.mjs`; demo: dalla radice `python3 -m http.server` e aprire `/tests/avatar_demo.html` (non pubblicata nell'app).

## Limiti
- Non e' ancora montato in chat/voce/header: integrazione a cura del coordinatore.
- Sguardo e testa non seguono il puntatore; nessun lip-sync a visemi (solo apertura).
- La colorazione usa le variabili CSS del pannello (`--accent`, `--on-accent`); fuori dal pannello valgono i colori di riserva.
- `collegaSintesi`: `boundary` non e' emesso da tutte le voci di iOS; in tal caso scatta il ritmo sintetico.
