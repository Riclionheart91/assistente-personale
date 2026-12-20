"""Feed della posta: ogni mail diventa una scheda azionabile (titolo-azione, riassunto, campi chiave, stato, azione primaria).

Modulo PURO e deterministico: niente rete, niente IA, niente db. Lavora su dizionari (mail, pratica, bolletta) e restituisce
dizionari. Quindi nessun contenuto di mail esce mai da qui; l'IA, se un giorno servira', passera' dal Controllo di uscita.

Regole fisse (testate): Lio non paga, non invia, non cambia password, non accede agli account: le azioni sono checklist,
proposte e bozze che l'utente conferma. Le ricevute e le mail «senza azione» sono sempre informative, mai pratiche."""
import re
import hashlib
from datetime import date, datetime, timedelta

import vita_pratiche as VP

STATI = ('Serve il tuo controllo', 'Da fare', 'In corso', 'Fatto', 'Solo informativa')
TIPI = ('sicurezza', 'bolletta', 'spedizione', 'evento', 'ricevuta', 'risposta', 'pratica', 'rimbalzo', 'newsletter', 'info')
EMOJI = {'sicurezza': '\U0001f512', 'bolletta': '\U0001f9fe', 'spedizione': '\U0001f4e6', 'evento': '\U0001f4c5', 'ricevuta': '\u2705',
         'risposta': '\u2709\ufe0f', 'pratica': '\U0001f4cc', 'rimbalzo': '\u26a0\ufe0f', 'newsletter': '\U0001f4e2', 'info': '\U0001f4ac'}
MINUTI = {'sicurezza': 8, 'bolletta': 3, 'spedizione': 1, 'evento': 1, 'risposta': 5, 'pratica': 5, 'rimbalzo': 3, 'ricevuta': 0,
          'newsletter': 0, 'info': 1}
MESI = {'gennaio': 1, 'febbraio': 2, 'marzo': 3, 'aprile': 4, 'maggio': 5, 'giugno': 6, 'luglio': 7, 'agosto': 8, 'settembre': 9,
        'ottobre': 10, 'novembre': 11, 'dicembre': 12, 'gen': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'mag': 5, 'giu': 6, 'lug': 7, 'ago': 8,
        'set': 9, 'sett': 9, 'ott': 10, 'nov': 11, 'dic': 12,
        'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6, 'july': 7, 'august': 8, 'september': 9,
        'october': 10, 'november': 11, 'december': 12, 'jan': 1, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'dec': 12}
MAX_CORPO = 2500

_RE_SICUREZZA = re.compile(
    r'(nuovo accesso|accesso (?:da|con) (?:un )?(?:nuovo|altro) (?:dispositivo|browser)|nuovo dispositivo|new (?:device|sign[- ]?in|login)|'
    r'sign[- ]?in (?:from|attempt|alert)|login (?:alert|attempt)|accesso (?:sospetto|non riconosciuto|insolito)|attivit[aà] (?:sospetta|insolita)|'
    r'unusual (?:activity|sign)|suspicious|password (?:modificata|cambiata|reset|changed)|reimposta(?:re)? la password|'
    r'reset (?:your )?password|account (?:bloccato|sospeso|compromesso|locked)|verifica (?:il tuo )?account|avviso di sicurezza|security alert)', re.I)
_RE_CODICE = re.compile(r'(codice (?:di )?(?:verifica|sicurezza|accesso|monouso)|verification code|one[- ]time (?:code|password)|\botp\b|il tuo codice)', re.I)
_RE_PAGATO = re.compile(
    r'(pagamento (?:inviato|ricevuto|effettuato|riuscito|completato|eseguito)|hai (?:pagato|inviato un pagamento)|payment (?:sent|received|successful|confirmation)|'
    r'bonifico eseguito|transazione completata|ricevuta (?:di )?pagamento|conferma (?:del )?pagamento|grazie per il (?:tuo )?pagamento|'
    r'you (?:sent|paid)|abbiamo ricevuto il (?:tuo )?pagamento|addebito (?:effettuato|eseguito))', re.I)
_RE_BOLLETTA = re.compile(
    r'(bolletta|fattura|avviso di pagamento|pagopa|da pagare|scadenza (?:del )?pagamento|pagamento entro|importo da pagare|totale da pagare|'
    r'invoice|amount due|payment due|rata|bollettino|sollecito di pagamento|rinnovo)', re.I)
_RE_SPEDIZIONE = re.compile(
    r'(spedizion|spedit[oa]|in consegna|consegnat[oa]|consegna prevista|tracking|tracciamento|numero di tracciamento|pacco|ordine .*spedito|'
    r'your (?:order|package|parcel)|out for delivery|has shipped|delivered|corriere|\bbrt\b|\bgls\b|\bdhl\b|\bups\b|fedex|\bsda\b|poste italiane|amazon logistics)', re.I)
_RE_EVENTO = re.compile(
    r'(invito|prenotazione|appuntamento|reservation|booking|biglietto|ticket|check[- ]?in|volo|flight|riunione|meeting|evento|conferma (?:di )?prenotazione|'
    r'calendar invitation|invitation:|promemoria appuntamento|visita)', re.I)
_RE_PROMO = re.compile(r'(offert|sconto|promo|saldi|newsletter|iscriviti|novit[aà]|% di sconto|black friday|coupon|approfitta|deals?)', re.I)
_RE_CORRIERE = re.compile(r'\b(brt|gls|dhl|ups|fedex|sda|tnt|poste italiane|amazon logistics|bartolini|nexive|inpost|cubyt)\b', re.I)
_RE_TRACKING = re.compile(r'\b(?:tracking|tracciamento|spedizione|waybill|lettera di vettura)[^\n]{0,30}?[:#]?\s*([A-Z0-9]{8,24})\b')
_RE_IBAN = re.compile(r'\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b')
_RE_IMPORTO = re.compile(r'(?:(?:\u20ac|eur(?:o)?)\s*(\d{1,3}(?:[.\s]\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)|(\d{1,3}(?:[.\s]\d{3})*(?:,\d{1,2})|\d+(?:[.,]\d{1,2})?)\s*(?:\u20ac|eur\b|euro\b))', re.I)
_RE_ORA = re.compile(r'\b(\d{1,2})[:.](\d{2})\s*(a\.?m\.?|p\.?m\.?)?', re.I)
_RE_DATA_NUM = re.compile(r'\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b')
_RE_DATA_TXT = re.compile(r'\b(\d{1,2})\s+(' + '|'.join(sorted(MESI, key=len, reverse=True)) + r')\.?(?:\s+(\d{4}))?\b', re.I)
_RE_DATA_EN = re.compile(r'\b(' + '|'.join(sorted(MESI, key=len, reverse=True)) + r')\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b', re.I)
_RE_DISPOSITIVO = re.compile(r'(?:dispositivo|device|browser|app|sistema operativo|os)\s*[:\-]\s*([^\n.;]{2,60})', re.I)
_RE_DEVICE_IN_TXT = re.compile(r'\b(iphone|ipad|android|windows|mac(?:os|book)?|linux|chrome|firefox|safari|edge|web browser|browser web|smart ?tv|apple tv|playstation|xbox|console)\b', re.I)
_RE_LUOGO = re.compile(r'(?:luogo|posizione|location|localit[aà]|dove|from|da)\s*[:\-]\s*([^\n.;]{2,60})', re.I)
_RE_LUOGO_IN = re.compile(r'\b(?:in|from|da|a)\s+([A-Z][\w\u00c0-\u00ff]+(?:\s+[A-Z][\w\u00c0-\u00ff]+){0,2}(?:,\s*[A-Z][\w\u00c0-\u00ff ]{2,25})?)')
_RE_DEST = re.compile(r'(?:a|to|per)\s+([A-Z][\w\u00c0-\u00ff.\' -]{2,40})', re.UNICODE)
_RE_DOMINIO = re.compile(r'@([\w.-]+)')
_COMUNI = {'gmail', 'outlook', 'hotmail', 'yahoo', 'icloud', 'live', 'libero', 'virgilio', 'mail', 'email'}
_SOTTODOM = {'mail', 'email', 'e', 'em', 'news', 'info', 'noreply', 'no-reply', 'notifications', 'accounts', 'account', 'service', 'send', 'mailer'}


def _pulisci(t):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', str(t or ''))).strip()


def maschera_iban(testo):
    """IBAN mascherato: mostra solo il paese e le ultime 4 cifre."""
    return _RE_IBAN.sub(lambda m: m.group(0)[:2] + '** **** ' + m.group(0)[-4:], str(testo or ''))


def _d(v):
    if isinstance(v, date) and not isinstance(v, datetime):
        return v
    if isinstance(v, datetime):
        return v.date()
    try:
        return date.fromisoformat(str(v)[:10])
    except (ValueError, TypeError):
        return None


def servizio_di(m):
    """Nome leggibile del servizio/mittente: nome visibile se c'e', altrimenti il dominio senza prefissi."""
    nome = _pulisci(m.get('mittente'))
    nome = re.sub(r'<[^>]*>|["\']', '', nome).strip()
    if nome and '@' not in nome and not re.fullmatch(r'(no[- ]?reply|noreply|info|notifiche?|notifications?)', nome, re.I):
        return nome[:40]
    mt = _RE_DOMINIO.search(m.get('mittente_addr') or nome)
    if mt:
        parti = [p for p in mt.group(1).lower().split('.') if p]
        if len(parti) >= 2:
            base = parti[-2] if parti[-2] not in ('co', 'com', 'org', 'net') or len(parti) < 3 else parti[-3]
            if base in _COMUNI and len(parti) >= 2:
                return (m.get('mittente_addr') or '').split('@')[0][:40] or base.capitalize()
            return base.capitalize()
    return 'Mittente sconosciuto'


def trova_data(testo, oggi=None):
    """Prima data riconoscibile nel testo (formato numerico, italiano o inglese). None se non ce n'e'."""
    t = str(testo or '')
    oggi = oggi or date.today()
    cand = []
    for m in _RE_DATA_NUM.finditer(t):
        g, me, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
        a = a + 2000 if a < 100 else a
        cand.append((m.start(), g, me, a))
    for m in _RE_DATA_TXT.finditer(t):
        cand.append((m.start(), int(m.group(1)), MESI[m.group(2).lower()], int(m.group(3)) if m.group(3) else None))
    for m in _RE_DATA_EN.finditer(t):
        cand.append((m.start(), int(m.group(2)), MESI[m.group(1).lower()], int(m.group(3)) if m.group(3) else None))
    for _p, g, me, a in sorted(cand):
        anno = a or oggi.year
        try:
            d = date(anno, me, g)
        except ValueError:
            continue
        if a is None and d < oggi - timedelta(days=60):
            try:
                d = date(anno + 1, me, g)
            except ValueError:
                continue
        return d
    return None


def trova_ora(testo):
    """Prima ora riconoscibile ('22:54', '10:54 p.m.') come 'HH:MM', altrimenti None."""
    for m in _RE_ORA.finditer(str(testo or '')):
        h, mi, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or '').lower().replace('.', '')
        if ap == 'pm' and h < 12:
            h += 12
        if ap == 'am' and h == 12:
            h = 0
        if 0 <= h < 24 and 0 <= mi < 60:
            return '%02d:%02d' % (h, mi)
    return None


def trova_importo(testo):
    """Primo importo in euro riconoscibile come numero (float) oppure None."""
    m = _RE_IMPORTO.search(str(testo or ''))
    if not m:
        return None
    s = (m.group(1) or m.group(2) or '').replace(' ', '')
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    elif s.count('.') > 1 or re.search(r'\.\d{3}$', s):
        s = s.replace('.', '')
    try:
        v = float(s)
    except ValueError:
        return None
    return v if 0 < v < 1e7 else None


def euro(v):
    if v is None:
        return ''
    return ('%.2f' % v).replace('.', ',') + ' \u20ac'


def data_it(d):
    if not d:
        return ''
    nomi = ('gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre')
    return '%d %s' % (d.day, nomi[d.month - 1])


def _campo(k, v):
    return {'k': k, 'v': str(v)[:80]}


def _riassunto(corpo, oggetto, n=170):
    t = _pulisci(corpo)
    t = re.sub(r'https?://\S+', '', t).strip()
    if len(t) < 12:
        t = _pulisci(oggetto)
    if len(t) > n:
        t = t[:n].rsplit(' ', 1)[0] + '\u2026'
    return maschera_iban(t)


def _tipo(m, p, b, testo):
    ogg = _pulisci(m.get('oggetto'))
    cat = m.get('categoria')
    if cat == 'rimbalzo':
        return 'rimbalzo'
    # ricevuta di un pagamento gia' fatto: sempre informativa, prima di ogni altra lettura (anche se parla di «fattura»)
    if VP.e_ricevuta_pagamento(ogg, m.get('mittente') or '') or (_RE_PAGATO.search(ogg) and not re.search(r'da pagare|scadut|sollecit|in scadenza', ogg, re.I)):
        return 'ricevuta'
    if _RE_SICUREZZA.search(ogg) or (_RE_SICUREZZA.search(testo) and not _RE_PROMO.search(ogg) and cat != 'newsletter'):
        return 'sicurezza'
    if _RE_CODICE.search(ogg):
        return 'ricevuta'
    if b and (b.get('stato') or 'da_pagare') == 'da_pagare':
        return 'bolletta'
    if _RE_BOLLETTA.search(ogg) and cat != 'newsletter':
        return 'bolletta'
    if _RE_SPEDIZIONE.search(ogg) or (_RE_SPEDIZIONE.search(testo[:600]) and _RE_TRACKING.search(testo)):
        return 'spedizione'
    if p and p.get('stato') != 'chiusa' and (p.get('richiede_risposta')):
        return 'risposta'
    if _RE_EVENTO.search(ogg) and (trova_data(ogg + ' ' + testo[:800]) is not None):
        return 'evento'
    if p and p.get('stato') not in (None, 'chiusa'):
        return 'pratica'
    if cat in ('newsletter',) or _RE_PROMO.search(ogg):
        return 'newsletter'
    return 'info'


def _campi_sicurezza(m, testo, oggi):
    campi = []
    mt = _RE_DISPOSITIVO.search(testo)
    disp = mt.group(1).strip() if mt else None
    if not disp:
        mt = _RE_DEVICE_IN_TXT.search(testo)
        disp = mt.group(1).strip().capitalize() if mt else None
    luogo = None
    ml = _RE_LUOGO.search(testo)
    if ml:
        luogo = ml.group(1).strip()
    else:
        ml = re.search(r'\b(?:in|from)\s+([A-Z][\w\u00c0-\u00ff]+(?:,?\s+[A-Z][\w\u00c0-\u00ff]+){0,2})', testo)
        luogo = ml.group(1).strip() if ml else None
    d, o = trova_data(testo, oggi), trova_ora(testo)
    quando = ' '.join(x for x in ((data_it(d) if d else ''), (o or '')) if x) or _ricevuta_ora(m)
    if disp:
        campi.append(_campo('Dispositivo', disp))
    if luogo:
        campi.append(_campo('Luogo', luogo))
    campi.append(_campo('Quando', quando or 'non indicato'))
    return campi


def _ricevuta_ora(m):
    try:
        return datetime.fromisoformat(str(m.get('ricevuto'))[:19]).strftime('%d/%m %H:%M')
    except (ValueError, TypeError):
        return ''


def _campi_bolletta(m, p, b, testo, oggi):
    importo = (b or {}).get('importo') or (p or {}).get('importo') or trova_importo(m.get('oggetto')) or trova_importo(testo)
    scad = _d((b or {}).get('scadenza')) or _d((p or {}).get('scadenza'))
    if not scad:
        mt = re.search(r'(?:scadenza|entro il|entro|scade il|due(?: date)?|by)\s*[:\-]?\s*([^\n]{3,30})', testo, re.I)
        scad = trova_data(mt.group(1), oggi) if mt else None
    forn = (b or {}).get('fornitore') or servizio_di(m)
    campi = [_campo('Fornitore', forn)]
    if importo:
        campi.append(_campo('Importo', euro(importo)))
    if scad:
        campi.append(_campo('Scadenza', data_it(scad)))
    ib = _RE_IBAN.search(testo)
    if ib:
        campi.append(_campo('IBAN', maschera_iban(ib.group(0))))
    return campi, importo, scad, forn


def _campi_spedizione(m, testo, oggi):
    campi = []
    mc = _RE_CORRIERE.search(testo) or _RE_CORRIERE.search(m.get('mittente') or '')
    campi.append(_campo('Corriere', mc.group(1).upper() if mc and len(mc.group(1)) <= 4 else (mc.group(1).title() if mc else servizio_di(m))))
    mt = _RE_TRACKING.search(testo)
    if mt:
        campi.append(_campo('Tracciamento', mt.group(1)))
    low = (m.get('oggetto') or '').lower() + ' ' + testo[:600].lower()
    if re.search(r'consegnat[oa]|delivered', low):
        stato = 'Consegnato'
    elif re.search(r'in consegna|out for delivery|oggi', low):
        stato = 'In consegna'
    elif re.search(r'spedit|shipped|partit', low):
        stato = 'Spedito'
    else:
        stato = 'In lavorazione'
    campi.append(_campo('Stato', stato))
    eta = trova_data(testo, oggi)
    if eta and stato != 'Consegnato':
        campi.append(_campo('Arrivo previsto', data_it(eta)))
    return campi, stato, eta


def _campi_evento(m, testo, oggi):
    d = trova_data(m.get('oggetto') or '', oggi) or trova_data(testo[:1200], oggi)
    o = trova_ora(m.get('oggetto') or '') or trova_ora(testo[:1200])
    luogo = None
    ml = re.search(r'(?:luogo|dove|location|indirizzo|where)\s*[:\-]\s*([^\n]{3,70})', testo, re.I)
    if ml:
        luogo = ml.group(1).strip()
    campi = []
    if d:
        campi.append(_campo('Data', data_it(d)))
    if o:
        campi.append(_campo('Ora', o))
    if luogo:
        campi.append(_campo('Luogo', luogo))
    return campi, d, o, luogo


def _campi_ricevuta(m, testo):
    campi = []
    v = trova_importo(m.get('oggetto')) or trova_importo(testo[:800])
    if v:
        campi.append(_campo('Importo', euro(v)))
    md = re.search(r'(?:a|to)\s+([A-Z][\w\u00c0-\u00ff.\' ]{2,40}?)(?:[,.;]|\s+(?:di|of|il|on)\b|$)', _pulisci(m.get('oggetto')))
    if md:
        campi.append(_campo('Destinatario', md.group(1)))
    return campi, v


def scheda(m, p=None, b=None, oggi=None, appresa=None):
    """Scheda del feed per una mail. `m`: dict con key, oggetto, mittente, mittente_addr, ricevuto, categoria, corpo;
    `p`: pratica (o None); `b`: bolletta (o None); `appresa`: {'non_utile': n, 'utile': n} del mittente (apprendimento).
    Ritorna un dict pronto per il pannello (nessun segreto, IBAN sempre mascherato)."""
    oggi = oggi or date.today()
    testo = _pulisci((m.get('corpo') or '')[:MAX_CORPO])
    tipo = _tipo(m, p, b, testo)
    serv = servizio_di(m)
    campi, titolo, stato, prio = [], '', 'Solo informativa', 5
    azione = {'id': None, 'etichetta': '', 'minuti': 0}
    scad = _d((p or {}).get('scadenza'))
    giorni = None
    if tipo == 'sicurezza':
        campi = _campi_sicurezza(m, testo, oggi)
        titolo = 'Metti in sicurezza il tuo account %s' % serv if not re.search(r'password|reset', m.get('oggetto') or '', re.I) else 'Controlla la modifica alla password di %s' % serv
        if re.search(r'nuov[oa] (?:accesso|dispositivo)|new (?:device|sign|login)|sign[- ]?in', _pulisci(m.get('oggetto')) + testo[:400], re.I):
            titolo = 'Controlla il nuovo accesso al tuo account %s' % serv
        stato, prio = 'Serve il tuo controllo', 90
        azione = {'id': 'passi_sicurezza', 'etichetta': 'Facciamolo', 'minuti': MINUTI['sicurezza']}
    elif tipo == 'bolletta':
        campi, importo, scad_b, forn = _campi_bolletta(m, p, b, testo, oggi)
        scad = scad_b or scad
        titolo = 'Prepara il pagamento di %s' % forn + (' (%s)' % euro(importo) if importo else '') + (' entro %s' % data_it(scad) if scad else '')
        stato = 'Da fare'
        giorni = (scad - oggi).days if scad else None
        prio = 85 if giorni is not None and giorni <= 3 else 75 if giorni is not None and giorni <= 7 else 60
        if giorni is not None and giorni < 0:
            stato, prio = 'Serve il tuo controllo', 92
            titolo = 'La bolletta di %s \u00e8 scaduta: controlla se l\'hai pagata' % forn
        azione = {'id': 'promemoria_pagamento', 'etichetta': 'Facciamolo', 'minuti': MINUTI['bolletta']}
    elif tipo == 'spedizione':
        campi, stato_sp, eta = _campi_spedizione(m, testo, oggi)
        titolo = ('Il pacco di %s \u00e8 arrivato' if stato_sp == 'Consegnato' else 'Segui la spedizione di %s') % serv
        stato = 'Fatto' if stato_sp == 'Consegnato' else 'In corso'
        prio = 20 if stato_sp == 'Consegnato' else 45
        azione = {'id': 'traccia', 'etichetta': 'Segui' if stato != 'Fatto' else 'Archivia', 'minuti': MINUTI['spedizione']}
    elif tipo == 'evento':
        campi, d, o, luogo = _campi_evento(m, testo, oggi)
        titolo = 'Aggiungi al calendario: %s' % (_pulisci(m.get('oggetto')) or 'evento')[:70]
        stato = 'Da fare'
        giorni = (d - oggi).days if d else None
        prio = 70 if giorni is not None and 0 <= giorni <= 2 else 55 if giorni is not None and giorni >= 0 else 25
        if giorni is not None and giorni < 0:
            stato = 'Solo informativa'
        azione = {'id': 'evento', 'etichetta': 'Facciamolo', 'minuti': MINUTI['evento']}
    elif tipo == 'ricevuta':
        campi, v = _campi_ricevuta(m, testo)
        titolo = '%s: pagamento registrato' % serv if _RE_PAGATO.search(_pulisci(m.get('oggetto'))) or VP.e_ricevuta_pagamento(m.get('oggetto'), '') else '%s: nessuna azione richiesta' % serv
        if _RE_CODICE.search(_pulisci(m.get('oggetto'))):
            titolo = '%s: codice di verifica (usalo subito, non condividerlo)' % serv
        stato, prio = 'Solo informativa', 3
    elif tipo == 'risposta':
        titolo = 'Rispondi a %s' % serv
        stato, prio = 'Da fare', 65
        if scad:
            giorni = (scad - oggi).days
            prio = 80 if giorni <= 2 else 65
            campi.append(_campo('Entro', data_it(scad)))
        azione = {'id': 'bozza', 'etichetta': 'Facciamolo', 'minuti': MINUTI['risposta']}
    elif tipo == 'rimbalzo':
        titolo = 'Una tua mail non \u00e8 stata consegnata'
        stato, prio = 'Serve il tuo controllo', 88
        azione = {'id': 'rimbalzo', 'etichetta': 'Controlla', 'minuti': MINUTI['rimbalzo']}
    elif tipo == 'pratica':
        titolo = (p.get('titolo') or _pulisci(m.get('oggetto')))[:90]
        stato, prio = 'Da fare', 50
        if p.get('azione'):
            campi.append(_campo('Prossima azione', _pulisci(p['azione'])[:70]))
        if scad:
            giorni = (scad - oggi).days
            campi.append(_campo('Scadenza', data_it(scad)))
            prio = 80 if giorni <= 2 else 65 if giorni <= 7 else 50
        azione = {'id': 'pratica', 'etichetta': 'Apri', 'minuti': MINUTI['pratica']}
    elif tipo == 'newsletter':
        titolo = '%s: novit\u00e0 e offerte' % serv
        stato, prio = 'Solo informativa', 1
    else:
        titolo = (_pulisci(m.get('oggetto')) or '(senza oggetto)')[:90]
        stato, prio = 'Solo informativa', 10
    if p and p.get('stato') == 'chiusa' and tipo not in ('sicurezza',):
        stato, prio = 'Fatto', min(prio, 5)
    if appresa and appresa.get('non_utile', 0) >= 2 and appresa.get('non_utile', 0) > appresa.get('utile', 0) and tipo not in ('sicurezza', 'bolletta', 'rimbalzo'):
        stato, prio = 'Solo informativa', min(prio, 8)
    elif appresa and appresa.get('utile', 0) > appresa.get('non_utile', 0):
        prio = min(100, prio + 5)
    informativa = stato == 'Solo informativa' or tipo in ('ricevuta', 'newsletter')
    ric = str(m.get('ricevuto') or '')[:19]
    return {
        'key': m.get('key'), 'tipo': tipo, 'emoji': EMOJI.get(tipo, '\U0001f4ac'), 'titolo': maschera_iban(titolo),
        'riassunto': _riassunto(testo, m.get('oggetto')), 'campi': campi, 'stato': stato, 'priorita': int(prio),
        'azione': azione if not informativa else {'id': None, 'etichetta': '', 'minuti': 0},
        'minuti': azione['minuti'] if not informativa else 0, 'informativa': informativa,
        'mittente': serv, 'oggetto': maschera_iban(_pulisci(m.get('oggetto'))[:120]),
        'ricevuta': ric, 'giorno': ric[:10], 'scadenza': scad.isoformat() if scad else None, 'giorni': giorni,
        'pratica_id': (p or {}).get('id'),
        'perche': perche(tipo, m, p, b),
    }


def perche(tipo, m, p=None, b=None):
    """Spiega in una frase perche' la mail e' stata letta cosi' (la regola, non un'impressione)."""
    serv = servizio_di(m)
    base = {
        'sicurezza': 'L\'oggetto o il testo parlano di un accesso, di un dispositivo nuovo o di una modifica alla password: va controllato presto.',
        'bolletta': 'Contiene una richiesta di pagamento (bolletta, fattura, avviso) con importo o scadenza.' + (' Esiste una bolletta da pagare collegata.' if b else ''),
        'spedizione': 'Parla di una spedizione o di una consegna (corriere, tracciamento, stato).',
        'evento': 'Contiene un invito, una prenotazione o un appuntamento con una data.',
        'ricevuta': 'Conferma un pagamento gia\' fatto o un codice: non richiede un\'azione e non diventa una pratica.',
        'risposta': 'L\'analisi della mail dice che \u00e8 attesa una tua risposta.',
        'rimbalzo': 'Una mail che hai inviato \u00e8 tornata indietro: l\'indirizzo potrebbe essere sbagliato.',
        'pratica': 'Collegata a una pratica ancora aperta' + (' (%s)' % (p or {}).get('titolo', '')[:50] if p else '') + '.',
        'newsletter': 'Sembra comunicazione commerciale o una newsletter.',
        'info': 'Nessuna regola specifica: la mostro come informazione.',
    }[tipo]
    return '%s Mittente: %s.' % (base, serv)


# ---------------------------------------------------------------- passi e proposte (mai azioni sugli account)
def passi_sicurezza(servizio):
    s = servizio or 'il servizio'
    return [
        'Non toccare i link della mail: apri tu l\'app o il sito ufficiale di %s digitando l\'indirizzo.' % s,
        'Guarda l\'elenco dei dispositivi e l\'attivit\u00e0 recente dell\'account: riconosci quell\'accesso?',
        'Se lo riconosci (sei stato tu o qualcuno di casa), non serve altro: puoi chiudere la scheda.',
        'Se non lo riconosci: esci da tutti i dispositivi e cambia la password con una lunga e diversa dalle altre.',
        'Attiva la verifica in due passaggi, se non c\'\u00e8 gi\u00e0.',
        'Cambia la stessa password anche negli altri servizi dove la usi.',
        'Se la mail ti sembra falsa (mittente strano, link sospetti), non rispondere e segnalala come phishing.',
    ]


def proposta_promemoria_pagamento(sch, oggi=None):
    """Promemoria di pagamento (NON il pagamento): titolo e data. Il pagamento lo fa sempre la persona."""
    oggi = oggi or date.today()
    forn = next((c['v'] for c in sch['campi'] if c['k'] == 'Fornitore'), sch.get('mittente'))
    imp = next((c['v'] for c in sch['campi'] if c['k'] == 'Importo'), '')
    scad = _d(sch.get('scadenza'))
    quando = (scad - timedelta(days=1)) if scad and scad - timedelta(days=1) >= oggi else (scad or oggi)
    return {'titolo': 'Pagare %s%s' % (forn, (' ' + imp) if imp else ''), 'scadenza': quando.isoformat(),
            'nota': 'Promemoria creato da Lio: il pagamento lo fai tu sul sito o sull\'app del fornitore.'}


# ---------------------------------------------------------------- filtro in linguaggio naturale (deterministico, locale)
_TIPI_PAROLE = (
    ('bolletta', r'bollett|fattur|scadenz|pagament|da pagare|importi'),
    ('spedizione', r'spedizion|pacch|consegn|ordini'),
    ('sicurezza', r'sicurezz|access[io]|password|dispositiv'),
    ('evento', r'event[io]|appuntament|prenotazion|viagg|bigliett|inviti'),
    ('risposta', r'rispond|risposte|da rispondere'),
    ('pratica', r'pratich'),
    ('ricevuta', r'ricevut|conferm'),
    ('newsletter', r'newsletter|offert|pubblicit'),
)
_GIORNI = {'lunedi': 0, 'luned\u00ec': 0, 'martedi': 1, 'marted\u00ec': 1, 'mercoledi': 2, 'mercoled\u00ec': 2, 'giovedi': 3, 'gioved\u00ec': 3,
           'venerdi': 4, 'venerd\u00ec': 4, 'sabato': 5, 'domenica': 6}


def filtro_da_testo(testo, oggi=None):
    """«solo bollette e scadenze», «cose da fare entro venerdi», «spedizioni»... -> filtro strutturato salvabile.
    Tutto in locale: il testo scritto dall'utente non va a nessun servizio."""
    oggi = oggi or date.today()
    t = ' '.join(str(testo or '').lower().split())[:200]
    f = {'tipi': [], 'stati': [], 'entro_giorni': None, 'min_priorita': 0, 'q': '', 'con_informative': False}
    for tipo, rx in _TIPI_PAROLE:
        if re.search(rx, t):
            f['tipi'].append(tipo)
    if re.search(r'da fare|azioni|urgent|important|cosa devo', t):
        f['stati'] = ['Serve il tuo controllo', 'Da fare']
        if re.search(r'urgent|important', t):
            f['min_priorita'] = 60
    if re.search(r'\boggi\b', t):
        f['entro_giorni'] = 0
    elif re.search(r'\bdomani\b', t):
        f['entro_giorni'] = 1
    elif re.search(r'settimana|7 giorni', t):
        f['entro_giorni'] = 7
    elif re.search(r'\bmese\b|30 giorni', t):
        f['entro_giorni'] = 30
    else:
        mg = re.search(r'entro\s+(?:il\s+)?(luned\u00ec|lunedi|marted\u00ec|martedi|mercoled\u00ec|mercoledi|gioved\u00ec|giovedi|venerd\u00ec|venerdi|sabato|domenica)', t)
        if mg:
            target = _GIORNI[mg.group(1)]
            f['entro_giorni'] = (target - oggi.weekday()) % 7
    if re.search(r'tutt[eio]|anche (?:le )?informativ|con (?:le )?informativ|ricevute', t):
        f['con_informative'] = True
    mq = re.search(r'\b(?:da|di|mittente)\s+([a-z0-9][\w.\- ]{1,30}?)(?:\s+(?:e|con|entro|che|per)\b|$)', t)
    if mq and mq.group(1).strip() not in ('fare', 'rispondere', 'pagare', 'oggi', 'domani', 'ora'):
        f['q'] = mq.group(1).strip()
    f['descrizione'] = descrivi_filtro(f)
    return f


def descrivi_filtro(f):
    parti = []
    if f.get('tipi'):
        parti.append(', '.join(f['tipi']))
    if f.get('stati'):
        parti.append('da fare')
    if f.get('entro_giorni') is not None:
        e = f['entro_giorni']
        parti.append('entro oggi' if e == 0 else 'entro domani' if e == 1 else 'entro %d giorni' % e)
    if f.get('q'):
        parti.append('da ' + f['q'])
    if f.get('min_priorita'):
        parti.append('importanti')
    return ' \u00b7 '.join(parti) or 'tutto'


def filtro_valido(f):
    """Rende sicuro un filtro arrivato dal pannello: solo chiavi note, tipi e stati ammessi, numeri limitati."""
    f = f if isinstance(f, dict) else {}
    out = {'tipi': [t for t in (f.get('tipi') or []) if t in TIPI][:8],
           'stati': [s for s in (f.get('stati') or []) if s in STATI][:5],
           'entro_giorni': None, 'min_priorita': 0, 'q': str(f.get('q') or '')[:40], 'con_informative': bool(f.get('con_informative'))}
    try:
        if f.get('entro_giorni') is not None:
            out['entro_giorni'] = max(0, min(365, int(f['entro_giorni'])))
    except (TypeError, ValueError):
        pass
    try:
        out['min_priorita'] = max(0, min(100, int(f.get('min_priorita') or 0)))
    except (TypeError, ValueError):
        pass
    out['descrizione'] = descrivi_filtro(out)
    return out


def passa_filtro(s, f):
    if f.get('tipi') and s['tipo'] not in f['tipi']:
        return False
    if f.get('stati') and s['stato'] not in f['stati']:
        return False
    if f.get('min_priorita') and s['priorita'] < f['min_priorita']:
        return False
    if f.get('entro_giorni') is not None:
        if s.get('giorni') is None or s['giorni'] > f['entro_giorni']:
            return False
    q = (f.get('q') or '').lower()
    if q and q not in (s.get('mittente') or '').lower() and q not in (s.get('oggetto') or '').lower():
        return False
    if s['informativa'] and not f.get('con_informative') and f.get('tipi') != ['ricevuta'] and f.get('tipi') != ['newsletter']:
        return False
    return True


def ordina(schede):
    """Per utilita': prima la priorita, poi le piu' recenti."""
    schede.sort(key=lambda s: s['ricevuta'] or '', reverse=True)
    schede.sort(key=lambda s: -s['priorita'])
    return schede


def firma(schede):
    """Impronta dell'elenco: il pannello ricarica solo se cambia (aggiornamento live senza sfarfallio)."""
    h = hashlib.sha1()
    for s in schede:
        h.update(('%s|%s|%s|%s;' % (s['key'], s['stato'], s['priorita'], s['tipo'])).encode())
    return h.hexdigest()[:12]
