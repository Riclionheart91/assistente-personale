"""Funzioni pure e database dell'assistente (orari, date, importi, classificazione, DB).

Estratto da assistant_core.py: nessun import dell'assistente, solo libreria standard.
"""
import json
import re
import sqlite3
import contextlib
import threading
from datetime import date, datetime, time, timedelta
import casa as _casa
import extra as _extra

# ---------------------------------------------------------------- orari

QUIET_START = time(22, 0)
QUIET_END = time(7, 30)


def in_quiet_hours(now):
    """Silenzio dalle 22:00 alle 07:30, senza eccezioni."""
    t = now.time()
    return t >= QUIET_START or t < QUIET_END


def brief_time(d):
    """Orario del briefing: lun-gio 07:30, ven 08:30, sab-dom 09:00."""
    wd = d.weekday()
    if wd <= 3:
        return time(7, 30)
    if wd == 4:
        return time(8, 30)
    return time(9, 0)


def brief_due(now, last_brief_date=None):
    if in_quiet_hours(now):
        return False
    if last_brief_date is not None and last_brief_date == now.date():
        return False
    return now.time() >= brief_time(now.date())


def can_notify(now):
    return not in_quiet_hours(now)


# ---------------------------------------------------------------- promemoria

ESCALATION_DAYS = (1, 3, 7, 14)
_HORIZON_DAYS = 730


def reminder_dates(opened, due=None):
    """Date dei promemoria: 1,3,7,14 giorni poi ogni 14; con scadenza
    anche -7,-3,-1,0,+3,+6,+9."""
    out = set()
    for n in ESCALATION_DAYS:
        out.add(opened + timedelta(days=n))
    n = ESCALATION_DAYS[-1] + 14
    while n <= _HORIZON_DAYS:
        out.add(opened + timedelta(days=n))
        n += 14
    if due is not None:
        for n in (-7, -3, -1, 0, 3, 6, 9):
            d = due + timedelta(days=n)
            if d >= opened:
                out.add(d)
    return sorted(out)


def reminder_due(opened, due, last_reminder, today):
    """Vero se c'è un promemoria maturato (<= oggi) non ancora dato."""
    maturi = [d for d in reminder_dates(opened, due) if d <= today]
    if not maturi:
        return False
    latest = maturi[-1]
    return last_reminder is None or last_reminder < latest


# ---------------------------------------------------------------- testo

MESI = {
    'gennaio': 1, 'febbraio': 2, 'marzo': 3, 'aprile': 4, 'maggio': 5,
    'giugno': 6, 'luglio': 7, 'agosto': 8, 'settembre': 9, 'ottobre': 10,
    'novembre': 11, 'dicembre': 12,
}
_RE_NUM_DATE = re.compile(r'(?<![\d.,/-])(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})(?![\d])')
_RE_TXT_DATE = re.compile(
    r'(?<!\d)(\d{1,2})\s+(' + '|'.join(MESI) + r')(?:\s+(\d{4}))?(?!\d)', re.I)


def extract_dates(text, ref):
    out = []
    for m in _RE_NUM_DATE.finditer(text or ''):
        g, mo, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a < 100:
            a += 2000
        try:
            out.append(date(a, mo, g))
        except ValueError:
            pass
    for m in _RE_TXT_DATE.finditer(text or ''):
        g, mo = int(m.group(1)), MESI[m.group(2).lower()]
        try:
            if m.group(3):
                d = date(int(m.group(3)), mo, g)
            else:
                d = date(ref.year, mo, g)
                if d < ref - timedelta(days=30):
                    d = date(ref.year + 1, mo, g)
            out.append(d)
        except ValueError:
            pass
    seen, res = set(), []
    for d in out:
        if d not in seen:
            seen.add(d)
            res.append(d)
    return res


_NUM = r'(\d+(?:[.,]\d{3})*(?:[.,]\d{1,2})?)'
_CUR = r'(?:€|eur(?:o)?\b)'
# 'euro 10' deve stare sulla stessa riga e non essere una data ('euro' a fine riga + '10 Dicembre' sotto non e' un importo)
_RE_AMT_BEFORE = re.compile(_CUR + r'[ \t]*' + _NUM + r'(?!\d)(?!\s*(?:%s)\b)' % _extra._MESI_RX, re.I)
_RE_AMT_AFTER = re.compile(r'(?<![\d.,])' + _NUM + r'\s*' + _CUR, re.I)


def _to_float(s):
    return _extra.parse_numero(s)


IMPORTO_MAX = 100_000   # oltre questo non e' un importo da pagare: e' un numero di conto, un codice, una data attaccata


def importi_plausibili(amts):
    return [a for a in amts if 0 < a < IMPORTO_MAX]


def extract_amounts(text):
    out = []
    for rx in (_RE_AMT_BEFORE, _RE_AMT_AFTER):
        for m in rx.finditer(text or ''):
            try:
                v = _to_float(m.group(1))
            except ValueError:
                continue
            # numeri lunghi senza separatori (contratti, codici) o fuori scala non sono importi
            if re.fullmatch(r'\d{6,}', m.group(1)) or v >= 1000000:
                continue
            if v not in out:
                out.append(v)
    return out


_IT = set('il lo la le gli di del della dei che per con non una un sono è ho hai ciao grazie buongiorno '
          'salve cordiali saluti vorrei puoi potresti ti mi ci vi siamo anche come quando dove'.split())
_EN = set('the and of to is are you your for with this that have has hello hi thanks thank regards '
          'please would could can we our will from not be'.split())


def detect_lang(text):
    words = re.findall(r"[a-zàèéìòù']+", (text or '').lower())
    it = sum(1 for w in words if w in _IT)
    en = sum(1 for w in words if w in _EN)
    return 'en' if en > it else 'it'


_RE_IBAN = re.compile(r'\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,3})?\b')
_RE_LONGNUM = re.compile(r'\d{8,}')
MAX_CHARS = 3000


def clean_title(t):
    """Toglie codici tra parentesi quadre e spazi doppi dai titoli (es. '[102739_10273...]')."""
    t = re.sub(r'\s*\[[^\]]{6,}\]', '', t or '')
    t = re.sub(r'\s+', ' ', t).strip()
    return t


_MASCHERE = (
    ('MAIL', re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')),
    ('CF', re.compile(r'\b[A-Za-z]{6}\d{2}[A-Za-z]\d{2}[A-Za-z]\d{3}[A-Za-z]\b')),
    ('IBAN', re.compile(r'\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b')),
    ('TEL', re.compile(r'(?<![\d.,])(?:\+?39[ .]?)?3\d{2}[ .]?\d{3}[ .]?\d{3,4}(?!\d)')),
    ('NUM', re.compile(r'\b\d{8,}\b')),
)


def mask_reversibile(text, mp):
    """Sostituisce i dati sensibili con segnaposto [IBAN1], [CF2]... e ricorda la corrispondenza in mp
    (solo in memoria). Gli importi restano: all'IA servono per ragionare."""
    t = text or ''
    for nome, rx in _MASCHERE:
        def sost(m, nome=nome):
            orig = m.group(0)
            for k, v in mp.items():
                if v == orig:
                    return k
            k = '[%s%d]' % (nome, len(mp) + 1)
            mp[k] = orig
            return k
        t = rx.sub(sost, t)
    return t


def smaschera(text, mp):
    t = text or ''
    for k, v in mp.items():
        t = t.replace(k, v)
    return t


def sanitize(text):
    t = _RE_IBAN.sub('[IBAN]', text or '')
    t = _RE_LONGNUM.sub('[NUM]', t)
    return t[:MAX_CHARS]


_RE_SEGNAPOSTO = re.compile(r'\[([^\]\[\n]{1,40})\]')


def segnaposto(testo):
    """Parti che la bozza lascia da completare, es. [data], [importo], [NUM]: una mail con queste dentro non deve partire.
    Ignoro i rimandi numerici tipo [1]. Ritorna la lista senza doppioni, nell'ordine in cui compaiono."""
    visti = []
    for m in _RE_SEGNAPOSTO.finditer(testo or ''):
        dentro = m.group(1).strip()
        if not dentro or dentro.isdigit() or m.group(0) in visti:
            continue
        visti.append(m.group(0))
    return visti


_RE_PREFIX = re.compile(r'^\s*(?:re|r|fwd|fw|i|inoltra|inol|rif)\s*:\s*', re.I)


def normalize_subject(s):
    s = s or ''
    while True:
        n = _RE_PREFIX.sub('', s)
        if n == s:
            break
        s = n
    return re.sub(r'\s+', ' ', s).strip().lower()


def cross_key(mail):
    return normalize_subject(mail.get('subject', '')) + '|' + (mail.get('date') or '')[:10]


_RE_NOREPLY = re.compile(r'(no[-_.]?reply|do[-_.]?not[-_.]?reply|newsletter|mailer-daemon|notifications?@|bounce)', re.I)
_STRONG = [re.compile(p, re.I) for p in (
    r'\bscadenz\w*', r'\bscad(?:e|ono|uto|uta)\b', r'\bassemble\w*', r'\bconvocazion\w*',
    r'\bfattur\w*', r'\bbollett\w*', r'\bpagament\w*', r'\bsollecit\w*', r'\brinnov\w*',
    r'\bappuntament\w*', r'\bconferm\w*', r'\binvoice\b', r'\bdeadline\b',
    r'\bpayment due\b', r'\bdue date\b', r'\brenewal\b', r'\bappointment\b')]
_ASK = re.compile(r'(fammi sapere|facci sapere|fammi avere|mi puoi|puoi |potresti|ti chiedo|'
                  r'confermami|conferma\b|let me know|can you|could you|please confirm|please reply)', re.I)


_RE_SPAM = re.compile(
    r'(hai vinto|vincita|lotteria|bitcoin|criptovalut|conto (sospeso|bloccato|limitato)|verifica (il tuo |i tuoi )?(account|dati)|'
    r'clicca (qui|subito|ora)|eredit[aà]|prestito (immediato|facile)|viagra|casin[oò]|you have won|verify your account|'
    r'account (suspended|locked)|urgent action|aggiorna (i tuoi )?dati (della )?carta)', re.I)
_RE_PROMO = re.compile(
    r'(sconto|saldi|offert[ae]|promo\w*|-\s?\d{1,2}\s?%|coupon|black friday|cyber monday|solo oggi|ultimi giorni|'
    r'spedizione gratuit\w*|gratis|novit[aà]|nuova collezione|iscriviti|newsletter|\bsale\b|discount|\bdeals?\b|'
    r'risparmia|premio|concorso)', re.I)


# Aumenti e cambi di prezzo di abbonamenti e servizi: pesano sul budget e spesso vanno ribaltati su altri.
_RE_VARIAZIONE_COSTO = re.compile(
    r'(\b(aument\w*|rincar\w*|adeguament\w*|variazion\w*|modific\w*|cambi\w*|aggiornament\w*)\s+(\w+\s+){0,2}(prezz|tariff|canon|cost[oi]\b)\w*'
    r'|\b(prezz|tariff|canon|cost[oi]\b)\w*\s+(\w+\s+){0,3}(aument|salir|cambi|variar|rincar|modific)\w*'
    r'|\b(aument\w*|rincar\w*|adeguament\w*)\s+(\w+\s+){0,2}abbonament\w*'
    r'|\bnuov[oie]\s+(prezz|tariff|canon)\w*'
    r'|\bprice\s+(increase|change|update|adjustment)'
    r'|\bprices?\s+(will\s+)?(increase|change|are\s+changing|going\s+up)'
    r'|\b(increase|change)\s+(in|to)\s+(our\s+|your\s+)?(prices?|pricing)\b|\bnew\s+(prices|pricing)\b)', re.I)
AZIONE_VARIAZIONE_COSTO = "Controllare il nuovo prezzo e avvisare chi condivide il costo"


def variazione_costo(oggetto, corpo=''):
    """True se la mail annuncia un aumento o un cambio di prezzo (oggetto o inizio del testo)."""
    if is_spam(oggetto):
        return False
    return bool(_RE_VARIAZIONE_COSTO.search('%s\n%s' % (oggetto or '', (corpo or '')[:3000])))


def is_spam(oggetto, mittente=''):
    return bool(_RE_SPAM.search(oggetto or ''))


_RE_BUONO = re.compile(
    r"\b(?:il tuo|tuo|ecco il tuo|ecco i tuoi|hai ricevuto un|hai ricevuto il)\s+(?:buono|voucher|coupon|codice\s+(?:sconto|promo\w*))"
    r"|\bbuono\s+(?:sconto|regalo|acquisto|spesa|da\s+\d)|\bvoucher\b|\bgift\s*card\b|\bcarta\s+regalo\b"
    r"|\bcodice\s+(?:sconto|promo\w*|coupon)\b|\bcoupon\b|\binvito\s+(?:per|a|all)\b", re.I)
_RE_BUONO_SCAD = re.compile(
    r"(?:valid\w*|scad\w*|utilizzabil\w*|entro(?:\s+il)?|fino\s+al|until|expires?)[^\n\d]{0,40}"
    r"(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}\s+[a-zA-Z]{3,9}\.?\s+\d{4})", re.I)


def segnali_buono(oggetto, corpo=''):
    """True se la mail porta un buono/voucher/coupon/codice sconto/invito da conservare."""
    return bool(_RE_BUONO.search('%s\n%s' % (oggetto or '', (corpo or '')[:3000])))


def scadenza_buono(oggetto, corpo=''):
    """Data di scadenza del buono (date) se il testo la dice, altrimenti None."""
    from extra import parse_data_it
    for m in _RE_BUONO_SCAD.finditer('%s\n%s' % (oggetto or '', (corpo or '')[:4000])):
        d = parse_data_it(m.group(1).replace('  ', ' '))
        if d:
            return d
    return None


def semaforo(msg, pratica, today):
    """(codice, emoji, etichetta, ordine) per una mail: cosa guardare, cosa scartare."""
    cat = msg.get('categoria')
    if cat == 'rimbalzo':
        return ('rimbalzo', '', 'Non consegnata', 0)
    if pratica:
        st = pratica.get('stato')
        if st == 'chiusa':
            return ('fatto', '\u2705', 'Chiusa', 6)
        if st == 'in_attesa':
            return ('attesa', '\u23f3', 'In attesa di risposta', 3)
        d = _pdate(pratica.get('scadenza'))
        if pratica.get('priorita') == 'alta' or pratica.get('richiede_risposta') or (d and (d - today).days <= 7):
            return ('rosso', '\U0001f534', 'Da vedere subito', 1)
        return ('arancio', '\U0001f7e0', 'Da gestire', 2)
    if cat == 'da_salvare':
        return ('salvare', '\U0001f39f\ufe0f', 'Da salvare', 5)
    if is_spam(msg.get('oggetto')):
        return ('spam', '\U0001f6ab', 'Sembra spam', 9)
    if cat == 'newsletter':
        if _RE_PROMO.search(msg.get('oggetto') or ''):
            return ('pub', '\U0001f4e2', 'Pubblicit\u00e0', 8)
        return ('auto', '\u2699\ufe0f', 'Notifica automatica', 7)
    if cat == 'info':
        if _RE_PROMO.search(msg.get('oggetto') or ''):
            return ('pub', '\U0001f4e2', 'Pubblicit\u00e0', 8)
        return ('leggere', '\U0001f7e1', 'Da leggere', 4)
    return ('altro', '\u26aa', 'Altro', 7)


def _is_noreply(addr):
    return bool(_RE_NOREPLY.search(addr or ''))


_MKT_LOCALPART = frozenset(('ciao', 'hello', 'hi', 'news', 'newsletter', 'marketing', 'promo', 'promozioni', 'offerte',
                            'rewards', 'club', 'community', 'comunicazioni', 'novita'))
_MKT_SOTTODOMINIO = frozenset(('my', 'email', 'e', 'em', 'news', 'newsletter', 'mkt', 'mailing', 'marketing', 'promo', 'send'))
_RE_MKT_PAROLE = re.compile(r'(rewards?|punti|offert\w+ esclusiv\w+|approfitt\w+|vantaggi|fedelt[aà]|livello (?:gold|silver|blue|diamond)|'
                            r'iscriviti|disiscriv\w+|novit[aà]|sconti?\b|promozion\w+|programma (?:fedelt|vantaggi))', re.I)
_RE_IMMAGINE_URL = re.compile(r'https?://\S+\.(?:png|jpe?g|gif)\b|https?://image[s]?\.\S+', re.I)


def e_marketing(addr, blob):
    """True se la mail sembra comunicazione commerciale (programma punti, promozioni) anche senza l'intestazione di
    disiscrizione: servono almeno due segnali fra mittente generico, sottodominio promozionale, immagini e parole da promo."""
    a = (addr or '').lower()
    loc, _, dom = a.partition('@')
    segnali = 0
    if loc in _MKT_LOCALPART:
        segnali += 1
    if dom.split('.')[0] in _MKT_SOTTODOMINIO and dom.count('.') >= 2:
        segnali += 1
    if len(_RE_IMMAGINE_URL.findall(blob or '')) >= 2:
        segnali += 1
    if len({m.group(1).lower() for m in _RE_MKT_PAROLE.finditer(blob or '')}) >= 2:
        segnali += 1
    return segnali >= 2


def _body_noquote(body):
    return '\n'.join(l for l in (body or '').splitlines() if not l.lstrip().startswith('>'))


def classify(mail, today):
    subj = mail.get('subject', '') or ''
    body = _body_noquote(mail.get('body', ''))
    blob = subj + '\n' + body
    kw = sum(1 for rx in _STRONG if rx.search(blob))
    noreply = _is_noreply(mail.get('from_addr', ''))
    unsub = bool(mail.get('list_unsubscribe'))
    marketing = e_marketing(mail.get('from_addr', ''), blob)
    newsletter = noreply or unsub or is_spam(subj) or marketing
    costo = variazione_costo(subj, body)
    bolletta0 = _extra.e_bolletta(subj, mail.get('from_addr', ''), blob) and _extra.estrai_bolletta(
        subj, mail.get('from_name', '') or '', mail.get('from_addr', ''), blob) is not None
    if newsletter and (kw < 2 or is_spam(subj)) and not costo and not (bolletta0 and not is_spam(subj)):
        return {'categoria': 'newsletter', 'richiede_risposta': False,
                'scadenza': None, 'importo': None, 'score': 0}
    senza_link = re.sub(r'(?:https?://|www\.)\S+', ' ', blob)  # un '?' dentro un link non e' una domanda
    richiede = (not noreply and not unsub and not marketing) and ('?' in senza_link or bool(_ASK.search(blob)))
    nome = mail.get('from_name', '') or ''
    bolletta = _extra.e_bolletta(subj, mail.get('from_addr', ''), blob)
    dati_bol = _extra.estrai_bolletta(subj, nome, mail.get('from_addr', ''), blob) if bolletta else None
    if kw >= 2 or richiede or costo or bolletta:
        categoria = 'pratica'
    else:
        categoria = 'info'
    future = sorted(d for d in extract_dates(blob, today) if d >= today)
    scadenza = future[0] if (future and categoria == 'pratica') else None
    amts = importi_plausibili(extract_amounts(blob))
    importo = max(amts) if (amts and categoria == 'pratica') else None
    if dati_bol and categoria == 'pratica':
        # per le bollette vale quanto estratto dall'etichetta (totale da pagare, scadenza), non il primo numero o la prima data
        importo = dati_bol['importo'] if dati_bol['importo'] is not None else importo
        d = _pdate(dati_bol['scadenza']) if dati_bol['scadenza'] else None
        scadenza = d if (d and d >= today) else None
    score = kw * 2 + (3 if richiede else 0) + (1 if importo else 0)
    if scadenza is not None:
        score += 3 if (scadenza - today).days <= 7 else 1
    out = {'categoria': categoria, 'richiede_risposta': richiede,
           'scadenza': scadenza, 'importo': importo, 'score': score}
    if costo:  # una modifica di costo non e' mai una notifica da archiviare: alta priorita'
        out.update(priorita='alta', azione=AZIONE_VARIAZIONE_COSTO, score=score + 5)
    return out


# ---------------------------------------------------------------- chat (comprensione a regole)
_GIORNI_SETT = {'lunedi': 0, 'martedi': 1, 'mercoledi': 2, 'giovedi': 3, 'venerdi': 4, 'sabato': 5, 'domenica': 6}
_MESI_IT = {'gen': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'mag': 5, 'giu': 6, 'lug': 7, 'ago': 8,
            'set': 9, 'ott': 10, 'nov': 11, 'dic': 12}


def _senza_accenti(t):
    return (t or '').lower().translate(str.maketrans('àèéìòù', 'aeeiou'))


def parse_when(text, now):
    """(data, ora, resto) dal testo italiano: oggi, domani, dopodomani, giorno della settimana,
    '25 novembre', '25/11', 'alle 18', 'alle 18:30'. Il resto e' il testo senza queste parole."""
    t = ' ' + _senza_accenti(text) + ' '
    oggi = now.date()
    d = None
    ora = None
    togli = []
    for k, n in (('dopodomani', 2), ('domani', 1), ('oggi', 0), ('stasera', 0), ('stanotte', 0)):
        if re.search(r'\b%s\b' % k, t):
            d = oggi + timedelta(days=n)
            togli.append(k)
            if k == 'stasera':
                ora = time(20, 0)
            break
    if d is None:
        for nome, wd in _GIORNI_SETT.items():
            if re.search(r'\b%s\b' % nome, t):
                delta = (wd - oggi.weekday()) % 7
                if delta == 0 and re.search(r'prossim', t):
                    delta = 7
                d = oggi + timedelta(days=delta)
                togli.append(nome)
                break
    if d is None:
        m = re.search(r'\b(\d{1,2})\s+(gen|feb|mar|apr|mag|giu|lug|ago|set|ott|nov|dic)\w*', t)
        m2 = re.search(r'\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b', t)
        try:
            if m:
                d = date(oggi.year, _MESI_IT[m.group(2)], int(m.group(1)))
            elif m2:
                d = date(oggi.year, int(m2.group(2)), int(m2.group(1)))
            if d and d < oggi:
                d = d.replace(year=d.year + 1)
        except ValueError:
            d = None
    m = re.search(r'\balle\s+(\d{1,2})(?:[:.e ]\s*(\d{2}))?\b', t)
    if m and int(m.group(1)) < 24:
        ora = time(int(m.group(1)), int(m.group(2) or 0))
    resto = ' ' + (text or '') + ' '
    for rx in (r'\b(dopodomani|domani|oggi|stasera|stanotte)\b', r'\b(lunedì|lunedi|martedì|martedi|mercoledì|mercoledi|giovedì|giovedi|venerdì|venerdi|sabato|domenica)\b',
               r'\balle\s+\d{1,2}(?:[:.e ]\s*\d{2})?\b', r'\b\d{1,2}\s+(?:gen|feb|mar|apr|mag|giu|lug|ago|set|ott|nov|dic)\w*', r'\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b',
               r'\b(prossimo|prossima)\b'):
        resto = re.sub(rx, ' ', resto, flags=re.I)
    resto = re.sub(r'\s+', ' ', resto).strip(' ,.;:')
    while re.search(r'\s(il|lo|la|di|a|alle|entro|per|e)$', resto, re.I):
        resto = re.sub(r'\s(il|lo|la|di|a|alle|entro|per|e)$', '', resto, flags=re.I).strip(' ,.;:')
    return d, ora, resto


_NON_NOMI = {'questa', 'questo', 'quella', 'quello', 'lei', 'lui', 'mail', 'email', 'pratica', 'posta',
             'oggi', 'domani', 'ieri', 'me', 'te', 'noi', 'tutte', 'tutto'}


def _nome_in_frase(raw):
    """Nome di persona/azienda citato nella frase ('di Valentina', 'da Enel'), se c'e'."""
    for m in re.finditer(r'\b(?:di|da|del|della|dal|con|per|su|a)\s+([A-Za-zÀ-ú][\wÀ-ú.&-]{2,}(?:\s+[A-Z][\wÀ-ú.&-]+)?)', raw or ''):
        w = m.group(1).strip()
        if _senza_accenti(w.split()[0]) not in _NON_NOMI:
            return w
    return ''


FASCE = {'mattina': (0, 12), 'pomeriggio': (12, 18), 'sera': (18, 24)}


def fascia_del_giorno(t):
    """'mattina' | 'pomeriggio' | 'sera' | None da una frase (stamattina, nel pomeriggio, stasera...)."""
    t = (t or '').lower()
    if re.search(r'\b(stamattina|mattina|mattinata|di mattina)\b', t):
        return 'mattina'
    if re.search(r'\b(pomeriggio|dopo pranzo|stapomeriggio)\b', t):
        return 'pomeriggio'
    if re.search(r'\b(stasera|sera|serata|di sera)\b', t):
        return 'sera'
    return None


def chat_intent(text, now):
    """Capisce a regole le richieste piu' comuni. Ritorna {'tipo': ..., ...} oppure {'tipo': 'altro'}."""
    raw = (text or '').strip()
    t = _senza_accenti(raw)
    if re.match(r'^(si|sì|ok|confermo|conferma|va bene|procedi|invia|inviala|manda|mandala|spediscila)\W*$', t):
        return {'tipo': 'conferma', 'invio': bool(re.match(r'^(invia|inviala|manda|mandala|spediscila)', t))}
    if re.match(r'^(no|annulla|lascia stare|niente)\W*$', t):
        return {'tipo': 'annulla'}
    ic = _casa.riconosci(raw)  # luci, tapparelle, clima...: comandi e domande sulla casa
    if ic:
        return ic
    if re.search(r'\b(cosa|che cosa|quali? (cose|articoli|prodotti)|che)\b.{0,12}\bmanc\w*|\blista della spesa\b|\bda comprare\b|\bcosa devo comprare\b|\bmanca (qualcosa|in casa)\b', t) \
            and not re.search(r'\bricord', t):
        return {'tipo': 'inv_manca'}
    m = re.match(r"^(?:dove (?:ho|abbiamo|sta|stanno|sono|trovo|e|metto|tengo)|ho ancora)\s+(?:(?:il|lo|la|l|i|gli|le|un|uno|una|dei|delle|della|del)\s+)?(.+?)\W*$", t)
    if m and not re.search(r'\b(riunion|appuntament|mail|email|event|pratic|bolletta|fattur|soldi|rata)\w*', t):
        return {'tipo': 'inv_cerca', 'q': m.group(1).strip()[:60]}
    m = re.match(r"^quant[ie]\s+(.{2,40}?)\s+(?:ho|abbiamo)\b(?:\s+in casa)?\W*$", t)
    if m and not re.search(r'\b(soldi|euro|mail|email|event|pratic|bollett|task|document)\w*', t):
        return {'tipo': 'inv_cerca', 'q': m.group(1).strip()}
    nome = _nome_in_frase(raw)
    m = re.search(r"\bscriv\w*\s+(?:una\s+(?:mail|email)\s+)?(?:all|alla|allo|al|ad|a)\b\W*\s*([^,.;]+?)"
                  r"(?:\s+(?:per|che|di|e|chiedendo|chiedendogli|chiedendole)\s+(.+))?\W*$", raw, re.I)
    if m and not re.search(r'\bricord', t) and len(m.group(1).split()) <= 4:
        return {'tipo': 'scrivi', 'dest': m.group(1).strip(), 'argomento': (m.group(2) or '').strip()}
    if re.search(r'\b(riassum\w*|sintesi|allegat\w*|di cosa parla|cosa dice|cosa c.?e scritto|cosa mi ha scritto|novita)\b', t):
        return {'tipo': 'riassumi', 'q': nome}
    if re.search(r'\b(chiudi|archivia|segna\w* (come )?(fatt\w+|chius\w+)|ho (gia )?(fatto|risposto))\b', t):
        return {'tipo': 'chiudi', 'q': nome}
    if re.search(r'\b(bozza|prepara\w* (la |una )?risposta|rispondi\w*|scrivi\w* (a|la risposta))\b', t) and \
            not re.search(r'\bricord', t):
        return {'tipo': 'bozza', 'q': nome}
    if re.search(r'\b(bollett\w*|fattur\w*|utenze)\b', t) and not re.search(r'\bricord', t):
        return {'tipo': 'bollette'}
    if re.search(r'\b(quanto (devo|ho da|c.?e da) pagare|da pagare|importi|quanto devo)\b', t):
        return {'tipo': 'importi'}
    if re.search(r'categorizz|categorie|senza categoria|da classificare|da codificare|codific', t):
        return {'tipo': 'categorizza'}
    if re.search(r'\b(splitwise|tricount|chi mi deve|mi devono|devo dei soldi|quanto devo a|debiti|crediti)\b', t):
        return {'tipo': 'splitwise', 'tricount': 'tricount' in t}
    if re.search(r'\b(rata|condomini\w*|salvadanaio)\b', t) and not re.search(r'\bricord', t):
        return {'tipo': 'condominio'}
    if re.search(r'\b(quanto ho speso|spese|speso|spendo|spendi)\b', t) and not re.search(r'\bricord', t):
        mese = None
        for k, v in _MESI_IT.items():
            if re.search(r'\b%s\w*' % k, t):
                mese = v
        return {'tipo': 'spese', 'scorso': bool(re.search(r'\b(scorso|precedente)\b', t)), 'mese_n': mese}
    m = re.match(r'^e\s+(.+)$', t)
    if m and len(t) < 60:
        d, ora, _ = parse_when(raw, now)
        if d:
            return {'tipo': 'seguito', 'data': d, 'giorni': 7 if re.search(r'settimana', t) else 1}
    m = re.match(r'^(?:per favore |ti prego )?(?:ricordami|ricordami di|ricorda(?:mi)? di|ricorda(?:mi)? che|promemoria)\s*(?:di |che |:)?\s*(.*)$', raw, re.I)
    if m and m.group(1).strip():
        d, ora, resto = parse_when(m.group(1), now)
        return {'tipo': 'promemoria', 'titolo': resto[:1].upper() + resto[1:], 'data': d, 'ora': ora}
    if re.search(r'\b(aggiung\w*|mett\w*|fiss\w*|segn\w*|cre\w*|inserisc\w*)\b.*\b(appuntament|event|calendario|riunion)', t) or \
            re.search(r'\b(appuntamento|riunione|evento)\b.*\b(domani|oggi|lunedi|martedi|mercoledi|giovedi|venerdi|sabato|domenica|\d{1,2}/\d{1,2})', t) and \
            re.search(r'\b(aggiungi|metti|fissa|segna|crea)\b', t):
        d, ora, resto = parse_when(raw, now)
        resto = re.sub(r'(?i)\b(aggiungi|metti|fissa|segna|crea|inserisci|un|uno|il|in|al|nel|calendario|appuntamento|evento|riunione|per|di)\b', ' ', resto)
        resto = re.sub(r'\s+', ' ', resto).strip(' ,.;:')
        resto = re.sub(r'(?i)\s+(del|della|di|il|alle|le|per|a)$', '', resto)
        if re.search(r'\b(riesci|puoi|potresti|vuoi|ok|per favore|mett\w*la|mett\w*lo|aggiung\w*la|aggiung\w*lo|segn\w*la|segn\w*lo)\b', _senza_accenti(resto) + ' ' + t) and not d:
            resto = ''      # «mettila nel calendario»: di cosa si parla lo dice la conversazione, non la frase
        return {'tipo': 'evento', 'titolo': resto[:1].upper() + resto[1:], 'data': d, 'ora': ora}
    if re.search(r'\b(appuntament|impegn|agenda|calendario|programma)\w*', t) or re.search(r'\bche (ho|cosa ho)\b', t):
        d, ora, _ = parse_when(raw, now)
        sett = bool(re.search(r'\bsettimana\b', t))
        return {'tipo': 'agenda', 'data': d or now.date(), 'giorni': 7 if sett else 1,
                'fascia': None if sett else fascia_del_giorno(t)}
    if re.search(r'\b(in sospeso|pratiche|da fare|cosa devo fare|cosa ho da fare|scadenz)', t):
        return {'tipo': 'sospeso'}
    return {'tipo': 'altro'}


# ---------------------------------------------------------------- database

class DB:
    def __init__(self, path):
        self.lock = threading.RLock()
        self._tx = 0  # profondita' di transazione(): dentro, q() non fa commit
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=5)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            # WAL: letture e scritture non si bloccano a vicenda; meno fsync sulla SD del Raspberry
            for pragma in ('PRAGMA busy_timeout=5000', 'PRAGMA journal_mode=WAL', 'PRAGMA synchronous=NORMAL'):
                try:
                    self.conn.execute(pragma).fetchall()
                except sqlite3.Error:
                    pass  # es. database in memoria: resta com'e'
            self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS messaggi(
                key TEXT PRIMARY KEY, cross TEXT, account TEXT, uid TEXT,
                mittente TEXT, mittente_addr TEXT, oggetto TEXT, ricevuto TEXT,
                categoria TEXT, corpo TEXT, meta TEXT, pratica_id INTEGER);
            CREATE INDEX IF NOT EXISTS ix_msg_cross ON messaggi(cross);
            CREATE TABLE IF NOT EXISTS pratiche(
                id INTEGER PRIMARY KEY AUTOINCREMENT, titolo TEXT, azione TEXT,
                msg_key TEXT, account TEXT, scadenza TEXT, importo REAL,
                priorita TEXT, richiede_risposta INTEGER, stato TEXT,
                creata TEXT, ultimo_promemoria TEXT, chiusa TEXT,
                evento INTEGER DEFAULT 0, ia INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS bozze(
                id INTEGER PRIMARY KEY AUTOINCREMENT, pratica_id INTEGER,
                testo TEXT, stato TEXT, creata TEXT);
            CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS llm_uso(
                giorno TEXT, provider TEXT, n INTEGER DEFAULT 0,
                PRIMARY KEY(giorno, provider));
            CREATE TABLE IF NOT EXISTS bollette(
                id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT UNIQUE, msg_key TEXT, graph_id TEXT,
                oggetto TEXT, ricevuta TEXT, tipo TEXT, fornitore TEXT, importo REAL, scadenza TEXT,
                periodo_dal TEXT, periodo_al TEXT, consumo REAL, unita TEXT, costo_unitario REAL,
                stato TEXT DEFAULT 'da_pagare', archiviata TEXT, creata TEXT);
            CREATE TABLE IF NOT EXISTS inviate(
                id INTEGER PRIMARY KEY AUTOINCREMENT, addr TEXT, oggetto TEXT, testo TEXT, quando TEXT);
            CREATE INDEX IF NOT EXISTS ix_inviate_addr ON inviate(addr);
            CREATE TABLE IF NOT EXISTS coda(
                id INTEGER PRIMARY KEY AUTOINCREMENT, titolo TEXT, testo TEXT, creata TEXT);
            CREATE TABLE IF NOT EXISTS registro(
                id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT, tipo TEXT, dettaglio TEXT, esito TEXT);
            CREATE TABLE IF NOT EXISTS regole(
                id INTEGER PRIMARY KEY AUTOINCREMENT, testo TEXT, struttura TEXT,
                attiva INTEGER DEFAULT 1, auto INTEGER DEFAULT 0, creata TEXT);
            CREATE TABLE IF NOT EXISTS metriche(
                giorno TEXT, voce TEXT, n INTEGER DEFAULT 0, err INTEGER DEFAULT 0,
                tot_ms INTEGER DEFAULT 0, max_ms INTEGER DEFAULT 0, PRIMARY KEY(giorno, voce));
            CREATE TABLE IF NOT EXISTS chat_log(
                id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT, domanda TEXT, risposta TEXT,
                via TEXT, strumenti TEXT, ms INTEGER, esito TEXT);
            CREATE TABLE IF NOT EXISTS documenti(
                id INTEGER PRIMARY KEY AUTOINCREMENT, titolo TEXT, categoria TEXT, data_doc TEXT, nome TEXT,
                pagine INTEGER, bytes INTEGER, sha TEXT, mega TEXT, mega_stato TEXT, mega_errore TEXT,
                evento TEXT, pratica_id INTEGER, testo TEXT, creato TEXT);
            """)
            try:  # migrazione sicura: tipo di risposta della bozza
                self.conn.execute('ALTER TABLE bozze ADD COLUMN tipo TEXT')
            except sqlite3.OperationalError:
                pass
            for idx in ('messaggi_cat_ric ON messaggi(categoria, ricevuto)', 'messaggi_pratica ON messaggi(pratica_id)',
                        'pratiche_stato_scad ON pratiche(stato, scadenza)', 'bollette_msg ON bollette(msg_key)',
                        'registro_tipo ON registro(tipo)', 'bozze_pratica_stato ON bozze(pratica_id, stato)',
                        'documenti_creato ON documenti(creato)'):
                try:
                    self.conn.execute('CREATE INDEX IF NOT EXISTS ix_' + idx)
                except sqlite3.OperationalError:
                    pass  # tabella o colonna non presente in un database molto vecchio
            self.conn.commit()

    def close(self):
        with self.lock:
            self.conn.close()

    def q(self, sql, params=()):
        with self.lock:
            cur = self.conn.execute(sql, params)
            if not self._tx:
                self.conn.commit()
            return cur.lastrowid

    @contextlib.contextmanager
    def transazione(self):
        """Piu' scritture o tutte o nessuna: se dentro scatta un errore si torna indietro. Tiene il lock per tutto il blocco,
        quindi un altro thread non si inserisce a meta'."""
        with self.lock:
            self._tx += 1
            try:
                yield
            except BaseException:
                self._tx -= 1
                if not self._tx:
                    self.conn.rollback()
                raise
            else:
                self._tx -= 1
                if not self._tx:
                    self.conn.commit()

    def all(self, sql, params=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def one(self, sql, params=()):
        rows = self.all(sql, params)
        return rows[0] if rows else None

    def kv_get(self, k, default=None):
        r = self.one('SELECT v FROM kv WHERE k=?', (k,))
        return r['v'] if r else default

    def kv_set(self, k, v):
        self.q('INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)', (k, v))

    def llm_count(self, giorno, provider):
        r = self.one('SELECT n FROM llm_uso WHERE giorno=? AND provider=?', (giorno, provider))
        return r['n'] if r else 0

    def llm_inc(self, giorno, provider):
        with self.lock:
            self.conn.execute('INSERT OR IGNORE INTO llm_uso(giorno,provider,n) VALUES(?,?,0)', (giorno, provider))
            self.conn.execute('UPDATE llm_uso SET n=n+1 WHERE giorno=? AND provider=?', (giorno, provider))
            self.conn.commit()

    def llm_dec(self, giorno, provider):
        """Restituisce una richiesta alla quota (risposta bloccata o vuota: nessun lavoro utile consumato)."""
        with self.lock:
            self.conn.execute('UPDATE llm_uso SET n=MAX(n-1,0) WHERE giorno=? AND provider=?', (giorno, provider))
            self.conn.commit()


# ---------------------------------------------------------------- assistente

def parse_json_obj(text):
    if not text:
        return None
    t = text.strip()
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', t)
    mm = re.search(r'\{.*\}', t, re.S)
    for cand in (t, mm.group(0) if mm else None):
        if not cand:
            continue
        try:
            o = json.loads(cand)
            if isinstance(o, dict):
                return o
        except ValueError:
            pass
    return None


def in_corso_scaduto(st, adesso, minuti=20):
    """True se uno stato 'in_corso' salvato e' vecchio (o senza orario di inizio): il lavoro e' stato interrotto da un riavvio."""
    if not isinstance(st, dict) or st.get('stato') != 'in_corso':
        return False
    try:
        inizio = datetime.fromisoformat(str(st.get('inizio')))
    except (ValueError, TypeError):
        return True
    return (adesso - inizio).total_seconds() > minuti * 60


def _pdate(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (ValueError, TypeError):
        return None



try:
    from zoneinfo import ZoneInfo
    _ROMA = ZoneInfo('Europe/Rome')
except Exception:  # senza tzdata: offset fisso con ora legale calcolata
    _ROMA = None


def _offset_roma(utc):
    """Ore di scarto di Roma da UTC (ora legale: ultima domenica di marzo - ultima di ottobre, alle 01:00 UTC)."""
    def ultima_dom(mese):
        d = date(utc.year, mese, 31)
        return d - timedelta(days=(d.weekday() + 1) % 7)
    ini = datetime.combine(ultima_dom(3), time(1))
    fin = datetime.combine(ultima_dom(10), time(1))
    return 2 if ini <= utc.replace(tzinfo=None) < fin else 1


def giorno_locale(rd):
    """Giorno 'AAAA-MM-GG' in ora di Roma di un recordDate UTC di Wallet (se manca l'ora vale cosi' com'e')."""
    s = str(rd or '').strip()
    if len(s) <= 10 or 'T' not in s:
        return s[:10]
    try:
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        return s[:10]
    if dt.tzinfo is None:
        return s[:10]
    if _ROMA is not None:
        return dt.astimezone(_ROMA).date().isoformat()
    from datetime import timezone
    u = dt.astimezone(timezone.utc)
    return (u + timedelta(hours=_offset_roma(u))).date().isoformat()


def inizio_periodo(anno, mese):
    """Inizio del mese di budget: il 27 (giorno dello stipendio); se cade di sabato o domenica, il lunedi' dopo."""
    d = date(anno, mese, 27)
    return d + timedelta(days=(7 - d.weekday()) if d.weekday() >= 5 else 0)


def periodo_budget(oggi):
    """(anno, mese, dal, al): periodo che contiene oggi, identificato dal mese in cui INIZIA; al e' esclusivo."""
    a, m = oggi.year, oggi.month
    if oggi < inizio_periodo(a, m):
        a, m = (a - (m == 1), 12 if m == 1 else m - 1)
    return a, m, inizio_periodo(a, m), inizio_periodo(a + (m == 12), m % 12 + 1)
