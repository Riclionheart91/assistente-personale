# Benessere, luoghi, timer e sveglie

## Cosa fa e cosa NO
- **Benessere** (sonno, passi/allenamenti, battito a riposo) è **spento di default**. Si accende da Impostazioni › Assistente › Benessere, con consenso **per categoria**.
- I dati restano **solo sul Raspberry**, in `…/benessere/salute.json` (permessi 0600), uno per profilo (il tuo e quello del tuo compagno non si vedono).
- Non escono MAI: il Controllo di uscita rifiuta la categoria `benessere` anche con il controllo spento o con una regola «sempre»; i comandi `salute_*` sono esclusi dall'orchestratore (l'IA non li vede); l'anonimizzatore tratta come «salute» frasi su battito, ore di sonno, HealthKit; niente altoparlanti, pagine condivise, esportazioni, memoria («Cosa so di te») o chat: **in chat non si parla di dati di salute**.
- Nessuna diagnosi. Solo medie su 7 giorni e piccoli suggerimenti (es. «stasera ti ricordo di andare a letto prima»), sempre con l'avviso: *non è un consiglio medico*.
- Un tasto «Cancella tutti i dati di Benessere» elimina file, consensi e codici. Durata di conservazione 30 giorni / 90 / 6 mesi / 1 anno (i giorni più vecchi si cancellano da soli). Togliere una categoria cancella subito i suoi dati.
- Nota: il file è nella cartella dati di Lio. Se fai copie su MEGA/Drive, escludi la cartella `benessere/` (le copie di Lio non la inseriscono apposta, ma controlla la tua).

## Limiti iOS (onesti)
- Una web app (PWA) **non può leggere Salute/HealthKit**. Serve un Comando rapido che legge Salute e lo spedisce a Lio: parte da un'**Automazione personale** (es. ogni giorno alle 07:30). iOS a volte chiede conferma prima di eseguirla; se il telefono è bloccato può slittare.
- Il Comando rapido deve raggiungere il Raspberry: iPhone con **Tailscale acceso**.
- Le **sveglie vere** di iOS le crea solo un Comando rapido (Lio da solo non può): Lio mette la richiesta in coda e il Comando la ritira (sotto). Non è istantaneo: avviene quando il Comando gira.
- Il battito/sonno non sono nei sensori standard dell'app Home Assistant. L'app HA espone, se attivi i sensori, i **passi** (`sensor.<iphone>_steps`, serve il permesso Movimento): Lio può leggerli da HA (comando `salute_sorgenti_imposta`) se c'è il consenso «Attività».
- Il profilo del compagno: la rotta `/salute` è sul server del tuo Lio; per lui va aggiunta quando la sua istanza avrà il proprio inoltro (oggi è solo su 127.0.0.1). Finché non lo fai, Benessere per lui si usa solo da HA/sensori.

## Impostare il Comando rapido (passi)
1. Benessere › «Crea codice per il Comando rapido». Il codice (`dXXXXXX.…`) si vede **una volta**: copialo subito. «Nuovo codice» sostituisce il vecchio (che smette di funzionare).
2. App **Comandi** › Automazione › Nuova › «Ora del giorno» 07:30 › Esegui subito.
3. Azioni: «Trova campioni Salute» per *Sonno* (ultimo giorno), poi per *Passi* e *Frequenza cardiaca a riposo*; calcola ore (sonno_ore = somma durate in ore).
4. «Ottieni contenuti dell'URL»: URL `https://homeassistant-1.tail5d3791.ts.net:8443/salute`, Metodo **POST**, Corpo **JSON** con i campi:
   - `token` (testo: il codice, incollato nel Comando; non scriverlo in note o chat)
   - `sonno_ore` (numero 0–24), `sonno_profondo_min`, `sonno_rem_min`
   - `passi` (0–100000), `energia_kcal`, `allenamento_min`
   - `fc_riposo` (20–250)
   - facoltativi: `giorno` (`AAAA-MM-GG`, al massimo 31 giorni fa), `fonte` (≤30 caratteri)
   Campi diversi → l'**intera** richiesta viene rifiutata (400). Categoria senza consenso → rifiutata.
5. Tailscale Serve deve inoltrare anche `/salute` (oltre a `/lio`):
   `docker exec addon_a0d7b954_tailscale tailscale serve --bg --https=8443 --set-path=/salute http://a0d7b954-appdaemon:5055/salute` (verifica i nomi con `docker ps`).
6. Limiti del server: 30 richieste/minuto per indirizzo; dopo 10 codici sbagliati l'indirizzo è bloccato 10 minuti; la rotta rifiuta ogni richiesta con intestazione `Origin` (mai da browser).

## Sveglie vere di iOS (coda)
In chat/impostazioni Lio può mettere in coda «sveglia alle 06:45» (comando `sveglia_chiedi`, con conferma). Comando rapido «Sveglie di Lio» (automazione ogni mattina/sera):
1. POST allo stesso URL `/salute` con JSON `{"token": "…", "coda": "sveglie"}` → risposta `{"data":{"sveglie":[{"id","ora","etichetta"}]}}`.
2. Per ogni elemento: azione «Crea sveglia» con ora ed etichetta.
3. POST `{"token": "…", "coda": "sveglie", "fatte": ["<id>", …]}` per togliere quelle create.
(Il token è lo stesso del Comando di Benessere; la coda funziona anche con Benessere spento perché non contiene dati di salute.)

## Promemoria di luogo
- Chat: «quando arrivo a casa ricordami di spegnere il forno» (anche «quando esco da…»). Lio risponde con la proposta e **aspetta il tuo sì** (rispetta il Centro permessi, collegamento Calendario e promemoria).
- Serve scegliere la persona HA da seguire (Impostazioni › Luoghi e timer, es. `person.riccardo`) e, per luoghi diversi da Casa, aggiungere la zona (`zone.palestra`).
- Lio guarda lo stato della persona ogni minuto; **non registra gli spostamenti**: conserva un solo valore (l'ultimo stato) per riconoscere il passaggio, e il promemoria scattato viene cancellato. Precisione e ritardo dipendono dalla posizione dell'app HA sul telefono.
- Ognuno ha i propri luoghi e promemoria (profili separati).

## Timer
- Chat: «imposta un timer di 10 minuti per la pasta», «avvisami tra 2 ore di chiamare Marco». Arriva una notifica dell'app HA con i bottoni **«Tra 10 minuti»** e **Ok**. I timer sopravvivono al riavvio di AppDaemon (sono nel database); un timer scaduto durante lo spegnimento suona al riavvio.
- Limite: la notifica non è una sveglia di iOS (può restare silenziosa con Non disturbare/Focus). Per svegliarti usa la sveglia vera (coda sopra).
- Massimo 20 timer, da 30 secondi a 24 ore.

## Prove
`python3 -m unittest tests.test_salute` e `node tests/salute_ui.mjs`. Nulla provato su iPhone reale: Comandi rapidi, Tailscale Serve e la posizione dell'app HA vanno verificati da te.
