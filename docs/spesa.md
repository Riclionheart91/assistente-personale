# Spesa assistita (Esselunga)

Lio prepara la spesa **fino al carrello** e si ferma: «Apri il carrello e paga tu.»
**Stato: logica, comandi, schermate e test pronti. Il browser vero non c'è ancora** (vedi «Cosa manca»).

## Cosa fa
1. **Lista da inventario** – `acquisti_spesa_inventario` (solo lettura) legge l'inventario di casa (stesso client e stesso token `inventario_token` di «Cosa manca in casa») e propone «Da inventario: cosa aggiungo?» con i prodotti finiti o sotto scorta già spuntati. L'utente toglie/aggiunge spunte e tocca **Conferma** (o dice «fatto»).
2. **Confronto** – `acquisti_spesa_avvia` cerca ogni prodotto in negozio e `motore_spesa.py` (puro) calcola prezzo al kg/l/pezzo, applica le offerte non scadute, esclude le marche non volute e propone 2-3 opzioni A/B/C con una riga di spiegazione («€/kg 6,40 · -20% fino al 31/12 · il più conveniente al chilo»).
3. **Criterio cambiabile** – prezzo al chilo (predefinito), prezzo più basso, offerte migliori, solo offerte, marca preferita, marche escluse. A voce o in chat: «solo offerte», «preferisco X», «niente Y» → `acquisti_spesa_criterio` ricalcola le opzioni non ancora scelte.
4. **Scelta e correzioni** – `acquisti_spesa_scegli` (A/B/C), `acquisti_spesa_togli`, `acquisti_spesa_sostituisci`, `acquisti_spesa_opzioni` (anche «altri gusti»), `acquisti_spesa_aggiungi`. `acquisti_spesa_frase` capisce le frasi italiane («togli le vitasnelle», «sostituisci X con Y», «dammi le opzioni per X, anche altri gusti», «aggiungi detergente intimo», «fatto»).
5. **Carrello preparato** – righe, quantità, prezzo, risparmio, **totale parziale e numero di pezzi** a ogni modifica (importi in centesimi). `acquisti_spesa_riepilogo` rilegge il carrello nel negozio, segnala le differenze e mostra «Apri il carrello e paga tu.».
6. **Riga di stato** – fasi «Leggo l'inventario · Cerco le offerte · Confronto i prezzi · Aggiungo al carrello · Verifico il carrello» (n/5) nella pillola di stato dell'Assistente (`acquisti_spesa_stato`, campo `riga_stato`).

Interfaccia: `lio_extra_spesa.js` (carte spuntabili in chat, stile `ch-card`/token del tema); in chat «fai la spesa» propone la carta, e a spesa avviata «togli X…» propone «Applico alla spesa» (parte solo al tocco).

## Regole che non si allentano
- Lio **non paga, non compila il checkout, non inserisce password, carte, IBAN o codici**; nessun codice in chat: il login lo fa l'utente con «Riprendi tu».
- Nessun comando di pagamento esiste: i comandi sono tutti `acquisti_spesa_*` (permesso «Acquisti e ricerche prodotti»; con «Nessuno» tutto si ferma). Le frasi tipo «paga», «ordina», «inserisci la password» sono rifiutate.
- `acquisti.blocca_dati_pagamento` filtra ogni argomento di ogni comando.
- `NegozioEsselunga` ammette solo `cerca`, `aggiungi`, `togli`, `leggi_carrello`; qualunque altra azione (`checkout`, `paga`, `login`…) solleva `AzioneVietata`. Solo esselunga.it.
- Il testo di pagine, nomi e offerte è **dato**: se prova a dare ordini al modello, il prodotto è scartato; i link non esselunga.it sono eliminati. Lo stesso vale per i nomi dell'inventario.

## Interfaccia verso il browser (`negozio_esselunga.py`)
`NegozioEsselunga(backend)` con `cerca(prodotto)`, `aggiungi(prodotto_id, qta)`, `togli(prodotto_id, qta=None)`, `leggi_carrello()`.
Il backend implementa gli stessi quattro metodi (`cerca(q)`, `aggiungi(pid, qta)`, `togli(pid, qta)`, `carrello()`) e solleva `LoginRichiesto` se il sito chiede l'accesso. Oggi:
- `BackendNonDisponibile` (predefinito): dice «Il browser per la spesa non è ancora collegato», non inventa prodotti; la lista resta salvata;
- `BackendSimulato`: catalogo finto, solo per i test.
Il backend vero si collega impostando `spesa_backend` sull'istanza (non serve toccare i comandi).

## Cosa manca
- **Worker browser reale** (Chromium) quando esisterà la VM: profilo persistente **solo per esselunga.it**, login fatto a mano dall'utente, azioni ammesse solo cerca/aggiungi/togli/leggi carrello, checkout e pagamento vietati anche nel worker (come già in `browser_sicurezza.py`).
- Profilo con login e flusso «Riprendi tu» per la spesa.
- **Miniatura in diretta** della pagina e pulsante **«Apri browser»**.
- Passaggio dal Controllo di uscita (`browser:esselunga.it`) e dal permesso Browser per il backend reale.
- Prova con il sito vero: i selettori, i formati dei prezzi e delle offerte non sono mai stati visti. Provato solo con il backend simulato.
- Quantità abituali per prodotto (oggi 1 a voce; l'inventario non le dà in modo affidabile).
- Il sensore HA/notifica a fine lavoro non c'è: la riga di stato si legge dalla chat.
