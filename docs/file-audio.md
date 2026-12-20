# File prodotti e podcast (punto 7)

- `esporta.py`: PDF, XLSX, DOCX, MD con la sola libreria standard (nessuna dipendenza nuova). Celle mai come formule.
- `api_esporta.py`: comandi `esporta_formati`, `esporta_crea` (conferma), `podcast_prefs/imposta/copione/crea/altoparlanti`.
  I file vanno in Libreria (`esportazioni/`, `podcast/`); Lio cancella solo quelli registrati lì.
- `podcast.py`: copione deterministico, versione privata (app) e sicura (altoparlanti: niente importi, mail, link).
  Le sezioni rispettano il Centro permessi (collegamento «nessuno» = sezione omessa).
- Audio: sintesi di Home Assistant (`/api/tts_get_url`, entità `tts.google_ai_tts` di default); se manca il token, solo testo.
- Altoparlanti: spenti di default; solo se sei in casa, non è silenzio, non c'è modalità ospiti (`input_boolean.modalita_ospiti`), tetto giornaliero della voce.
- Programmazione: `podcast_tick` ogni minuto (spento di default).
- Pannello: `lio_extra_esporta.js`, montato da `lio_extra_agente.js` (Libreria: «Crea PDF/Excel/Word», sezione Podcast).
- Test: `tests/test_esporta.py`.
