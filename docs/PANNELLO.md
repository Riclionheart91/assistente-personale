# Pannello Assistente

Pannello di Home Assistant solo per admin, in JavaScript puro (nessuna libreria, nessun CDN).

## Installazione
1. Copia `homeassistant/www/assistente/panel.js` in `/config/www/assistente/panel.js`.
2. Aggiungi il blocco di `homeassistant/panel_custom_snippet.yaml` a `configuration.yaml`.
3. Riavvia Home Assistant.

Aggiornamento: sostituisci `panel.js` e alza il numero in `?v=` nel `module_url`, poi ricarica la pagina (nessun riavvio se `panel_custom` è già caricato; basta svuotare la cache del browser).

## Contratto col backend (AppDaemon)
Invio: evento `assistente_cmd` con `{req_id, cmd, args}`.
Risposta: evento `assistente_reply` con `{req_id, ok, data}` oppure `{req_id, ok:false, error:"testo"}`. Se manca `data` viene letto `result`. Timeout lato pannello: 15 secondi.

| cmd | args | risposta (data) |
|---|---|---|
| `status` | - | `{outlook_collegato, aperte, ...}` |
| `today` | - | `{data, saluto_ora?, nome?, briefing:{title,text}, urgenti:[card], scadenze:[card], bozze_pronte}` |
| `pratiche` | `{filtro: aperte/in_attesa/chiuse/tutte, q, limit}` | lista di card, o `{pratiche:[card]}` |
| `pratica` | `{id}` | `{card, messaggio:{da,da_addr,oggetto,ricevuto,corpo}, bozze:[{id,stato,testo}], evento, cartella_proposta}` |
| `bozza` | `{id, azione: send/edit/discard, istruzione?}` | `{}` |
| `chiudi` | `{id}` | `{}` |
| `evento` | `{id, azione: add/ignore}` | `{}` |
| `sposta_proponi` | `{id}` | `{cartella}` |
| `sposta` | `{id, cartella, conferma:true}` | `{}` |
| `cestina` | `{id, conferma:true}` | `{}` (sposta in Posta eliminata, mai cancellazione definitiva) |
| `settings_get` / `settings_set` | `{key, value}` | chiavi: `auto_move, bozze, briefing, promemoria, usa_ia, impara_inviata` |
| `servizio_stato` | - | `[{nome, stato}]` |

`card` = `{id, titolo, mittente, ricevuta, scadenza, importo, priorita (alta/media/bassa), stato, ha_bozza, azione, richiede_risposta}`.

Il backend deve rifiutare `sposta` e `cestina` senza `conferma:true`.

## Sicurezza
- Tutto il testo passa da `textContent`, mai `innerHTML`.
- Nessun dato nei URL e nessun contenuto email nei log del browser.
- Spostamento, cestino e invio chiedono sempre una conferma esplicita.
- Nessun campo per password o chiavi: restano in `secrets.yaml`.

## Configurazione
In cima a `panel.js`, oggetto `CONFIG`: `AGENT_ID` (agente conversazione, null = predefinito), calendari, timeout, giorni agenda.

## Anteprima e test
- `dev/preview.html` con un `hass` finto: aprila da un server statico (`python3 -m http.server` dalla radice del repo, poi `/dev/preview.html`).
- `node tests/panel_smoke.mjs` (DOM finto minimale, nessuna dipendenza).
