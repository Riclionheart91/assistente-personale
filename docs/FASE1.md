# Fase 1: posta, calendario, chat

## Chi fa cosa
- Riccardo: crea la password per app Gmail, registra l'app Entra (id applicazione), crea le chiavi IA, e le inserisce lui in `secrets.yaml` di AppDaemon. Nessuno le chiede o le vede.
- Claude: prepara i file e li applica a Home Assistant solo dopo il via libera esplicito. Nessun commit o push senza ok.

## Ordine
1. Revisione del codice nel repo (questo pacchetto).
2. Riccardo compila `secrets.yaml` partendo da `secrets.yaml.template`.
3. Copia di `appdaemon/apps/*` nella cartella apps di AppDaemon (dopo ok).
4. Primo avvio con il solo Gmail; controllo log e RAM.
5. Login Outlook: arriva una notifica con codice e URL, lo inserisci tu.
6. Prompt di Assist: incolla `homeassistant/assist_prompt.txt` nell'agente di conversazione.

## Test
`python3 -m unittest discover -s tests`

## Da verificare al primo avvio
- Gli import tra moduli fratelli funzionano in AppDaemon.
- Forma del risultato di `todo/get_items` (l'estrattore è difensivo).
- Nome esatto dei calendari e provenienza di `todo.promemoria`.
- `notify/mobile_app_rics_iphone` è l'iPhone giusto.
- RAM: 3 GB usati su 4. Misurare l'app dopo l'avvio.

## Limiti noti
- Primo avvio: solo ultimi 30 giorni; l'IA non elabora l'arretrato oltre il budget.
- Silenzio 22:00-7:30 senza eccezioni: le notifiche vanno in coda.
- Pannello a schede, bollette, Wallet: fasi successive.
