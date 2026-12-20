# Lio

Lio legge posta, soldi, documenti e casa e ti scrive solo quando serve.

## Prima di avviare
1. Copia `istanze.yaml.esempio` in `istanze.yaml` nella cartella del componente (`addon_configs/…_lio`) e adattala.
   I blocchi sono gli stessi di `apps.yaml` di AppDaemon (puoi incollarli: `module` e `class` vengono ignorati).
2. Metti i segreti in `secrets.yaml` nella stessa cartella (stesso formato di AppDaemon).
3. Per portare i dati da AppDaemon: `python3 migra_da_appdaemon.py` (prima senza opzioni = prova, poi `--esegui`).
4. Spegni `mail_assistant` (e `lio_partner`) in `apps.yaml` di AppDaemon: due Lio insieme mandano notifiche doppie.
   Se dimentichi, il nuovo Lio si rifiuta di partire e lo scrive nel registro.

## Opzioni
- `log_level`: livello del registro.
- `istanze_file`, `secrets_file`: nomi dei file nella cartella del componente.
- `forza_avvio`: parte anche se vede un altro Lio attivo. Solo per emergenze.

## Porte (interne, non pubblicate)
5055 pannello/persone · 5056 istanza partner · 5057 salute principale · 5058 salute partner.
Per l'accesso da fuori inoltra con Tailscale verso `http://<hostname-del-componente>:5055/lio`.
