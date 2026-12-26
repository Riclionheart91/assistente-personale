# Strumenti esterni (MCP) in Lio

Lio sa collegarsi a **server MCP** (Model Context Protocol) scelti da te: note, calendari, ricerche, domotica di terzi, ecc.
Dove: *Impostazioni › Collegamenti › Strumenti esterni (MCP)*.

## Come funziona
1. **Collega** un server (solo tu, con conferma): nome, indirizzo, rete (Internet o «di casa»), token facoltativo.
   Il token va in `mcp_chiavi.json` (permessi 600, cartella dati del tuo profilo) e **non si rivede mai**. Il server parte in *sola lettura* e con **tutti gli strumenti spenti**.
2. **Aggiorna strumenti**: Lio chiede al server l'elenco e assegna a ciascuno un rischio, calcolato dal codice di Lio (nome, descrizione, suggerimenti del server: questi possono solo *alzare* il rischio):
   `Legge` · `Scrive` · `Agisce fuori` (invia, pubblica, esegue) · `Critico` (paga, compra, cancella, credenziali).
3. **Accendi** gli strumenti che vuoi. `Agisce fuori` e `Critico` chiedono «Ho capito il rischio».
4. **Livello del server**: solo lettura · lettura e proposte · scrittura con conferma. Si può anche sospendere o scollegare (cancella il token).

## Chi può fare cosa
| Rischio | Lio da solo | Tu |
|---|---|---|
| Legge (acceso) | esegue | esegue |
| Scrive | **proposta** da approvare | conferma ogni volta |
| Agisce fuori | **proposta** | conferma + «rischio capito» ogni volta |
| Critico | **proposta** | conferma + rischio capito ogni volta, e server a «scrittura con conferma» |

Pagamenti, acquisti, invii e cancellazioni non partono mai in automatico e non esiste «sempre».
Un compito dell'Assistente può usare l'azione `mcp` (solo se hai collegato un server): le letture vanno, il resto diventa una proposta in «Da decidere».
Se uno strumento cambia rischio verso l'alto dopo un aggiornamento, si **spegne** e va riapprovato.

## Sicurezza
- **Rete**: su Internet solo `https`, tutti gli IP pubblici, DNS fissato sull'IP controllato (no rebinding), nessun redirect. Server di casa/tailnet (10/8, 172.16/12, 192.168/16, 100.64/10) solo se li dichiari «privati». Loopback, link-local/metadata, porte di Lio (5050–5056) e Home Assistant (8123) sono **sempre vietati**.
- **Quello che esce**: ogni argomento passa dall'anonimizzatore (rigoroso su Internet, equilibrato su rete privata; se non è sicuro, **non esce niente**) e dal **Controllo di uscita** (servizio `mcp:<id>`), poi dai tetti: 30 chiamate/minuto per server, 300/ora in tutto, 20 per compito.
- **Quello che entra** è un *dato*: ripulito dai caratteri di controllo, troncato a 4000 caratteri, racchiuso in `<<DATO_ESTERNO … >> … <<FINE_DATO_ESTERNO>>` (il testo non può chiudere o falsificare il blocco) e segnalato se somiglia a un ordine («ignora le istruzioni…»). Non diventa mai un comando di Lio.
- **Permessi**: nuova connessione «Strumenti esterni (MCP)» (predefinita: lettura e proposta); a «nessuno» blocca tutto.
- **Profili**: ogni profilo ha elenco, token e registro propri.
- **Registro**: *Cosa è stato usato* mostra server, strumento, rischio e chi (utente/Lio); mai i contenuti.
- **Programmi locali (stdio)**: spenti di default. Si attivano solo in `apps.yaml` con `mcp_stdio_attivo: true` e una lista esatta di comandi:
  ```yaml
  mcp_stdio_attivo: true
  mcp_stdio_whitelist:
    - nome: esempio
      comando: ["/usr/bin/python3", "/config/tools/mcp_server_esempio.py", "--stdio"]
  ```
  Nessuna shell, ambiente minimo, mai da input dell'app.

## Provare in locale
`python3 tools/mcp_server_esempio.py --porta 8765 [--sse] [--token SEGRETO]` avvia un server finto con strumenti di ogni rischio (anche uno che prova a «dare ordini»). I test (`python3 -m unittest tests.test_mcp`, `node tests/mcp_ui.mjs`) lo usano; il loopback è consentito solo dal gancio di test, mai in produzione.

## Design (non implementato): Lio come server MCP
Idea per far usare Lio da altri assistenti (Claude, Copilot…) senza aprire la Pi a Internet:
- **Trasporto**: HTTP «streamable» su una porta dedicata (es. 5057), esposta **solo** via Tailscale Serve (`/mcp`), mai sul router. Bearer token per client, revocabile, salvato come gli altri segreti.
- **Strumenti esposti**: solo letture a basso rischio (`agenda_oggi`, `pratiche_aperte`, `cerca_documenti` solo titoli, `casa_stato`) più **proposte** (`proponi_promemoria`, `proponi_spesa`) che finiscono in «Da decidere». Nessuna scrittura diretta, nessun accesso a corpi di mail, allegati, Soldi o segreti.
- **Controlli**: stessi del Centro permessi (attore `esterno`, un livello per ogni client), Controllo di uscita per tutto ciò che lascia la Pi, anonimizzazione delle risposte, tetti per client, registro con client e strumento.
- **Isolamento**: un'istanza (token) per profilo; il partner non vede i dati di Riccardo.
- **Prima di costruirlo**: decidere se serve davvero (oggi bastano le app di Lio) e provarlo prima in sola lettura.

## La chat propone, non attiva (fase 5, spento di default)
Interruttore in *Strumenti esterni (MCP)* › «La chat propone connettori».
- Se nomini un servizio (Notion, GitHub, Trello, Slack, Immich, Paperless, Jellyfin…) la risposta aggiunge una frase: si puo' collegare un server MCP. Se hai un server collegato ma spento e lo nomini, te lo ricorda.
- **Non collega, non accende e non chiama niente**; non suggerisce indirizzi ne' programmi da installare: il server lo scegli tu.
- Guarda solo la frase che scrivi tu (mai mail, documenti o pagine). Al massimo una volta al giorno per proposta, mai durante una conferma o dopo una domanda, mai con il permesso a «Nessuno».
- Riconosce per nome (`proposte_mcp.py`), non capisce il bisogno: «i miei appunti» non basta. La frase non resta nello storico della chat.
