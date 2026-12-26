# «Cosa so di te» (memoria di Lio)

Impostazioni › Cosa so di te. Tutto resta sulla Pi (kv `mem_voci`, `mem_esclusi`, `mem_proposte`) e, leggibile, in `<data_dir>/memoria/<categoria>.md` (+ `indice.md`).

- **Categorie**: persone, luoghi, abitudini, acquisti, orari, fornitori, regole, mittenti, alias, altro.
- **Si vede, si corregge, si dimentica.** «Dimentica» toglie anche i dati derivati (la cronologia della chat che li contiene).
- **Mai in chiaro**: password, PIN, codici; dati di salute, identità, banca (si può salvare solo una nota generica, senza dettagli).
- **Dati personali** (telefoni, mail, indirizzi): sempre anteprima, poi conferma.
- **Non ricordare mai X**: toglie ciò che so su X e blocca il futuro; X non va mai ai prompt.
- **Proposte**: Lio può proporre «posso ricordare…», ma non salva mai da solo.
- **Esporta** in Markdown; **Dimentica tutto** con doppia conferma.
- Vecchi appunti (`memoria_fatti`) migrati una volta, l'elenco originale resta come copia.
- Regole delle bozze (`memorie`), feedback del Feed e alias dell'anagrafica compaiono in sola lettura, si correggono dove nascono.
- Il partner ha una memoria completamente separata (propria `data_dir`). Nessuna lettura tra profili.
- Comandi: `memoria_elenco|aggiungi|modifica|dimentica|escludi|escludi_togli|proposta_accetta|proposta_ignora|esporta|dimentica_tutto`; ogni scrittura vuole `conferma:true`.

## Memoria che cresce (interruttore `memoria_cresce`, spento di default)
Impostazioni › «Memoria che cresce (prova)». Acceso:
- dalle **tue** frasi in chat (riconoscimento a regole, in casa, senza IA) Lio propone al massimo una cosa da ricordare; si salva solo col tocco. Niente proposte per dati delicati, contatti, indirizzi, domande o cose di giornata. Un «No» vale anche dopo (si tiene solo un'impronta, non il testo).
- la memoria guida idee e obiettivi; una preferenza non può mai nascondere scadenze, bollette, pratiche o garanzie.
- «Perché me lo dici?» (chat, idee, obiettivi in Oggi) mostra da dove viene. Per le risposte dell'IA non può sapere quale voce ha pesato: mostra quelle legate alla domanda, e lo dice se non ne vede.
