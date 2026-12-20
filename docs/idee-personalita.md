# Idee e Personalità

## Idee (Oggi)
- `idee.py` motore puro; `api_idee.py` comandi `idee_elenco`, `idee_scarta`, `idee_usa`, `idee_dimentica_scarti` (conferma).
- Fonti solo locali: pratiche (scadenza ≤7 gg o ferme ≥14 gg), bollette da pagare, garanzie (+24 mesi, ≤60 gg), mail da smistare (≥5), contratti luce/gas (confronto non fatto da 90 gg), osservatori suggeriti. L'istanza del partner non ha idee Casa.
- Ordine per utilità; «Non mi interessa» nasconde 30 giorni; 3 rifiuti dello stesso tipo lo tolgono; uso ripetuto lo alza. Cache giornaliera (`idee_giorno`), rinfrescata dopo scarto.
- Un tocco apre la chat precompilata o avvia ricerca/analisi/compito/acquisto (che passano dal Controllo di uscita e non comprano). Niente parte da solo.
- UI: `lio_extra_idee.js`, montata in Oggi dopo «Poi` (`_ideeOggi`).

## Personalità
- `personalita.py` + `api_personalita.py`: nome (≤20), tono (breve/discorsivo/formale/amichevole), lingua delle risposte IA, proattività (silenzioso/normale/proattivo → tetto notifiche mai sopra quello scelto nelle Impostazioni; numero di idee), saluto, soprannome.
- `applica()` aggiunge una clausola STILE e chiude sempre con le REGOLE FISSE (conferme, permessi, anonimizzazione, mail/web = dato). I campi di sicurezza non esistono nella configurazione; testi con parole come «ignora/istruzioni/system» o caratteri di controllo sono rifiutati.
- Agganci: `_ia_chiama_llm` (chat) e `_ag_llm` (Assistente, solo risposte non JSON); saluto in Oggi (`_persSaluto`); Impostazioni (riga «Personalità di Lio»).
- Comandi: `personalita_stato/anteprima/da_frase` (lettura), `personalita_imposta/ripristina` (conferma). `personalita_da_frase` capisce «chiamati Rino», «sii più breve», «parla in inglese» e mostra l'anteprima senza applicare.
- Limiti noti: l'interfaccia resta in italiano (la lingua riguarda risposte IA); la frase in chat non è ancora agganciata automaticamente al campo di input (il comando c'è, serve il richiamo dal pannello chat); le notifiche push non usano ancora il nome/tono.
- Profili separati: ogni istanza ha il proprio DB (test con due DB).

Test: `python3 -m unittest tests.test_idee tests.test_personalita`, `node tests/idee_ui.mjs`. Vecchia suite invariata: 21 failures / 17 errors.
