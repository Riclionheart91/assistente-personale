# Voce a tutto schermo

Icona telefono in chat → schermata `lio_extra_voce.js` sopra la chat. Nessun motore nuovo: riusa quello della chat
(registrazione → Whisper in casa `voce_trascrivi` → risposta → voce del telefono; fallback SpeechRecognition).

- Stati: ti ascolto / ti sento / sto pensando / sto cercando (se ci sono lavori) / ti rispondo / microfono spento.
- Sfera animata originale (solo CSS, statica con «riduci movimento»); tocco sulla sfera = zittisce Lio.
- Trascrizione: con Whisper il testo compare **dopo** la pausa (non in tempo reale); in tempo reale solo col fallback del telefono.
- Lavori in corso: pillola + suono/vibrazione leggeri quando uno parte o finisce (si spengono in «Voce»).
- Conferme: azioni che scrivono/inviano/soldi/serrature chiedono sempre il tocco su Conferma/Annulla (server: `tocco`). Domande sì/no: bottoni Sì/No o voce.
- Impostazioni (localStorage `lio_voce_imp`): voce italiana, velocità 0,7–1,5, suoni, vibrazione, niente numeri lunghi a voce (IBAN, carte, CF).
- Privacy: audio non salvato, mai agli altoparlanti di casa (nessun uso di `voce_casa`/`notifica_vocale_casa`).
- Nome: da `_personalizzazione.nome` o `lio_nome`, altrimenti «Lio».

## Limiti
- Interruzione a voce (barge-in) NON implementata: l'eco della voce del telefono nel microfono darebbe falsi scatti. Si interrompe col tocco sulla sfera.
- iOS PWA: con schermo spento o app in secondo piano audio e microfono si fermano; la schermata va in pausa e si riprende col tocco. Wake Lock tiene acceso lo schermo dove disponibile.
- Non provata su telefono vero.

## Punti di aggancio
`panel_main.js` (bus `_voceBus`, `_apriVoce`, impostazioni in `parla`), `lio_extra_chat.js` (icona), `lio_extra_integra.js` (`caricaVoce`).


---

# Chiamata a voce continua (v1.3.0)

Pulsante telefono accanto al campo messaggio della chat (e voce «Chiamata a voce continua» nel menu, sezione Strumenti della chat). Apre una schermata in stile Muse
(`lio_extra_chiamata.js`) con avatar, nome, riga di stato (Ascolto / Penso / Parlo / Lavoro: fase), **Muto**, **Riduci** (torna alla chat, la chiamata resta: pillola «In chiamata» in alto), **Voce** (impostazioni) e **Termina**.
La logica pura sta in `lio_extra_voce_core.js` (test: `tests/voce_core_ui.mjs` e `tests/voce_ui.mjs`).

## Come funziona
- **A turni**, come un walkie-talkie continuo: ascolto → penso → parlo → ascolto. Non e' full-duplex.
- Ascolto continuo con `webkitSpeechRecognition` (it-IT). Fine frase = risultato finale del browser o pausa (~0,7–1,2 s). Il testo parte come messaggio di chat normale (compare la bolla). A Lio arriva **solo il testo**, mai l'audio; il riconoscimento lo fa il browser (Apple/Google secondo le loro regole). La nota e' in Impostazioni > Assistente.
- Risposte lette con `speechSynthesis` (voce italiana migliore disponibile, velocita' in Impostazioni > Assistente o in «Voce» nella chiamata), a frasi in coda. Prima della lettura si tolgono markdown, emoji, link e numeri lunghi (IBAN, carte).
- **Interruzione (barge-in)**: se parli (almeno due parole che non siano la voce di Lio captata dal microfono) o tocchi lo schermo mentre Lio parla, la voce si ferma subito.
- **Lavori in background** (spesa, ricerche): la riga di stato mostra la fase (`agente_lavori`, ogni 3 s). Quando un lavoro finisce o chiede una scelta Lio lo dice: «Ho trovato delle opzioni: guarda lo schermo.» Dopo una risposta con scelte o conferme dice di guardare lo schermo.

## Sicurezza
- Il microfono parte **solo dopo un tocco** (quello che apre la chiamata, o «Riprendi il microfono»). Si spegne con Termina, con schermo bloccato / app in secondo piano (`visibilitychange`) e dopo 2 minuti senza parlare. Indicatore «Microfono acceso» (pallino rosso) sempre visibile.
- Password, PIN, CVV, IBAN, numeri di carta e codici a 6 cifre (soprattutto dopo che Lio ha chiesto un codice) non vengono inviati: Lio dice «Questo non lo scrivo in chat: usa la finestra protetta.» Il filtro e' euristico: non e' una garanzia, e non c'e' mai un invio di audio.
- Azioni che scrivono/inviano/soldi continuano a chiedere il tocco di conferma.

## Limiti
- **iPhone/PWA**: `SpeechRecognition` spesso non c'e' nelle app aggiunte alla Home, oppure serve Siri/Dettatura attiva e il permesso microfono. Senza, la chiamata lo dice e suggerisce di dettare con il microfono della tastiera iOS o di aprire Lio in Safari. Schermo bloccato = microfono spento (lo impone iOS); si riprende col tocco.
- `onend` a raffica: dopo 6 riavvii in 10 s l'ascolto si ferma con un messaggio invece di girare all'infinito.
- Voce di sistema (non neurale), ritardo di circa un secondo tra fine frase e invio, nessun testo parziale letto mentre Lio scrive: la risposta si legge quando e' completa (vedi sotto).
- Eco: con vivavoce forte il microfono puo' captare Lio; il filtro scarta cio' che assomiglia al testo letto, ma puo' sbagliare. Con le cuffie e' molto piu' affidabile.
- Il filtro dei dati sensibili riconosce cifre scritte («123456») o dette una a una («uno due tre...»), non ogni possibile formulazione.
- Non provata su telefono vero.
- Convive con la schermata «Voce a tutto schermo» (Whisper in casa): non si aprono insieme. Durante la chiamata il pannello non legge le risposte da solo.

## Frasi mentre Lio cerca (fase 5, spente di default)
Interruttore: Impostazioni › Assistente › Chiamata a voce continua › «Dice cosa sta facendo».
- Mentre la chat a passi legge i dati, la chiamata dice frasi brevi e **fisse** («Sto guardando la posta.»), al massimo 3 per messaggio (`flusso.py`, `lio_extra_flusso.js`, comando `flusso_leggi` interrogato solo in «Penso»).
- La risposta vera si legge **a frasi**: nella chiamata continua l'audio della frase successiva si prepara mentre suona la precedente (gia' cosi').
- **Il testo della risposta non arriva a flusso.** `LLMRouter.generate` fa una richiesta sola, e la chat verifica la risposta intera (i numeri devono tornare nei dati letti): leggerla a pezzi salterebbe quel controllo. Per averlo servirebbe lo streaming di Gemini/Groq in `sources.py` e solo per le risposte libere senza dati: da decidere.
- Le frasi compaiono solo quando la chat usa uno strumento: non prima della prima chiamata al modello, ne' con le risposte a regole.
- Non provate su telefono vero ne' con un motore vocale vero.

## Passo futuro (non implementato): tempo reale con Gemini Live
Per una conversazione full-duplex (si parla sopra, risposta in streaming) servirebbe un canale audio bidirezionale verso un modello live (es. Gemini Live API, WebSocket):
1. Un piccolo endpoint sul Raspberry (o una funzione serverless) che rilascia un token effimero, cosi' la chiave non sta mai nel pannello.
2. `getUserMedia` + AudioWorklet per mandare PCM 16 kHz in streaming e riprodurre l'audio di ritorno; cancellazione dell'eco del browser.
3. Gli strumenti di Lio (lavori, spesa, conferme col tocco) esposti come *function calling* del modello live, con le stesse regole: niente dati sensibili a voce, conferme a schermo.
4. Va chiarito prima dove va l'audio (a un servizio esterno, a differenza di oggi) e aggiunto un consenso esplicito.
Lo stato/barge-in/filtro sensibile di `lio_extra_voce_core.js` si riusano; cambierebbero solo `creaAscolto` e `creaParlato`.
