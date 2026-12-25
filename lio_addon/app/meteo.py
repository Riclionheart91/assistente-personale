"""Meteo in chat: riconosce la domanda e risponde dai dati dell'entita' `weather` di Home Assistant (sola lettura).
Parte pura (nessun accesso alla rete o a HA): il collegamento sta in api_casa.meteo_risposta."""
import re
from datetime import date, datetime, timedelta

from casa import norm

CONDIZIONI = {
    'clear-night': 'sereno', 'cloudy': 'nuvoloso', 'exceptional': 'condizioni eccezionali', 'fog': 'nebbia', 'hail': 'grandine',
    'lightning': 'temporali', 'lightning-rainy': 'temporali con pioggia', 'partlycloudy': 'parzialmente nuvoloso',
    'pouring': 'pioggia forte', 'rainy': 'pioggia', 'snowy': 'neve', 'snowy-rainy': 'neve e pioggia', 'sunny': 'sereno',
    'windy': 'ventoso', 'windy-variant': 'ventoso e nuvoloso'}
PIOGGIA = {'rainy', 'pouring', 'lightning-rainy', 'snowy-rainy', 'lightning', 'hail'}
NEVE = {'snowy', 'snowy-rainy'}

_RX = re.compile(
    r'\b(che tempo (fa|fara|c e|ci sara|ce)|com e il tempo|come e il tempo|meteo|previsioni|piove|piovera|pioggia|pioggie|nevica|nevichera|neve|'
    r'temporale|temporali|ombrello|ombrellino|quanti gradi|che temperatura c e fuori|fa (caldo|freddo) fuori|fuori fa (caldo|freddo)|vento|ventoso)\b')
_NO = re.compile(r'\b(ho tempo|hai tempo|quanto tempo|tempo libero|ogni tanto|per tempo|a tempo|il tempo di|in tempo|da tempo|tempo di|che tempo ho)\b')


def riconosci(testo):
    """{'tipo':'meteo','quando':'ora|oggi|domani|dopodomani|settimana|weekend','chiede':'pioggia|neve|temp|generico'} oppure None."""
    t = norm(testo)
    if not t or len(t) > 120 or not _RX.search(t) or _NO.search(t):
        return None
    if re.search(r'\b(in casa|dentro|in (salotto|soggiorno|camera|cucina|bagno))\b', t):
        return None      # la temperatura in casa e' una domanda sulla casa
    if re.search(r'\bdopodomani\b', t):
        q = 'dopodomani'
    elif re.search(r'\bdomani\b', t):
        q = 'domani'
    elif re.search(r'\b(weekend|fine settimana|sabato|domenica)\b', t):
        q = 'weekend'
    elif re.search(r'\b(settimana|prossimi giorni|prossimo giorni|giorni)\b', t):
        q = 'settimana'
    elif re.search(r'\b(adesso|ora|attualmente|in questo momento|quanti gradi|fuori)\b', t) and not re.search(r'\boggi\b', t):
        q = 'ora'
    else:
        q = 'oggi'
    if re.search(r'\b(piove|piovera|pioggia|pioggie|ombrello|ombrellino)\b', t):
        c = 'pioggia'
    elif re.search(r'\b(nevica|nevichera|neve)\b', t):
        c = 'neve'
    elif re.search(r'\b(gradi|temperatura|caldo|freddo)\b', t):
        c = 'temp'
    else:
        c = 'generico'
    return {'tipo': 'meteo', 'quando': q, 'chiede': c}


def _n(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _gradi(v):
    v = _n(v)
    return None if v is None else ('%d' % round(v))


def _cond(c):
    return CONDIZIONI.get(str(c or ''), str(c or '').replace('-', ' ') or 'condizioni non note')


def _giorno(f):
    d = str(f.get('datetime') or '')[:10]
    try:
        return date.fromisoformat(d)
    except ValueError:
        return None


def _riga(f, nome):
    mx, mn, pp = _gradi(f.get('temperature')), _gradi(f.get('templow')), _n(f.get('precipitation_probability'))
    out = '%s: %s' % (nome, _cond(f.get('condition')))
    if mx is not None and mn is not None:
        out += ', tra %s e %s °C' % (mn, mx)
    elif mx is not None:
        out += ', %s °C' % mx
    if pp is not None and pp >= 20:
        out += ', pioggia %d%%' % round(pp)
    return out


def _nome_giorno(d, oggi):
    if d == oggi:
        return 'oggi'
    if d == oggi + timedelta(days=1):
        return 'domani'
    return ('lunedì martedì mercoledì giovedì venerdì sabato domenica'.split())[d.weekday()]


def descrivi(stato, attrs, previsioni, intento, ora=None):
    """Testo della risposta. stato/attrs: dell'entita' weather; previsioni: lista giornaliera (puo' essere vuota)."""
    ora = ora or datetime.now()
    oggi = ora.date()
    attrs = attrs or {}
    prev = sorted([(g, f) for f in (previsioni or []) if isinstance(f, dict) for g in [_giorno(f)] if g and g >= oggi], key=lambda x: x[0])
    q = (intento or {}).get('quando') or 'oggi'
    chiede = (intento or {}).get('chiede') or 'generico'
    unita = attrs.get('temperature_unit') or '°C'
    ora_txt = None
    if stato not in (None, '', 'unknown', 'unavailable'):
        ora_txt = 'Adesso fuori: %s' % _cond(stato)
        t = _gradi(attrs.get('temperature'))
        if t is not None:
            ora_txt += ', %s %s' % (t, unita)
        u = _gradi(attrs.get('humidity'))
        if u is not None:
            ora_txt += ', umidità %s%%' % u
        v = _gradi(attrs.get('wind_speed'))
        if v is not None and _n(attrs.get('wind_speed')) >= 20:
            ora_txt += ', vento %s %s' % (v, attrs.get('wind_speed_unit') or 'km/h')
        ora_txt += '.'
    if q == 'ora' or not prev:
        if not ora_txt:
            return 'L\'entità meteo di Home Assistant non mi dà dati in questo momento.'
        return ora_txt + ('' if prev or q == 'ora' else ' Le previsioni non sono disponibili.')

    def scelta(giorni):
        return [(g, f) for g, f in prev if g in giorni]
    if q == 'domani':
        sel = scelta({oggi + timedelta(days=1)})
    elif q == 'dopodomani':
        sel = scelta({oggi + timedelta(days=2)})
    elif q == 'weekend':
        sel = [(g, f) for g, f in prev if g.weekday() >= 5][:2]
    elif q == 'settimana':
        sel = prev[:7]
    else:
        sel = scelta({oggi})
    if not sel:
        return (ora_txt or 'Non ho la previsione per quel giorno.')
    if chiede == 'pioggia':
        pioggia = [(g, f) for g, f in sel if f.get('condition') in PIOGGIA or (_n(f.get('precipitation_probability')) or 0) >= 50]
        if not pioggia:
            return 'No, %s non è prevista pioggia.' % ('oggi' if q == 'oggi' else 'nel periodo' if len(sel) > 1 else _nome_giorno(sel[0][0], oggi))
        return 'Sì. ' + '; '.join(_riga(f, _nome_giorno(g, oggi)) for g, f in pioggia) + '.'
    if chiede == 'neve':
        neve = [(g, f) for g, f in sel if f.get('condition') in NEVE]
        if not neve:
            return 'No, neve non prevista.'
        return 'Sì. ' + '; '.join(_riga(f, _nome_giorno(g, oggi)) for g, f in neve) + '.'
    righe = [_riga(f, _nome_giorno(g, oggi).capitalize()) for g, f in sel]
    testa = (ora_txt + '\n') if (q == 'oggi' and ora_txt) else ''
    return testa + '\n'.join(righe)
