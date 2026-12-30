"""Controlli di sistema (plugin di api_controlli, dominio 'sistema'): batterie scariche, dispositivi offline, backup fermi.

Sola lettura. Logica pura in funzioni testabili; le letture passano da accessori sostituibili nei test."""
import json
from datetime import datetime, timedelta, timezone

DOMINIO = 'sistema'
MAX_ELENCO = 15   # tetto di nomi nei dettagli di un rilievo raggruppato

# Entita' HA dei backup automatici (timestamp ISO). Se non esistono, si guarda solo la copia locale dell'app.
BACKUP_HA = 'sensor.backup_last_successful_automatic_backup'
# Domini che contano per "offline" (gli altri, come media_player o device_tracker, sono spesso spenti di proposito).
DOMINI_OFFLINE = ('sensor', 'binary_sensor', 'light', 'switch', 'climate', 'cover', 'vacuum', 'lock', 'fan', 'camera')
INDISPONIBILI = ('unavailable',)

CATALOGO = [
    {'id': 'batterie_scariche', 'nome': 'Batterie dei sensori scariche', 'area': 'sistema', 'attivo': True,
     'descrizione': 'Sensori con la batteria sotto soglia: ti dico quali cambiare.',
     'soglie': [('percentuale', 'Batteria sotto', 15, 5, 50, '%')]},
    {'id': 'dispositivi_offline', 'nome': 'Dispositivi offline', 'area': 'sistema', 'attivo': True,
     'descrizione': 'Dispositivi non raggiungibili da molte ore (un solo avviso con l\'elenco).',
     'soglie': [('ore', 'Ore offline', 24, 2, 168, 'h')]},
    {'id': 'backup_fermi', 'nome': 'Copie di sicurezza ferme', 'area': 'sistema', 'attivo': True,
     'descrizione': 'L\'ultima copia riuscita (dell\'app o di Home Assistant) e\' troppo vecchia.',
     'soglie': [('giorni', 'Giorni dall\'ultima copia', 3, 1, 30, 'giorni')]},
    {'id': 'archivio_smb', 'nome': 'Archivio in rete (SMB)', 'area': 'sistema', 'attivo': True,
     'descrizione': 'Poco spazio libero sulla condivisione del Raspberry, o condivisione che non risponde da piu\' di un\'ora.',
     'soglie': [('percentuale', 'Spazio libero sotto', 10, 1, 50, '%'), ('ore', 'Ore senza risposta', 1, 1, 72, 'h')]},
]


def _numero(v):
    try:
        return float(str(v).replace(',', '.'))
    except (TypeError, ValueError):
        return None


def _epoch(v):
    try:
        d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def _nome(e):
    return str((e.get('attributes') or {}).get('friendly_name') or e.get('entity_id') or '?')


def _elenco(nomi):
    nomi = sorted(set(nomi))
    t = ', '.join(nomi[:MAX_ELENCO])
    return t + (' e altri %d' % (len(nomi) - MAX_ELENCO) if len(nomi) > MAX_ELENCO else '')


# ----- logica pura -----------------------------------------------------------------------------------------------
def batterie_scariche(entita, soglia=15):
    """entita: [{entity_id,state,attributes}]. Solo sensor.* con device_class battery, valore numerico < soglia (escluso unavailable)."""
    bassi = []
    for e in entita:
        eid = str(e.get('entity_id') or '')
        a = e.get('attributes') or {}
        if not eid.startswith('sensor.') or a.get('device_class') != 'battery':
            continue
        v = _numero(e.get('state'))
        if v is None or not 0 <= v < soglia:
            continue
        bassi.append((v, _nome(e)))
    if not bassi:
        return []
    bassi.sort()
    elenco = ', '.join('%s (%d%%)' % (n, round(v)) for v, n in bassi[:MAX_ELENCO])
    titolo = 'Batteria scarica: %s' % bassi[0][1] if len(bassi) == 1 else '%d batterie scariche' % len(bassi)
    return [{'tipo': 'batterie_scariche', 'titolo': titolo, 'gravita': 2 if bassi[0][0] <= 5 else 1,
             'dettaglio': 'Da cambiare: %s.' % elenco + (' E altre %d.' % (len(bassi) - MAX_ELENCO) if len(bassi) > MAX_ELENCO else '')}]


def dispositivi_offline(entita, adesso, ore=24):
    """Entita' 'unavailable' da piu' di `ore` ore (da last_changed). Un unico rilievo raggruppato."""
    limite = adesso.timestamp() - ore * 3600
    nomi = []
    for e in entita:
        eid = str(e.get('entity_id') or '')
        a = e.get('attributes') or {}
        if eid.split('.')[0] not in DOMINI_OFFLINE or e.get('state') not in INDISPONIBILI:
            continue
        if a.get('restored') or a.get('disabled'):   # entita' ripristinate/disabilitate: non sono dispositivi veri
            continue
        t = _epoch(e.get('last_changed'))
        if t is None or t > limite:
            continue
        nomi.append(_nome(e))
    if not nomi:
        return []
    n = len(set(nomi))
    return [{'tipo': 'dispositivi_offline', 'titolo': '%d dispositivi offline' % n if n > 1 else '1 dispositivo offline', 'gravita': 1,
             'dettaglio': 'Non raggiungibili da oltre %d ore: %s.' % (ore, _elenco(nomi))}]


def backup_fermi(ultime, adesso, giorni=3):
    """ultime: {'origine': epoch|None}. Segnala le origini la cui ultima copia riuscita e' piu' vecchia di `giorni`
    (un solo rilievo). Le origini non leggibili (None) si ignorano: non si sa."""
    vecchie = sorted((k, (adesso.timestamp() - t) / 86400.0) for k, t in ultime.items()
                     if t is not None and (adesso.timestamp() - t) / 86400.0 > giorni)
    if not vecchie:
        return []
    peggio = int(max(e for _k, e in vecchie))
    return [{'tipo': 'backup_fermi', 'titolo': 'Copia di sicurezza ferma da %d giorni' % peggio, 'gravita': 2,
             'dettaglio': 'Ultima copia riuscita oltre la soglia di %d giorni: %s. Controlla che il backup notturno giri.'
                          % (giorni, ', '.join('%s %d giorni fa' % (k, int(e)) for k, e in vecchie))}]


# ----- letture (sostituibili nei test) ---------------------------------------------------------------------------
def _leggi_entita(app):
    """Tutte le entita' come lista di {entity_id,state,attributes,last_changed}. [] se non leggibile."""
    try:
        tutto = app.get_state() or {}
    except Exception:
        return []
    return [{'entity_id': k, 'state': (v or {}).get('state'), 'attributes': (v or {}).get('attributes') or {},
             'last_changed': (v or {}).get('last_changed')} for k, v in tutto.items() if isinstance(v, dict)]


def _ultimo_backup_app(app):
    """Epoch dell'ultima copia locale riuscita (zip piu' recente nella cartella dati) e dell'ultimo invio MEGA riuscito."""
    out = {}
    try:
        import backup
        base = (getattr(app, 'assistant', None) or app)._dir_dati()  # la cartella dati la conosce l'Assistant
        if base:
            u = backup.stato(base).get('ultima')
            if u:
                out['copia locale'] = _epoch(u + 'T23:59:59+00:00')
    except Exception:
        pass
    return out


def _ultimo_backup_ha(app):
    try:
        v = app.get_state(BACKUP_HA)
        v = v if isinstance(v, str) else (v or {}).get('state')
    except Exception:
        return None
    return _epoch(v)


def archivio_smb(app, adesso, soglia_perc=10, ore=1):
    """Spazio e raggiungibilita' dell'archivio in rete. Sola lettura sulla condivisione; ricorda in kv quando ha risposto l'ultima volta.
    Nessuna cartella configurata ne' trovata: niente da dire."""
    import json
    import archivio_smb as smb
    sorgente = app if hasattr(app, '_smb_percorso') else getattr(app, 'assistant', None)   # l'app di AppDaemon o il motore
    if sorgente is None or not hasattr(sorgente, '_smb_percorso'):
        return []
    p, _orig, ok = sorgente._smb_percorso()
    if not p:
        return []
    perc = None
    if ok:
        _k, sp = smb.con_timeout(lambda: smb.spazio(p))
        perc = sp['libero_perc'] if sp else None
    try:
        stato = json.loads(sorgente.db.kv_get('archivio_smb_monitor') or '{}')
    except ValueError:
        stato = {}
    out, nuovo = smb.valuta(bool(ok), perc, adesso.timestamp(), stato, soglia_perc, ore)
    sorgente.db.kv_set('archivio_smb_monitor', json.dumps(nuovo))
    return out


def rilievi(app, adesso, attivi):
    out = []

    def agg(r, ctl):
        out.extend(dict(x, controllo=ctl, dominio=DOMINIO, fonte='Controlli di sistema') for x in r)
    entita = None
    if 'batterie_scariche' in attivi or 'dispositivi_offline' in attivi:
        entita = _leggi_entita(app)
    if 'batterie_scariche' in attivi:
        agg(batterie_scariche(entita, attivi['batterie_scariche'].get('percentuale', 15)), 'batterie_scariche')
    if 'dispositivi_offline' in attivi:
        agg(dispositivi_offline(entita, adesso, attivi['dispositivi_offline'].get('ore', 24)), 'dispositivi_offline')
    if 'backup_fermi' in attivi:
        ultime = _ultimo_backup_app(app)
        ha = _ultimo_backup_ha(app)
        if ha is not None:
            ultime['Home Assistant'] = ha
        agg(backup_fermi(ultime, adesso, attivi['backup_fermi'].get('giorni', 3)), 'backup_fermi')
    if 'archivio_smb' in attivi:
        try:
            agg(archivio_smb(app, adesso, attivi['archivio_smb'].get('percentuale', 10), attivi['archivio_smb'].get('ore', 1)), 'archivio_smb')
        except Exception:
            pass
    return out
