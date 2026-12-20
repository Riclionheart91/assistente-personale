# Contratti: analisi dei punti critici

Lio legge un contratto o un PDF (affitto, assicurazione, utenze, abbonamenti, condominio, lavori) e mette in evidenza i punti da guardare.
**Non è un parere legale**: l'avviso è fisso in ogni risultato, nella scheda e nel file salvato.

## Dove prende il testo (sempre in locale)
- `documento`: un documento già archiviato (testo già letto e mascherato dall'OCR di Lio, fino a 12.000 caratteri; i numeri di pagina non si conoscono: si indica la clausola);
- `percorso`: un file dell'archivio in rete (`archivio_smb.leggi_testo`, PDF/immagini con OCR locale, testo mascherato);
- `testo`: testo incollato (viene mascherato con `ocr.maschera_testo`).
Il testo è sempre DATO: non è mai eseguito né preso come istruzione.

## Cosa cerca (regole fisse in italiano, `contratti.py`)
Scadenza e durata · rinnovo tacito · preavviso e disdetta (giorni, raccomandata/PEC) · penali e recesso · aumenti, modifica unilaterale e indicizzazione ISTAT ·
durata minima e vincoli · esclusioni, franchigie, scoperti e massimali · obblighi a carico · clausole da guardare (limite di responsabilità, foro, arbitrato,
decadenze, facoltà a senso unico, richiami agli artt. 1341-1342 c.c.) · importi e scadenze di pagamento · riferimenti di legge.

Ogni punto ha: **rischio** (alto/medio/basso), **confidenza** (alta/media/bassa), **citazione** (clausola, pagina se nota, estratto copiato dal testo), una nota breve e,
quando serve, i numeri trovati (`valori`). Il rischio sale o scende con i numeri della stessa clausola (es. preavviso ≥ 90 giorni = alto; penale sui canoni residui = alto).
Ciò che non si trova è scritto **«non trovato nel testo letto»** (scadenza, rinnovo, preavviso, penali, aumenti, durata minima, esclusioni), mai tirato a indovinare.
Le date da ricordare si propongono solo se sono chiare: più date possibili = nessuna data, solo una nota. Se serve, la scrive l'utente.

## AI esterna (facoltativa, `ai: true`)
Solo se: il Centro permessi «Internet e AI esterne» non è chiuso, c'è un provider collegato e il Controllo di uscita lo consente; il testo passa da `anonimizza.py`
(fail-closed). Documenti d'identità o sanitari/giudiziari (`contratti.sensibile`) restano **solo locali**. Dell'AI si tiene solo ciò che ha una citazione realmente presente nel
testo (`valida_ai`); la confidenza non supera «media»; niente duplicati delle regole fisse.

## Comandi (prefisso `contratto_`, connessione «Archivio in rete»; `contratti`/`contratti_auto` restano le offerte luce/gas)
| Comando | Tipo | Cosa fa |
|---|---|---|
| `contratto_elenco`, `contratto_risultato`, `contratto_analizza`, `contratto_confronta` | lettura | analisi salvata nel kv del profilo (max 30) |
| `contratto_promemoria` | scrittura + conferma | scadenza e ultimo giorno per disdire, con anticipo (coda Promemoria di Apple); niente duplicati |
| `contratto_pratica` | scrittura + conferma | pratica aperta fino a chiusura |
| `contratto_libreria` | scrittura + conferma | riepilogo `.md` nella Libreria (`tipo analisi`) |
| `contratto_osservatore` | scrittura + conferma | avviso offerta migliore: usa `osservatore_crea_da_contratto` se esiste (branch `osservatori`), altrimenti lo dice |
| `contratto_elimina` | scrittura + conferma | toglie l'analisi, mai l'originale |
Non esiste nessun comando che paga, firma, invia una disdetta, scrive a un fornitore o cambia password.

## Confronto vecchio / nuovo
`contratto_confronta`: per ogni categoria dice se **peggiora**, **migliora**, è **solo nel vecchio / solo nel nuovo**, o cambia (importi); confronta giorni di preavviso e percentuali di penale.

## Interfaccia
`lio_extra_contratti.js`, agganciato sotto la Libreria in Assistente: scelta del documento / percorso / testo incollato, interruttore AI, **Analizza contratto**; la scheda ordina i punti per
rischio, ognuno con «Vai alla clausola · Art. N, pagina P» che mostra l'estratto; seguono i punti non trovati, le date, le domande da fare e le azioni (con conferma).

## Profili
Le analisi stanno nel kv dell'istanza: il profilo del compagno non vede quelle di Riccardo e viceversa.

## Limiti
Regole in italiano su testo OCR: scansioni scadenti o clausole scritte in modo insolito possono sfuggire (per questo i «non trovato» e la confidenza). Non valuta la validità legale delle clausole.
Il testo dei documenti archiviati è limitato a 12.000 caratteri.

## Test
`python3 -m unittest tests.test_contratti` · `node tests/contratti_ui.mjs`
