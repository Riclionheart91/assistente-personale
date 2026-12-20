# Lio ibrido: dati a casa, lavoro pesante in cloud — studio

Data: 20 dic 2026 · Stato: studio, nulla di quanto segue e' implementato.

## 1. Conclusione (leggi questa)
- **Non spostare Lio intero in cloud.** Lio vive di dati che devono restare a casa (posta, soldi, documenti, token, archivio SMB) e
  comanda la casa (Home Assistant e' in LAN). In cloud servirebbero tunnel permanente, copia dei dati e un nuovo bersaglio da difendere.
- **Prima misura, poi decidi.** Il passaggio all'add-on (branch `addon-lio`) toglie AppDaemon dal mezzo e dovrebbe gia'
  alleggerire il Pi. Il cloud serve solo se, dopo, restano lavori davvero pesanti.
- **Se serve, ibrido minimo (Fase 1):** un piccolo server europeo senza stato che fa solo OCR/lettura PDF e smistamento verso le IA,
  riceve **solo testo gia' anonimizzato** o file che l'utente ha marcato «non sensibili», restituisce il risultato e **non conserva nulla**.
  Costo atteso: circa 6–8 euro/mese (Hetzner CAX11, vedi §5).
- **Non esce mai dal Pi:** token Outlook/Google/Drive, database, chiavi IA, IBAN/codici fiscali/password, documenti sanitari e legali,
  archivio SMB, comandi della casa, foto (iCloud Photos non si tocca).

## 2. Dove Lio e' pesante (da misurare sul Pi)
| Lavoro | Perche' pesa | Sensibile? | Spostabile? |
|---|---|---|---|
| OCR di scansioni (tesseract + poppler) | CPU/RAM a raffiche, secondi per pagina | Spesso si' (bollette, ricevute) | Solo dopo controllo di uscita, o in locale |
| Indicizzazione archivio SMB | I/O di rete, hash, estrazione testo | Si' | No (resta a casa; magari piu' lenta e di notte) |
| Chiamate alle IA (Gemini/Groq/altre) | Attesa di rete, non CPU | Dipende | Gia' in cloud: serve solo un punto unico con limiti e anonimizzazione |
| Ricerca/analisi dell'Assistente (agente) | Molte chiamate IA + lettura Libreria | Dipende | Parte «ragiona» si', parte «legge i dati» no |
| Sincronizzazioni posta/calendario | Rete, periodiche | Si' | No |
| Pannello/endpoint | Leggero | – | No |

Regola: si sposta il **calcolo**, mai il **dato**. Un lavoro e' spostabile solo se l'input puo' passare dal «Controllo di uscita»
(anonimizza.py/uscita.py) senza perdere senso.

## 3. Architettura proposta (Fase 1)
```
Pannello/PWA ──Tailscale──▶ Lio sul Pi (add-on) ──[testo anonimizzato / file «non sensibile»]──▶ Worker in cloud ──▶ IA / OCR
                                    ▲                                                               │
                                    └───────────────── risultato (JSON) ◀───────────────────────────┘
```
- **Worker senza stato**: un contenitore con tesseract + un piccolo servizio HTTP; coda in memoria, nessun disco persistente, nessun database.
- **Chi chiama chi**: sempre il Pi chiama il cloud (mai il contrario). Nessuna porta aperta sul Pi, nessun accesso del cloud a Home Assistant.
- **Autenticazione**: rete privata Tailscale tra Pi e worker (oppure HTTPS + token a scadenza breve firmato dal Pi); un token per lavoro.
- **Dati**: il Pi manda il minimo (testo anonimizzato o un file singolo), il worker risponde e cancella subito; log senza contenuti.
- **Cifratura**: TLS in transito; se il file e' sensibile ma serve l'OCR, cifratura con chiave del Pi non e' utile (il worker deve leggerlo):
  quindi **quei file restano in locale**.
- **Audit**: il Pi registra ogni invio (cosa, quando, perche', esito) nella Libreria, visibile nel Centro permessi.
- **Interruttore**: se il worker non risponde o l'utente lo spegne, Lio torna a lavorare in locale (piu' lento, ma funziona).

## 4. Rischi e punti di rottura
- Server non raggiungibile → fallback locale (da progettare e provare per primo).
- Anonimizzazione imperfetta (nomi propri, indirizzi) → soglia prudente: nel dubbio non esce; revisione a campione nel Controllo di uscita.
- Costi che salgono per errore (cicli di richieste) → limite giornaliero e allarme su Lio.
- Fornitore di cloud: log e backup di terzi → scegliere UE, disattivare snapshot e log applicativi.
- GDPR: i dati personali dell'utente trattati per uso personale; il compagno e' un secondo interessato → il suo Lio non deve usare il worker
  senza suo consenso esplicito (impostazione per profilo).
- Complessita' di manutenzione per una persona sola: ogni pezzo in piu' e' un pezzo che si rompe.

## 5. Costi (verificati dove indicato)
- **Hetzner Cloud**, prezzi in vigore dal 15 giu 2026, IVA esclusa, da [pagina ufficiale Hetzner](https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/):
  CAX11 (ARM, Germania/Finlandia) **5,99 €/mese**; CX23 (x86) **5,49 €/mese**. Con IVA italiana 22%: circa 7,3 € e 6,7 €.
  I server negli USA costano molto di piu' e non servono.
- **Fly.io** e **Google Cloud Run**: le pagine ufficiali dei prezzi non sono state raggiungibili durante lo studio → **costi non verificati**,
  non li uso nel confronto. Cloud Run e' in genere a consumo (potrebbe costare quasi zero con pochi lavori), ma e' da controllare prima di sceglierlo.
- Le IA (Gemini/Groq) restano a parte, con i limiti gia' impostati.

Scelta consigliata se si procede: **Hetzner CAX11 in Germania/Finlandia**: prezzo fisso e prevedibile, UE, immagine Docker ARM identica a quella del Pi.

## 6. Piano a fasi (con criteri di successo)
0. **Misura (1 settimana dopo l'add-on)**: tempo di risposta del pannello, CPU/RAM del Pi, durata OCR/indicizzazione. Successo: numeri scritti; se il Pi sta sotto
   il 60% di CPU e le risposte sotto 1 s, **fermarsi qui**.
1. **Worker OCR/IA senza stato** per i soli file «non sensibili» e i testi anonimizzati. Successo: stesso risultato del locale su 20 documenti di prova,
   zero contenuti nei log del cloud, fallback locale provato spegnendo il server.
2. **Analisi pesanti dell'Assistente** (confronti, riassunti lunghi) tramite il worker, con anteprima di cio' che esce. Successo: tempo dimezzato, nessun dato sensibile uscito (audit).
3. **Solo se serve**: seconda copia di sola lettura del pannello in cloud per quando il Pi e' spento. Non prima.

## 7. Cosa decidere
1. Procedo con la sola Fase 0 (misura)? *(consigliato)*
2. Il compagno accetta/rifiuta l'uso del worker per il suo Lio?
3. Budget massimo mensile (propongo 10 €).
