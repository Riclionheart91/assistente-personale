"""Controlli extra sulla casa (plugin di api_controlli): materiali di consumo del robot e consumi anomali.

Sola lettura: l'azione e' sempre una nota (mai premere i button.*reset*). Logica pura in funzioni testabili; le letture
passano da accessori sostituibili nei test (_leggi_stato / _leggi_storia)."""
import statistics
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

FUSO = 'Europe/Rome'

# Materiali di consumo del robot: (entita', nome, vita utile in ore del ricambio nuovo). Le entita' sono i contatori
# "tempo rimanente" di Roborock. I button.*reset* NON si toccano mai: qui si legge soltanto.
ROBOT_RICAMBI = [
    ('sensor.soggiorno_s7_maxv_tempo_di_filtraggio_rimanente', 'Filtro del robot', 150),
    ('sensor.soggiorno_s7_maxv_tempo_residuo_del_sensore', 'Sensori del robot', 30),
    ('sensor.soggiorno_s7_maxv_tempo_residuo_della_spazzola_laterale', 'Spazzola laterale del robot', 200),
    ('sensor.soggiorno_s7_maxv_tempo_residuo_della_spazzola_principale', 'Spazzola principale del robot', 300),
    ('sensor.s7_maxv_dock_maintenance_brush_time_left', 'Spazzola della base', 300),
    ('sensor.s7_maxv_dock_strainer_time_left', 'Filtro a rete della base', 150),
]

# Consumo totale di casa: (entita' energia cumulativa, nome, fattore per portare il valore in kWh). VUOTA: in Home Assistant
# oggi non c'e' un contatore generale (ci sono solo energie dei singoli dispositivi: Shelly, clima, scaldabagno). Se un
# giorno ci sara' un contatore, basta aggiungere la riga, ad esempio: ('sensor.contatore_energia_totale', 'Casa', 1).
CONSUMO_TOTALE = []
CONSUMO_GIORNI = 14
CONSUMO_MIN_GIORNI = 5   # giorni minimi di storia per fidarsi della mediana

CATALOGO = [
    {'id': 'robot_ricambi', 'nome': 'Ricambi del robot da sostituire', 'area': 'elettrodomestici', 'attivo': True,
     'descrizione': 'Filtri e spazzole del robot aspirapolvere quasi esauriti: ti ricorda di ordinare il ricambio.',
     'soglie': [('percentuale', 'Vita residua sotto', 10, 1, 50, '%'),
                ('ore', 'Ore residue sotto', 5, 1, 50, 'h')]},
    {'id': 'consumo_giornaliero', 'nome': 'Consumo giornaliero anomalo', 'area': 'energia', 'attivo': True,
     'descrizione': 'Confronta il consumo di ieri con la mediana degli ultimi 14 giorni.',
     'soglie': [('percentuale', 'Aumento rispetto al solito', 40, 20, 300, '%'),
                ('watt', 'Watt medi minimi di scarto', 100, 20, 1000, 'W')]},
]


# ----- logica pura -----------------------------------------------------------------------------------------------
def _numero(v):
    try:
        x = float(str(v).replace(',', '.'))
    except (TypeError, ValueError):
        return None
    return x if x == x and x not in (float('inf'), float('-inf')) else None


def ore_residue(stato, unita):
    """Valore dello stato -> ore (unita' h, min, s, d). None se non numerico o unita' sconosciuta."""
    x = _numero(stato)
    if x is None:
        return None
    f = {'h': 1.0, 'hr': 1.0, 'min': 1 / 60.0, 'm': 1 / 60.0, 's': 1 / 3600.0, 'd': 24.0}.get(str(unita or 'h').strip().lower())
    return None if f is None else x * f


def ricambi_da_sostituire(letture, percentuale=10, ore=5):
    """letture: [(nome, ore_residue|None, vita_ore)]. Ritorna rilievi (uno per ricambio sotto soglia)."""
    out = []
    for nome, res, vita in letture:
        if res is None:
            continue
        pct = 100.0 * res / vita if vita else None
        if res > ore and (pct is None or pct > percentuale):
            continue
        scaduto = res <= 0
        det = ('Il materiale di consumo e\' esaurito.' if scaduto else
               'Restano circa %d ore%s.' % (round(res), ' (%d%%)' % round(pct) if pct is not None else ''))
        out.append({'tipo': 'robot_ricambio', 'titolo': '%s: ordina il ricambio' % nome, 'gravita': 2 if scaduto else 1,
                    'dettaglio': det + ' Ordina il ricambio e sostituiscilo; poi azzera il contatore dall\'app del robot.'})
    return out


def consumi_giornalieri(serie, tz=FUSO):
    """serie [(epoch, kWh cumulativi)] -> {data_locale: kWh del giorno} sommando i salti positivi (i reset si ignorano)."""
    zona = ZoneInfo(tz) if ZoneInfo else timezone.utc
    pts = sorted((t, v) for t, v in serie if v is not None)
    out = {}
    for (_t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if v1 >= v0:
            d = datetime.fromtimestamp(t1, zona).date()
            out[d] = out.get(d, 0.0) + (v1 - v0)
    return out


def consumo_anomalo(giorni, ieri, percentuale=40, watt=100, min_giorni=CONSUMO_MIN_GIORNI):
    """giorni {data: kWh}; ieri = data del giorno completo da valutare. Ritorna (kWh_ieri, mediana, scarto_W) se anomalo."""
    if ieri not in giorni:
        return None
    prec = [v for d, v in giorni.items() if d < ieri and v > 0]
    if len(prec) < min_giorni:
        return None
    med = statistics.median(prec)
    x = giorni[ieri]
    scarto_w = (x - med) * 1000.0 / 24.0
    if med > 0 and x > med * (1 + percentuale / 100.0) and scarto_w >= watt:
        return x, med, scarto_w
    return None


# ----- letture (sostituibili nei test) ---------------------------------------------------------------------------
def _leggi_stato(app, eid):
    """(stato, unita') di un'entita'; (None, None) se non leggibile."""
    try:
        v = app.get_state(eid, attribute='all')
    except Exception:
        try:
            v = app.get_state(eid)
        except Exception:
            return None, None
    if isinstance(v, dict):
        return v.get('state'), (v.get('attributes') or {}).get('unit_of_measurement')
    return v, None


def _leggi_storia(app, eid, giorni):
    """[(epoch, valore float)] dalla storia; [] se non leggibile."""
    try:
        storia = app.get_history(entity_id=eid, days=giorni)
    except Exception:
        return []
    righe = storia[0] if storia and isinstance(storia[0], list) else (storia or [])
    out = []
    for r in righe:
        if not isinstance(r, dict):
            continue
        try:
            d = datetime.fromisoformat(str(r.get('last_changed') or r.get('last_updated')).replace('Z', '+00:00'))
        except ValueError:
            continue
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        x = _numero(r.get('state'))
        if x is not None:
            out.append((d.timestamp(), x))
    return out


def rilievi(app, adesso, attivi):
    out = []
    s = attivi.get('robot_ricambi')
    if s is not None:
        letture = []
        for eid, nome, vita in ROBOT_RICAMBI:
            st, un = _leggi_stato(app, eid)
            letture.append((nome, ore_residue(st, un), vita))
        for r in ricambi_da_sostituire(letture, s.get('percentuale', 10), s.get('ore', 5)):
            out.append(dict(r, controllo='robot_ricambi', dominio='casa', fonte='Materiali di consumo del robot'))
    s = attivi.get('consumo_giornaliero')
    if s is not None:
        zona = ZoneInfo(FUSO) if ZoneInfo else timezone.utc
        ieri = (adesso.astimezone(zona) - timedelta(days=1)).date()
        for eid, nome, fattore in CONSUMO_TOTALE:
            serie = [(t, v * fattore) for t, v in _leggi_storia(app, eid, CONSUMO_GIORNI + 2)]
            r = consumo_anomalo(consumi_giornalieri(serie), ieri, s.get('percentuale', 40), s.get('watt', 100))
            if r:
                x, med, w = r
                out.append({'controllo': 'consumo_giornaliero', 'dominio': 'casa', 'tipo': 'consumo_giornaliero',
                            'titolo': 'Consumo di ieri sopra il solito (%s)' % nome, 'gravita': 1,
                            'fonte': 'Consumi della casa',
                            'dettaglio': 'Ieri %.1f kWh contro una mediana di %.1f kWh negli ultimi %d giorni (circa %d W in piu\' in media).'
                                         % (x, med, CONSUMO_GIORNI, round(w))})
    return out
