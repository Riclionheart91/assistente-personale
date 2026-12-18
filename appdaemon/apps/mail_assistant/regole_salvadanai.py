"""Movimenti automatici dei salvadanai di Wallet, in italiano chiaro. Funzioni pure (niente rete, niente scritture)."""
import calendar
import re
from datetime import date, datetime, timedelta

MESI = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto',
        'settembre', 'ottobre', 'novembre', 'dicembre']
GIORNI = ['lunedi\'', 'martedi\'', 'mercoledi\'', 'giovedi\'', 'venerdi\'', 'sabato', 'domenica']
_BYDAY = {'MO': 0, 'TU': 1, 'WE': 2, 'TH': 3, 'FR': 4, 'SA': 5, 'SU': 6}


def euro(v):
    """850.9 -> '850,90', 200 -> '200', 1234.5 -> '1.234,50'."""
    try:
        v = abs(float(v))
    except (TypeError, ValueError):
        return '?'
    s = ('%d' % round(v)) if abs(v - round(v)) < 0.005 else ('%.2f' % v)
    intero, _, dec = s.partition('.')
    intero = '{:,}'.format(int(intero)).replace(',', '.')
    return intero + (',' + dec if dec else '')


def _data(s):
    """'2026-11-28', '2026-11-28T00:00:00Z', '20261128' o '20261128T235959Z' -> date, altrimenti None."""
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    s = str(s or '').strip()
    m = re.match(r'^(\d{4})-?(\d{2})-?(\d{2})', s)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_rrule(regola):
    """'FREQ=MONTHLY;INTERVAL=2;BYMONTHDAY=7' -> dict. Tollerante: chiavi sconosciute ignorate, None se non c'e' FREQ."""
    parti = {}
    for p in str(regola or '').replace('RRULE:', '').split(';'):
        if '=' in p:
            k, v = p.split('=', 1)
            parti[k.strip().upper()] = v.strip().upper()
    freq = parti.get('FREQ')
    if freq not in ('DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'):
        return None

    def intero(k, d=None):
        try:
            return int(parti[k])
        except (KeyError, ValueError):
            return d
    giorni = []
    for g in parti.get('BYDAY', '').split(','):
        g = re.sub(r'^[+-]?\d*', '', g)
        if g in _BYDAY:
            giorni.append(_BYDAY[g])
    gm = intero('BYMONTHDAY')
    if gm is not None and not (1 <= abs(gm) <= 31):
        gm = None  # BYMONTHDAY ammette solo 1..31 e -31..-1: altrimenti si usa il giorno della scadenza
    return {'freq': freq, 'intervallo': max(1, intero('INTERVAL', 1) or 1), 'giorno_mese': gm,
            'giorno_anno': intero('BYYEARDAY'), 'mese': intero('BYMONTH'), 'giorni_sett': giorni,
            'until': _data(parti.get('UNTIL'))}


def _giorno_mese(anno, mese, g):
    ultimo = calendar.monthrange(anno, mese)[1]
    if g is None:
        return None
    r = ultimo + 1 + g if g < 0 else min(g, ultimo)
    return max(1, min(r, ultimo))  # mai fuori dal mese, anche con valori assurdi


def _aggiungi_mesi(anno, mese, n):
    t = anno * 12 + (mese - 1) + n
    return t // 12, t % 12 + 1


def prossima_data(regola, scadenza=None, oggi=None):
    """Prossima data (>= oggi) della ricorrenza; None se finita (UNTIL passato) o non calcolabile."""
    r = parse_rrule(regola) if not isinstance(regola, dict) else regola
    oggi = _data(oggi) or date.today()
    if not r:
        return None
    due = _data(scadenza)
    fine = r['until']
    base = due or oggi
    cand = None
    if r['freq'] == 'DAILY':
        n = 0 if base >= oggi else -(-(oggi - base).days // r['intervallo'])
        cand = base + timedelta(days=n * r['intervallo'])
    elif r['freq'] == 'WEEKLY':
        passo = 7 * r['intervallo']
        n = 0 if base >= oggi else -(-(oggi - base).days // passo)
        cand = base + timedelta(days=n * passo)
    elif r['freq'] == 'MONTHLY':
        g = r['giorno_mese'] or base.day
        a, m = base.year, base.month
        for i in range(0, 1200):
            aa, mm = _aggiungi_mesi(a, m, i * r['intervallo'])
            d = date(aa, mm, _giorno_mese(aa, mm, g))
            if d >= oggi and d >= base:
                cand = d
                break
    else:
        for i in range(0, 200):
            aa = base.year + i * r['intervallo']
            if r['giorno_anno']:
                try:
                    d = date(aa, 1, 1) + timedelta(days=r['giorno_anno'] - 1)
                except (ValueError, OverflowError):
                    continue
                if d.year != aa:
                    continue
            else:
                mm = r['mese'] or base.month
                d = date(aa, mm, _giorno_mese(aa, mm, r['giorno_mese'] or base.day))
            if d >= oggi and d >= base:
                cand = d
                break
    if cand is None or (fine and cand > fine):
        return None
    return cand


def _ordinale_giorno(r, base):
    g = r['giorno_mese'] or (base.day if base else None)
    if g is None:
        return ''
    return "l'ultimo giorno del mese" if g == -1 else 'il %d' % abs(g)


def traduci_ricorrenza(regola, scadenza=None, oggi=None):
    """Descrizione breve: 'Ogni mese il 28', 'Ogni 2 mesi il 7', 'Ogni anno il 15 marzo'.
    Ritorna {'testo','prossima' (date|None),'scaduta' (bool)}."""
    r = parse_rrule(regola)
    oggi = _data(oggi) or date.today()
    due = _data(scadenza)
    if not r:
        return {'testo': 'Con una ricorrenza che non so leggere', 'prossima': due if due and due >= oggi else None, 'scaduta': False}
    n = r['intervallo']
    if r['freq'] == 'MONTHLY':
        t = ('Ogni mese ' if n == 1 else 'Ogni %d mesi ' % n) + _ordinale_giorno(r, due)
    elif r['freq'] == 'WEEKLY':
        gs = r['giorni_sett'] or ([due.weekday()] if due else [])
        giorni = ' e '.join(GIORNI[g] for g in gs)
        t = ('Ogni settimana' if n == 1 else 'Ogni %d settimane' % n) + (' di ' + giorni if giorni else '')
    elif r['freq'] == 'YEARLY':
        d = None
        if r['giorno_anno']:
            try:
                d = date(2023, 1, 1) + timedelta(days=r['giorno_anno'] - 1)
            except (ValueError, OverflowError):
                d = None
        elif r['giorno_mese'] or due:
            d = date(2023, r['mese'] or (due.month if due else 1), min(abs(r['giorno_mese'] or (due.day if due else 1)), 28))
            if r['giorno_mese'] and r['giorno_mese'] > 28:
                d = d.replace(day=min(r['giorno_mese'], calendar.monthrange(2023, d.month)[1]))
        t = ('Ogni anno' if n == 1 else 'Ogni %d anni' % n) + (' il %d %s' % (d.day, MESI[d.month - 1]) if d else '')
    else:
        t = 'Ogni giorno' if n == 1 else 'Ogni %d giorni' % n
    pros = prossima_data(r, due, oggi)
    scaduta = bool(r['until'] and r['until'] < oggi)
    if r['until'] and not scaduta:
        t += ' fino al %d %s %d' % (r['until'].day, MESI[r['until'].month - 1], r['until'].year)
    return {'testo': t.strip(), 'prossima': pros, 'scaduta': scaduta}


def _nome_conto(conti, i):
    return (conti.get(i) or {}).get('nome') or 'un altro conto'


def descrivi_pagamento(po, categorie, oggi):
    """Un pagamento ricorrente di Wallet -> dict per il pannello."""
    tipo = 'entrata' if str(po.get('type', '')).lower() in ('income', 'entrata') else 'uscita'
    imp = po.get('amount')
    if isinstance(imp, dict):
        imp = imp.get('value')
    try:
        imp = abs(float(imp))
    except (TypeError, ValueError):
        imp = None
    tr = traduci_ricorrenza(po.get('recurrenceRule'), po.get('dueDate'), oggi)
    cat = categorie.get(po.get('categoryId')) if po.get('categoryId') else None
    frase = tr['testo'] + ': ' + ('entrano' if tipo == 'entrata' else 'escono') + ' ' + (euro(imp) + ' euro' if imp is not None else 'un importo non indicato')
    if cat:
        frase += ', categoria ' + cat
    return {'id': po.get('id'), 'nome': po.get('name') or po.get('counterParty') or 'Senza nome', 'tipo': tipo, 'importo': imp,
            'conto': po.get('accountId'), 'testo': frase, 'categoria': cat, 'prossima': tr['prossima'].isoformat() if tr['prossima'] else None,
            'scaduta': tr['scaduta'], 'compensa': False}


def segna_compensazioni(movimenti):
    """Entrata e uscita dello stesso importo sullo stesso conto (spese fisse che si compensano): le marca compensa=True."""
    entrate = [m for m in movimenti if m['tipo'] == 'entrata' and m['importo'] is not None and not m['scaduta']]
    for u in movimenti:
        if u['tipo'] != 'uscita' or u['importo'] is None or u['scaduta']:
            continue
        for e in entrate:
            if not e['compensa'] and abs(e['importo'] - u['importo']) < 0.005 and e.get('conto') == u.get('conto'):
                e['compensa'] = u['compensa'] = True
                break
    return movimenti


def _parole(k):
    if isinstance(k, str):
        k = [k]
    out = []
    for x in k or []:
        x = x.get('keyword') or x.get('text') or x.get('value') if isinstance(x, dict) else x
        if x:
            out.append(str(x))
    return out


def descrivi_giroconto(rr, conti):
    """Regola sui movimenti con conto di partenza e arrivo -> dict; None se non e' un giroconto."""
    da, a = rr.get('fromAccountId'), rr.get('toAccountId')
    if not da and not a:
        return None
    parole = _parole(rr.get('keywords'))
    cond = ('Se la descrizione contiene ' + ' o '.join('"%s"' % p for p in parole) + ', ') if parole else 'Per i movimenti che riconosco, '
    return {'nome': rr.get('name') or 'Senza nome', 'da': _nome_conto(conti, da), 'a': _nome_conto(conti, a),
            'testo': cond + 'il movimento va da %s a %s' % (_nome_conto(conti, da), _nome_conto(conti, a))}


def costruisci(conti_api, ordini, regole, categorie, oggi, nomi_salvadanai=()):
    """Mette insieme salvadanai, movimenti automatici e giroconti. Tutti gli input sono liste/dict grezzi di Wallet."""
    conti = {c.get('id'): {'nome': c.get('name') or '', 'raw': c} for c in conti_api or [] if c.get('id')}

    def salvadanaio(c):
        tipo = str(c.get('accountType') or c.get('type') or '')
        return not c.get('archived') and (tipo.lower().replace('_', '') in ('savingaccount', 'saving', 'savings')
                                           or (c.get('name') or '').lower() in nomi_salvadanai)
    out = []
    for c in conti_api or []:
        if not c.get('id') or not salvadanaio(c):
            continue
        movs = [descrivi_pagamento(po, categorie, oggi) for po in ordini or [] if po.get('accountId') == c['id']]
        segna_compensazioni(movs)
        movs.sort(key=lambda m: (m['scaduta'], m['tipo'] != 'uscita', m['prossima'] or '9999', m['nome'].lower()))
        out.append({'id': c['id'], 'nome': c.get('name') or '', 'saldo': (c.get('balance') or {}).get('currentBalance'),
                    'movimenti': movs, 'scadute': sum(m['scaduta'] for m in movs), 'compensati': sum(m['compensa'] for m in movs)})
    out.sort(key=lambda s: s['nome'].lower())
    giro = [g for g in (descrivi_giroconto(r, conti) for r in regole or []) if g]
    giro.sort(key=lambda g: g['nome'].lower())
    return {'salvadanai': out, 'giroconti': giro}
