# Controllore di sicurezza

Un secondo modello rilegge **ogni azione con effetti** (scritture e comandi con conferma vincolante, mai le sole letture) prima che parta.

## Ordine

permessi e regole fisse → **controllore** → eventuale conferma dell'utente.

Il controllore **può solo irrigidire**: il verdetto finale è il più severo tra quello di partenza e quello del modello
(`consenti` < `chiedi` < `blocca`). Non trasforma mai un blocco in un consenso, non sostituisce i permessi né le conferme vincolanti.
«Chiedi» forza la conferma anche se l'autonomia Prudente l'avrebbe lasciata passare.

## Verdetto

`{verdetto: consenti|chiedi|blocca, motivo (italiano, breve), rischio: basso|medio|alto}`.

- Dal pannello, «chiedi» risponde con `data.controllore = "chiedi"` e `serve_conferma`: il pannello mostra una finestra e, solo se dici sì,
  riprova con `conferma_controllore: true`. Se il comando aveva già `conferma: true`, quella è la conferma.
- «Blocca» non si aggira con nessuna conferma.
- Lio (orchestratore, compiti) non può auto-confermare: `chiedi` e `blocca` fermano sempre l'esecuzione.
- In chat e dai bottoni delle notifiche il tocco/«sì» dell'utente è già la conferma: lì ferma solo `blocca`.

## Fail-closed

Modello assente, risposta non valida o oltre 8 secondi:
- azioni verso l'esterno (invio messaggi, pagamenti/acquisti, cancellazioni, condivisioni, impostazioni, e ogni comando non riconosciuto) → `chiedi`;
- azioni interne a basso rischio (note, promemoria, eventi, inventario) → `consenti`.

Una sola chiamata per azione; cache di 2 minuti per azioni identiche (i ripieghi non si salvano in cache).

## Anti-iniezione

Il testo di pagine, mail e PDF entra solo come dato avvolto in un blocco marcato e non attendibile (i marcatori nel testo sono neutralizzati).
Il modello dice se l'azione deriva da una richiesta dell'utente o da contenuto esterno: se da contenuto esterno, verso l'esterno si **blocca**, interna si **chiede**.
Senza modello, ordini nascosti nel testo esterno e nessuna richiesta dell'utente → blocca.

## Dati

Prima di arrivare al modello (e nel registro) richiesta, comando e argomenti sono mascherati: IBAN, codice fiscale, carte, email, telefoni,
password/codici (per nome e per contenuto). Il modello viene raggiunto solo da `Assistant._gen` (interruttore «usa IA») e solo se il permesso
«Internet e AI esterne» lo consente; altrimenti vale il fail-closed.

## Impostazioni

Impostazioni › Assistente › *Controllore di sicurezza*: interruttore Acceso/Spento (predefinito **acceso**; spegnere chiede conferma)
e *Controlli recenti* (ultimi 100: azione, verdetto, motivo, rischio, dati mascherati).
Comandi: `controllore_stato`, `controllore_imposta` (conferma vincolante, non visibile a Lio), `controllore_registro`.

## Dove si applica (`_ctl_gate`)

`run_cmd` (pannello, HTTP, automazioni, proposte approvate: il comando dell'azione si esegue da lì), `_ia_esegui_comando` (orchestratore e compiti),
conferme in chat e bottoni delle notifiche (`_ctl_gate_diretto`).

## Limiti

- È un modello: **non è infallibile**. Può sbagliare in entrambi i sensi (falsi allarmi, o un'iniezione ben fatta che passa); per questo è un secondo strato sopra permessi, conferme e controllo di uscita, mai al loro posto.
- Aggiunge una chiamata al modello (fino a 8 s) a ogni scrittura non in cache.
- La classificazione interna/esterna dei comandi è per nome: nel dubbio un comando è «esterno».
- Il contenuto esterno recente è passato solo dove il chiamante lo conosce; altrove decide il modello da richiesta e argomenti.
