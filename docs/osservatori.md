# Osservatori, Piano azioni, Registro

**Osservatori («avvisami se…»)** – Assistente › scheda «Osservatori», oppure in chat scrivendo «avvisami quando…» (anteprima + conferma).
Tipi: *pagina che cambia*, *parola su una pagina* (compare/sparisce), *ricerca sul web*, *valore di casa* (soglia su un sensore; non per il profilo membro).
Un osservatore **legge soltanto**: niente acquisti, login, password, scritture.

Regole fisse (testate): nessun dato di pagamento negli argomenti; solo http/https pubblico (anti-SSRF in `provider_ai.valida_url`, robots.txt), senza credenziali;
ogni dominio passa dal **Controllo di uscita** (consenso una volta/sempre/mai); testo del web con istruzioni sospette mai usato nel messaggio;
intervallo minimo 30 min, 12 controlli/giorno per osservatore, 48 in tutto (configurabile fino a 200), max 20 osservatori, scadenza automatica (default 30 giorni),
ritiro esponenziale sugli errori e pausa dopo 8 errori di fila, avviso **solo quando la situazione cambia** (si riarma quando torna falsa), silenzio notturno e tetto
`proattive_max_giorno` dalla `notify` esistente. Ogni profilo ha il suo archivio (kv `osservatori`): il membro non vede quelli di Riccardo.

**Piano azioni** – «Cosa farò nelle prossime ore»: controlli osservatori, monitor prezzi, bozze/scadenze che aspettano te. Per gli osservatori: *Ferma* e *Rimanda 4 ore*.

**Registro** – filtri per connessione, esito, testo, ultimi 30 giorni (riusa il registro dei Permessi).

File: `osservatori.py` (motore puro), `api_osservatori.py` (comandi `osserva_*`, `piano_azioni`, `piano_voce`, `registro_attivita`, giro ogni 30 min),
`lio_extra_osservatori.js`. Hook: import/mixin/modulo/run_every in `mail_assistant.py`, `CONFERMA_VINCOLANTE` in `moduli.py`, prefisso `osserva`→«esterne» in `permessi.py`,
tab in `lio_extra_agente.js`, carta in `lio_extra_chat.js`. Test: `tests/test_osservatori.py`, `tests/osservatori_ui.mjs`.
Nota: esisteva già `controlla_osservatori` (osservatori di posta nel tick): è un'altra cosa e resta com'è.
