# Lio con una VM Oracle

Stato: preparato, **mai provato su una VM vera**.

## Cosa ci va
| Lavoro | Sulla VM? | Perche' |
|---|---|---|
| Browser (`browser_worker/`) | Si', per primo | Solo pagine pubbliche, nessun tuo account, gia' separato |
| OCR di file non sensibili | Poi | Vedi `IBRIDO.md`, Fase 1 |
| Trascrizione della voce | Da decidere | La voce uscirebbe di casa |
| Modello di IA locale | No | Con 2 core ARM mi aspetto risposte troppo lente |
| Dati di Lio, token, posta, soldi, foto | No | Restano sul Pi |

## Il piano gratuito (da verificare sul sito Oracle)
- Fonti di terzi dicono che da giugno 2026 il limite ARM gratuito e' **2 OCPU e 12 GB** (prima 4 e 24).
- Le VM inattive di un account solo gratuito possono essere recuperate da Oracle: un worker fermo e' inattivo.
  Il passaggio a «Pay As You Go», con un avviso di spesa a 1 euro, secondo le stesse fonti lo evita.
- «Out of host capacity» e' frequente: si riprova, anche in un altro availability domain.
- La regione principale non si cambia dopo la registrazione. Scegli in UE.

## Passi
1. **Crea la VM**: Ubuntu 24.04 (aarch64), `VM.Standard.A1.Flex`, 2 OCPU, 12 GB, disco 50 GB, la tua chiave SSH.
2. **Tailscale**, pannello Access controls: definisci il tag e lascia che solo i tuoi dispositivi aprano connessioni,
   cosi' la VM non raggiunge la casa. **Unisci** con le regole che hai gia', non sostituirle alla cieca.
   ```json
   "tagOwners": { "tag:vm": ["autogroup:admin"] },
   "acls": [ { "action": "accept", "src": ["autogroup:member"], "dst": ["*:*"] } ]
   ```
3. **Copia i file** dal computer che ha il progetto:
   ```bash
   tar czf lio-browser.tgz browser_worker appdaemon/apps/mail_assistant/browser_worker.py appdaemon/apps/mail_assistant/browser_sicurezza.py
   scp lio-browser.tgz ubuntu@IP_PUBBLICO:
   ```
4. **Installa**, sulla VM:
   ```bash
   mkdir -p lio && tar xzf lio-browser.tgz -C lio && sudo bash lio/browser_worker/installa_vm.sh
   ```
5. **Chiudi l'accesso pubblico**: verificato l'SSH via Tailscale, togli la regola della porta 22 nella Security List.
   La porta 5060 non va mai aperta su Internet.
6. **Collega Lio**: in `istanze.yaml` (cartella di configurazione dell'add-on) `browser_url: http://IP_TAILSCALE:5060`
   e `browser_token: !secret lio_browser_token`; il token in `secrets.yaml`. Riavvia Lio.
   Nell'app Tailscale di Home Assistant `userspace_networking` va spento, altrimenti Lio non raggiunge la VM.
7. **Accendi** in Lio: Impostazioni › Permessi › Browser integrato (Solo lettura) e Assistente › Pagina web.

**Fatto quando:** Lio apre e riassume una pagina; dalla VM il Pi non e' raggiungibile; dopo un riavvio della VM riparte da solo.
