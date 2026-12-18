"""Funzioni pure per: stile di scrittura imparato dalla posta inviata, lettura delle bollette, confronto offerte.

Solo libreria standard, nessuna rete. Tutto il calcolo avviene in locale sul Raspberry.
"""
import os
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

_N = r'(\d+(?:[.,]\d{3})*(?:[.,]\d{1,2})?)'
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


def parse_numero(s):
    """Numero da testo, in formato italiano o inglese: l'ultimo separatore con 1-2 cifre dopo e' il decimale,
    con 3 cifre dopo (o ripetuto) e' delle migliaia. '12.50' = 12,5; '1.234' = 1234; '1.234,56' = '1,234.56' = 1234,56."""
    s = (s or '').strip()
    if not re.fullmatch(r'\d+(?:[.,]\d+)*', s):
        raise ValueError(s)
    seps = [c for c in s if c in '.,']
    if not seps:
        return float(s)
    ultimo = max(s.rfind('.'), s.rfind(','))
    dopo = s[ultimo + 1:]
    if len(set(seps)) == 2 or (len(seps) == 1 and len(dopo) in (1, 2)):
        intero = re.sub(r'[.,]', '', s[:ultimo])
        return float('%s.%s' % (intero, dopo))
    return float(re.sub(r'[.,]', '', s))


def num_it(s):
    return parse_numero(s)


def tipo_bolletta(testo):
    t = (testo or '').lower()
    for nome, rx in TIPI:
        if re.search(rx, t):
            return nome
    return 'altro'


def e_bolletta(oggetto, mittente, testo):
    """True se sembra una bolletta o fattura vera (non una promozione)."""
    t = (testo or '').lower()
    if _RE_PROMO.search(oggetto or ''):
        # una promo che nomina la bolletta non e' una bolletta, salvo che il testo non chieda davvero un pagamento
        return bool(re.search(r'(totale|importo) da pagare|importo dovuto|da pagare entro|scadenza (della )?(bolletta|fattura)', t))
    if _RE_OGGETTO.search(oggetto or ''):
        return True
    return bool(re.search(r'(totale|importo) da pagare|scadenza (della )?(bolletta|fattura)', t)
                and tipo_bolletta(oggetto + ' ' + t[:2000]) != 'altro')


def _fornitore(nome, indirizzo):
    n = re.sub(r'\b(servizio clienti|clienti|fatture|fattura|bollette|bolletta|no-?reply|noreply|customer care|assistenza|spa|s\.p\.a\.|srl)\b',
               '', nome or '', flags=re.I).strip(' -_.,<>')
    if n and '@' not in n and len(n) >= 3:
        return n[:40]
    dom = (indirizzo or '').split('@')[-1].split('.')
    return (dom[-2] if len(dom) >= 2 else (dom[0] or 'Fornitore')).capitalize()[:40]


_RE_ESCLUDI = re.compile(r'minim|massim|annu[oa]|rata\s+min|\bmax\b|capitale\s+sociale', re.I)
_MESI_RX = '|'.join(sorted(_MESI, key=len, reverse=True))
# un numero seguito da un mese e' una data ("10 Dicembre"), e uno seguito da /o - e cifre fa parte di una data (10/12/2026)
_RE_FINE_DATA = r'(?!\d)(?![/\-]\d)(?!\s*(?:%s)\b)' % _MESI_RX
_VALUTA = r'(?:€|eur(?:o)?\b)'
# importo con due decimali: la valuta puo' stare qualche riga sotto (mail con le celle della tabella una per riga)
_N2 = r'(\d+(?:[.,]\d{3})*[.,]\d{2})(?![\d.,])'
_RE_IMPORTO_VALUTA = re.compile(
    _VALUTA + r'[ \t]*' + _N + _RE_FINE_DATA                       # euro 54,49   (stessa riga)
    + r'|(?<![\d.,])' + _N + r'[ \t]{0,3}' + _VALUTA               # 54,49 euro   (stessa riga)
    + r'|(?<![\d.,])' + _N2 + r'\s{1,8}' + _VALUTA, re.I)          # 54,49 <a capo> euro


def _scegli_importo(t):
    """Importo dovuto dal testo: prima le etichette 'totale da pagare / importo dovuto / totale bolletta',
    poi un generico 'importo/totale', poi il primo importo con simbolo; scarta minimi, massimali, totali annui e
    capitale sociale, e non scambia una data ('10 Dicembre') per una cifra."""
    for pat in (r'(?:totale (?:bolletta|fattura|documento|da pagare)|importo (?:da pagare|dovuto|totale)|totale complessivo)',
                r'da pagare(?!\s+entro)', r'(?:importo|totale)'):
        for m in re.finditer(pat + r'[^\d\n€]{0,40}(?:€|eur(?:o)?)?\s*' + _N + _RE_FINE_DATA, t, re.I):
            if _RE_ESCLUDI.search(m.group(0)):
                continue
            try:
                return parse_numero(m.group(1))
            except ValueError:
                continue
    for m in _RE_IMPORTO_VALUTA.finditer(t):
        if _RE_ESCLUDI.search(t[max(0, m.start() - 40):m.start()]):
            continue
        try:
            return parse_numero(m.group(1) or m.group(2) or m.group(3))
        except ValueError:
            continue
    return None


# la scadenza: prima "scadenza ... data" sulla stessa riga; poi "QUANDO SCADE" e simili, con l'etichetta sopra e la data
# qualche riga sotto (mail a tabella). Fra l'etichetta e la data non devono esserci parole che dicono altro
# (emissione, periodo, lettura, contratto...): non sarebbe la data di pagamento.
_RE_SCAD_RIGA = re.compile(r'(?:scadenza|scade il|entro il|pagare entro(?: il)?|data di scadenza)([^\d\n]{0,30})' + _DATA, re.I)
_RE_SCAD_ETICHETTA = re.compile(r'(?:quando\s+scade|scadenza|scade(?:\s+il)?)([\s\S]{0,160}?)' + _DATA, re.I)
_RE_NON_SCADENZA = re.compile(r'emission|period|lettur|stipul|contratt|attivazion|fattura\s+del|\bdal\b', re.I)


def _scadenza_da_testo(t):
    for rx in (_RE_SCAD_RIGA, _RE_SCAD_ETICHETTA):
        for m in rx.finditer(t):
            if _RE_NON_SCADENZA.search(m.group(1)):
                continue
            d = parse_data_it(m.group(2))
            if d:
                return d
    return None


# Contratto letto dalla bolletta: scadenza delle condizioni economiche, penale, preavviso, prezzo fisso o variabile.
_RE_CT_FINE = [re.compile(x + _DATA, re.I) for x in (
    r'(?:scadenz\w*|scad\w*|valid\w*|termine|fino)\s+(?:de[il]l?\s+|delle\s+)?(?:condizioni\s+economiche|offerta|contratto|prezzo|blocco)[^\d\n]{0,50}',
    r'(?:condizioni\s+economiche|offerta|prezzo\s+(?:fisso|bloccato))[^\n]{0,70}?(?:scadono|scade|valid\w*|in\s+vigore|fino)\s+(?:il\s+|al\s+)?',
    r'(?:data\s+)?(?:fine|scadenza)\s+(?:offerta|contratto|condizioni\s+economiche)[^\d\n]{0,30}')]
_RE_CT_FISSO = re.compile(r'prezzo\s+(?:fisso|bloccato|garantito)|blocco\s+(?:del\s+)?prezzo|tariffa\s+fissa|price\s*lock|offerta\s+a\s+prezzo\s+fisso', re.I)
_RE_CT_VARIABILE = re.compile(r'prezzo\s+variabile|indicizzat\w*|\bPUN\b|\bPSV\b', re.I)
_RE_CT_NO_PENALE = re.compile(r'oneri\s+di\s+recesso(?:\s+anticipato)?[^\d\n]{0,20}non\s+previst\w*|senza\s+penal\w*|nessuna\s+penal\w*|non\s+(?:sono\s+previste|prevede|\u00e8\s+prevista|e\'\s+prevista)\s+penal\w*', re.I)
_RE_CT_PENALE = re.compile(r'penale[^\d\n\u20ac]{0,40}(?:\u20ac\s*)?' + _N, re.I)
_RE_CT_PREAVVISO = re.compile(r'preavviso[^\d\n]{0,30}(\d{1,3})\s*(giorn\w*|mes\w*)', re.I)


def estrai_contratto(testo):
    """Dati del contratto di luce o gas dal testo della bolletta. Ritorna un dict con le sole chiavi trovate
    (fine, penale, preavviso, bloccato) oppure None se non c'e' niente."""
    t = testo or ''
    out = {}
    for rx in _RE_CT_FINE:
        for m in rx.finditer(t):
            d = parse_data_it(m.group(1))
            if d:
                out['fine'] = d.isoformat()
                break
        if 'fine' in out:
            break
    if _RE_CT_FISSO.search(t):
        out['bloccato'] = True
    elif _RE_CT_VARIABILE.search(t):
        out['bloccato'] = False
    if _RE_CT_NO_PENALE.search(t):
        out['penale'] = 0.0
    else:
        m = _RE_CT_PENALE.search(t)
        if m:
            try:
                v = parse_numero(m.group(1))
                if 0 <= v <= 5000:
                    out['penale'] = v
            except ValueError:
                pass
    m = _RE_CT_PREAVVISO.search(t)
    if m:
        n = int(m.group(1)) * (30 if m.group(2).lower().startswith('mes') else 1)
        if 0 < n <= 180:
            out['preavviso'] = n
    return out or None


_QUADRO = (
    ('materia', r'spesa\s+per\s+la\s+materia\s+(?:energia|gas(?:\s+naturale)?|prima)'),
    ('trasporto', r'spesa\s+per\s+(?:il\s+)?trasporto(?:\s+e\s+(?:la\s+)?gestione\s+(?:del\s+)?contatore)?'),
    ('oneri', r'spesa\s+per\s+(?:gli\s+)?oneri\s+(?:generali\s+)?di\s+sistema'),
    ('imposte', r'(?:totale\s+)?imposte(?:\s+e\s+iva)?|iva\s+e\s+imposte'),
)
_EU = r'€/\S+'
_RE_VENDITA = r'di\s+cui\s+spesa\s+per\s+(?:la\s+)?vendita(?:\s+di)?\s+(?:energia\s+elettrica|gas(?:\s+naturale)?)'
_RE_RETE = r'di\s+cui\s+spesa\s+per\s+la\s+rete\s+e\s+gli\s+oneri\s+generali\s+di\s+sistema'


def _importi(t, rx):
    """(totale, [(prezzo, unita, importo)]) delle righe 'di cui ...  prezzo euro/unita importo'."""
    righe = []
    for m in re.finditer(rx + r'\s+[\d.,]+\s*(' + _EU + r')\s+' + _N, t, re.I):
        try:
            righe.append((None, m.group(1).lower(), parse_numero(m.group(2))))
        except ValueError:
            continue
    return righe


def _quadro_scontrino(t):
    """Scontrino dell'energia (formato ARERA 2025+): vendita, rete e oneri di sistema, accise e IVA, con parte a consumo e parte fissa."""
    vend, rete = _importi(t, _RE_VENDITA), _importi(t, _RE_RETE)
    if not vend or not rete:
        return None
    m_imp = re.search(r'accise\s+e\s+iva\s+' + _N, t, re.I)
    m_bol = re.search(r'totale\s+bolletta\s+' + _N, t, re.I)
    m_pag = re.search(r'totale\s+da\s+pagare\s+' + _N, t, re.I)
    if not (m_imp and (m_bol or m_pag)):
        return None
    try:
        imposte = parse_numero(m_imp.group(1))
        tot_bol = parse_numero(m_bol.group(1)) if m_bol else None
        tot_pag = parse_numero(m_pag.group(1)) if m_pag else tot_bol
    except ValueError:
        return None
    var = lambda righe: [r for r in righe if 'kwh' in r[1] or 'smc' in r[1] or r[1].endswith('mc')]
    fis = lambda righe: [r for r in righe if r not in var(righe)]
    materia, sistema = sum(r[2] for r in vend), sum(r[2] for r in rete)
    if tot_bol is not None and abs(materia + sistema + imposte - tot_bol) > 1.0:
        return None  # somma incoerente: meglio niente che numeri falsi
    q = {'materia': round(materia, 2), 'sistema': round(sistema, 2), 'imposte': round(imposte, 2), 'totale': tot_pag}
    q['altri'] = round(max(0.0, tot_pag - materia - sistema - imposte), 2)
    mk = re.search(r'quota\s+per\s+consumi\s+' + _N + r'\s*(kwh|smc|mc)', t, re.I)
    mm = re.search(r'quota\s+fissa\s+(\d{1,2})\s+mesi', t, re.I)
    if mk and mm:
        try:
            kwh, mesi = float(mk.group(1).replace('.', '').replace(',', '.')), int(mm.group(1))  # '441,000 kWh' = 441 (decimali all'italiana)
            m_iva = re.search(r'totale\s+iva\s+' + _N, t, re.I)
            m_aliq = re.search(r'iva\s+(\d{1,2})\s*%', t, re.I)
            iva = parse_numero(m_iva.group(1)) if m_iva else None
            if kwh > 0 and mesi > 0:
                q['dettaglio'] = {'kwh': kwh, 'mesi': mesi,
                                  'materia_cons': round(sum(r[2] for r in var(vend)), 2), 'materia_fissa': round(sum(r[2] for r in fis(vend)), 2),
                                  'sistema_cons': round(sum(r[2] for r in var(rete)), 2), 'sistema_fissa': round(sum(r[2] for r in fis(rete)), 2),
                                  'accise': round(max(0.0, imposte - iva), 2) if iva is not None else 0.0,
                                  'aliquota': int(m_aliq.group(1)) / 100.0 if m_aliq else IVA_DOMESTICA,
                                  'canone_tv': bool(re.search(r'canone\s+di\s+abbonamento\s+alla\s+televisione', t, re.I))}
        except ValueError:
            pass
    return q


def estrai_quadro(testo):
    """Voci della bolletta: materia prima, costi di sistema (rete, trasporto, oneri), imposte e IVA, altri costi, totale.
    Ritorna un dict o None se non riesco a leggerle in modo coerente."""
    t = testo or ''
    q = _quadro_scontrino(t)
    if q:
        return q
    out = {}
    for chiave, rx in _QUADRO:
        valori = []
        for m in re.finditer('(?:' + rx + r')[^\d\n]{0,80}' + _N, t, re.I):
            try:
                v = parse_numero(m.group(1))
            except ValueError:
                continue
            if 0 < v < 20000:
                valori.append(v)
        if valori:
            out[chiave] = max(valori)  # il totale della voce e' piu' grande delle sue righe di dettaglio
    tot = _scegli_importo(t)
    if tot is not None and 0 < tot < 20000:
        out['totale'] = tot
    if 'materia' not in out or 'totale' not in out:
        return None
    sistema = out.get('trasporto', 0) + out.get('oneri', 0)
    voci = out['materia'] + sistema + out.get('imposte', 0)
    if voci > out['totale'] * 1.02:
        return None
    return {'materia': out['materia'], 'sistema': round(sistema, 2), 'imposte': out.get('imposte', 0.0),
            'altri': round(max(0.0, out['totale'] - voci), 2), 'totale': out['totale']}


def estrai_conto(oggetto, testo=''):
    """Numero del conto contrattuale (o il POD/PDR): distingue due contratti dello stesso fornitore."""
    for t in (oggetto or '', testo or ''):
        m = re.search(r'conto\s+contrattuale\D{0,6}(\d{5,})', t, re.I)
        if m:
            return m.group(1)
    m = re.search(r'\b(?:POD|PDR)\W{0,6}([A-Z0-9]{10,})', testo or '')
    return m.group(1) if m else None


# Venditori le cui offerte valgono solo in certe province: (host del venditore) -> sigle ammesse.
# Il Portale Offerte non indica l'area, quindi senza questo elenco si proporrebbero offerte che non si possono attivare.
VENDITORI_LOCALI = {'cvaenergie.it': {'AO'}}


def estrai_provincia(testo):
    """Sigla della provincia dell'indirizzo di fornitura in bolletta ('... 20162 MILANO - MI' -> 'MI')."""
    m = re.search(r'indirizzo\s+di\s+fornitura\s*:(.{0,160}?)\b\d{5}\s+[^-\n]{2,40}?\s*-\s*([A-Z]{2})\b', testo or '', re.I | re.S)
    return m.group(2).upper() if m else None


_REGIONI = {'abruzzo': {'AQ', 'CH', 'PE', 'TE'}, 'basilicata': {'MT', 'PZ'}, 'calabria': {'CZ', 'CS', 'KR', 'RC', 'VV'},
            'campania': {'AV', 'BN', 'CE', 'NA', 'SA'}, 'emilia': {'BO', 'FE', 'FC', 'MO', 'PR', 'PC', 'RA', 'RE', 'RN'},
            'friuli': {'GO', 'PN', 'TS', 'UD'}, 'lazio': {'FR', 'LT', 'RI', 'RM', 'VT'},
            'liguria': {'GE', 'IM', 'SP', 'SV'}, 'lombardia': {'BG', 'BS', 'CO', 'CR', 'LC', 'LO', 'MN', 'MI', 'MB', 'PV', 'SO', 'VA'},
            'marche': {'AN', 'AP', 'FM', 'MC', 'PU'}, 'molise': {'CB', 'IS'}, 'piemonte': {'AL', 'AT', 'BI', 'CN', 'NO', 'TO', 'VB', 'VC'},
            'puglia': {'BA', 'BT', 'BR', 'FG', 'LE', 'TA'}, 'sardegna': {'CA', 'NU', 'OR', 'SS', 'SU'},
            'sicilia': {'AG', 'CL', 'CT', 'EN', 'ME', 'PA', 'RG', 'SR', 'TP'}, 'toscana': {'AR', 'FI', 'GR', 'LI', 'LU', 'MS', 'PI', 'PT', 'PO', 'SI'},
            'trentino': {'TN', 'BZ'}, 'alto adige': {'BZ'}, 'umbria': {'PG', 'TR'}, "valle d'aosta": {'AO'}, 'veneto': {'BL', 'PD', 'RO', 'TV', 'VE', 'VR', 'VI'}}
_VOCI_ZONA = re.compile(r"\b(region[ei]|provinc\w+|comun[ei]|zona|zone|aree?|territori\w*|rete di distribuzione|residenti? (?:in|nel|nella|a)|ubicat\w+)\b")


def condizioni_non_valide_qui(lim, provincia):
    """True se una condizione limitante parla di una zona (regione, provincia, comune, area) e non e' la tua.
    Senza nomi di regione riconoscibili ma con un riferimento al territorio: escludo (non posso dimostrare che valga da te)."""
    prov = (provincia or '').upper()
    for testo in lim or []:
        t = testo.lower().replace('\u2019', "'")
        citate = [r for r in _REGIONI if re.search(r'\b' + r + r'\b', t)]
        if citate:
            if not any(prov in _REGIONI[r] for r in citate):
                return True
        elif _VOCI_ZONA.search(t):
            return True
    return False


# Zone nel nome dell'offerta ("... Alto Adige"): valgono solo in quelle province.
NOMI_LOCALI = ((re.compile(r"alto\s+adige|s[uü]dtirol"), {'BZ'}), (re.compile(r"valle\s+d.aosta"), {'AO'}))


def offerta_non_valida_qui(o, provincia):
    """True se l'offerta e' di un venditore che opera solo altrove o porta nel nome una zona che non e' la tua."""
    prov = (provincia or '').upper()
    host = (o.get('venditore') or '').lower().replace('www.', '')
    ammesse = VENDITORI_LOCALI.get(host)
    if ammesse and prov not in ammesse:
        return True
    nome = (o.get('nome') or '').lower()
    if any(rx.search(nome) and prov not in prov_ok for rx, prov_ok in NOMI_LOCALI):
        return True
    return condizioni_non_valide_qui(o.get('lim'), provincia)


_NUM_MESE = {k: v for k, v in _MESI.items() if len(k) == 3}


def estrai_consumi(testo):
    """Consumo annuo e consumi mensili dal riquadro 'Dettaglio dei consumi degli ultimi N mesi' della bolletta.
    Ritorna {'annuo', 'fino_al', 'unita', 'mesi': [['YYYY-MM', valore], ...]} oppure None."""
    t = testo or ''
    out = {}
    m = re.search(r'consumo\s+annuo[^\d\n]{0,30}' + _N + r'(?:\s*(?:kwh|smc|mc))?(?:\s+fino\s+al\s+' + _DATA + ')?', t, re.I)
    if m:
        try:
            out['annuo'] = parse_numero(m.group(1))
            d = parse_data_it(m.group(2)) if m.group(2) else None
            out['fino_al'] = d.isoformat() if d else None
        except ValueError:
            pass
    h = re.search(r'consumi\s*degli\s*ultimi\s*(\d{1,2})\s*mesi\s*\(\s*(kwh|smc|mc)\s*\)', t, re.I)
    if h:
        out['unita'] = h.group(2).lower()
        coda = t[h.end():h.end() + 1500]
        num = r'\d{1,3}(?:\.\d{3})*'
        lab = r'(?:[a-z]{3,4}-\d{2}(?:\s+|$))+'
        mm = re.search(r'((?:' + num + r'\s+){3,})(' + lab + ')', coda, re.I)
        valori = labels = None
        if mm:
            valori, labels = re.findall(num, mm.group(1)), re.findall(r'([a-z]{3,4})-(\d{2})', mm.group(2), re.I)
        else:
            mm = re.search(r'(' + lab + r')((?:' + num + r'(?:\s+|$)){3,})', coda, re.I)
            if mm:
                labels, valori = re.findall(r'([a-z]{3,4})-(\d{2})', mm.group(1), re.I), re.findall(num, mm.group(2))
        if not (valori and labels):  # numeri ed etichette alternati (dipende dall'estrattore del PDF): 'set-25 12' oppure '12 set-25'
            lab1 = r'[a-z]{3,4}-\d{2}'
            cand = []
            for rx, ordine in ((r'((?:' + lab1 + r'\s+' + num + r'(?:\s+|$)){4,})', 'le'), (r'((?:' + num + r'\s+' + lab1 + r'(?:\s+|$)){4,})', 'el')):
                mm = re.search(rx, coda, re.I)
                if mm:
                    cand.append((mm.start(), ordine, mm))
            if cand:
                _, ordine, mm = min(cand, key=lambda c: c[0])  # vale la sequenza che comincia per prima
                coppie = re.findall(r'(' + lab1 + r')\s+(' + num + r')' if ordine == 'le' else r'(' + num + r')\s+(' + lab1 + r')', mm.group(1), re.I)
                labels = [tuple(c[0].split('-')) if ordine == 'le' else tuple(c[1].split('-')) for c in coppie]
                valori = [c[1] if ordine == 'le' else c[0] for c in coppie]
        if valori and labels:
            try:
                valori = [parse_numero(v) for v in valori][-int(h.group(1)):]
                mese, anno = _NUM_MESE.get(labels[-1][0][:3].lower()), 2000 + int(labels[-1][1])
                serie = []
                for v in reversed(valori):  # l'ultima etichetta e' sempre l'ultimo mese: risalgo da li
                    if not mese:
                        raise ValueError
                    serie.append(['%04d-%02d' % (anno, mese), v])
                    mese -= 1
                    if mese == 0:
                        mese, anno = 12, anno - 1
                out['mesi'] = list(reversed(serie))
            except ValueError:
                pass
    return out or None


def _adatta_gauss(pts):
    """Curva a campana sui mesi dell'anno (mese 0-11, consumo): picco in estate (centro tra giugno e agosto) piu' una base minima.
    Ritorna (centro, larghezza, ampiezza, base) con il minor errore quadratico."""
    import math
    n = len(pts)
    sy = sum(v for _, v in pts)
    best = None
    for mu10 in range(50, 76):  # il picco e' sempre in estate: il centro della campana cade tra giugno (5,0) e agosto (7,5)
        mu = mu10 / 10.0
        for s10 in range(8, 61):
            sig = s10 / 10.0
            g = [math.exp(-0.5 * (min(abs(m - mu), 12 - abs(m - mu)) / sig) ** 2) for m, _ in pts]
            sg, sgg = sum(g), sum(x * x for x in g)
            sgy = sum(x * v for x, (_, v) in zip(g, pts))
            den = n * sgg - sg * sg
            if den <= 1e-9:
                continue
            A = (n * sgy - sg * sy) / den
            B = (sy - A * sg) / n
            if A < 0:
                A, B = 0.0, sy / n
            if B < 0:
                B, A = 0.0, (sgy / sgg if sgg else 0.0)
            sse = sum((B + A * x - v) ** 2 for x, (_, v) in zip(g, pts))
            if best is None or sse < best[0]:
                best = (sse, mu, sig, A, B)
    return best[1:]


def curva_gauss(par, mese):
    """Valore della curva a campana per un mese (0-11)."""
    import math
    mu, sig, A, B = par
    d = min(abs(mese - mu), 12 - abs(mese - mu))
    return max(0.0, B + A * math.exp(-0.5 * (d / sig) ** 2))


def stima_consumo_annuo(mesi, minimo=9):
    """Consumo dei 12 mesi piu' recenti. Con almeno 12 mesi di fornitura e' la somma dei letti; con 9-11 mesi i mesi mancanti
    li stimo adattando una curva a campana (gaussiana con il picco in estate e una base minima) ai consumi reali.
    mesi: [['YYYY-MM', kwh]] in ordine. Ritorna {'annuo','reali','stimati','mesi_stimati','metodo','finestra','curva'} o None.
    finestra: i 12 mesi, ciascuno {mese, kwh, reale, curva}; curva: {centro, larghezza}."""
    serie = [(k, float(v)) for k, v in (mesi or [])]
    while serie and not serie[0][1]:  # prima dell'inizio della fornitura i consumi sono zero: non sono dati
        serie.pop(0)
    if len(serie) < minimo:
        return None
    ult = serie[-12:]
    par = _adatta_gauss([(int(k[5:7]) - 1, v) for k, v in ult])
    y, m = int(ult[-1][0][:4]), int(ult[-1][0][5:7])
    reali = dict(ult)
    finestra = []
    for _ in range(12):  # i 12 mesi che finiscono all'ultimo mese letto
        k = '%04d-%02d' % (y, m)
        c = round(curva_gauss(par, m - 1), 1)
        if k in reali:
            finestra.append({'mese': k, 'kwh': reali[k], 'reale': True, 'curva': c})
        else:
            finestra.append({'mese': k, 'kwh': c, 'reale': False, 'curva': c})
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    finestra.reverse()
    stim = [[f['mese'], f['kwh']] for f in finestra if not f['reale']]
    return {'annuo': round(sum(f['kwh'] for f in finestra), 1), 'reali': len(ult), 'stimati': len(stim), 'mesi_stimati': stim,
            'metodo': 'letti' if not stim else 'gaussiana', 'finestra': finestra,
            'curva': {'centro': round(par[0], 1), 'larghezza': round(par[1], 1)}}


def costo_mese(quadro, kwh, mese):
    """Spesa di un mese con il contratto della bolletta: parte a consumo + quota fissa, IVA e accise; il canone TV (9 euro da gennaio a ottobre)."""
    d = (quadro or {}).get('dettaglio')
    if not d:
        return None
    materia = kwh * d['materia_cons'] / d['kwh'] + d['materia_fissa'] / d['mesi']
    sistema = kwh * d['sistema_cons'] / d['kwh'] + d['sistema_fissa'] / d['mesi']
    accise = kwh * d['accise'] / d['kwh']
    tot = materia + sistema + accise + d['aliquota'] * (materia + sistema + accise)
    if d.get('canone_tv') and 1 <= mese <= 10:
        tot += 9.0
    return round(tot, 2)


ETICHETTE_VOCI = (('materia', 'Materia prima'), ('sistema', 'Costi di sistema'), ('imposte', 'Imposte e IVA'), ('altri', 'Altri costi'))
IVA_DOMESTICA = 0.10
QUOTA_MATERIA_STIMA = {'luce': 0.45, 'gas': 0.50}


def voci_annue(quadro, consumo_annuo, attuale_annuo=None, tipo='luce'):
    """Quanto spendi in un anno per ciascuna voce. Con lo scontrino della bolletta separo parte a consumo e parte fissa;
    altrimenti riporto le voci della bolletta in proporzione al totale annuo. Ritorna (voci, stimato)."""
    d = (quadro or {}).get('dettaglio')
    if d:
        C = consumo_annuo
        materia = C * d['materia_cons'] / d['kwh'] + 12 * d['materia_fissa'] / d['mesi']
        sistema = C * d['sistema_cons'] / d['kwh'] + 12 * d['sistema_fissa'] / d['mesi']
        accise = C * d['accise'] / d['kwh']
        imposte = accise + d['aliquota'] * (materia + sistema + accise)
        altri = 90.0 if d.get('canone_tv') else quadro['altri'] * 12 / d['mesi']
        return {'materia': round(materia, 2), 'sistema': round(sistema, 2), 'imposte': round(imposte, 2), 'altri': round(altri, 2),
                'aliquota': d['aliquota']}, False
    if quadro and attuale_annuo:
        k = attuale_annuo / quadro['totale']
        return {c: round(quadro.get(c, 0.0) * k, 2) for c, _ in ETICHETTE_VOCI}, False
    if attuale_annuo:
        m = attuale_annuo * QUOTA_MATERIA_STIMA.get(tipo, 0.45)
        return {'materia': round(m, 2), 'sistema': 0.0, 'imposte': 0.0, 'altri': round(attuale_annuo - m, 2)}, True
    return None, True


def confronta_voci(cur, stimato, consumo_annuo, offerte, tipo, contratto, oggi, soglia, n=4, provincia=None):
    """Confronto voce per voce con le offerte del mercato. Solo la materia prima cambia col fornitore: i costi di sistema
    e gli altri costi sono regolati e restano uguali; le imposte seguono l'IVA sulla differenza. cur: voci_annue."""
    if not cur or not consumo_annuo:
        return None
    iva = cur.get('aliquota', IVA_DOMESTICA)
    cur = {c: cur[c] for c, _ in ETICHETTE_VOCI}
    tot_cur = round(sum(cur.values()), 2)
    out = []
    visti = set()
    for o in offerte:
        try:
            if o.get('fine') and o['fine'] < oggi.isoformat():
                continue
            if offerta_non_valida_qui(o, provincia):
                continue  # venditore locale: non attivabile dalla tua zona
            if (o.get('cmin') and consumo_annuo < o['cmin']) or (o.get('cmax') and consumo_annuo > o['cmax']):
                continue  # l'offerta vale solo per una fascia di consumo che non e' la tua
            materia = consumo_annuo * float(o['prezzo']) + float(o.get('quota_anno') or 0)
        except (KeyError, TypeError, ValueError):
            continue
        nuova = dict(cur)
        nuova['materia'] = round(materia, 2)
        nuova['imposte'] = round(cur['imposte'] + iva * (materia - cur['materia']), 2)
        tot_new = round(sum(nuova.values()), 2)
        out.append((tot_cur - tot_new, o, nuova, tot_new))
    out.sort(key=lambda x: -x[0])
    offerte_ok = []
    for ris, o, nuova, tot_new in out:
        chiave = o.get('venditore') or o.get('nome')
        if chiave in visti:
            continue
        visti.add(chiave)
        righe = [{'voce': et, 'attuale': cur[c], 'nuova': nuova[c], 'diff': round(nuova[c] - cur[c], 2)}
                 for c, et in ETICHETTE_VOCI if cur[c] or nuova[c]]
        esito = {'risparmio_annuo': round(ris, 2)}
        offerte_ok.append({'nome': o.get('nome'), 'venditore': o.get('venditore'), 'url': o.get('url'),
                           'fine': o.get('fine'), 'durata': o.get('durata'), 'prezzo': o.get('prezzo'),
                           'quota_anno': o.get('quota_anno'), 'righe': righe, 'totale_nuovo': tot_new,
                           'risparmio_annuo': esito['risparmio_annuo'],
                           'quando': quando_conviene(esito, contratto, oggi, soglia)})
        if len(offerte_ok) >= n:
            break
    return {'tipo': tipo, 'attuale_annuo': tot_cur, 'consumo_annuo': round(consumo_annuo, 1), 'stimato': stimato,
            'voci_attuali': [{'voce': et, 'importo': cur[c]} for c, et in ETICHETTE_VOCI if cur[c]],
            'offerte': offerte_ok, 'valutate': len(out)}


def estrai_bolletta(oggetto, mittente_nome, mittente_addr, testo):
    """Dati di una bolletta dal testo (mail + allegati). Ritorna None se non c'e' ne' importo ne' scadenza."""
    full = '%s\n%s' % (oggetto or '', testo or '')
    t = full
    importo = _scegli_importo(t)
    if importo is not None and not (0 < importo < 20000):
        importo = None
    scad = _scadenza_da_testo(t)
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


SOGLIA_IMPORTO = 35.0      # % sopra la media dei periodi precedenti
SOGLIA_UNITARIO = 15.0     # % sopra la media del costo unitario
SOGLIA_CONSUMO = 50.0      # % di scostamento dal consumo medio
MIN_STORICO = 3            # bollette confrontabili per importo e consumo


def _eur_it(x):
    return ('%.2f' % x).replace('.', ',') + ' euro'


def _num_it(x, dec=1):
    s = ('%.*f' % (dec, x)).rstrip('0').rstrip('.') if dec else '%d' % round(x)
    return s.replace('.', ',')


def _data_rif(r):
    return (r.get('periodo_al') or (r.get('ricevuta') or '')[:10] or r.get('scadenza') or '')[:10]


def _giorni_periodo(r):
    try:
        if r.get('periodo_dal') and r.get('periodo_al'):
            return max(1, (date.fromisoformat(r['periodo_al']) - date.fromisoformat(r['periodo_dal'])).days + 1)
    except ValueError:
        pass
    return None


def _media_normalizzata(campo, bolletta, confr):
    """Media del campo dei periodi precedenti, riportata alla durata della bolletta se i giorni sono noti."""
    gb = _giorni_periodo(bolletta)
    giornalieri = [r[campo] / _giorni_periodo(r) for r in confr if r.get(campo) is not None and _giorni_periodo(r)]
    if gb and len(giornalieri) >= MIN_STORICO and len(giornalieri) == len([r for r in confr if r.get(campo) is not None]):
        return sum(giornalieri) / len(giornalieri) * gb, True
    valori = [r[campo] for r in confr if r.get(campo) is not None]
    if not valori:
        return None, False
    return sum(valori) / len(valori), False


def anomalie_bolletta(bolletta, storico):
    """Anomalie di una bolletta rispetto alle altre dello stesso tipo e fornitore.
    Ritorna una lista di dict {codice, gravita (alta|media|info), titolo, testo, numeri}, le piu' gravi per prime.
    Codici: importo_alto, costo_unitario_alto, consumo_alto, consumo_basso, doppia."""
    tipo = (bolletta.get('tipo') or '').lower()
    forn = (bolletta.get('fornitore') or '').strip().lower()
    altre = [r for r in (storico or []) if r.get('id') != bolletta.get('id') and r.get('stato') != 'ignorata'
             and (r.get('tipo') or '').lower() == tipo and (r.get('fornitore') or '').strip().lower() == forn]
    out = []
    # bolletta doppia: stesso periodo (o stessa scadenza e importo) di un'altra
    for r in altre:
        stesso_periodo = bolletta.get('periodo_dal') and bolletta.get('periodo_al') and \
            r.get('periodo_dal') == bolletta['periodo_dal'] and r.get('periodo_al') == bolletta['periodo_al']
        stessa_scad = (not bolletta.get('periodo_dal') and bolletta.get('scadenza') and bolletta.get('importo')
                       and r.get('scadenza') == bolletta['scadenza'] and r.get('importo') == bolletta['importo'])
        if stesso_periodo or stessa_scad:
            quando = 'dal %s al %s' % (bolletta['periodo_dal'][8:] + '/' + bolletta['periodo_dal'][5:7],
                                       bolletta['periodo_al'][8:] + '/' + bolletta['periodo_al'][5:7]) \
                if stesso_periodo else 'con scadenza %s' % bolletta['scadenza']
            out.append({'codice': 'doppia', 'gravita': 'alta', 'titolo': 'Sembra doppia',
                        'testo': 'Ho trovato un\'altra bolletta %s di %s per lo stesso periodo (%s): potresti averla ricevuta due volte, '
                                 'controlla di non pagarla due volte.' % (tipo, bolletta.get('fornitore') or 'questo fornitore', quando),
                        'numeri': {'altra_id': r.get('id'), 'importo': bolletta.get('importo'), 'importo_altra': r.get('importo')}})
            break
    # confronto solo con i periodi precedenti (o tutti, se la data manca)
    rif = _data_rif(bolletta)
    prec = [r for r in altre if not rif or not _data_rif(r) or _data_rif(r) < rif]
    diversi = [r for r in prec if not (bolletta.get('periodo_dal') and r.get('periodo_dal') == bolletta['periodo_dal']
                                       and r.get('periodo_al') == bolletta.get('periodo_al'))]
    confr = [r for r in diversi if r.get('importo')]
    if bolletta.get('importo') and len(confr) >= MIN_STORICO:
        media, norm = _media_normalizzata('importo', bolletta, confr)
        if media:
            pct = (bolletta['importo'] - media) / media * 100
            if pct > SOGLIA_IMPORTO:
                out.append({'codice': 'importo_alto', 'gravita': 'alta' if pct > 70 else 'media', 'titolo': 'Più alta del solito',
                            'testo': 'Questa bolletta %s e\' di %s: circa il %s%% in piu\' della media delle %d precedenti (%s)%s.' % (
                                tipo, _eur_it(bolletta['importo']), _num_it(pct, 0), len(confr), _eur_it(media),
                                ', rapportata alla stessa durata' if norm else ''),
                            'numeri': {'importo': bolletta['importo'], 'media': round(media, 2), 'scostamento_pct': round(pct, 1),
                                       'bollette': len(confr)}})
    cu = [r for r in diversi if r.get('costo_unitario')]
    if bolletta.get('costo_unitario') and len(cu) >= 2:
        media = sum(r['costo_unitario'] for r in cu) / len(cu)
        pct = (bolletta['costo_unitario'] - media) / media * 100
        if pct > SOGLIA_UNITARIO:
            out.append({'codice': 'costo_unitario_alto', 'gravita': 'alta' if pct > 30 else 'media', 'titolo': 'Costo per unità in salita',
                        'testo': 'Il costo per %s e\' salito a %s euro, circa il %s%% in piu\' della media precedente (%s euro): '
                                 'puo\' essere cambiato il prezzo.' % (
                                     bolletta.get('unita') or 'unita\'', _num_it(bolletta['costo_unitario'], 3),
                                     _num_it(pct, 0), _num_it(media, 3)),
                        'numeri': {'costo_unitario': bolletta['costo_unitario'], 'media': round(media, 4), 'scostamento_pct': round(pct, 1)}})
    cc = [r for r in diversi if r.get('consumo') and r.get('unita') == bolletta.get('unita')]
    if bolletta.get('consumo') and len(cc) >= MIN_STORICO:
        media, norm = _media_normalizzata('consumo', bolletta, cc)
        if media:
            pct = (bolletta['consumo'] - media) / media * 100
            u = bolletta.get('unita') or ''
            if pct > SOGLIA_CONSUMO:
                out.append({'codice': 'consumo_alto', 'gravita': 'media', 'titolo': 'Consumo alto',
                            'testo': 'Hai consumato %s %s, circa il %s%% in piu\' della media (%s %s): controlla se c\'e\' una perdita o '
                                     'un\'apparecchio acceso, oppure se la lettura e\' una stima.' % (
                                         _num_it(bolletta['consumo']), u, _num_it(pct, 0), _num_it(media), u),
                            'numeri': {'consumo': bolletta['consumo'], 'media': round(media, 1), 'scostamento_pct': round(pct, 1)}})
            elif pct < -SOGLIA_CONSUMO:
                out.append({'codice': 'consumo_basso', 'gravita': 'info', 'titolo': 'Consumo molto basso',
                            'testo': 'Hai consumato %s %s, circa il %s%% in meno della media (%s %s): se non eri via, controlla la lettura.' % (
                                _num_it(bolletta['consumo']), u, _num_it(-pct, 0), _num_it(media), u),
                            'numeri': {'consumo': bolletta['consumo'], 'media': round(media, 1), 'scostamento_pct': round(pct, 1)}})
    ordine = {'alta': 0, 'media': 1, 'info': 2}
    out.sort(key=lambda a: ordine[a['gravita']])
    return out


def quando_conviene(esito, contratto, oggi, soglia=30.0, durata_offerta=None):
    """Dice se conviene cambiare ora o aspettare, tenendo conto del tuo contratto attuale.
    esito: risultato di confronta_offerta. contratto: {fine: 'YYYY-MM-DD'|None, penale: euro, preavviso: giorni, bloccato: bool}.
    Ritorna {consiglio: resta|cambia_ora|aspetta, frase, data_azione, ...} oppure None se manca l'esito."""
    if not esito:
        return None
    r = float(esito['risparmio_annuo'])
    c = contratto or {}
    penale = max(0.0, float(c.get('penale') or 0))
    preavviso = int(c.get('preavviso') or 30)
    fine = None
    try:
        fine = date.fromisoformat(str(c.get('fine'))[:10]) if c.get('fine') else None
    except ValueError:
        fine = None
    eur = lambda v: '%d euro' % round(v)
    if r <= 0:
        return {'consiglio': 'resta', 'data_azione': None,
                'frase': 'Con questa offerta spenderesti circa %s in più all\'anno: restare dove sei conviene.' % eur(-r)}
    if r < soglia:
        return {'consiglio': 'resta', 'data_azione': None,
                'frase': 'Risparmieresti circa %s all\'anno, sotto la tua soglia di %s: non vale la fatica di cambiare.' % (eur(r), eur(soglia))}
    vincolo = bool(c.get('bloccato')) and fine is not None and fine > oggi
    if not vincolo and penale <= 0:
        extra = '' if fine is not None or c.get('bloccato') is not None else ' Non so quando scade il tuo contratto: se hai un prezzo bloccato controlla le penali.'
        return {'consiglio': 'cambia_ora', 'data_azione': oggi.isoformat(),
                'frase': 'Conviene cambiare: risparmieresti circa %s all\'anno e non hai vincoli che costano.%s' % (eur(r), extra)}
    mesi = max(0.0, ((fine - oggi).days / 30.4) if fine else 0.0)
    guadagno_ora = r * mesi / 12.0 - penale
    if fine is None:
        # penale ma nessuna scadenza: conviene se il risparmio di un anno la supera
        if r > penale:
            return {'consiglio': 'cambia_ora', 'data_azione': oggi.isoformat(),
                    'frase': 'Risparmieresti circa %s all\'anno e la penale è di %s: già dal primo anno conviene.' % (eur(r), eur(penale))}
        return {'consiglio': 'aspetta', 'data_azione': None,
                'frase': 'La penale (%s) è più alta del risparmio di un anno (%s): aspetta la scadenza del contratto.' % (eur(penale), eur(r))}
    if guadagno_ora > 0:
        return {'consiglio': 'cambia_ora', 'data_azione': oggi.isoformat(), 'netto_ora': round(guadagno_ora, 2),
                'frase': 'Conviene cambiare ora anche pagando la penale di %s: fino alla scadenza (%d mesi) risparmieresti circa %s, e poi %s all\'anno.' % (
                    eur(penale), round(mesi), eur(r * mesi / 12.0), eur(r))}
    azione = fine - timedelta(days=preavviso)
    if azione < oggi:
        azione = oggi
    persi = r * mesi / 12.0
    return {'consiglio': 'aspetta', 'data_azione': azione.isoformat(), 'persi_aspettando': round(persi, 2),
            'frase': 'Aspetta: il tuo contratto scade il %s e cambiare prima ti costerebbe %s di penale contro circa %s risparmiati. '
                     'Muoviti entro il %s (preavviso di %d giorni), così passi alla nuova offerta alla scadenza.' % (
                         fine.strftime('%d/%m/%Y'), eur(penale), eur(persi), azione.strftime('%d/%m/%Y'), preavviso)}


def avvisi_risparmio(offerte, soglia):
    """Offerte salvate (con campo 'esito' di confronta_offerta) che fanno risparmiare oltre la soglia, in euro l'anno."""
    return [o for o in offerte if o.get('esito') and o['esito']['risparmio_annuo'] > max(0.0, soglia)]


def testo_reclamo_base(bolletta, anomalie, nome, firma):
    """Bozza semplice senza IA, con i numeri delle anomalie. Non viene mai inviata."""
    righe = ['Buongiorno,', '',
             'ho ricevuto la bolletta %s di %s%s e vorrei qualche chiarimento:' % (
                 bolletta.get('tipo') or '', bolletta.get('fornitore') or 'vostra',
                 (' del periodo dal %s al %s' % (bolletta['periodo_dal'], bolletta['periodo_al'])) if bolletta.get('periodo_dal') and bolletta.get('periodo_al') else '')]
    righe += ['- ' + a['testo'] for a in anomalie]
    righe += ['', 'Vi chiedo di verificare i dati e di inviarmi una spiegazione dettagliata (letture, prezzi applicati e periodo di fatturazione). '
              'Nel frattempo vi prego di sospendere eventuali addebiti contestati.', '', 'Grazie e cordiali saluti', firma or nome]
    return '\n'.join(righe)


def nome_file_archivio(tipo, fornitore, ricevuta, nome):
    """Percorso relativo stabile: argomento/AAAA-MM_fornitore_nome.ext (una cartella per argomento, anno e mese nel nome),
    senza caratteri pericolosi."""
    def pulito(s, n):
        return re.sub(r'[^\w.\-]+', '_', s or '', flags=re.U).strip('._')[:n] or 'file'
    d = (ricevuta or '')[:7]
    mese = d if re.match(r'^\d{4}-\d{2}$', d) else 'senza_data'
    return '%s/%s_%s_%s' % (pulito(tipo, 20), mese, pulito(fornitore, 24), pulito(nome, 60))


def nome_libero(nome, presenti):
    """Nome che non sovrascrive niente: se esiste gia' aggiunge _2, _3... prima dell'estensione."""
    presenti = set(presenti)
    if nome not in presenti:
        return nome
    radice, ext = os.path.splitext(nome)
    n = 2
    while '%s_%d%s' % (radice, n, ext) in presenti:
        n += 1
    return '%s_%d%s' % (radice, n, ext)


# ------------------------------------------------------------------ tipo di risposta

TIPI_RISPOSTA = ('conferma', 'rifiuto', 'richiesta_informazioni', 'ringraziamento', 'sollecito', 'risposta_informativa')

_PAROLE_TIPO = (
    ('rifiuto', ('rifiut', 'declin', 'non accett', 'non posso partecipare', 'non sono disponibile', 'dire di no',
                 'digli di no', 'dille di no', 'no grazie', 'not interested', 'turn down', 'decline')),
    ('sollecito', ('sollecit', 'promemoria', 'reminder', 'follow up', 'follow-up', 'ancora in attesa',
                   'nessuna risposta', 'non ho ricevuto risposta', 'restiamo in attesa', 'ultimo avviso', 'ricordami di')),
    ('ringraziamento', ('ringrazi', 'grazie per', 'thank you', 'thanks for', 'ti ringrazio', 'vi ringrazio')),
    ('conferma', ('conferma', 'confermi', 'confermare', 'confermo', 'please confirm', 'confirm your', 'prenotazione',
                  'appuntamento', 'appointment', 'rsvp', 'sei disponibile', 'siete disponibili', 'are you available')),
    ('richiesta_informazioni', ('preventivo', 'quotation', 'informazioni su', 'chiedere informazioni', 'chiedi informazioni',
                                'disponibilita', 'availability', 'quanto costa', 'listino', 'chiedigli', 'chiedile',
                                'chiedere se', 'ask for')),
    ('risposta_informativa', ('vorrei sapere', 'mi puoi dire', 'puoi dirmi', 'potresti dirmi', 'potete dirmi',
                              'potreste indicare', 'let me know', 'fammi sapere', 'fateci sapere', 'sapere se',
                              'could you tell', 'can you tell', 'could you let', 'come funziona', 'a che ora', 'dove si')),
)

SCHEMI_RISPOSTA = {
    'conferma': 'Schema: conferma chiara in apertura, poi i dettagli utili (data, ora, luogo, importi) e il prossimo passo.',
    'rifiuto': 'Schema: tono cortese, ringrazia, rifiuto chiaro, motivo breve senza giustificarti troppo, eventuale alternativa.',
    'richiesta_informazioni': 'Schema: spiega in una riga perche\' scrivi, elenca le domande precise (a punti se sono piu\' di due), '
                              'indica entro quando ti serve la risposta.',
    'ringraziamento': 'Schema: ringraziamento sincero e breve, cosa e\' stato utile, eventuale disponibilita\' a risentirvi.',
    'sollecito': 'Schema: richiamo gentile alla richiesta precedente, cosa manca, nuova scadenza, nessun tono accusatorio.',
    'risposta_informativa': 'Schema: rispondi subito alla domanda, aggiungi solo i dettagli necessari, offri di chiarire altro.',
}


def _norm_tipo(t):
    t = (t or '').lower()
    for a, b in (('à', 'a'), ('è', 'e'), ('é', 'e'), ('ì', 'i'), ('ò', 'o'), ('ù', 'u')):
        t = t.replace(a, b)
    return re.sub(r'\s+', ' ', t)


def tipo_risposta(oggetto, corpo):
    """Tipo di risposta da scrivere, ricavato a regole (nessuna chiamata IA). None se incerto."""
    testo = _norm_tipo('%s\n%s' % (oggetto or '', (corpo or '')[:1500]))
    if not testo.strip():
        return None
    punti = {}
    for tipo, parole in _PAROLE_TIPO:
        n = sum(1 for p in parole if p in testo)
        if n:
            punti[tipo] = n
    if not punti:
        return None
    ordine = [t for t, _p in _PAROLE_TIPO]
    migliore = max(punti.values())
    primi = [t for t in ordine if punti.get(t) == migliore]
    # a parita' tra tipi diversi sono incerto: meglio lasciar scegliere all'IA
    return primi[0] if len(primi) == 1 else None


def schema_tipo(tipo):
    return SCHEMI_RISPOSTA.get(tipo, '')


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
