# Installare Lio come componente aggiuntivo (guida passo passo)

Stato: provato solo con un Home Assistant finto (avvio, sensore, salute, doppio avvio, migrazione). Mai costruito con Docker
né provato su un vero Home Assistant: il primo avvio sul Raspberry è il vero collaudo. Il rollback è in fondo.
Versione 1.1.0: contiene tutto il codice di Lio (chat, acquisti, feed, osservatori, memoria, pagine, voce, MCP, obiettivi,
contratti, salute…). Il pannello (`/config/www/assistente/`) NON è nel componente: resta dov'è e va aggiornato come sempre.

## 0. Prima di tutto
- Fai un backup completo da Impostazioni › Sistema › Backup.
- Il repository GitHub è **privato**: Home Assistant da solo non riesce a leggerlo. Scegli una delle due strade (punto 1).
- AppDaemon e il componente **non devono girare insieme**: due Lio sugli stessi dati si rovinano. Il componente rifiuta di
  partire se vede AppDaemon con Lio acceso.

## 1. Aggiungi il repository (scegli A oppure B)
**A. Repository privato con token.** Su GitHub crea un token «fine-grained» solo lettura sul repo `assistente-personale`
(Contents: Read-only). Poi in Home Assistant: Impostazioni › Componenti aggiuntivi › Store › ⋮ › Repository, incolla
`https://riclionheart91:<TOKEN>@github.com/Riclionheart91/assistente-personale#release-addon` › Aggiungi.
Il token resta nella configurazione di Home Assistant: non incollarlo in chat e revocalo quando non serve più.
**B. Cartella locale (nessun token).** Dal Mac, con la condivisione «addons» di Home Assistant (Samba), crea la cartella
`addons/lio` e copiaci **il contenuto** della cartella `lio_addon/` del ramo `release-addon` (config.yaml, Dockerfile, run.py,
app/…). Poi Store › ⋮ › Controlla aggiornamenti: Lio compare tra i componenti «Locali».
In entrambi i casi, apri «Lio», premi Installa (la prima costruzione sul Raspberry richiede alcuni minuti).
Annota nella pagina l'indirizzo interno del componente: con A è tipo `xxxxxxxx-lio`, con B è `local-lio`. Serve al punto 6.
(Se un giorno rendi pubblico il repository, basta l'URL semplice `https://github.com/Riclionheart91/assistente-personale#release-addon`.)

## 2. Prepara le istanze
Nella cartella del componente (`addon_configs/<codice>_lio`), via Samba o «Advanced SSH & Web Terminal»:
- copia `istanze.yaml.esempio` in `istanze.yaml` e incolla i blocchi `mail_assistant` e `lio_partner` presi da `apps.yaml` di AppDaemon;
- copia `secrets.yaml` (stesso formato di AppDaemon). Il file resta in quella cartella e non va mai in GitHub.

## 3. Porta i dati (prima la prova)
Da «Advanced SSH & Web Terminal»:
`docker exec -it addon_<codice>_lio python3 /opt/lio/migra_da_appdaemon.py` (prova, non scrive nulla),
poi `... migra_da_appdaemon.py --esegui`. Copia database, token e dati del partner; l'originale non viene toccato.
In alternativa copia a mano `mail_assistant` e `lio_utenti` da `addon_configs/a0d7b954_appdaemon` a `addon_configs/<codice>_lio`.

## 4. Passa da AppDaemon al componente
1. Copia `apps.yaml` in `apps.yaml.bak_addon`.
2. In `apps.yaml` commenta i blocchi `mail_assistant` e `lio_partner` (le altre app restano).
3. Riavvia AppDaemon, poi avvia il componente Lio e attiva «Avvia all'avvio» e «Watchdog».

## 5. Controlla
Nel registro del componente: «istanze: mail_assistant (salute :5057)…». Nel pannello l'host è «addon» e il cuore batte
(`sensor.lio_attivo`, attributo `host: addon`). Se leggi «avvio rifiutato», AppDaemon ha ancora Lio acceso: completa il punto 4.

## 6. Tailscale (solo /lio, mai Funnel)
`docker exec addon_a0d7b954_tailscale tailscale serve --bg --https=8443 --set-path=/lio http://<hostname-del-componente>:5055/lio`

## Aggiornare
Nuova versione sul ramo: Store › ⋮ › Controlla aggiornamenti › Lio › Aggiorna. I dati restano in `addon_configs/<codice>_lio`.

## Rollback (2 minuti)
Ferma il componente, rimetti `apps.yaml.bak_addon`, riavvia AppDaemon. I dati originali sono rimasti dove erano; le novità
fatte dopo la migrazione restano nel componente (non tornano indietro da sole).
