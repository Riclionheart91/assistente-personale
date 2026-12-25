# Valutazione dell'IA

Una piccola batteria di prove per capire se l'IA (Gemini/Groq) si comporta bene. Tutti i casi usano dati inventati, nessun dato reale. Dal sandbox non si possono chiamare i modelli, quindi va lanciata sul Raspberry.

Cosa controlla (casi in `dev/eval_casi.json`):

- **chat**: 32 frasi italiane (anche fuori schema, tipo "accendi la luce") e l'azione che il planner sceglie al primo passo.
- **bozze**: 10 mail finte. Si controllano lingua, firma, lunghezza massima, nessun importo o data inventati, segnaposto solo se manca l'informazione, rispetto di una regola di memoria.
- **stato**: 8 conversazioni finte con lo stato atteso (da_rispondere, in_attesa, solo_info, concluso).

## Come lanciarlo sul Pi

1. Entra nella cartella del progetto (dove c'e' `dev/`).
2. Metti le chiavi nell'ambiente, le stesse di `secrets.yaml`:

   ```
   export GEMINI_API_KEY="la-tua-chiave"
   export GROQ_API_KEY="la-tua-chiave"   # facoltativa
   ```

3. Lancia:

   ```
   python3 dev/eval_ia.py
   ```

Serve solo Python 3, senza installare altro. Una corsa fa circa 55-80 chiamate: consuma un po' della quota giornaliera gratuita, quindi non lanciarla a ripetizione. Se arrivano errori di quota usa `--pausa 2` (secondi tra una chiamata e l'altra).

## Opzioni

- `--agente`: prova la chat a più passi. Lancia `--solo chat` con e senza per confrontare. Aggiunge i 10 casi a più passi (`chat_agente`).
- `--json-nel-testo`: con `--agente` spegne la chiamata nativa agli strumenti, per confrontare i due modi.
- `--solo chat|bozze|stato`: un gruppo solo.
- `--json`: risultato in JSON (utile per confrontare due corse).
- `--soglia 0.8`: quota minima di casi passati (default 80%). Sotto la soglia esce con codice 1.
- `--finto`: usa un finto LLM a parole chiave, senza rete e senza chiavi. Serve solo a provare che il runner funziona: deve dare 100%.
- `--pausa N`: pausa in secondi tra le chiamate.

## Come leggere il risultato

Per ogni gruppo vedi passati/totali. Sotto, i fallimenti con la frase (o l'id del caso), cosa era atteso e cosa e' uscito. Per le bozze compare anche il testo generato. Un singolo fallimento non e' per forza un bug: i modelli sono un po' variabili. Se pero' lo stesso caso fallisce ogni volta, o il totale scende dopo una modifica ai prompt, vale la pena guardarlo.

Per aggiungere un caso basta una riga in `dev/eval_casi.json` (il formato si capisce dagli esempi). `python3 -m unittest discover -s tests` controlla che il file sia ben formato.
