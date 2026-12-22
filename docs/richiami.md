# Richiami («lavori lunghi»)

Lio tiene d'occhio qualcosa nel tempo e **ti richiama** quando cambia, anche ad app chiusa:
«avvisami se il prezzo di X scende sotto 40 €», «dimmi quando arriva il pacco», «avvisami se la bolletta della luce non è pagata entro il 10».

**Dove:** Assistente › scheda «Richiami» (elenco, Controlla ora, Pausa/Riprendi, Elimina, «Crea da frase»), carta «Richiamami quando cambia» nella chat quando scrivi la frase, badge «N richiami scattati» in Chat.
**Comandi:** `osservatori_crea` (anteprima, poi conferma), `osservatori_elenca`, `osservatori_pausa`, `osservatori_riprendi`, `osservatori_elimina`, `osservatori_esegui_ora`, `osservatori_visti`.
L'orchestratore sa usare `osservatori_crea` con `{"frase": "..."}`: diventa una proposta che confermi tu.

## Cosa è un richiamo
`{id, titolo, fonte, parametri, condizione, ogni_min, scade, stato, ultimo_valore, firma, storico}`.
- **Fonti:** `bolletta`, `pratica`, `wallet`, `inventario`, `calendario`, `tracking` (mail di consegna: solo oggetto e mittente) — tutte senza browser — e `web` (pagina pubblica).
- **Condizioni:** `soglia` (sotto/sopra un numero), `cambio` (il valore cambia), `scadenza` (data limite arrivata e cosa non a posto), `stato` (es. «consegnato», «manca»).
- **Stati:** attivo, pausa, scattato, scaduto. Un richiamo scatta **una volta** (salvo «ripeti»: si riarma quando la condizione torna falsa e dopo 12 ore).

## Regole fisse (testate)
- **Solo lettura:** un richiamo non esegue azioni con effetto. Avvisa (notifica con apertura sulla Chat) e, per i prezzi, crea una **proposta** («Il prezzo di X è sceso a 38,90 €. Lo aggiungo alla lista degli acquisti?») che confermi tu.
- **Frequenza:** minimo 30 minuti, predefinito 6 ore, con jitter fino al +10%. Scadenza del controllo: 30 giorni (1–365).
- **Limiti:** massimo 20 richiami attivi; ticker ogni 30 minuti, al massimo 4 controlli per giro, uno dopo l'altro.
- **Errori:** ogni errore di fila raddoppia l'attesa (fino a 24 ore); dopo 8 errori il richiamo va in pausa. «In attesa del browser» / permesso mancante / consenso mancante **non** sono errori.
- **Web:** solo col browser integrato se acceso, collegato e permesso (Permessi › «Internet e AI esterne» e Browser) e col Controllo di uscita; altrimenti resta «in attesa del browser». Non chiude la pagina che stai guardando tu.
- **Permessi:** ogni fonte controlla il suo collegamento (Soldi, Posta e pratiche, Calendario, Internet): a «nessuno» non legge.
- **Sicurezza:** il testo del web è un dato non attendibile. Si salvano solo il valore estratto e un'impronta (hash), mai la pagina. Una pagina con frasi rivolte a un assistente non fa scattare niente. Nessun dato di pagamento o credenziali negli argomenti (carte, IBAN, password rifiutati) né negli indirizzi.

## Rapporto con gli «Osservatori»
`osservatori.py` / `osserva_*` (pagina che cambia, parola su una pagina, ricerca web, valore di casa) restano com'erano. I Richiami sono un archivio e un motore separati (`osservatori_lavori.py`, kv `richiami`) con fonti locali e condizioni più ricche; i comandi `osservatori_*` (con la «i» finale) sono i loro.

File: `osservatori_lavori.py` (motore puro), `api_richiami.py` (comandi, fonti reali, ticker `richiami_giro`), `lio_extra_richiami.js`.
Hook: import/mixin/modulo/run_every in `mail_assistant.py`, prefisso `osservatori_` senza collegamento in `permessi.py`, una riga di regole in `orchestratore._sistema`, scheda in `lio_extra_agente.js`, carta in `lio_extra_chat.js`, caricamento in `lio_extra_integra.js`.
Test: `tests/test_osservatori_lavori.py`, `tests/richiami_ui.mjs`.
