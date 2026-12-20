# Pagine condivisibili

Lio trasforma una scheda (file della Libreria, pratica, spese del mese, lista acquisti, riepilogo casa, testo libero) in una pagina HTML statica con un link a scadenza e revocabile.

## Come funziona
1. **Impostazioni › Copie › Pagine condivise** (o «Pagina con link» da un file della Libreria): scegli la fonte.
2. **Anteprima**: vedi esattamente cosa uscirà, già mascherato dall'anonimizzazione (email, IBAN, carte, codici fiscali, documenti, chiavi sempre nascosti). Puoi mostrare solo nomi, indirizzi, telefoni e importi, con una casella per ciascuno.
3. **Conferma** → il link compare **una volta sola** (Copia / Condividi). Nel database resta solo l'impronta sha256 del token.
4. Durata 1–30 giorni (default 7). Revoca singola o «Revoca tutti i link» con conferma.

Contenuti di salute, identità o banca: nessuna pagina (fail-closed). Se il mascheramento non è sicuro: nessuna pagina.

## Sicurezza
- Token casuale da 256 bit; link sconosciuto, scaduto o revocato = identico 404; 10 tentativi falliti in 10 minuti per indirizzo = 429.
- HTML senza script né risorse esterne, tutto con escape; CSP `default-src 'none'`, `no-store`, `no-referrer`, `noindex`, `X-Frame-Options: DENY`.
- Il server risponde solo a `GET /p/<token>`; `/p` e `/p/` sono 404; il POST `/lio` non cambia.
- Pagine private: rifiutate se la richiesta arriva da Funnel. Pagine **pubbliche**: spente di default; servono l'opzione in Lio (doppia conferma) E Funnel acceso da te su Tailscale. Max 3 giorni, sempre in modalità rigorosa, nessuna rivelazione. Lio non accende mai Funnel.
- Centro permessi: nuova connessione «Pagine condivise» (`pagine_*`), predefinita «Lettura e proposta» (creare e revocare richiedono comunque conferma esplicita).
- Profili separati: ogni istanza ha il suo indice; i link dell'istanza del partner sono serviti da quella istanza (inoltro interno, stesse regole).

## Attivazione (Tailscale Serve, solo il percorso /p)
Dal terminale dell'add-on Tailscale:
`tailscale serve --bg --https=8443 --set-path=/p http://a0d7b954-appdaemon:5055/p`
Poi in Lio, Impostazioni › Pagine condivise › Impostazioni: indirizzo di base `https://<nome-pi>.<tailnet>.ts.net:8443`. (Serve `persone_porta`/`persone_bind` già attivi come per `/lio`.) I link funzionano per chi è nella tua tailnet.

## File
Nuovi: `pagine.py` (motore), `api_pagine.py` (comandi + fonti), `lio_extra_pagine.js` (UI), `tests/test_pagine.py`, `tests/pagine_ui.mjs`.
Modificati (in coda): `server_persone.py` (`rotta_get` per `/p/`), `mail_assistant.py` (mixin, modulo, `rotta_get`, ingresso istanza `pagine_servi`), `permessi.py` (connessione `condivisione`), `lio_extra_integra.js` (`caricaPagine`), `panel_main.js` (sezione in Copie), `lio_extra_agente.js` (bottone «Pagina con link»).
Opzione apps.yaml facoltativa: `pagine_base_url`.
