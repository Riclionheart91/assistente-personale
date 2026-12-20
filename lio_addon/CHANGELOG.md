# Cambiamenti

## 1.0.0
- Prima versione: Lio gira come componente aggiuntivo, senza AppDaemon.
- Una istanza per processo (principale e partner), riavvio automatico, controllo di salute per il watchdog.
- Protezione contro il doppio avvio (lucchetto sul disco + sensore `sensor.lio_attivo`).
