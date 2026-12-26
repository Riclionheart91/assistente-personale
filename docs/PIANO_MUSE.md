# Lio verso Muse: revisione e piano

Data: 25 dic 2026. Stato: proposta, nulla di quanto segue e' implementato.

## 1. Il riferimento
Muse (Meta, settembre 2026) e' un agente personale che porta avanti compiti lunghi anche ad app chiusa, mostra l'azione esatta
e aspetta l'ok prima di inviare o comprare, ricorda preferenze che l'utente puo' leggere e correggere, e propone cose di sua iniziativa.
Schermate descritte dalle recensioni: chat, Feed, Idee, Obiettivi, Libreria, attivita' programmate, registro delle azioni.
Limite: le pagine ufficiali erano bloccate dalla rete della sessione; il quadro viene da estratti di ricerca, in buona parte di terzi.

## 2. Dove siamo
**Gia' allineato:** chat come prima schermata, Feed, Idee, Obiettivi, Libreria, chiamata vocale, avatar, memoria modificabile,
osservatori, lavori in secondo piano, proposte con conferma, permessi per collegamento, controllore (secondo modello),
controllo di uscita. La grafica somiglia gia'; la sicurezza e' un punto forte.

**Il divario e' nel comportamento.** La chat non e' un agente.

| # | Constatazione nel codice | Effetto |
|---|---|---|
| 1 | La chat decide con regex (`core_base.chat_intent`, `intenti.py`, `casa.riconosci`); l'IA arriva dopo | Capisce bene solo le frasi previste |
| 2 | Tre cicli agentici separati: `api_chat._chat_pianifica` (4 passi, strumenti scritti nel prompt), `orchestratore.py` (registro comandi, usato da `lio_chiedi` nel Centro), `agente.py` (lavori lunghi) | Ogni capacita' nuova va collegata piu' volte |
| 3 | Due livelli per i modelli: `sources.LLMRouter` (chat, Gemini/Groq) e `provider_ai.Router` (Assistente, anche Claude) | Due quote, due contatori, la chat non usa i modelli migliori |
| 4 | La chat non avvia ricerche, analisi o compiti di `agente.py` | «Cercami il miglior contratto luce» non diventa un lavoro |
| 5 | La risposta arriva tutta insieme (richiesta/risposta, timeout 25 s) | Nessun «sto guardando la posta…», nessuna continuazione |
| 6 | Tanti giri a timer indipendenti; non ho trovato attivita' ricorrenti definite dall'utente | Proattivita' rumorosa o assente; manca «ogni venerdi' fammi il punto» |
| 7 | La memoria si riempie da comandi e schermate, non dalla conversazione | Lio non «impara» parlando |
| 8 | «Riccardo» scritto nei prompt della chat (`api_chat.py`), anche se esiste `_nome()` | L'istanza partner si sente chiamare col nome sbagliato |

**Manutenzione:** `panel_main.js` ha 5850 righe; il backend e' duplicato (`appdaemon/` e `lio_addon/app/`, tenuti uguali con
`tools/sync_addon.py`). Test: 1060 Python passati; `tests/panel_smoke.mjs` fallisce perche' il suo finto DOM non ha `classList.contains`.

## 3. Piano
Ogni fase sta dietro un interruttore, si prova sul Pi e si accende solo se i criteri sono soddisfatti. Stime: tempo mio di
scrittura e test, escluse le prove sul Pi.

### Fase 0 — Basi (circa mezza giornata)
- Correggere `panel_smoke.mjs` e il nome nei prompt.
- Allargare `dev/eval_casi.json` con 30-40 richieste vere a piu' passi, e misurare oggi: senza numeri non sappiamo se miglioriamo.
- **Fatto quando:** test tutti verdi, punteggio di partenza scritto.

### Fase 1 — Un solo cervello (1-2 giornate) · il salto principale
- La chat usa `Orchestratore` sul registro dei comandi (gia' con permessi, controllore e proposte); gli strumenti scritti a mano
  in `_chat_pianifica` diventano comandi del registro.
- Un solo router dei modelli (`provider_ai.Router`), con chiamata nativa agli strumenti dove il provider la offre e il
  protocollo JSON come ripiego.
- Le regole restano solo per si'/no, comandi casa immediati e funzionamento senza IA.
- **Invariato:** nessuna scrittura senza conferma; dopo aver letto mail o file niente comandi alla casa.
- **Fatto quando:** l'eval supera il punteggio di partenza, nessun test di sicurezza cambia, risposta semplice entro pochi secondi.

### Fase 2 — Lavori dalla chat, con avanzamento (1-2 giornate)
- Strumento «avvia lavoro» (ricerca, analisi, compito, osservatore) dalla conversazione.
- Stato in tempo reale nella chat (`stato_lavoro.py` c'e' gia') via eventi, risultato come messaggio e notifica.
- Approvazioni come schede nel thread: cosa fara', verso chi, con quale contenuto; Approva / Modifica / No.
- **Fatto quando:** chiedo una ricerca, chiudo l'app, ricevo il risultato nella stessa conversazione.

### Fase 3 — Iniziativa e routine (1-2 giornate)
- «Programmati»: attivita' ricorrenti dette a parole («ogni lunedi' alle 8 …»), elenco, pausa, elimina.
- Un solo «battito»: raccoglie gli eventi dei giri esistenti, sceglie cosa merita una notifica, il resto va nel riepilogo;
  silenzio notturno, tetto giornaliero, «meno/piu' spesso».
- **Fatto quando:** non piu' di N notifiche al giorno (N lo scegli tu) e nessun doppione.

### Fase 4 — Memoria che cresce (circa 1 giornata)
- Dopo la conversazione Lio propone cosa ricordare; salvi con un tocco (regole di `memoria.py` invariate, mai dati sensibili).
- La memoria guida suggerimenti, idee e obiettivi; «perche' me lo dici?» mostra la fonte.
- **Fatto quando:** una preferenza detta oggi cambia una risposta di domani, ed e' visibile e cancellabile.

### Fase 5 — Voce, browser, connettori (da decidere dopo)
- Chiamata con risposta a flusso; browser isolato (`browser_worker/`) per compiti veri fino al passo prima del pagamento;
  connettori MCP proposti dalla chat.

### In parallelo
Spezzare `panel_main.js` quando si tocca un'area; eliminare la copia `appdaemon/` se ormai usi solo l'add-on.

### Avanzamento (25 dic 2026)
- Fase 0: nome del profilo nella chat; 10 casi a piu' passi nell'eval (**punteggio di partenza non misurato**: servono le chiavi, si lancia sul Pi). `panel_smoke.mjs` aggiornato solo in parte: dal passo Wallet in poi descrive un'interfaccia vecchia.
- Fase 1, primo pezzo: interruttore `agente_chat` (spento). La chat fa fino a 6 passi e legge un elenco chiuso di comandi (`chat_strumenti.py`).
- Fase 1, secondo pezzo (1.5.9): chiamata nativa agli strumenti nella chat a più passi (`chat_nativo.py`), con ripiego sul JSON. Provata solo con finti modelli, non con Gemini/Groq veri.
- Fase 1, terzo pezzo (26 dic 2026): interruttore `cervello_unico` (spento). Con un modello disponibile decide lui; le regole restano per sì/no, casa, lavori e come ripiego. Sei letture in più. Non provato con Gemini/Groq veri.
- Fase 1, quarto pezzo (26 dic 2026), stesso interruttore: scelta del modello dalle impostazioni dell'app (`scelta_modello.py`); gli strumenti di lettura sono comandi del registro con permessi (`api_chat_strumenti.py`); prova con modello vero da Lio (`api_prova_chat.py`). La chat tiene il suo ciclo a passi: non usa `orchestratore.py`, che resta per `lio_chiedi`.
- Fase 1, orchestratore «capo» (26 dic 2026, interruttore `capo_chat`, spento): `capo.py` + `api_capo.py`. Vede tutte le aree (non corpi di mail, documenti, salute, chiavi), mette le modifiche in coda e le conferma una alla volta. Non provato con un modello vero.
- Capo, 1.8.0: unica voce in chat, legge i contenuti riservati (`capo_riservati`), modifiche delicate con «autorizzo», mail nuove, correzione dagli errori, missioni (`capo_giro`).
- Fase 1, da fare: lanciare la prova sul Pi e confrontare i due numeri.

- Fase 5 (26 dic 2026), tre pezzi, tutti **spenti** e non provati dal vivo: frasi di avanzamento in chiamata (`voce.md`; la risposta del modello non e' a flusso), ricerca nel sito con arresto (`browser.md`), proposte MCP in chat (`mcp.md`).
  Restano tue: dove far girare il worker del browser e installarlo; se aggiungere lo streaming del modello; browser con la tua sessione (carrello).
  Prima di pubblicare: `python3 tools/sync_addon.py` (l'add-on e' una copia).

## 4. Cosa non copiare
Pagamenti e invii automatici, agente con login nei tuoi account, dati in un computer nel cloud: restano le conferme e il dato a casa.
Il modello e la potenza di Muse non sono replicabili su un Raspberry: la qualita' dipendera' dal provider scelto.

## 5. Decisioni tue
1. Per la chat posso usare un modello a pagamento (es. Claude) con un tetto mensile, o restiamo su Gemini/Groq gratuiti?
   Cambia molto il risultato della Fase 1. Con un provider esterno il testo passa dall'anonimizzazione, ma esce di casa.
2. Usi ancora AppDaemon o solo l'add-on?
3. Parto da Fase 0 + 1?

## 6. Aggiornamento: solo l'hardware gia' disponibile
Il Raspberry Pi 4 non basta per tutte le funzioni volute e non si compra un nuovo server. Ripartizione proposta (da verificare):

| Dispositivo | Ruolo |
|---|---|
| Raspberry Pi 4 (sempre acceso) | Home Assistant, dati di Lio, chat, giri essenziali |
| MacBook (quando e' acceso) | Lavori pesanti: browser (`browser_worker/`, gia' separabile), OCR, trascrizione; se spento il lavoro resta in coda |
| iPhone | App: OCR dei documenti e voce eseguiti sul telefono |
| IA esterne | Ragionamento, con anonimizzazione come oggi |

Ordine: Fase 0 (compresa la misura di RAM e CPU sul Pi), Fase 1, scarico dei lavori sul MacBook, app iPhone, poi fasi 2-4.
RAM del Pi: 4 GB. Da sapere ancora: modello e RAM del MacBook. Per TestFlight serve il programma sviluppatori Apple a pagamento.

### Misura del 25 dic 2026 (una lettura, a riposo, dalle schermate di Home Assistant)
Pi: 3 GB usati su 4, CPU 16%. RAM per app: Immich 15,3%, Whisper 7,2%, Jellyfin 3,2%, Lio 2%, Postgres 1,9%.
Lio non e' cio' che satura il Pi. Le fasi 0-4 si possono fare sul Pi; il browser (Chromium) resta da spostare sul MacBook.
Picchi (Immich che elabora, Whisper che trascrive) non misurati.

## 7. Browser assistito nell'app iPhone
Browser interno all'app (WKWebView) per i siti dove serve il tuo account, per primo il carrello Esselunga.
- Funziona solo con l'app aperta. Pagine pubbliche: lettura leggera sul Pi (`provider_ai.Web`). Navigazioni lunghe: MacBook.
- La password la scrivi tu; Lio non la legge e non la salva. Le regole di `browser_sicurezza.py` si riusano, con una sola
  eccezione decisa sito per sito: navigare dentro la sessione che hai aperto tu.
- Conferma prima di ogni passo che spende o invia; il pagamento lo fai tu. Il testo delle pagine resta dato non attendibile.
- Ordine: insieme all'app iPhone, dopo le fasi 0 e 1. Richiede l'installazione dal Mac o TestFlight.

## 8. VM Oracle
Se la VM viene concessa, il browser automatico va li' invece che sul MacBook (sempre accesa). Vedi `VM_ORACLE.md`.
