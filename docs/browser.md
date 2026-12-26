# Browser integrato di Lio

Lio può aprire, leggere e cercare nelle pagine web in un **browser isolato**, come il widget browser di Muse, ma con le regole di Lio.
**Non testato con un Chromium vero** (vedi «Cosa non è stato provato»).

## Come funziona
```
Lio (AppDaemon)  --token-->  worker (contenitore separato)  -->  Chromium headless, profilo temporaneo vuoto
   browser.py                  browser_worker.py                   (nessun cookie, nessun accesso tuo)
```
- `browser_sicurezza.py`: regole pure (URL, azioni, campi, iniezioni, truffe).
- `browser_worker.py`: API JSON `POST /v1/<comando>` con `Authorization: Bearer <token>`. Una sola sessione per volta.
- `browser.py`: client in Lio. Ogni sito passa dal **Controllo di uscita** (servizio `browser:<dominio>`, categoria «pagina»).
- `api_browser.py`: comandi `browser_*` e `naviga_avvia` (lavoro dell'Assistente: apre, legge, riassume).
- `lio_extra_browser.js`: Assistente › «Pagina web»: indirizzo, miniatura, **Ferma**, **Riprendi tu**.

## Regole fisse
1. Solo http/https. Mai credenziali nell'URL, mai file://, mai indirizzi interni (rete di casa, localhost, tailnet 100.64/10, `.ts.net`, `.local`, metadati cloud 169.254.169.254), anche camuffati (`2130706433`, `0x7f.1`) e dopo reindirizzamenti; il DNS è verificato (anti-rebinding), fail-closed.
2. L'indirizzo deve restare identico dopo l'anonimizzazione (anche decodificato: `Mario+Rossi`) e non contenere token, chiavi o sessioni.
3. Il testo delle pagine è **dato non attendibile**: avvolto in un blocco, con avviso se contiene frasi rivolte a un assistente. Nessun comando di Lio viene eseguito per ciò che dice una pagina.
4. **Mai** login, pagamenti, invii, registrazioni, accettazione di termini: il worker rifiuta questi clic e questi campi (password, carte, IBAN, email, telefono, documenti) anche se Lio li chiedesse. Si cliccano solo azioni innocue: rifiuta cookie, mostra altro, scegli variante, aggiungi al carrello.
5. Profilo temporaneo vuoto, cancellato a ogni chiusura; download disattivati; finestre di dialogo chiuse.
6. Limiti: 1 sessione, 12 pagine, 240 s totali, 90 s di inattività, testo 12.000 caratteri, miniatura piccola, 12 passi per lavoro.
7. Avvisi di truffa (http, punycode, nomi che imitano marchi, estensioni a rischio) mostrati all'utente.

## Cercare nel sito e fermarsi (fase 5, spento di default)
Lavoro «Pagina web» con un campo in piu', «Cosa cercare nel sito?». Lio apre la pagina, scrive la ricerca nel **solo** campo di ricerca, preme il solo pulsante di ricerca, legge i risultati e **si ferma**, lasciandoti l'indirizzo.
- Servono tutti: browser acceso, «Accendi la ricerca nel sito», permesso **con conferma**, e la tua conferma a ogni lavoro (`naviga_cerca_avvia`). `naviga_avvia` ignora la ricerca.
- Su una pagina di accesso o di pagamento (campo password o carta, indirizzo `/checkout`, `/cassa`, `/login`…) non scrive niente.
- Non preme pulsanti che pagano, accedono, inviano, prenotano o confermano, nemmeno se sembrano «cerca».
- Se la ricerca porta a un altro dominio, non lo legge.
- **Scrivere in un campo di ricerca e' comunque mandare quel testo al sito**: passa dal filtro dei dati personali.
- Non c'e' un lavoro che riempie il carrello: il worker non offre l'elenco dei pulsanti, e sui siti con accesso servirebbe la tua sessione (decisione tua, vedi `PIANO_MUSE.md` §7).
- Limite: un sito con la finestra di accesso nascosta in ogni pagina fa fermare Lio anche dove si potrebbe cercare.
- Corretto insieme: nell'app completa il lavoro «naviga» non riceveva mai il browser (ordine delle classi in `MailAssistant`).

## Permessi
Connessione **Browser integrato** in Impostazioni › Permessi, predefinita **Nessuno**:
- Nessuno = spento · Solo lettura = apre e legge · Lettura+proposta = come lettura · Con conferma = anche cerca nel sito e clic innocui (con conferma).
In più c'è l'interruttore «Accendi il browser» nell'Assistente (conferma esplicita).

## Installazione (worker separato)
Requisiti: macchina con ≥ 2 GB di RAM liberi (Chromium ~300–700 MB per pagina) e CPU ARM64/x86-64. Un Raspberry Pi 4/5 da 4 GB regge una sessione, ma rallenta Home Assistant: meglio un altro dispositivo (mini PC, NAS, VPS economico) in una rete **senza accesso alla LAN**.
1. Crea `.env` con `BROWSER_TOKEN=<32+ caratteri casuali>` (`openssl rand -hex 24`).
2. `docker compose -f browser_worker/docker-compose.yml up -d --build`.
3. In `secrets.yaml` della Pi: `lio_browser_token: <lo stesso>`; in `apps.yaml` (con backup) nel blocco `mail_assistant`: `browser_url: http://<host>:5060` e `browser_token: !secret lio_browser_token`.
4. Riavvia AppDaemon (lo fai tu). In Lio: Impostazioni › Permessi › Browser integrato (Solo lettura) e Assistente › Pagina web › «Accendi il browser».
Non esporre la porta 5060 a Internet. Se il worker gira su una VPS, mettila dietro Tailscale.

## Limiti noti
- Il controllo DNS avviene prima della richiesta: un attaccante molto abile potrebbe rispondere in modo diverso al secondo lookup di Chromium. Per questo il worker va tenuto **in una rete senza accesso alla LAN** (difesa in profondità, non solo codice).
- I siti con «Accedi con Google», CAPTCHA o contenuti dietro login non si leggono: Lio non accede; usa «Riprendi tu».
- Il partner ha lo stesso worker ma configurazione, permessi e consensi propri; una sessione per volta in tutto.

## Cosa non è stato provato
- Nessuna prova con Chromium/Playwright reali, né con il Dockerfile (versione immagine `v1.48.0-jammy` da verificare), né su Raspberry.
- Provate con un browser simulato: ricerca con arresto, SSRF, reindirizzamenti, clic/campi vietati, token, limiti, profilo cancellato, anti-iniezione, giro HTTP locale, permessi, lavoro «naviga».
