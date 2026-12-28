# Cambiamenti

## 1.8.2

- Controlli: «Risposte da preparare», scadenza dei contratti luce e gas, nome del fornitore e data dell'ultima copia locale leggono di nuovo i dati. Il controllo della posta falliva; gli altri venivano saltati senza avvisi, quindi ora potresti vedere segnalazioni nuove.

## 1.8.1
- Groq: quando rifiuta la risposta con «tool_use_failed», Lio recupera la richiesta del modello invece di restare senza risposta.

## 1.8.0
Orchestratore capo (sempre in prova, interruttore spento):
- Una voce sola: in chat decide lui; il comando di casa secco resta immediato.
- Legge anche mail, documenti e salute (interruttore a parte per impedirlo). Chiavi, password e IBAN restano nascosti.
- Può proporre modifiche a permessi e impostazioni: partono solo se scrivi «autorizzo».
- Scrive mail nuove: le leggi per intero e partono solo con il sì.
- Impara come si usa un comando e, se fallisce, si corregge e ripropone.
- Segue ricerche, analisi e osservatori che ha avviato e passa da solo al passo successivo.

## 1.7.0
- La chat aspetta di più prima di arrendersi e, se non risponde, dice il motivo.
- «Elencami le pratiche con un pulsante per chiedere»: un pulsante per ogni pratica.
- In prova, spento: «Orchestratore capo». Guarda tutte le aree di Lio, fa un piano e mette le modifiche in coda: si confermano in chat una alla volta.

## 1.6.2
- Due richieste nello stesso messaggio («… E per la bolletta …?») ricevono due risposte.
- In prova, spento: «Un solo cervello in chat». In Impostazioni si può confrontarlo con la chat di adesso usando il modello vero.

## 1.6.1
- Feed più semplice: titolo, una riga, un bottone, «Fatto» e «⋯» per il resto; poche schede alla volta.
- Lio indica al massimo 3 proposte; le altre si aprono con «Mostra le altre».
- Memoria che cresce (se accesa): capisce anche le frasi libere e chiede prima di ricordare.

## 1.6.0
- In chat: pulsanti Sì/No per le conferme e per chiudere le pratiche; quantità nella lista della spesa.
- Mail da scartare: la finestra resta aperta dopo ogni scelta.
- Chiavi e consumi unici per chat e lavori; la chiave Groq si può inserire dall'app.
- Novità in prova, spente finché non le accendi: lavori avviati dalla chat, routine e notifiche, memoria che cresce, frasi in chiamata, browser nei lavori, connettori proposti.

## 1.5.15
- Chiamata: il microfono parte al tocco della cornetta; gli avvisi restano in chat; se la voce di casa non risponde parla il telefono.

## 1.5.14
- Telefonata dentro la chat: i messaggi restano a schermo mentre parli; chiudi, microfono e tutto schermo in alto a destra. Il pulsante per chiamare è in alto, accanto alle impostazioni.
- Muto dal tasto della cuffia, dove il telefono lo consente.

## 1.5.13
- Casa: Home Assistant rifiutava la lettura di stanze e dispositivi, e Lio riprovava entità per entità restando bloccato oltre un minuto dopo ogni riavvio. Corretto.

## 1.5.12
- SearXNG: l'indirizzo si scrive dall'app (Ricerca web → SearXNG). Nel repository c'è l'app «SearXNG (per Lio)» da installare sul Raspberry.

## 1.5.11
- Barra in basso: solo Chat, Feed e Soldi. Obiettivi, Libreria e le altre schermate stanno nel pannello laterale, in alto a sinistra; le Impostazioni passano in alto a destra.
- Pannello laterale con le chat: si possono archiviare e riportare senza perdere messaggi.
- Impostazioni più corte: sei voci in prima pagina.
- Ricerca web: tolti Brave e Tavily (avevano piani d'uso). Restano SearXNG e DuckDuckGo.

## 1.5.10
- La chiave di Gemini si può cambiare dall'app (Assistente → Servizi di intelligenza artificiale → Gemini → Collega o Cambia chiave): vale subito anche per la chat, senza riavviare. «Scollega» torna a quella scritta nei file del Raspberry.

## 1.5.9
- Groq rispondeva sempre 403 e non faceva da riserva quando Gemini non era disponibile: ora Lio si presenta con il proprio nome.
- Chat a più passi (prova): Lio chiede ai modelli di usare gli strumenti come funzioni, non più solo scrivendo JSON nel testo; se il modello non ci riesce torna al modo di prima. Con l'interruttore spento non cambia niente.

## 1.5.8
- Chat a più passi (prova), spenta di default: per domande che toccano più cose Lio legge più dati prima di rispondere, solo in lettura. Si accende in Impostazioni → Giri automatici.
- La chat usa il nome del profilo: l'istanza personale non viene più chiamata «Riccardo».

## 1.5.7
- Tabella unica degli intenti della chat (prova, dietro «Capisci più richieste»): meteo, che ore sono, cosa ho in agenda, cerca nella posta. Solo letture.
- Chiamata continua (prova), spenta di default: microfono sempre aperto e voce di Lio da un motore vocale di Home Assistant, interrompibile come al telefono. Si accende in Impostazioni → Giri automatici; serve Whisper e un motore vocale (meglio locale, es. Piper).

## 1.5.6
- Casa: i sensori di temperatura esterni (modulo outdoor, giardino, balcone…) non generano più l'avviso «Fa freddo» come se fossero una stanza.

## 1.5.5
- «Mettila nel calendario» ora è un'azione: Lio ricorda di cosa parlavate, chiede la data se manca e poi conferma. Prima mostrava l'agenda del giorno.

## 1.5.4
- Meteo in chat («che tempo fa oggi?», «piove domani?»), dal meteo di Home Assistant. In prova: spento di default, si accende da Impostazioni → Giri automatici.
- L'entità meteo si può consentire in Impostazioni → Casa (sola lettura).

## 1.5.3
- Impostazioni → Giri automatici: interruttori per posta, spesa e acquisti, podcast. Spenti, il controllo automatico salta; nulla viene cancellato e le azioni a mano restano.

## 1.5.2
- Notifiche con l'icona di Lio: briefing del mattino, riepilogo «Per domani» delle 21 e avvisi degli osservatori passano dal Web Push di Lio (il tocco apre l'app). Se il push non raggiunge nessun telefono si ripiega su Home Assistant, senza pulsanti.
- Bollette già pagate in Wallet non contano più tra quelle da pagare.

## 1.5.1
- Libreria: le schede (Ricerca, Analisi, Compiti, Acquisto, Osservatori, Pagine web, Richiami) vanno a capo come chip e non si schiacciano più lettera per lettera.
- «Fa molto caldo» solo per l'aria di una stanza: niente più avvisi per scaldabagno, caldaia, elettrodomestici o valori sopra 45 °C.

## 1.5.0
- Ricollega Outlook da Lio, senza Home Assistant: in Impostazioni > Collegamenti (o dal pulsante "Sistema" nella Chat) vedi il codice e il link di Microsoft, accedi tu e Lio si accorge da solo che è collegato.
- Richiami: Lio tiene d'occhio bollette, pratiche, prezzi, consegne e pagine e ti avvisa quando cambia qualcosa (solo lettura, le proposte le confermi tu).
- Servizi API: archivio cifrato per chiavi API (mai password o carte) e connettori in sola lettura, permesso "Connettori API" su Nessuno di default.

## 1.4.0
- Nuova schermata Chat: avatar grande con stato ("Pronto · N cose da guardare"), avviso Outlook in una barra sottile, una sola card «Adesso» con Apri/Dopo, chip uguali (In sospeso, Spese, Bollette, Idee). Anche la spesa ha il nuovo aspetto: avatar con anello che gira, passo N di 5, barra, scelta A/B/C.
- Controllore di sicurezza: un secondo modello rivede ogni azione prima della conferma e può solo irrigidire (consenti/chiedi/blocca). Interruttore e registro in Impostazioni > Assistente.
- Stato dei lavori a tre livelli (frase breve, dettaglio, passi) con una sola card in Chat.
- Avatar animato originale (modulo pronto, non ancora collegato alla chiamata).
- Regole di dialogo più brevi e chiare nel prompt di Lio.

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
