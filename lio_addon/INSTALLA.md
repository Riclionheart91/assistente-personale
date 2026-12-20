# Installare Lio come componente aggiuntivo (guida passo passo)

Stato: costruito e provato con un Home Assistant finto (avvio vero, sensore, salute, rifiuto del doppio avvio, migrazione).
NON ancora provato su un vero Home Assistant: il primo avvio sul Raspberry e' il vero collaudo. Il rollback e' sotto.

## 1. Aggiungi il repository
Impostazioni › Componenti aggiuntivi › Store › ⋮ › Repository › incolla
`https://github.com/Riclionheart91/assistente-personale` › Aggiungi. (Il ramo da usare e' quello predefinito: dopo l'unione di `addon-lio`.)
Poi ⋮ › Ricarica, apri «Lio» e premi Installa (la prima costruzione sul Raspberry richiede alcuni minuti).
Annota nella pagina l'indirizzo interno del componente (hostname tipo `xxxxxxxx-lio`): serve al punto 6.

## 2. Prepara le istanze
Dal Mac o da SSH, nella cartella del componente (`addon_configs/<codice>_lio`):
- copia `istanze.yaml.esempio` in `istanze.yaml`; incolla i blocchi `mail_assistant` e `lio_partner` presi da `apps.yaml` di AppDaemon;
- copia `secrets.yaml` (stesso formato di AppDaemon). Il file resta nella cartella del componente.

## 3. Porta i dati (prima la prova)
Da «Advanced SSH & Web Terminal»: `docker exec -it addon_<codice>_lio python3 /opt/lio/migra_da_appdaemon.py`
(poi `--esegui`). Copia database, token e dati del partner; l'originale non viene toccato.
In alternativa: copia a mano `mail_assistant` e `lio_utenti` da `addon_configs/a0d7b954_appdaemon` a `addon_configs/<codice>_lio`.

## 4. Passa da AppDaemon al componente
1. Fai una copia di `apps.yaml` (es. `apps.yaml.bak_addon`).
2. In `apps.yaml` commenta i blocchi `mail_assistant` e `lio_partner` (le altre app, clima/tapparelle/sveglia, restano).
3. Riavvia AppDaemon, poi avvia il componente Lio (attiva «Avvia all'avvio» e «Watchdog»).

## 5. Controlla
Registro del componente: «istanze: mail_assistant (salute :5057)…». Nel pannello compare l'host «addon» e il cuore batte
(`sensor.lio_attivo`, attributo `host: addon`). Se leggi «avvio rifiutato», AppDaemon ha ancora Lio acceso: completa il punto 4.

## 6. Tailscale (solo /lio)
`docker exec addon_a0d7b954_tailscale tailscale serve --bg --https=8443 --set-path=/lio http://<hostname-del-componente>:5055/lio`

## Rollback (2 minuti)
Ferma il componente, rimetti `apps.yaml.bak_addon`, riavvia AppDaemon. I dati originali sono rimasti dov'erano; le novita'
fatte dopo la migrazione restano nel componente (non tornano indietro da sole).
