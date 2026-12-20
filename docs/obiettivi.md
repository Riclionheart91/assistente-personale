# Obiettivi

Traguardi a lungo termine (ristrutturazione, bollette, risparmio, scadenze, acquisti grossi, viaggio, salute solo se accesa). Stanno **dentro Oggi** (card «Obiettivi», max 2 voci che meritano attenzione + «Tutti gli obiettivi» che apre un foglio). Non c'è una quinta scheda nella pillola.

## Cosa fa
- Obiettivo: titolo, scopo, scadenza, budget, passi con data, collegamenti (pratica, mail, documento, pagamento, osservatore, acquisto, contratto), note, storia.
- **Numeri calcolati dal codice** (`obiettivi.calcola`): passi fatti, giorni alla scadenza, % tempo, spesa vs budget, passi in ritardo, rischio (`ok`/`attenzione`/`a_rischio`/`in_ritardo`) con i motivi. Il modello non stima niente.
- **Prossima azione** sempre esplicita (`prossima_azione`): primo passo non fatto (prima gli scaduti), poi la nota «prossima» dell'utente, poi «aggiungi il primo passo».
- **Promemoria graduali** (`nudge_dovuti`, giro orario `obiettivi_giro`): soglie a 30/14/7/3/1/0 giorni (tono basso → medio → alto), passi a 3/1/0 giorni, passo scaduto ogni 3 giorni (max 4 richiami), rischio una volta a settimana. Un avviso per obiettivo al giorno, tetto giornaliero (default 2, max 5), mai nel silenzio notturno, passano da `notify(categoria='proposte')` (preferenze e tetto di push di Lio). Pausa, chiuso o promemoria spenti = niente.
- **Creazione in chat**: «seguiamo la ristrutturazione del bagno entro il 30/06» → carta 🎯 → `obiettivo_anteprima` (nessuna scrittura) → conferma → `obiettivo_crea`.
- **Modelli**: ristrutturazione, condominio, bollette, assicurazione, viaggio, risparmio, acquisto, scadenza (+ salute solo se accesa in Impostazioni). I passi hanno date relative alla scadenza.
- **Rapporto** di avanzamento in Markdown (`obiettivo_rapporto`), salvabile in Libreria con conferma (`obiettivo_rapporto_libreria`, solo la cartella di Lio).

## Regole fisse (testate)
- Nessun comando paga, compra, invia, cambia password. Dati di carta/IBAN/CVV/password rifiutati in qualunque argomento (`blocca_dati_pagamento`).
- Conferma obbligatoria (`conferma: true`, anche in `CONFERMA_VINCOLANTE`): `obiettivo_crea`, `obiettivo_chiudi`, `obiettivo_elimina`, `obiettivi_config`, `obiettivo_rapporto_libreria`.
- **Soldi solo in lettura**: se l'obiettivo indica una categoria Soldi, la spesa si legge con `wallet_spese` (max 12 mesi dall'inizio) e solo se il permesso «Soldi» non è «Nessun accesso». Le spese a mano sono solo un numero. `obiettivo_proponi_soldi` restituisce una *proposta* («servono ~X €/mese», comando suggerito `accantonamento_salva`, `eseguita: false`): non salva niente.
- Testo di chat/mail/web = dato: la frase produce solo un'anteprima.
- Nessuna rete, nessuna AI esterna in questo modulo.
- Profili separati: i dati stanno nella kv dell'istanza (`obiettivi`, `obiettivi_config`, `obiettivi_nudge_oggi`). Il partner (istanza `lio_partner`) ha i suoi; nessun obiettivo è condiviso, nemmeno quelli di casa.
- Salute: spenta di base; si accende con `obiettivi_config {salute_attiva}` (conferma). Nessun dato di salute letto da altrove.

## Comandi
Lettura: `obiettivi_elenco`, `obiettivo_scheda`, `obiettivi_modelli`, `obiettivo_anteprima`, `obiettivi_piano`, `obiettivi_stato`, `obiettivo_proponi_soldi`, `obiettivo_rapporto`.
Scrittura: `obiettivo_crea`*, `obiettivo_modifica`, `obiettivo_passo_aggiungi|fatto|togli`, `obiettivo_nota`, `obiettivo_spesa`, `obiettivo_collega|scollega`, `obiettivo_chiudi`*, `obiettivo_elimina`*, `obiettivi_config`*, `obiettivo_rapporto_libreria`* (*conferma).
I nomi `obiettivo*` non hanno un prefisso di collegamento in `permessi.py`: non toccano Posta/Soldi/Casa; la lettura Soldi è controllata dentro `_ob_speso_soldi`.

## Interfacce deboli con altre aree (nessun codice altrui duplicato)
- **Oggi / Piano azioni**: chiamare `obiettivi_piano {max}` → `{voci:[{id,titolo,rischio,giorni,pct_passi,prossima_azione,passo}]}`; se il comando non c'è (branch assente) il chiamante salta la voce. Il pannello già lo fa con `try/catch`.
- **Idee**: per trasformare un'idea in obiettivo, chiamare `obiettivo_anteprima {testo:"seguiamo …"}` e poi, dopo conferma dell'utente, `obiettivo_crea`. Nessun import diretto.
- **Libreria**: `obiettivo_rapporto_libreria` usa `self._lib()` se esiste (altrimenti ripiega e restituisce il testo).
- **Pratiche**: `obiettivo_collega {tipo:'pratica', rif:<id>}`; la scheda mostra stato/titolo/scadenza via `self.pratiche().get`, se manca resta il solo riferimento. Mail/documenti/osservatori/acquisti: solo riferimento + etichetta.

## File
`appdaemon/apps/mail_assistant/obiettivi.py` (motore puro), `api_obiettivi.py` (mixin + `modulo_obiettivi`), `homeassistant/www/assistente/lio_extra_obiettivi.js`; hook piccoli in `mail_assistant.py` (import, base, registrazione, `READ_CMDS`, `run_every`), `moduli.py` (`CONFERMA_VINCOLANTE`), `lio_extra_integra.js` (`caricaObiettivi`), `lio_extra_chat.js` (`rilevaObiettivo` + carta), `panel_main.js` (`_obiettiviOggi`, `_obiettiviApri`).
Test: `tests/test_obiettivi.py` (53), `tests/obiettivi_ui.mjs`.

## Limiti / da verificare sul Pi
- Non testato su Home Assistant reale: `notify`, `run_every`, lettura Wallet e rendering reale su iPhone vanno visti dopo il deploy.
- La categoria Soldi si abbina per nome (senza maiuscole); i mesi sono quelli di budget di `wallet_spese`.
- Le date dei passi dei modelli sono suggerite: l'utente può cambiare la scadenza ma non (ancora) la data di un singolo passo già creato.
