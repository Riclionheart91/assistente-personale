# Cambiamenti

## 1.1.0
- Codice allineato a `integrazione-totale`: chat a thread, Libreria, Centro permessi, Controllo di uscita, acquisti, feed, osservatori, idee e personalita, memoria, esporta e podcast, pagine condivise, voce, MCP, browser isolato, obiettivi, contratti, salute e luoghi.
- Il pannello (cartella www/assistente) resta su Home Assistant e non fa parte dell'add-on.
- Tutte le funzioni nuove partono spente o con valori predefiniti.

## 1.0.0
- Prima versione: Lio gira come componente aggiuntivo, senza AppDaemon.
- Una istanza per processo (principale e partner), riavvio automatico, controllo di salute per il watchdog.
- Protezione contro il doppio avvio (lucchetto sul disco + sensore `sensor.lio_attivo`).
