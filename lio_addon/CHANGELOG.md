# Cambiamenti

## 1.3.0
- Chiamata a voce continua nel pannello: ascolto con il riconoscimento del browser, risposte a voce, interruzione parlando o toccando, fase dei lavori sotto l'avatar e annuncio quando finiscono. A turni, non in tempo reale.
- Il microfono parte solo con un tocco e si spegne a Termina, con schermo bloccato e dopo 2 minuti di silenzio. Password, codici, carte e IBAN non vengono inviati. A Lio arriva solo il testo, mai l'audio.
- Nessuna modifica al codice dell'add-on: cambia solo il pannello (vedi docs/voce.md).

## 1.2.0
- Spesa assistita (Esselunga): lista a spunte dall'inventario, confronto prezzi al chilo/litro con offerte, opzioni A/B/C, correzioni a voce o in chat, carrello preparato con totale parziale. Si ferma prima del checkout: il login e il pagamento li fai tu.
- Il browser per la spesa non c'è ancora: finché manca, Lio lo dice e tiene la lista (vedi docs/spesa.md).

## 1.1.0
- Codice allineato a `integrazione-totale`: chat a thread, Libreria, Centro permessi, Controllo di uscita, acquisti, feed, osservatori, idee e personalita, memoria, esporta e podcast, pagine condivise, voce, MCP, browser isolato, obiettivi, contratti, salute e luoghi.
- Il pannello (cartella www/assistente) resta su Home Assistant e non fa parte dell'add-on.
- Tutte le funzioni nuove partono spente o con valori predefiniti.

## 1.0.0
- Prima versione: Lio gira come componente aggiuntivo, senza AppDaemon.
- Una istanza per processo (principale e partner), riavvio automatico, controllo di salute per il watchdog.
- Protezione contro il doppio avvio (lucchetto sul disco + sensore `sensor.lio_attivo`).
