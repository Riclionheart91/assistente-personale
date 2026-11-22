"""Funzioni pure per: stile di scrittura imparato dalla posta inviata, lettura delle bollette, confronto offerte.

Solo libreria standard, nessuna rete. Tutto il calcolo avviene in locale sul Raspberry.
"""
import re
from collections import Counter
from datetime import date, timedelta

# ------------------------------------------------------------------ stile di scrittura

_RE_CITAZ = re.compile(
    r'^\s*(?:da|from|de)\s*:|^\s*(?:il|on)\b.{3,120}\b(?:ha scritto|wrote)\b|^\s*-{2,}\s*(?:original|messaggio|forwarded)|'
    r'^\s*_{5,}|^\s*>|^\s*inviato da\b|^\s*sent from\b|^\s*scaricare outlook', re.I)
_RE_EMOJI = re.compile('[\U0001F300-\U0001FAFF☀-➿]')
_RE_CONTATTI = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+|\+?\d[\d\s/.-]{7,}\d')
_SALUTI = ('ciao', 'ehi', 'ei', 'hey', 'buongiorno', 'buonasera', 'salve', 'gentile', 'egregio', 'spettabile',
           'hi', 'hello', 'dear')
_INFORMALI = ('ciao', 'ehi', 'ei', 'hey', 'hi')


def pulisci_inviata(testo):
    """Tiene solo cio' che hai scritto tu: toglie testo citato, intestazioni di risposta e firme automatiche."""
    righe = []
    for r in (testo or '').replace('\r', '').split('\n'):
        if _RE_CITAZ.match(r):
            if r.lstrip().startswith('>'):
                continue
            break
        righe.append(r.rstrip())
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(righe)).strip()


def _righe(t):
    return [r.strip() for r in t.split('\n') if r.strip()]


def analizza_stile(testi, max_esempi=3):
    """Ricava lo stile da una lista di testi gia' puliti. Ritorna None se ce ne sono troppo pochi."""
    buoni = []
    for t in testi:
        n = len(re.findall(r'\w+', t))
        if 6 <= n <= 300:
            buoni.append(t)
    if len(buoni) < 5:
        return None
    saluti, chiusure, firme, aperture = Counter(), Counter(), Counter(), Counter()
    parole, emoji, escl, informali = 0, 0, 0, 0
    for t in buoni:
        rr = _righe(t)
        parole += len(re.findall(r'\w+', t))
        emoji += bool(_RE_EMOJI.search(t))
        escl += t.count('!')
        prima = rr[0]
        w = re.findall(r"[\w']+", prima.lower())
        if w and w[0] in _SALUTI and len(w) <= 4:
            con_nome = len(w) > 1
            punt = prima[-1] if prima[-1] in ',!.' else ''
            saluti['%s%s%s' % (w[0].capitalize(), ' {nome}' if con_nome else '', punt)] += 1
            informali += w[0] in _INFORMALI
        # chiusura e firma: le ultime righe brevi
        coda = [r for r in rr[-3:] if len(re.findall(r'\w+', r)) <= 5]
        if coda:
            if len(coda) >= 2:
                firme[coda[-1]] += 1
                chiusure[coda[-2].rstrip(',!.')] += 1
            else:
                chiusure[coda[-1].rstrip(',!.')] += 1
        corpo = rr[1:] if len(rr) > 1 else rr
        if corpo:
            apertura = ' '.join(re.findall(r"[\w']+", corpo[0].lower())[:3])
            if apertura:
                aperture[apertura] += 1
    n = len(buoni)
    top = lambda c, k, minimo=1: [x for x, v in c.most_common(k) if v >= minimo]  # noqa: E731
    ordinati = sorted((t for t in buoni if 15 <= len(re.findall(r'\w+', t)) <= 90),
                      key=lambda t: -len(set(re.findall(r'\w+', t.lower()))))
    esempi, visti = [], set()
    for t in ordinati:
        k = _righe(t)[0].lower()[:30]
        if k in visti:
            continue
        visti.add(k)
        esempi.append(_RE_CONTATTI.sub('[...]', t)[:500])
        if len(esempi) >= max_esempi:
            break
    return {'n': n, 'saluti': top(saluti, 3), 'chiusure': top(chiusure, 3, 2) or top(chiusure, 2),
            'firma': top(firme, 1, 2)[:1], 'parole_medie': round(parole / n),
            'emoji': round(emoji / n, 2), 'esclamativi': round(escl / n, 1),
            'informale': informali / n >= 0.4, 'aperture': top(aperture, 3, 2), 'esempi': esempi}


def descrivi_stile(st):
    """Testo da aggiungere all'istruzione per le bozze."""
    if not st:
        return ''
    p = ['Imita lo stile con cui scrive di solito: tono %s, circa %d parole per mail' % (
        'informale' if st.get('informale') else 'cortese', st.get('parole_medie', 40))]
    if st.get('saluti'):
        p.append('saluta cosi: %s' % ' oppure '.join('"%s"' % s for s in st['saluti']))
    if st.get('chiusure'):
        p.append('chiude con: %s' % ' oppure '.join('"%s"' % s for s in st['chiusure']))
    if st.get('emoji', 0) < 0.1:
        p.append('niente emoji')
    if st.get('esclamativi', 0) < 0.5:
        p.append('pochi punti esclamativi')
    out = '. '.join(p) + '.'
    if st.get('esempi'):
        out += ' Esempi di come scrive (solo come stile, non copiarne il contenuto):\n' + \
               '\n---\n'.join(st['esempi'][:3])
    return out


# ------------------------------------------------------------------ bollette

TIPI = (('luce', r'energia elettrica|\bluce\b|\bkwh\b|\bpod\b'),
        ('gas', r'\bgas\b|\bsmc\b|\bpdr\b|metano'),
        ('acqua', r'\bacqua\b|idric'),
        ('internet', r'fibra|internet|adsl|ftth|connession|wi-?fi'),
        ('telefono', r'telefon|mobile|\bsim\b|ricaricabile|linea mobile'),
        ('rifiuti', r'rifiuti|\btari\b|\btarip\b'))
_RE_OGGETTO = re.compile(r'bollett|fattur|avviso di pagamento|nota di addebito|sollecito di pagamento|e-?bill', re.I)
_RE_PROMO = re.compile(r'offerta|sconto|promo|scopri|risparmia|novit|webinar|sondaggio', re.I)

_N = r'(\d{1,3}(?:\.\d{3})*,\d{1,2}|\d+,\d{1,2}|\d+(?:\.\d{1,2})?)'
_MESI = {'gennaio': 1, 'febbraio': 2, 'marzo': 3, 'aprile': 4, 'maggio': 5, 'giugno': 6, 'luglio': 7, 'agosto': 8,
         'settembre': 9, 'ottobre': 10, 'novembre': 11, 'dicembre': 12,
         'gen': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'mag': 5, 'giu': 6, 'lug': 7, 'ago': 8, 'set': 9, 'sett': 9,
         'ott': 10, 'nov': 11, 'dic': 12}
_DATA = (r'(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}\s+(?:%s)\.?\s+\d{4})' % '|'.join(sorted(_MESI, key=len, reverse=True)))


def parse_data_it(s):
    s = (s or '').strip().lower()
    m = re.match(r'^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})$', s)
    try:
        if m:
            g, me, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return date(a + 2000 if a < 100 else a, me, g)
        m = re.match(r'^(\d{1,2})\s+([a-z]+)\.?\s+(\d{4})$', s)
        if m and m.group(2) in _MESI:
            return date(int(m.group(3)), _MESI[m.group(2)], int(m.group(1)))
    except ValueError:
        return None
    return None


def num_it(s):
    s = s.strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    return float(s)


def tipo_bolletta(testo):
    t = (testo or '').lower()
    for nome, rx in TIPI:
        if re.search(rx, t):
            return nome
    return 'altro'


def e_bolletta(oggetto, mittente, testo):
    """True se sembra una bolletta o fattura vera (non una promozione)."""
    if _RE_PROMO.search(oggetto or '') and not _RE_OGGETTO.search(oggetto or ''):
        return False
    if _RE_OGGETTO.search(oggetto or ''):
        return True
    t = (testo or '').lower()
    return bool(re.search(r'(totale|importo) da pagare|scadenza (della )?(bolletta|fattura)', t)
                and tipo_bolletta(oggetto + ' ' + t[:2000]) != 'altro')


def _fornitore(nome, indirizzo):
    n = re.sub(r'\b(servizio clienti|clienti|fatture|fattura|bollette|bolletta|no-?reply|noreply|customer care|assistenza|spa|s\.p\.a\.|srl)\b',
               '', nome or '', flags=re.I).strip(' -_.,<>')
    if n and '@' not in n and len(n) >= 3:
        return n[:40]
    dom = (indirizzo or '').split('@')[-1].split('.')
    return (dom[-2] if len(dom) >= 2 else (dom[0] or 'Fornitore')).capitalize()[:40]


def estrai_bolletta(oggetto, mittente_nome, mittente_addr, testo):
    """Dati di una bolletta dal testo (mail + allegati). Ritorna None se non c'e' ne' importo ne' scadenza."""
    full = '%s\n%s' % (oggetto or '', testo or '')
    t = full
    importo = None
    m = re.search(r'(?:totale (?:bolletta|fattura|documento|da pagare)|importo (?:da pagare|dovuto|totale)|da pagare|'
                  r'totale complessivo|importo)[^\d\n€]{0,40}(?:€|eur(?:o)?)?\s*' + _N, t, re.I)
    if m:
        try:
            importo = num_it(m.group(1))
        except ValueError:
            importo = None
    if importo is None:
        m = re.search(r'(?:€|eur(?:o)?)\s*' + _N + r'|' + _N + r'\s*(?:€|eur\b)', t, re.I)
        if m:
            try:
                importo = num_it(m.group(1) or m.group(2))
            except ValueError:
                pass
    if importo is not None and not (0 < importo < 20000):
        importo = None
    scad = None
    m = re.search(r'(?:scadenza|scade il|entro il|pagare entro(?: il)?|data di scadenza)[^\d\n]{0,30}' + _DATA, t, re.I)
    if m:
        scad = parse_data_it(m.group(1))
    dal = al = None
    m = re.search(r'(?:periodo|competenza|fatturazione)[^\d\n]{0,40}' + _DATA + r'[^\d\n]{1,20}' + _DATA, t, re.I)
    if m:
        dal, al = parse_data_it(m.group(1)), parse_data_it(m.group(2))
    consumo = unita = None
    m = re.search(r'consum\w*[^\d\n]{0,40}' + _N + r'\s*(kwh|smc|mc|gb)\b', t, re.I) or \
        re.search(_N + r'\s*(kwh|smc)\b', t, re.I)
    if m:
        try:
            consumo, unita = num_it(m.group(1)), m.group(2).lower()
        except ValueError:
            pass
    if importo is None and scad is None:
        return None
    tipo = tipo_bolletta(full[:3000])
    return {'tipo': tipo, 'fornitore': _fornitore(mittente_nome, mittente_addr), 'importo': importo,
            'scadenza': scad.isoformat() if scad else None,
            'periodo_dal': dal.isoformat() if dal else None, 'periodo_al': al.isoformat() if al else None,
            'consumo': consumo, 'unita': unita,
            'costo_unitario': round(importo / consumo, 4) if importo and consumo else None}


def riepilogo_bollette(righe, oggi):
    """righe: dict con tipo, importo, scadenza, stato, periodo_dal/al, consumo, costo_unitario, ricevuta."""
    da_pagare = [r for r in righe if r['stato'] == 'da_pagare']
    tot = round(sum(r['importo'] or 0 for r in da_pagare), 2)
    scadute = [r for r in da_pagare if r['scadenza'] and r['scadenza'] < oggi.isoformat()]
    per_tipo = {}
    for r in righe:
        if r['stato'] == 'ignorata' or not r['importo']:
            continue
        d = per_tipo.setdefault(r['tipo'], {'n': 0, 'totale': 0.0, 'unitari': []})
        d['n'] += 1
        d['totale'] += r['importo']
        if r.get('costo_unitario'):
            d['unitari'].append((r.get('ricevuta') or '', r['costo_unitario']))
    out = []
    for tipo, d in sorted(per_tipo.items()):
        u = [v for _k, v in sorted(d['unitari'])]
        out.append({'tipo': tipo, 'n': d['n'], 'media': round(d['totale'] / d['n'], 2),
                    'unitario_ultimo': u[-1] if u else None,
                    'variazione': round((u[-1] - u[0]) / u[0] * 100, 1) if len(u) >= 2 and u[0] else None})
    return {'da_pagare': round(tot, 2), 'n_da_pagare': len(da_pagare), 'scadute': len(scadute), 'per_tipo': out}


def confronta_offerta(righe, oggi, prezzo, quota_mensile=0.0):
    """Stima il risparmio annuo con un'offerta (prezzo all-in per unita' + quota fissa mensile).
    righe: bollette dello stesso tipo con consumo e importo. Ritorna dict o None se i dati non bastano."""
    limite = (oggi - timedelta(days=365)).isoformat()
    ok = [r for r in righe if r.get('consumo') and r.get('importo') and r['stato'] != 'ignorata'
          and (r.get('periodo_al') or r.get('ricevuta') or '') >= limite]
    if not ok:
        return None
    giorni = 0
    for r in ok:
        dal, al = r.get('periodo_dal'), r.get('periodo_al')
        if dal and al:
            giorni += max(1, (date.fromisoformat(al) - date.fromisoformat(dal)).days + 1)
    stimato = False
    if giorni < 60:  # periodi non letti: stimo dalla distanza tra le bollette
        date_ = sorted(date.fromisoformat((r.get('ricevuta') or oggi.isoformat())[:10]) for r in ok)
        intervallo = ((date_[-1] - date_[0]).days / (len(date_) - 1)) if len(date_) > 1 else 30
        giorni = max(30, int((date_[-1] - date_[0]).days + intervallo))
        stimato = True
    k = 365.0 / giorni
    consumo = sum(r['consumo'] for r in ok) * k
    attuale = sum(r['importo'] for r in ok) * k
    nuovo = consumo * prezzo + 12 * (quota_mensile or 0)
    return {'consumo_annuo': round(consumo, 1), 'unita': ok[0].get('unita'), 'attuale_annuo': round(attuale, 2),
            'nuovo_annuo': round(nuovo, 2), 'risparmio_annuo': round(attuale - nuovo, 2),
            'bollette': len(ok), 'stimato': stimato}


def nome_file_archivio(tipo, fornitore, ricevuta, nome):
    """Percorso relativo stabile: anno/tipo/data_fornitore_nome.ext, senza caratteri pericolosi."""
    def pulito(s, n):
        return re.sub(r'[^\w.\-]+', '_', s or '', flags=re.U).strip('._')[:n] or 'file'
    d = (ricevuta or '')[:10]
    anno = d[:4] if re.match(r'^\d{4}-\d{2}-\d{2}$', d) else 'senza_data'
    return '%s/%s/%s_%s_%s' % (anno, pulito(tipo, 20), d or 'senza_data', pulito(fornitore, 24), pulito(nome, 60))


# ------------------------------------------------------------------ mail non consegnate (rimbalzi)

_RE_NDR_MITT = re.compile(r'postmaster|mailer-daemon|mail delivery|microsoft outlook|mail delivery subsystem|'
                          r'delivery (?:status|notification)|no-?reply@.*(?:outlook|microsoft)', re.I)
_RE_NDR_OGG = re.compile(r'undeliverable|undelivered|non\s+recapitabil|non\s+consegnat|mancata\s+consegna|'
                         r'delivery status notification|delivery has failed|returned mail|mail delivery failed|'
                         r'failure notice|notifica (?:di )?(?:stato|mancato)', re.I)
_RE_NDR_CORPO = re.compile(r"couldn'?t be delivered|wasn'?t delivered|was not delivered|delivery has failed|"
                           r"non (?:è|e'|è) stat[oa] (?:recapitat|consegnat)|messaggio non recapitato|"
                           r'permanent (?:error|failure)|remote server returned|diagnostic-code|final-recipient',
                           re.I)
_RE_CODICE = re.compile(r'\b([45]\.\d{1,3}\.\d{1,3})\b')
_RE_SMTP = re.compile(r'\b([45]\d\d)\b[ -]+[45]\.\d{1,3}\.\d{1,3}')
_RE_AS = re.compile(r'\bAS\(\d+\)', re.I)
_RE_MAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_RE_DEST = (
    re.compile(r'final-recipient:\s*rfc822;\s*([\w.+-]+@[\w-]+(?:\.[\w-]+)+)', re.I),
    re.compile(r"(?:delivered to|consegnat[oa] a|recapitat[oa] a|messaggio (?:inviato )?a|message to|"
               r"delivery has failed to these recipients or groups:?)\s*[:<\"']*\s*([\w.+-]+@[\w-]+(?:\.[\w-]+)+)", re.I),
    re.compile(r'(?:to|a)\s*:\s*<?([\w.+-]+@[\w-]+(?:\.[\w-]+)+)>?\s*$', re.I | re.M),
)
_SENZA_DEST = re.compile(r'postmaster|mailer-daemon|microsoft|outlook\.com$|no-?reply', re.I)

# (regex su codice + testo, motivo in italiano semplice); il primo che combacia vince
_MOTIVI = (
    (re.compile(r'5\.7\.50[0-9]|AS\(\d+\)|access denied.*(?:spam|abuse)|spam abuse|account.*(?:blocked|suspended)|'
                r'sending limit|banned sender|blocked.*sender', re.I),
     'Microsoft ha bloccato il tuo account in uscita (sospetto spam o troppi invii): la mail non è partita. '
     'Controlla l\'account su Outlook e riprova più tardi.'),
    (re.compile(r'5\.1\.[01](?!\d)|5\.1\.10|user unknown|unknown user|no such user|does(?: not|n\'t) exist|'
                r'recipientnotfound|address (?:not found|rejected)|mailbox (?:not found|unavailable)|'
                r'non esiste|indirizzo.*(?:inesistente|errato)', re.I),
     'L\'indirizzo del destinatario non esiste o è scritto male.'),
    (re.compile(r'5\.1\.2|5\.4\.[0-9]+|domain.*(?:not found|does(?: not|n\'t) exist)|host not found|'
                r'dominio.*non', re.I),
     'Il dominio dell\'indirizzo non esiste o non risponde: controlla come è scritto.'),
    (re.compile(r'5\.2\.[12]\b|mailbox (?:is )?full|over quota|quota exceeded|casella.*piena', re.I),
     'La casella del destinatario è piena.'),
    (re.compile(r'5\.2\.3|too large|message size|troppo grande|exceeds.*size', re.I),
     'La mail è troppo grande per il destinatario (allegati pesanti).'),
    (re.compile(r'5\.7\.1\b|5\.7\.[2-9]\b|5\.7\.[1-9][0-9]\b|relay(?:ing)? denied|not authorized|rejected|'
                r'blocked|blacklist|policy', re.I),
     'Il server del destinatario ha rifiutato la mail (la considera sospetta o non ti accetta).'),
)


def e_rimbalzo(oggetto, mittente, corpo):
    """Riconosce una mail non consegnata (NDR). {destinatario, codice, motivo} oppure None."""
    oggetto, mittente, corpo = oggetto or '', mittente or '', corpo or ''
    blob = oggetto + '\n' + corpo
    da_ndr = bool(_RE_NDR_MITT.search(mittente))
    ogg_ndr = bool(_RE_NDR_OGG.search(oggetto))
    corpo_ndr = bool(_RE_NDR_CORPO.search(corpo))
    cod = [c for c in _RE_CODICE.findall(blob) if c.startswith('5.')] or _RE_CODICE.findall(blob)
    # servono almeno due indizi, uno dei quali sul mittente o sull'oggetto: una mail normale con la parola
    # "undeliverable" non basta
    indizi = sum([da_ndr, ogg_ndr, corpo_ndr, bool(cod)])
    if not (da_ndr or ogg_ndr) or indizi < 2:
        return None
    if re.search(r'^(?:delayed|ritardo)|\bdelayed\b|ritardata', oggetto, re.I) and not any(c.startswith('5.') for c in cod):
        return None  # avviso di ritardo, non e' ancora un fallimento
    dest = ''
    for rx in _RE_DEST:
        for mm in rx.finditer(blob):
            a = mm.group(1).strip('.,;:<>').lower()
            if not _SENZA_DEST.search(a):
                dest = a
                break
        if dest:
            break
    if not dest:
        for a in _RE_MAIL.findall(blob):
            a = a.strip('.,;:<>').lower()
            if not _SENZA_DEST.search(a):
                dest = a
                break
    codice = cod[0] if cod else ''
    smtp = _RE_SMTP.search(blob)
    if codice and smtp:
        codice = '%s %s' % (smtp.group(1), codice)
    mas = _RE_AS.search(blob)
    if mas and codice and mas.group(0).upper() not in codice:
        codice += ' ' + mas.group(0).upper()
    motivo = None
    for rx, testo in _MOTIVI:
        if rx.search(blob):
            motivo = testo
            break
    if not motivo:
        motivo = 'La mail non è stata consegnata' + (' (codice %s)' % codice if codice else '') + '.'
    return {'destinatario': dest, 'codice': codice, 'motivo': motivo}


# ------------------------------------------------------------------ follow-up automatico

def sollecito_dovuto(fino, oggi):
    """True se la data di attesa (date) e' arrivata. Dopo un sollecito 'fino' viene spostata avanti."""
    return fino is not None and oggi >= fino


def data_attesa(da, giorni):
    """Data entro cui aspetto una risposta: 'da' (date) piu' giorni (1-30, altrimenti 4)."""
    try:
        g = int(giorni)
    except (TypeError, ValueError):
        g = 4
    if not 1 <= g <= 30:
        g = 4
    return da + timedelta(days=g)
