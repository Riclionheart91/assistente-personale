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
