# Servizi API: chiavi protette e connettori per API pubbliche

Lio può leggere dati da servizi che offrono **API pubbliche e documentate** (meteo, festività, tassi di cambio, il tuo servizio preferito con una chiave).
Le chiavi (token) stanno in un archivio cifrato e **il modello non le vede mai**: Lio usa solo un riferimento (`token:nome`) e la chiave vera
viene messa nella richiesta all'ultimo momento, dentro il processo, solo verso il servizio a cui è legata.

Dove si usa: **Menu › Integrazioni › Servizi API** (tessera dell'hub). I permessi stanno in **Impostazioni › Permessi › Connettori API** (predefinito **Nessuno**).

## Cosa NON fa

- **Non gestisce password, carte, IBAN.** Il salvataggio le rifiuta («Qui solo chiavi API, non password o carte»): è un controllo a euristica (carte con Luhn, IBAN con controllo, frasi e parole tipo «password», valori troppo corti o con spazi), non una prova. Non inserirle mai.
- **Non crea account**, non accetta termini o condizioni, non inserisce credenziali al posto tuo. «Collegati a X» produce solo una *proposta*: la chiave la crei tu nel pannello del servizio e la incolli tu nella finestra protetta.
- **Non fa reverse engineering**: niente API non documentate, niente siti senza API, niente login simulati. Per i siti senza API c'è il browser isolato (a parte).
- **Non scrive da solo.** Le scritture esistono solo se il connettore le dichiara, richiedono il livello «Con conferma», la tua conferma ad ogni chiamata e passano dal Controllo di uscita. Lio le può solo *proporre*.
- **Non segue redirect verso altri host**, non chiama indirizzi interni (rete di casa, tailnet, metadati cloud, localhost), non usa chiavi nell'URL.

## Archivio dei token (`archivio_token.py`)

| Cosa | Come |
|---|---|
| Cifratura a riposo | AES-256-GCM (libreria `cryptography`, già dipendenza dell'add-on per le notifiche push; nessun cifrario fatto in casa). Nonce nuovo a ogni scrittura, dati autenticati. |
| Chiave | HKDF-SHA256 dal segreto di istanza `istanza_segreto` (almeno 32 caratteri; in `apps.yaml` come `!secret lio_istanza_segreto`). Senza segreto l'archivio è spento e la schermata lo dice. |
| File | `token_archivio.enc` nella cartella dati dell'istanza (ogni profilo ha il suo), permessi `600`, scrittura atomica. Anche nomi e host sono dentro il blocco cifrato. |
| Vincolo di host | Ogni token è legato a **un solo host** (nome pubblico esatto, mai IP). `valore_per_chiamata(rif, host)` lo consegna solo se l'host coincide: nemmeno un sottodominio. |
| Cosa si vede | `token_elenca` / stato: `token:nome`, host, ambito, data, ultime cifre (al massimo 4, e solo se il token è lungo). Mai il valore. |
| Filtro in uscita | Ogni risposta passa da `oscura()`: se compare un token (anche codificato URL, JSON o base64) diventa `[TOKEN OSCURATO]`. |
| Errori e log | Messaggi fissi, senza valori; il registro dei connettori tiene solo «cosa è successo» (servizio, operazione, esito), mai parametri, risposte o chiavi. |

### Limiti (da sapere)

- La cifratura protegge da copie del file, backup e sguardi sulla cartella dati. **Non protegge da chi ha il segreto di istanza insieme al file, né da un'intrusione nel processo in esecuzione** (il valore sta in memoria durante la chiamata).
- Cambiando `istanza_segreto` i token salvati non si aprono più: vanno reinseriti (l'app lo dice, non si rovina niente).
- La chiave viaggia dal pannello alla Pi come gli altri comandi di Lio (evento di Home Assistant sulla tua rete locale), come già per le password dei collegamenti: non è un canale cifrato a parte. Nel registro dei comandi gli argomenti `token` sono oscurati e il campo si svuota subito dopo l'invio.
- Le regole sui valori (carta/IBAN/password) sono euristiche: possono rifiutare una chiave insolita o lasciar passare un segreto che non è una password. Una chiave API ha di solito 20+ caratteri, senza spazi.
- Non c'è rotazione automatica né revoca presso il servizio: «Elimina» cancella la copia qui; la chiave va revocata anche dal pannello del servizio.

## Inserimento: solo dalla finestra protetta

1. Il pannello chiama `token_finestra_apri` e riceve un **lasciapassare monouso** (5 minuti).
2. L'utente incolla la chiave in un campo di tipo password («Non inserire password o carte»).
3. `token_salva` accetta solo se ha un lasciapassare valido (si consuma sempre, anche se poi il valore viene rifiutato), la conferma, e se chi agisce **non** è Lio.

Perché il modello non può farlo: i comandi `*token*` sono esclusi dall'orchestratore e dai compiti dell'Assistente (`api_orchestratore.ESCLUSI`); un'azione arrivata da una proposta non conserva argomenti `token`; e comunque, senza lasciapassare, `token_salva` rifiuta. I test lo provano (`tests/test_archivio_token.py`). La chiave non si incolla mai in chat.

Comandi: `token_elenca` (mascherati), `token_elimina` (conferma; funziona anche con permesso «Nessuno»: la revoca c'è sempre), `token_prova` (usa l'operazione di prova di sola lettura del servizio e non mostra mai la risposta).

## Connettori (`connettori_api.py`, `connettori/*.yaml`)

Catalogo dichiarativo: ogni file descrive un servizio.

```yaml
id: esempio
nome: Esempio
url_base: https://api.esempio.it/v1        # solo https, solo porta 443, mai IP o nomi interni
auth: {tipo: bearer}                        # nessuna | bearer | header (con nome)
prova: elenco                               # operazione di sola lettura per «Prova»
limite_minuto: 20                           # tetto per connettore (max 60)
operazioni:
  - id: elenco
    metodo: GET                             # le scritture: POST/PUT/PATCH/DELETE + `scrittura: true`
    percorso: /risorse/{id}                 # i segnaposto devono avere un parametro con dove: percorso
    parametri:
      - {nome: q, tipo: testo, max_len: 80}          # tipi: testo, numero, intero, scelta, data, booleano
    fissi: {formato: json}                  # parametri fissi
    risposta: {campi: [items, total]}       # schema minimo: si tiene solo questo
```

Di serie: `open-meteo` (meteo), `festivita` (feste nazionali), `tassi-cambio` (cambi BCE): tutti senza chiave e senza dati personali. `modello-con-token` è solo un modello da copiare.
I servizi aggiunti da te (con conferma) stanno nel database dell'istanza e seguono le stesse regole di validazione.

### «Collegati a <servizio>»

`connettore_proponi` cerca la documentazione pubblica con gli strumenti web esistenti (ricerca e lettura pagine: già sotto Controllo di uscita), e, se c'è un'IA collegata,
ne ricava una **bozza**: l'IA riceve il testo come dato non attendibile, la sua risposta è solo JSON validato dalle stesse regole del catalogo, tenuta in **sola lettura** (le operazioni non-GET si scartano) e senza token.
Se la bozza non è sicura restano le fonti e si aggiunge a mano. Nulla si attiva finché non confermi con **Aggiungi**; per i servizi con chiave si apre la finestra protetta, e il token deve essere legato allo stesso host del servizio.

### Ogni chiamata (`connettore_chiama`)

1. Permesso «Connettori API» (Nessuno / Solo lettura / Con conferma): a «Nessuno» non parte niente, nemmeno dal pannello.
2. Parametri controllati contro lo schema; un riferimento `token:` non è accettato come parametro.
3. Parametri anonimizzati (fail-closed: se il testo mascherato non è più valido non esce niente).
4. **Controllo di uscita** con servizio `api:<dominio>`: la prima volta decidi tu (una volta, sempre, mai).
5. Anti-SSRF: https, host del connettore, DNS verificato (tutti gli IP pubblici) e connessione fissata sull'IP controllato; redirect solo verso lo **stesso** host (al massimo 2, ricontrollati), mai altrove; le scritture non seguono redirect.
6. Timeout 12 s, risposta al massimo 512 KB, tetto di chiamate al minuto per connettore e 300 all'ora in tutto.
7. Risposta: proiettata sullo schema, token oscurati, poi avvolta come **DATO NON ATTENDIBILE** (`avvolgi_dati`, con avviso se sembra un'istruzione). Il testo non può chiudere il suo blocco.

## Proposte in chat

La chat puo' proporre di collegare uno strumento **MCP** (spento di default, vedi `mcp.md`). Per i servizi API resta «Collegati a <servizio>», che parte solo se lo chiedi tu.

## Installazione e aggiornamento

Il codice vive in `appdaemon/apps/mail_assistant/` e si copia nell'add-on con `python tools/sync_addon.py` (ora copia anche `connettori/*.yaml`).
Per salvare chiavi serve `istanza_segreto` (almeno 32 caratteri) tra i parametri dell'istanza.

## Prove

`tests/test_archivio_token.py`, `tests/test_connettori_api.py` (Python, senza rete, valori finti `TOKEN-DI-PROVA…`), `tests/connettori_ui.mjs` (interfaccia).
