"""Motore dei controlli sui soldi: funzioni pure (nessuna rete, nessun database, nessuna scrittura).

Formati in ingresso (li prepara il plugin controlli_soldi):
  movimento: {'data': 'AAAA-MM-GG', 'importo': float (spesa > 0, entrata < 0 non arriva qui), 'controparte': str,
              'categoria': str, 'entita': id anagrafica o None}
  bolletta:  {'id', 'fornitore', 'tipo', 'importo', 'scadenza': 'AAAA-MM-GG', 'ricevuta', 'stato', 'entita'}
  voce da pagare: {'titolo', 'importo', 'scadenza', 'fonte'}
Ogni rilievo: {controllo, tipo, titolo, dettaglio, gravita (1-3), fonte, azione?}."""
import re
from datetime import date, timedelta
from statistics import median

FONTE = 'Controlli soldi'
GENERICHE = ('senza categoria', 'unknown expense', 'uncategorized', 'altro', '')


def euro(v):
    s = ('%.2f' % abs(float(v))).replace('.', ',')
    intero, dec = s.split(',')
    gruppi = []
    while len(intero) > 3:
        gruppi.insert(0, intero[-3:])
        intero = intero[:-3]
    gruppi.insert(0, intero)
    return '%s,%s euro' % ('.'.join(gruppi), dec) if dec != '00' else '%s euro' % '.'.join(gruppi)


def data_it(d):
    return '%02d/%02d' % (d.day, d.month)


def _giorno(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except (ValueError, TypeError):
        return None


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def nome_controparte(testo):
    """Nome pulito di una controparte (Wallet mette 'nome // altro')."""
    return str(testo or '').split(' // ')[0].strip()


def _chiave_cp(m):
    if m.get('entita'):
        return 'e:%s' % m['entita']
    n = re.sub(r'[\d*#]+', ' ', nome_controparte(m.get('controparte')).lower())
    n = re.sub(r'\s+', ' ', n).strip()
    return 'n:%s' % n if len(n) >= 3 else ''


def _mese_prima(d, n):
    m = d.year * 12 + d.month - 1 - n
    return date(m // 12, m % 12 + 1, 1)


def _mesi_diff(a, b):
    return (b.year - a.year) * 12 + b.month - a.month


# ---------------------------------------------------------------- 1. abbonamenti che aumentano
def abbonamenti_aumentati(movs, oggi, soglia_perc=10.0, aumento_min=1.0, fresco_giorni=40):
    """Pagamenti ricorrenti (stessa controparte, cadenza mensile o annuale) il cui ultimo importo supera il
    precedente di piu' della soglia. Mensile: almeno 3 pagamenti, gli ultimi due intervalli di 25-35 giorni e il
    penultimo e il terzultimo simili (un importo variabile come una bolletta non e' un abbonamento).
    Annuale: almeno 2 pagamenti a 350-380 giorni. Si segnala solo se l'ultimo pagamento e' recente."""
    gruppi = {}
    for m in movs:
        d, v = _giorno(m.get('data')), _num(m.get('importo'))
        k = _chiave_cp(m)
        if d is None or v is None or v <= 0 or not k or d > oggi:
            continue
        gruppi.setdefault(k, []).append((d, round(v, 2), nome_controparte(m.get('controparte')) or 'Abbonamento'))
    out = []
    for k, righe in gruppi.items():
        righe.sort()
        # un solo pagamento per giorno (somma): evita doppioni dello stesso addebito
        per_giorno = {}
        for d, v, n in righe:
            per_giorno[d] = (per_giorno.get(d, (0, n))[0] + v, n)
        serie = [(d, round(v, 2), n) for d, (v, n) in sorted(per_giorno.items())]
        if len(serie) < 2:
            continue
        (d1, v1, _), (d2, v2, nome) = serie[-2], serie[-1]
        gap = (d2 - d1).days
        cadenza = None
        if len(serie) >= 3 and 25 <= gap <= 35:
            d0, v0, _ = serie[-3]
            if 25 <= (d1 - d0).days <= 35 and v0 > 0 and abs(v1 - v0) / v0 <= 0.05:
                cadenza = 'mensile'
        if cadenza is None and 350 <= gap <= 380:
            cadenza = 'annuale'
        if cadenza is None:
            continue
        if (oggi - d2).days > (fresco_giorni if cadenza == 'mensile' else 60):
            continue
        aumento = v2 - v1
        if v1 <= 0 or aumento < aumento_min or aumento / v1 * 100.0 <= soglia_perc:
            continue
        perc = aumento / v1 * 100.0
        out.append({
            'controllo': 'soldi_abbonamenti', 'dominio': 'soldi', 'tipo': 'abbonamento_aumento',
            'titolo': 'Abbonamento aumentato: %s' % nome[:40],
            'dettaglio': '%s (%s): ora %s, prima %s, +%s (+%d%%). Ultimo addebito il %s.' % (
                nome, cadenza, euro(v2), euro(v1), euro(aumento), round(perc), data_it(d2)),
            'gravita': 2 if perc >= 50 else 1, 'fonte': FONTE})
    out.sort(key=lambda r: r['titolo'])
    return out


# ---------------------------------------------------------------- 2. spese fuori dal solito
def spese_fuori_dal_solito(movs, oggi, mesi=6, soglia_perc=50.0, importo_min=30.0, soglia_singola_perc=200.0,
                           min_mesi=3, min_singole=5, giorni_singola=14):
    """Categoria del mese corrente molto sopra la mediana mensile degli ultimi `mesi` mesi completi (servono almeno
    `min_mesi` mesi con spesa nella categoria); transazione singola recente molto sopra la mediana delle singole
    della stessa categoria (servono almeno `min_singole` precedenti)."""
    primo = date(oggi.year, oggi.month, 1)
    inizio = _mese_prima(primo, mesi)
    per_cat_mese, per_cat_tx = {}, {}
    for m in movs:
        d, v = _giorno(m.get('data')), _num(m.get('importo'))
        cat = str(m.get('categoria') or '').strip()
        if d is None or v is None or v <= 0 or d < inizio or d > oggi or cat.lower() in GENERICHE:
            continue
        mese = date(d.year, d.month, 1)
        per_cat_mese.setdefault(cat, {}).setdefault(mese, 0.0)
        per_cat_mese[cat][mese] += v
        per_cat_tx.setdefault(cat, []).append((d, v, nome_controparte(m.get('controparte'))))
    out, segnalate = [], set()
    for cat, per_mese in sorted(per_cat_mese.items()):
        passati = [v for mm, v in per_mese.items() if mm < primo]
        if len(passati) < min_mesi:
            continue
        # i mesi senza spesa contano zero, cosi' una categoria saltuaria non ha una mediana gonfiata
        serie = passati + [0.0] * max(0, mesi - len(passati))
        med = median(serie)
        corrente = per_mese.get(primo, 0.0)
        if med <= 0 or corrente - med < importo_min or (corrente - med) / med * 100.0 < soglia_perc:
            continue
        segnalate.add(cat)
        perc = (corrente - med) / med * 100.0
        out.append({
            'controllo': 'soldi_fuori_solito', 'dominio': 'soldi', 'tipo': 'spesa_categoria',
            'titolo': 'Spesa sopra il solito: %s' % cat[:40],
            'dettaglio': '%s: %s questo mese contro una mediana di %s negli ultimi %d mesi (+%s, +%d%%).' % (
                cat, euro(corrente), euro(med), mesi, euro(corrente - med), round(perc)),
            'gravita': 2 if perc >= 150 else 1, 'fonte': FONTE})
    for cat, righe in sorted(per_cat_tx.items()):
        if cat in segnalate:
            continue
        for d, v, cp in sorted(righe):
            if (oggi - d).days > giorni_singola or v < importo_min:
                continue
            prima = [x[1] for x in righe if x[0] < d]
            if len(prima) < min_singole:
                continue
            med = median(prima)
            if med <= 0 or (v - med) / med * 100.0 < soglia_singola_perc:
                continue
            out.append({
                'controllo': 'soldi_fuori_solito', 'dominio': 'soldi', 'tipo': 'spesa_singola',
                'titolo': 'Spesa singola alta: %s %s' % (cat[:30], data_it(d)),
                'dettaglio': '%s%s il %s: %s, di solito in questa categoria %s (mediana di %d spese).' % (
                    cp or cat, '' if not cp else ' (%s)' % cat, data_it(d), euro(v), euro(med), len(prima)),
                'gravita': 1, 'fonte': FONTE})
    return out


# ---------------------------------------------------------------- 3. bollette senza movimento
def bollette_senza_movimento(bollette, movs, oggi, giorni_attesa=5, giorni_max=90, tolleranza=0.02):
    """Bollette segnate 'pagata' con importo e scadenza passata da almeno `giorni_attesa` giorni (non oltre
    `giorni_max`) per cui in Wallet non c'e' nessuna spesa dello stesso importo vicino alla scadenza.
    Il movimento conta se l'importo coincide (tolleranza in euro) oppure, se la controparte e' lo stesso fornitore
    dell'anagrafica, se differisce meno dell'1%. Un movimento si usa per una sola bolletta.
    Se i movimenti noti non coprono la scadenza non si dice nulla."""
    spese = []
    for m in movs:
        d, v = _giorno(m.get('data')), _num(m.get('importo'))
        if d is not None and v is not None and v > 0:
            spese.append({'d': d, 'v': v, 'e': m.get('entita'), 'usato': False})
    if not spese:
        return []
    primo_noto = min(s['d'] for s in spese)
    out = []
    ordinate = sorted((b for b in bollette if str(b.get('stato')) == 'pagata'),
                      key=lambda b: str(b.get('scadenza') or b.get('ricevuta') or ''))
    for b in ordinate:
        imp = _num(b.get('importo'))
        sc = _giorno(b.get('scadenza')) or _giorno(b.get('ricevuta'))
        if imp is None or imp <= 0 or sc is None:
            continue
        passati = (oggi - sc).days
        if passati < giorni_attesa or passati > giorni_max or sc - timedelta(days=20) < primo_noto:
            continue
        da, a = sc - timedelta(days=20), min(oggi, sc + timedelta(days=giorni_attesa + 25))
        trovato = None
        for s in spese:
            if s['usato'] or not (da <= s['d'] <= a):
                continue
            diff = abs(s['v'] - imp)
            stesso = bool(b.get('entita')) and b.get('entita') == s['e']
            if diff <= tolleranza or (stesso and diff / imp <= 0.01):
                trovato = s
                break
        if trovato:
            trovato['usato'] = True
            continue
        nome = ('%s %s' % ((b.get('tipo') or '').capitalize(), b.get('fornitore') or '')).strip() or 'Bolletta'
        out.append({
            'controllo': 'soldi_bollette_senza_movimento', 'dominio': 'soldi', 'tipo': 'bolletta_senza_movimento',
            'titolo': 'Bolletta pagata ma senza movimento: %s %s' % (nome[:40], data_it(sc)),
            'dettaglio': '%s da %s, scadenza %s: segnata come pagata, ma in Wallet non trovo nessuna uscita di quell\'importo '
                         '(%d giorni dopo la scadenza). Controlla se il pagamento e\' partito.' % (
                             nome, euro(imp), data_it(sc), passati),
            'gravita': 2 if passati >= 15 else 1, 'fonte': FONTE})
    return out


# ---------------------------------------------------------------- 3b. bollette da pagare ma gia' pagate in Wallet
def bollette_pagate_in_wallet(bollette, movs, oggi, tolleranza=0.02, giorni_prima=30, giorni_dopo=30):
    """Bollette ancora 'da_pagare' per cui in Wallet c'e' gia' una spesa dello stesso importo (tolleranza in euro)
    tra l'arrivo (o 30 giorni prima della scadenza) e 30 giorni dopo la scadenza, e non oltre oggi.
    Un movimento vale per una sola bolletta e prima si assegnano le bollette gia' segnate pagate, cosi' lo stesso
    pagamento non viene riusato. Importi a zero o assenti non si propongono. Lio non cambia lo stato da solo:
    propone «segno pagata?» e basta un tocco (comando bolletta_stato)."""
    spese = []
    for m in movs:
        d, v = _giorno(m.get('data')), _num(m.get('importo'))
        if d is not None and v is not None and v > 0:
            spese.append({'d': d, 'v': v, 'e': m.get('entita'), 'cp': m.get('controparte') or '', 'usato': False})
    if not spese:
        return []

    def cerca(b, imp, sc):
        da = _giorno(b.get('ricevuta')) or (sc - timedelta(days=giorni_prima))
        a = min(oggi, sc + timedelta(days=giorni_dopo))
        for sp in spese:
            if sp['usato'] or not (da <= sp['d'] <= a):
                continue
            diff = abs(sp['v'] - imp)
            stesso = bool(b.get('entita')) and b.get('entita') == sp['e']
            if diff <= tolleranza or (stesso and diff / imp <= 0.01):
                return sp
        return None
    chiave = lambda b: str(b.get('scadenza') or b.get('ricevuta') or '')
    for b in sorted((x for x in bollette if str(x.get('stato')) == 'pagata'), key=chiave):
        imp = _num(b.get('importo'))
        sc = _giorno(b.get('scadenza')) or _giorno(b.get('ricevuta'))
        if imp and imp > 0 and sc is not None:
            sp = cerca(b, imp, sc)
            if sp:
                sp['usato'] = True
    out = []
    for b in sorted((x for x in bollette if str(x.get('stato')) == 'da_pagare'), key=chiave):
        imp = _num(b.get('importo'))
        sc = _giorno(b.get('scadenza')) or _giorno(b.get('ricevuta'))
        if imp is None or imp <= 0 or sc is None or b.get('id') is None:
            continue
        sp = cerca(b, imp, sc)
        if not sp:
            continue
        sp['usato'] = True
        nome = ('%s %s' % ((b.get('tipo') or '').capitalize(), b.get('fornitore') or '')).strip() or 'Bolletta'
        out.append({
            'controllo': 'soldi_bollette_pagate_wallet', 'dominio': 'soldi', 'tipo': 'bolletta_pagata_in_wallet',
            'titolo': 'Sembra gia\' pagata: %s %s' % (nome[:40], euro(imp)),
            'dettaglio': '%s da %s, scadenza %s: risulta ancora da pagare, ma in Wallet c\'e\' un\'uscita di quell\'importo il %s%s. '
                         'Se e\' quella, la segno come pagata. Lio non paga mai.' % (
                             nome, euro(imp), data_it(sc), data_it(sp['d']), (' (%s)' % sp['cp'][:30]) if sp['cp'] else ''),
            'gravita': 2, 'fonte': FONTE,
            'azione': {'comando': 'bolletta_stato', 'args': {'id': int(b['id']), 'stato': 'pagata'}}})
    return out


# ---------------------------------------------------------------- 4. scadenze di pagamento
def scadenze_imminenti(voci, oggi, giorni=5, giorni_scadute_max=90):
    """Da pagare entro `giorni` giorni (o gia' scadute da non piu' di `giorni_scadute_max`). Gravita' 3 solo se
    scade oggi o e' scaduta. L'azione e' solo una nota: Lio non paga mai."""
    out = []
    for v in voci:
        sc = _giorno(v.get('scadenza'))
        if sc is None:
            continue
        g = (sc - oggi).days
        if g > giorni or g < -giorni_scadute_max:
            continue
        nome = str(v.get('titolo') or 'Pagamento')[:50]
        imp = _num(v.get('importo'))
        cifra = (' da %s' % euro(imp)) if imp else ''
        if g < 0:
            quando, grav, pre = 'scaduta il %s (%d giorni fa)' % (data_it(sc), -g), 3, 'Scaduta'
        elif g == 0:
            quando, grav, pre = 'scade oggi', 3, 'Scade oggi'
        else:
            quando, grav, pre = 'scade il %s (tra %d giorni)' % (data_it(sc), g) if g > 1 else 'scade domani (%s)' % data_it(sc), \
                (2 if g <= 2 else 1), 'Da pagare'
        out.append({
            'controllo': 'soldi_scadenze', 'dominio': 'soldi', 'tipo': 'scadenza_pagamento',
            'titolo': '%s: %s (%s)' % (pre, nome, data_it(sc)),
            'dettaglio': '%s%s %s. Non risulta ancora pagata.' % (nome, cifra, quando),
            'gravita': grav, 'fonte': FONTE,
            'azione': {'comando': '', 'args': {'nota': 'Ricordati di pagare %s%s entro il %s. Lio non paga mai al posto tuo.' % (
                nome[:40], cifra, data_it(sc))}}})
    out.sort(key=lambda r: (-r['gravita'], r['titolo']))
    return out
