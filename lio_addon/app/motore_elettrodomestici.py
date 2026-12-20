"""Motore elettrodomestici: rilevatori PURI su serie storiche (nessuna rete, nessun AppDaemon).

Le serie sono gia' state lette da Home Assistant: liste di (timestamp_epoch_secondi, valore_o_stato).
Ogni rilevatore restituisce una lista di rilievi {id, tipo, titolo, dettaglio, gravita 1-3, dati:{...}}.
Il motore NON comanda nulla: propone soltanto. I valori 'unavailable'/'unknown'/None sono ignorati.
"""
import statistics
from datetime import datetime

try:
    from zoneinfo import ZoneInfo
except ImportError:                                    # pragma: no cover
    ZoneInfo = None

STATI_NON_VALIDI = ('unavailable', 'unknown', 'none', '')
STATI_ON = ('on', 'open', 'opened', 'true')
STATI_OFF = ('off', 'closed', 'close', 'false')
PRESENTI = ('home', 'on')
ASSENTI = ('not_home', 'off', 'away')
DURATA_MIN_CICLO_MIN = 10


# ------------------------------------------------------------------ utilita'

def _ts(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _stato(v):
    """Stato testuale normalizzato, oppure None se non valido."""
    if v is None:
        return None
    s = str(v).strip().lower()
    return None if s in STATI_NON_VALIDI else s


def _numero(v):
    """Valore numerico, oppure None se non valido (stati testuali, bool, NaN compresi)."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, str) and v.strip().lower() in STATI_NON_VALIDI:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x or x in (float('inf'), float('-inf')) else x


def _pulisci(serie, conv):
    """Serie ordinata di (ts, valore convertito), scartando punti non validi."""
    out = []
    for p in serie or []:
        try:
            t, v = p
        except (TypeError, ValueError):
            continue
        t = _ts(t)
        v = conv(v)
        if t is None or v is None:
            continue
        out.append((t, v))
    out.sort(key=lambda x: x[0])
    return out


def _da_quando(serie, vero):
    """Inizio dell'ultima serie continua di stati per cui `vero(stato)` e' True (None se ora e' falso)."""
    inizio = None
    for t, v in serie:
        if vero(v):
            if inizio is None:
                inizio = t
        else:
            inizio = None
    return inizio


def _intervalli_veri(serie, adesso, vero):
    """Intervalli (inizio, fine, ancora_in_corso) in cui lo stato e' vero; l'ultimo arriva fino ad `adesso`."""
    out, inizio = [], None
    for t, v in serie:
        if vero(v):
            if inizio is None:
                inizio = t
        elif inizio is not None:
            out.append((inizio, t, False))
            inizio = None
    if inizio is not None:
        out.append((inizio, max(adesso, inizio), True))
    return out


def _fmt_durata(sec):
    m = int(round(sec / 60.0))
    if m < 60:
        return '%d min' % m
    h, r = divmod(m, 60)
    return '%d h %02d min' % (h, r) if r else '%d h' % h


def _rilievo(id_, tipo, titolo, dettaglio, gravita, dati):
    return {'id': id_, 'tipo': tipo, 'titolo': titolo, 'dettaglio': dettaglio,
            'gravita': max(1, min(3, int(gravita))), 'dati': dati}


def _vero_on(v):
    return v in STATI_ON


# ------------------------------------------------------------------ 1) porta aperta

def porta_aperta_a_lungo(serie_on_off, adesso, soglia_min=3):
    """Porta (es. frigo) aperta da piu' di `soglia_min` minuti ora, o aperture lunghe nelle ultime 24 ore."""
    serie = _pulisci(serie_on_off, _stato)
    adesso = float(adesso)
    soglia = soglia_min * 60.0
    out = []
    for inizio, fine, in_corso in _intervalli_veri(serie, adesso, _vero_on):
        if in_corso:
            durata = adesso - inizio
            if durata > soglia:
                grave = 3 if durata > soglia * 3 else 2
                out.append(_rilievo(
                    'porta_aperta_ora:%d' % inizio, 'porta_aperta_ora', 'Porta aperta da %s' % _fmt_durata(durata),
                    'La porta e\' aperta da %s (soglia %d min). Chiudila per non sprecare freddo.' % (_fmt_durata(durata), soglia_min),
                    grave, {'inizio': inizio, 'durata_s': durata, 'soglia_min': soglia_min}))
            continue
        if fine < adesso - 86400:
            continue
        durata = fine - inizio
        if durata > soglia:
            out.append(_rilievo(
                'porta_apertura_lunga:%d' % inizio, 'porta_apertura_lunga',
                'Apertura lunga della porta (%s)' % _fmt_durata(durata),
                'Nelle ultime 24 ore la porta e\' rimasta aperta per %s.' % _fmt_durata(durata),
                1 if durata <= soglia * 3 else 2, {'inizio': inizio, 'fine': fine, 'durata_s': durata, 'soglia_min': soglia_min}))
    return out


# ------------------------------------------------------------------ 2) ciclo terminato

def _cicli(serie, adesso, soglia_w, quiete_s):
    """Cicli (inizio, fine, energia_wh, in_corso): potenza sopra soglia, unita se la pausa e' < quiete."""
    attivi = []
    for i, (t, w) in enumerate(serie):
        fine = serie[i + 1][0] if i + 1 < len(serie) else max(adesso, t)
        if w > soglia_w and fine > t:
            attivi.append([t, fine, w])
    gruppi = []
    for t0, t1, w in attivi:
        if gruppi and t0 - gruppi[-1]['fine'] < quiete_s:
            gruppi[-1]['fine'] = t1
        else:
            gruppi.append({'inizio': t0, 'fine': t1})
    # energia (Wh) sull'intero ciclo, pause sotto soglia comprese
    for g in gruppi:
        g['wh'] = 0.0
    for i, (t, w) in enumerate(serie):
        fine = serie[i + 1][0] if i + 1 < len(serie) else max(adesso, t)
        for g in gruppi:
            a, b = max(t, g['inizio']), min(fine, g['fine'])
            if b > a:
                g['wh'] += w * (b - a) / 3600.0
    return [(g['inizio'], g['fine'], g['wh'], g['fine'] >= adesso) for g in gruppi]


def ciclo_terminato(serie_potenza, adesso, soglia_w=5, quiete_min=3, attesa_min=30):
    """Riconosce l'ultimo ciclo (potenza > soglia per almeno 10 minuti) finito da piu' di `attesa_min` minuti."""
    serie = _pulisci(serie_potenza, _numero)
    adesso = float(adesso)
    cicli = [c for c in _cicli(serie, adesso, soglia_w, quiete_min * 60.0)
             if c[1] - c[0] >= DURATA_MIN_CICLO_MIN * 60]
    if not cicli:
        return []
    inizio, fine, wh, in_corso = cicli[-1]
    if in_corso:
        return []
    attesa = adesso - fine
    if attesa <= attesa_min * 60:
        return []
    durata = fine - inizio
    return [_rilievo(
        'ciclo_terminato:%d' % fine, 'ciclo_terminato', 'Ciclo finito: bucato da ritirare?',
        'Il ciclo e\' finito da %s (durata %s, circa %.2f kWh). Se e\' la lavatrice, il bucato e\' ancora dentro.'
        % (_fmt_durata(attesa), _fmt_durata(durata), wh / 1000.0),
        2 if attesa >= 120 * 60 else 1,
        {'inizio': inizio, 'fine': fine, 'durata_s': durata, 'energia_kwh': round(wh / 1000.0, 3),
         'attesa_s': attesa, 'attesa_min': attesa_min})]


# ------------------------------------------------------------------ 3) consumo di fondo

def minimo_notturno(serie_potenza_notte, tz='Europe/Rome'):
    """Mediana (W) dei campioni tra le 01:00 e le 05:00 locali, o None se non ce ne sono."""
    zona = ZoneInfo(tz) if (ZoneInfo and isinstance(tz, str)) else tz
    valori = []
    for t, w in _pulisci(serie_potenza_notte, _numero):
        if 1 <= datetime.fromtimestamp(t, zona).hour < 5:
            valori.append(w)
    return statistics.median(valori) if valori else None


def consumo_di_fondo(serie_potenza_notte, storico_notti, tz='Europe/Rome', min_notti=3,
                     soglia_perc=40.0, soglia_w=50.0):
    """Segnala se il consumo minimo notturno supera la media delle notti precedenti (>40% e >= 50 W).

    `storico_notti`: lista dei minimi notturni (W) delle notti precedenti."""
    minimo = minimo_notturno(serie_potenza_notte, tz)
    if minimo is None:
        return []
    storico = [x for x in (_numero(v) for v in storico_notti or []) if x is not None]
    if len(storico) < min_notti:
        return []
    media = sum(storico) / len(storico)
    diff = minimo - media
    if diff < soglia_w or minimo <= media * (1 + soglia_perc / 100.0):
        return []
    perc = diff / media * 100.0 if media > 0 else None
    testo_perc = ' (+%d%%)' % round(perc) if perc is not None else ''
    return [_rilievo(
        'consumo_di_fondo', 'consumo_di_fondo', 'Consumo notturno piu\' alto del solito',
        'Di notte (01:00-05:00) la casa consuma %d W, contro una media di %d W nelle ultime %d notti%s. '
        'Qualcosa resta acceso o assorbe piu\' del normale.' % (round(minimo), round(media), len(storico), testo_perc),
        3 if diff >= 150 else 2,
        {'minimo_w': round(minimo, 1), 'media_w': round(media, 1), 'differenza_w': round(diff, 1),
         'percentuale': round(perc, 1) if perc is not None else None, 'notti': len(storico)})]


# ------------------------------------------------------------------ 4) carico a casa vuota

def carico_acceso_a_casa_vuota(serie_potenza, presenza_serie, soglia_w, adesso=None, minuti=30):
    """Carico oltre soglia per tutta la finestra mentre nessuno e' in casa da piu' di `minuti` minuti."""
    pot = _pulisci(serie_potenza, _numero)
    pres = _pulisci(presenza_serie, _stato)
    if not pot or not pres:
        return []
    adesso = float(adesso) if adesso is not None else max(pot[-1][0], pres[-1][0])
    if pres[-1][1] not in ASSENTI:
        return []
    assente_da = _da_quando(pres, lambda s: s in ASSENTI)
    if assente_da is None or adesso - assente_da <= minuti * 60:
        return []
    inizio_fin = adesso - minuti * 60
    prima = [w for t, w in pot if t <= inizio_fin]
    campioni = ([prima[-1]] if prima else []) + [w for t, w in pot if inizio_fin < t <= adesso]
    if not campioni or any(w <= soglia_w for w in campioni):
        return []
    attuale = pot[-1][1]
    return [_rilievo(
        'carico_casa_vuota:%d' % assente_da, 'carico_casa_vuota', 'Carico acceso a casa vuota',
        'Nessuno e\' in casa da %s e c\'e\' un carico da %d W (soglia %d W).'
        % (_fmt_durata(adesso - assente_da), round(attuale), round(soglia_w)),
        3 if attuale >= 1000 else 2,
        {'potenza_w': round(attuale, 1), 'soglia_w': soglia_w, 'assente_da': assente_da, 'assente_s': adesso - assente_da})]


# ------------------------------------------------------------------ 5) clima con finestra aperta

def clima_con_finestra_aperta(serie_clima_stato, serie_finestra_on_off, adesso, minuti=10):
    """Clima acceso (stato non 'off') con la finestra aperta da piu' di `minuti` minuti."""
    clima = _pulisci(serie_clima_stato, _stato)
    fin = _pulisci(serie_finestra_on_off, _stato)
    adesso = float(adesso)
    da_clima = _da_quando(clima, lambda s: s not in STATI_OFF)
    da_fin = _da_quando(fin, _vero_on)
    if da_clima is None or da_fin is None:
        return []
    insieme = adesso - max(da_clima, da_fin)
    if insieme <= minuti * 60:
        return []
    return [_rilievo(
        'clima_finestra_aperta:%d' % max(da_clima, da_fin), 'clima_finestra_aperta',
        'Clima acceso con la finestra aperta',
        'Il clima e\' in funzione (%s) e la finestra e\' aperta da %s: si disperde energia.' % (clima[-1][1], _fmt_durata(insieme)),
        3 if insieme > minuti * 60 * 3 else 2,
        {'clima_stato': clima[-1][1], 'finestra_aperta_da': da_fin, 'insieme_s': insieme, 'minuti': minuti})]


# ------------------------------------------------------------------ 6) sensore che non misura

def sensore_che_non_misura(serie_valori, giorni, adesso, min_aggiornamenti=20):
    """Sensore con pochissimi aggiornamenti o valore sempre identico in `giorni` giorni: forse e' solo un'impostazione."""
    if not serie_valori:
        return []
    adesso = float(adesso)
    da = adesso - giorni * 86400.0
    valori = [v for t, v in _pulisci(serie_valori, _numero) if da <= t <= adesso]
    n = len(valori)
    pochi = n < min_aggiornamenti
    identico = n >= 2 and len(set(valori)) == 1
    if not pochi and not identico:
        return []
    motivi = []
    if pochi:
        motivi.append('solo %d aggiornamenti validi in %d giorni (ne servono almeno %d)' % (n, giorni, min_aggiornamenti))
    if identico:
        motivi.append('il valore e\' sempre %g' % valori[0])
    return [_rilievo(
        'sensore_non_misura', 'sensore_non_misura', 'Il sensore forse non misura davvero',
        'Probabilmente e\' solo un\'impostazione e non una misura reale: %s.' % '; '.join(motivi),
        2 if (pochi and identico) else 1,
        {'aggiornamenti': n, 'giorni': giorni, 'min_aggiornamenti': min_aggiornamenti,
         'valore_costante': valori[0] if identico else None})]
