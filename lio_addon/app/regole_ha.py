"""Regole di Home Assistant create e lette da Lio: logica PURA (nessuna rete, nessun Home Assistant).

Principio: il modello (o l'utente) descrive una regola in una struttura JSON piccola e CHIUSA; qui la si valida riga per riga
(chiavi ammesse, tipi, limiti, entita' esistenti e consentite) e solo DOPO la si traduce in una automazione di Home Assistant.
Mai YAML libero, mai template, mai servizi fuori elenco. Serrature, allarmi, garage, cancelli, telecamere: esclusi.

Struttura (tutte le chiavi sono in italiano):
  {alias, trigger, condizioni: [..], azioni: [..]}
  trigger:   {tipo: orario, ora: 'HH:MM', giorni?: [lun..dom]}
             {tipo: stato, entita, a, per_minuti?}
             {tipo: soglia, entita, sopra | sotto, per_minuti?}
             {tipo: presenza, entita (person.*), evento: arriva | parte}
  condizioni: {tipo: orario, dopo?, prima?} | {tipo: giorni, giorni} | {tipo: stato, entita, valore} | {tipo: presenza, entita, chi: casa | fuori}
  azioni:    {tipo: luce, entita, comando: accendi | spegni, luminosita?}
             {tipo: clima, entita, comando: imposta | spegni, temperatura?}
             {tipo: tapparella, entita, comando: apri | chiudi | posizione, posizione?}
             {tipo: notifica, messaggio}
             {tipo: robot, entita, comando: avvia}
"""
import json
import re
import unicodedata

PREFISSO_ID = 'lio_'                     # Lio modifica SOLO le automazioni il cui id inizia cosi'
MAX_CONDIZIONI = 3
MAX_AZIONI = 4
GIORNI = ('lun', 'mar', 'mer', 'gio', 'ven', 'sab', 'dom')
GIORNI_HA = dict(zip(GIORNI, ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')))
GIORNI_IT = dict(zip(GIORNI, ('lunedì', 'martedì', 'mercoledì', 'giovedì', 'venerdì', 'sabato', 'domenica')))
GIORNI_DA_HA = {v: k for k, v in GIORNI_HA.items()}

DOM_TRIGGER_STATO = ('binary_sensor', 'sensor', 'person', 'device_tracker', 'light', 'switch', 'cover', 'climate',
                     'input_boolean', 'media_player', 'vacuum')
DOM_TRIGGER_SOGLIA = ('sensor', 'input_number', 'counter')
DOM_CONSENTITI_DA_IMPOSTAZIONE = ('light', 'climate', 'cover')     # devono stare in Impostazioni > Casa
VIETATE_PAROLE = ('garage', 'cancello', 'portone', 'gate', 'serratur', 'lock', 'allarme', 'alarm', 'sirena', 'siren')
CLASSI_COVER_VIETATE = ('garage', 'gate', 'door')
AUTOMAZIONI_DELICATE = ('sicurezza', 'allarme', 'serratur', 'garage', 'sorveglianza', 'cancello', 'alarm', 'lock', 'camera')

STATI_AMMESSI = {'on', 'off', 'home', 'not_home', 'open', 'closed', 'opening', 'closing', 'playing', 'paused', 'idle', 'heat',
                 'cool', 'cleaning', 'docked', 'detected', 'clear', 'unavailable', 'true', 'false'}
STATI_IT = {'on': 'acceso', 'off': 'spento', 'home': 'a casa', 'not_home': 'fuori casa', 'open': 'aperto', 'closed': 'chiuso',
            'opening': 'in apertura', 'closing': 'in chiusura', 'playing': 'in riproduzione', 'paused': 'in pausa', 'idle': 'inattivo',
            'heat': 'in riscaldamento', 'cool': 'in raffrescamento', 'cleaning': 'in pulizia', 'docked': 'alla base',
            'detected': 'rilevato', 'clear': 'libero', 'unavailable': 'non disponibile', 'true': 'vero', 'false': 'falso'}

_RE_ENT = re.compile(r'^[a-z_]+\.[a-z0-9_]+$')
_RE_ORA = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?$')
_RE_TEMPLATE = re.compile(r'\{\{|\{%|\{#|<script|`')


class RegolaErrore(Exception):
    """Regola non valida: il messaggio e' gia' pronto per l'utente."""


def norm(s):
    s = unicodedata.normalize('NFD', str(s or '').lower())
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


class Ambiente:
    """Cio' che la validazione deve sapere della casa. `stati`: {entity_id: {'state', 'attributes'}};
    `consentite`: entita' abilitate in Impostazioni > Casa; `notifica`: l'UNICO servizio notify ammesso."""

    def __init__(self, stati=None, consentite=(), notifica='notify.mobile_app_rics_iphone'):
        self.stati = stati or {}
        self.consentite = set(consentite or ())
        self.notifica = notifica

    def esiste(self, eid):
        return eid in self.stati

    def nome(self, eid):
        a = (self.stati.get(eid) or {}).get('attributes') or {}
        return str(a.get('friendly_name') or eid)

    def classe(self, eid):
        return str((((self.stati.get(eid) or {}).get('attributes')) or {}).get('device_class') or '')


# ---------------------------------------------------------------- validazione

def _solo(d, ammesse, dove):
    if not isinstance(d, dict):
        raise RegolaErrore('%s: formato non valido.' % dove)
    extra = sorted(set(d) - set(ammesse))
    if extra:
        raise RegolaErrore('%s: campo non ammesso (%s).' % (dove, ', '.join(str(x)[:30] for x in extra)))


def _testo(v, dove, massimo, minimo=1):
    if not isinstance(v, str):
        raise RegolaErrore('%s: serve un testo.' % dove)
    t = re.sub(r'\s+', ' ', v).strip()
    if len(t) < minimo or len(t) > massimo:
        raise RegolaErrore('%s: lunghezza non valida (da %d a %d caratteri).' % (dove, minimo, massimo))
    if _RE_TEMPLATE.search(t):
        raise RegolaErrore('%s: non sono ammessi template o codice.' % dove)
    return t


def _numero(v, dove, lo, hi, intero=False):
    if isinstance(v, bool):
        raise RegolaErrore('%s: serve un numero.' % dove)
    if isinstance(v, str):
        try:
            v = float(v.replace(',', '.'))
        except ValueError:
            raise RegolaErrore('%s: serve un numero.' % dove)
    if not isinstance(v, (int, float)) or v != v:
        raise RegolaErrore('%s: serve un numero.' % dove)
    if v < lo or v > hi:
        raise RegolaErrore('%s: deve essere tra %s e %s.' % (dove, lo, hi))
    return int(round(v)) if intero else round(float(v), 1)


def _ora(v, dove):
    m = _RE_ORA.match(str(v or '').strip())
    if not m:
        raise RegolaErrore('%s: ora non valida (scrivi HH:MM).' % dove)
    return '%s:%s' % (m.group(1), m.group(2))


def _giorni(v, dove):
    if not isinstance(v, list) or not v:
        raise RegolaErrore('%s: indica almeno un giorno.' % dove)
    out = []
    for g in v:
        g = str(g or '').strip().lower()[:3]
        if g not in GIORNI:
            raise RegolaErrore('%s: giorno non valido.' % dove)
        if g not in out:
            out.append(g)
    return sorted(out, key=GIORNI.index)


def _entita(v, dove, env, domini, azione=False):
    e = str(v or '').strip().lower()
    if not _RE_ENT.match(e) or e.split('.')[0] not in domini:
        raise RegolaErrore('%s: entità non ammessa.' % dove)
    if not env.esiste(e):
        raise RegolaErrore('%s: non trovo «%s» in Home Assistant.' % (dove, e))
    if azione:
        blob = norm(e + ' ' + env.nome(e))
        if any(p in blob for p in VIETATE_PAROLE) or env.classe(e) in CLASSI_COVER_VIETATE:
            raise RegolaErrore('%s: non comando serrature, allarmi, garage, cancelli o porte.' % dove)
        if e.split('.')[0] in DOM_CONSENTITI_DA_IMPOSTAZIONE and e not in env.consentite:
            raise RegolaErrore('%s: «%s» non è tra le cose che mi hai permesso di comandare (Impostazioni > Casa).' % (dove, env.nome(e)))
    return e


def _valida_trigger(t, env):
    if not isinstance(t, dict):
        raise RegolaErrore('Trigger mancante.')
    tipo = t.get('tipo')
    if tipo == 'orario':
        _solo(t, ('tipo', 'ora', 'giorni'), 'Trigger orario')
        out = {'tipo': 'orario', 'ora': _ora(t.get('ora'), 'Trigger orario')}
        if t.get('giorni') is not None:
            out['giorni'] = _giorni(t['giorni'], 'Trigger orario')
        return out
    if tipo == 'stato':
        _solo(t, ('tipo', 'entita', 'a', 'per_minuti'), 'Trigger di stato')
        a = str(t.get('a') or '').strip().lower()
        if a not in STATI_AMMESSI:
            raise RegolaErrore('Trigger di stato: stato «%s» non ammesso.' % a[:20])
        out = {'tipo': 'stato', 'entita': _entita(t.get('entita'), 'Trigger di stato', env, DOM_TRIGGER_STATO), 'a': a}
        if t.get('per_minuti') not in (None, 0):
            out['per_minuti'] = _numero(t['per_minuti'], 'Trigger di stato (minuti)', 1, 180, True)
        return out
    if tipo == 'soglia':
        _solo(t, ('tipo', 'entita', 'sopra', 'sotto', 'per_minuti'), 'Trigger a soglia')
        if (t.get('sopra') is None) == (t.get('sotto') is None):
            raise RegolaErrore('Trigger a soglia: indica "sopra" oppure "sotto" (uno solo).')
        out = {'tipo': 'soglia', 'entita': _entita(t.get('entita'), 'Trigger a soglia', env, DOM_TRIGGER_SOGLIA)}
        k = 'sopra' if t.get('sopra') is not None else 'sotto'
        out[k] = _numero(t[k], 'Trigger a soglia (valore)', -50, 10000)
        if t.get('per_minuti') not in (None, 0):
            out['per_minuti'] = _numero(t['per_minuti'], 'Trigger a soglia (minuti)', 1, 180, True)
        return out
    if tipo == 'presenza':
        _solo(t, ('tipo', 'entita', 'evento'), 'Trigger di presenza')
        if t.get('evento') not in ('arriva', 'parte'):
            raise RegolaErrore('Trigger di presenza: "arriva" oppure "parte".')
        return {'tipo': 'presenza', 'entita': _entita(t.get('entita'), 'Trigger di presenza', env, ('person', 'device_tracker')),
                'evento': t['evento']}
    if tipo == 'sole':
        _solo(t, ('tipo', 'evento', 'scarto_min'), 'Trigger del sole')
        if t.get('evento') not in ('alba', 'tramonto'):
            raise RegolaErrore('Trigger del sole: "alba" oppure "tramonto".')
        return {'tipo': 'sole', 'evento': t['evento'], 'scarto_min': _numero(t.get('scarto_min') or 0, 'Trigger del sole (minuti)', -180, 180, True)}
    if tipo == 'casa':
        _solo(t, ('tipo', 'evento', 'per_minuti'), 'Trigger della casa')
        if t.get('evento') not in ('si_svuota', 'primo_rientro'):
            raise RegolaErrore('Trigger della casa: "si_svuota" oppure "primo_rientro".')
        if not env.esiste('zone.home'):
            raise RegolaErrore('Non vedo la zona «casa» in Home Assistant: non so chi è in casa.')
        out = {'tipo': 'casa', 'evento': t['evento']}
        if t.get('per_minuti') not in (None, 0):
            out['per_minuti'] = _numero(t['per_minuti'], 'Trigger della casa (minuti)', 1, 180, True)
        return out
    raise RegolaErrore('Tipo di trigger non ammesso: usa orario, stato, soglia, presenza, sole o casa.')


def _valida_condizione(c, env):
    if not isinstance(c, dict):
        raise RegolaErrore('Condizione non valida.')
    tipo = c.get('tipo')
    if tipo == 'orario':
        _solo(c, ('tipo', 'dopo', 'prima'), 'Condizione oraria')
        if not c.get('dopo') and not c.get('prima'):
            raise RegolaErrore('Condizione oraria: indica "dopo" e/o "prima".')
        out = {'tipo': 'orario'}
        for k in ('dopo', 'prima'):
            if c.get(k):
                out[k] = _ora(c[k], 'Condizione oraria')
        return out
    if tipo == 'giorni':
        _solo(c, ('tipo', 'giorni'), 'Condizione sui giorni')
        return {'tipo': 'giorni', 'giorni': _giorni(c.get('giorni'), 'Condizione sui giorni')}
    if tipo == 'stato':
        _solo(c, ('tipo', 'entita', 'valore'), 'Condizione di stato')
        v = str(c.get('valore') or '').strip().lower()
        if v not in STATI_AMMESSI:
            raise RegolaErrore('Condizione di stato: stato «%s» non ammesso.' % v[:20])
        return {'tipo': 'stato', 'entita': _entita(c.get('entita'), 'Condizione di stato', env, DOM_TRIGGER_STATO), 'valore': v}
    if tipo == 'presenza':
        _solo(c, ('tipo', 'entita', 'chi'), 'Condizione di presenza')
        if c.get('chi') not in ('casa', 'fuori'):
            raise RegolaErrore('Condizione di presenza: "casa" oppure "fuori".')
        return {'tipo': 'presenza', 'entita': _entita(c.get('entita'), 'Condizione di presenza', env, ('person', 'device_tracker')),
                'chi': c['chi']}
    if tipo == 'stagione':
        _solo(c, ('tipo', 'valore'), 'Condizione di stagione')
        if c.get('valore') not in ('inverno', 'estate'):
            raise RegolaErrore('Condizione di stagione: "inverno" oppure "estate".')
        return {'tipo': 'stagione', 'valore': c['valore']}
    if tipo == 'casa':
        _solo(c, ('tipo', 'chi'), 'Condizione della casa')
        if c.get('chi') not in ('qualcuno', 'nessuno'):
            raise RegolaErrore('Condizione della casa: "qualcuno" oppure "nessuno".')
        if not env.esiste('zone.home'):
            raise RegolaErrore('Non vedo la zona «casa» in Home Assistant: non so chi è in casa.')
        return {'tipo': 'casa', 'chi': c['chi']}
    if tipo == 'soglia':
        _solo(c, ('tipo', 'entita', 'sopra', 'sotto'), 'Condizione a soglia')
        if (c.get('sopra') is None) == (c.get('sotto') is None):
            raise RegolaErrore('Condizione a soglia: indica "sopra" oppure "sotto" (uno solo).')
        out = {'tipo': 'soglia', 'entita': _entita(c.get('entita'), 'Condizione a soglia', env, DOM_TRIGGER_SOGLIA)}
        k = 'sopra' if c.get('sopra') is not None else 'sotto'
        out[k] = _numero(c[k], 'Condizione a soglia (valore)', -50, 10000)
        return out
    raise RegolaErrore('Tipo di condizione non ammesso: usa orario, giorni, stato, presenza, stagione, casa o soglia.')


def _valida_azione(a, env):
    if not isinstance(a, dict):
        raise RegolaErrore('Azione non valida.')
    tipo = a.get('tipo')
    if tipo == 'luce':
        _solo(a, ('tipo', 'entita', 'comando', 'luminosita'), 'Azione luce')
        if a.get('comando') not in ('accendi', 'spegni'):
            raise RegolaErrore('Azione luce: "accendi" oppure "spegni".')
        out = {'tipo': 'luce', 'entita': _entita(a.get('entita'), 'Azione luce', env, ('light',), True), 'comando': a['comando']}
        if a.get('luminosita') is not None:
            if a['comando'] == 'spegni':
                raise RegolaErrore('Azione luce: la luminosità vale solo per "accendi".')
            out['luminosita'] = _numero(a['luminosita'], 'Azione luce (luminosità)', 1, 100, True)
        return out
    if tipo == 'clima':
        _solo(a, ('tipo', 'entita', 'comando', 'temperatura'), 'Azione clima')
        if a.get('comando') not in ('imposta', 'spegni'):
            raise RegolaErrore('Azione clima: "imposta" oppure "spegni".')
        out = {'tipo': 'clima', 'entita': _entita(a.get('entita'), 'Azione clima', env, ('climate',), True), 'comando': a['comando']}
        if a['comando'] == 'imposta':
            out['temperatura'] = _numero(a.get('temperatura'), 'Azione clima (temperatura)', 10, 30)
        elif a.get('temperatura') is not None:
            raise RegolaErrore('Azione clima: la temperatura vale solo per "imposta".')
        return out
    if tipo == 'tapparella':
        _solo(a, ('tipo', 'entita', 'comando', 'posizione'), 'Azione tapparella')
        if a.get('comando') not in ('apri', 'chiudi', 'posizione'):
            raise RegolaErrore('Azione tapparella: "apri", "chiudi" oppure "posizione".')
        out = {'tipo': 'tapparella', 'entita': _entita(a.get('entita'), 'Azione tapparella', env, ('cover',), True), 'comando': a['comando']}
        if a['comando'] == 'posizione':
            out['posizione'] = _numero(a.get('posizione'), 'Azione tapparella (posizione)', 0, 100, True)
        elif a.get('posizione') is not None:
            raise RegolaErrore('Azione tapparella: la posizione vale solo per "posizione".')
        return out
    if tipo == 'notifica':
        _solo(a, ('tipo', 'messaggio'), 'Azione notifica')
        return {'tipo': 'notifica', 'messaggio': _testo(a.get('messaggio'), 'Azione notifica', 160)}
    if tipo == 'robot':
        _solo(a, ('tipo', 'entita', 'comando'), 'Azione robot')
        if a.get('comando') != 'avvia':
            raise RegolaErrore('Azione robot: solo "avvia".')
        return {'tipo': 'robot', 'entita': _entita(a.get('entita'), 'Azione robot', env, ('vacuum',), True), 'comando': 'avvia'}
    raise RegolaErrore('Azione non ammessa: usa luce, clima, tapparella, notifica o robot.')


def valida(struttura, env):
    """Ritorna la struttura PULITA (solo chiavi ammesse, valori normalizzati) o solleva RegolaErrore."""
    if not isinstance(struttura, dict):
        raise RegolaErrore('La regola non è nel formato giusto.')
    _solo(struttura, ('alias', 'trigger', 'condizioni', 'azioni'), 'Regola')
    alias = _testo(struttura.get('alias'), 'Nome della regola', 80, 3)
    cond = struttura.get('condizioni') or []
    if not isinstance(cond, list) or len(cond) > MAX_CONDIZIONI:
        raise RegolaErrore('Al massimo %d condizioni.' % MAX_CONDIZIONI)
    az = struttura.get('azioni')
    if not isinstance(az, list) or not 1 <= len(az) <= MAX_AZIONI:
        raise RegolaErrore('Servono da 1 a %d azioni.' % MAX_AZIONI)
    return {'alias': alias, 'trigger': _valida_trigger(struttura.get('trigger'), env),
            'condizioni': [_valida_condizione(c, env) for c in cond], 'azioni': [_valida_azione(a, env) for a in az]}


# ---------------------------------------------------------------- traduzione verso Home Assistant

def crea_id(alias, esistenti=()):
    base = re.sub(r'[^a-z0-9]+', '_', norm(alias)).strip('_')[:40] or 'regola'
    base = PREFISSO_ID + base
    usati = set(esistenti)
    cand, n = base, 2
    while cand in usati:
        cand = '%s_%d' % (base, n)
        n += 1
    return cand


def id_di_lio(i):
    return isinstance(i, str) and i.startswith(PREFISSO_ID) and re.match(r'^[a-z0-9_]{4,64}$', i) is not None


MESI_INVERNO = (11, 12, 1, 2, 3)
MESI_ESTATE = (5, 6, 7, 8, 9)
MESI_TEMPLATE = {'inverno': '{{ now().month in %s }}' % list(MESI_INVERNO), 'estate': '{{ now().month in %s }}' % list(MESI_ESTATE)}
_RE_MESI_OK = re.compile(r'\{\{ now\(\)\.month in \[[0-9, ]+\] \}\}')


def a_ha(st, rid, descrizione='Creata da Lio'):
    """Struttura validata -> configurazione di automazione HA (sintassi attuale: triggers/conditions/actions).
    Il servizio notify e' il segnaposto '@notifica': lo sostituisce con_notifica() con l'unico servizio ammesso."""
    t = st['trigger']
    cond = []
    if t['tipo'] == 'orario':
        trig = {'trigger': 'time', 'at': t['ora'] + ':00'}
        if t.get('giorni'):
            cond.append({'condition': 'time', 'weekday': [GIORNI_HA[g] for g in t['giorni']]})
    elif t['tipo'] == 'stato':
        trig = {'trigger': 'state', 'entity_id': t['entita'], 'to': t['a']}
    elif t['tipo'] == 'soglia':
        trig = {'trigger': 'numeric_state', 'entity_id': t['entita']}
        trig['above' if 'sopra' in t else 'below'] = t.get('sopra', t.get('sotto'))
    elif t['tipo'] == 'sole':
        m = int(t.get('scarto_min') or 0)
        trig = {'trigger': 'sun', 'event': 'sunset' if t['evento'] == 'tramonto' else 'sunrise',
                'offset': '%s%02d:%02d:00' % ('-' if m < 0 else '', abs(m) // 60, abs(m) % 60)}
    elif t['tipo'] == 'casa':
        trig = {'trigger': 'numeric_state', 'entity_id': 'zone.home'}
        trig.update({'below': 1} if t['evento'] == 'si_svuota' else {'above': 0})
    else:
        trig = {'trigger': 'state', 'entity_id': t['entita']}
        trig.update({'to': 'home'} if t['evento'] == 'arriva' else {'from': 'home', 'to': 'not_home'})
    if t.get('per_minuti'):
        trig['for'] = {'hours': 0, 'minutes': t['per_minuti'], 'seconds': 0}
    for c in st['condizioni']:
        if c['tipo'] == 'orario':
            x = {'condition': 'time'}
            if c.get('dopo'):
                x['after'] = c['dopo'] + ':00'
            if c.get('prima'):
                x['before'] = c['prima'] + ':00'
        elif c['tipo'] == 'giorni':
            x = {'condition': 'time', 'weekday': [GIORNI_HA[g] for g in c['giorni']]}
        elif c['tipo'] == 'stato':
            x = {'condition': 'state', 'entity_id': c['entita'], 'state': c['valore']}
        elif c['tipo'] == 'stagione':
            x = {'condition': 'template', 'value_template': MESI_TEMPLATE[c['valore']]}
        elif c['tipo'] == 'casa':
            x = {'condition': 'numeric_state', 'entity_id': 'zone.home'}
            x.update({'above': 0} if c['chi'] == 'qualcuno' else {'below': 1})
        elif c['tipo'] == 'soglia':
            x = {'condition': 'numeric_state', 'entity_id': c['entita']}
            x['above' if 'sopra' in c else 'below'] = c.get('sopra', c.get('sotto'))
        else:
            x = {'condition': 'state', 'entity_id': c['entita'], 'state': 'home' if c['chi'] == 'casa' else 'not_home'}
        cond.append(x)
    azioni = []
    for a in st['azioni']:
        tg = {'entity_id': a.get('entita')}
        if a['tipo'] == 'luce':
            if a['comando'] == 'spegni':
                x = {'action': 'light.turn_off', 'target': tg}
            else:
                x = {'action': 'light.turn_on', 'target': tg}
                if a.get('luminosita'):
                    x['data'] = {'brightness_pct': a['luminosita']}
        elif a['tipo'] == 'clima':
            if a['comando'] == 'spegni':
                x = {'action': 'climate.turn_off', 'target': tg}
            else:
                x = {'action': 'climate.set_temperature', 'target': tg, 'data': {'temperature': a['temperatura']}}
        elif a['tipo'] == 'tapparella':
            if a['comando'] == 'posizione':
                x = {'action': 'cover.set_cover_position', 'target': tg, 'data': {'position': a['posizione']}}
            else:
                x = {'action': 'cover.open_cover' if a['comando'] == 'apri' else 'cover.close_cover', 'target': tg}
        elif a['tipo'] == 'robot':
            x = {'action': 'vacuum.start', 'target': tg}
        else:
            x = {'action': '@notifica', 'data': {'title': 'Lio', 'message': a['messaggio']}}
        azioni.append(x)
    return {'id': rid, 'alias': st['alias'], 'description': descrizione, 'mode': 'single',
            'triggers': [trig], 'conditions': cond, 'actions': azioni}


def con_notifica(cfg, servizio):
    """Sostituisce il segnaposto @notifica con l'UNICO servizio notify ammesso (es. notify.mobile_app_x)."""
    for x in cfg.get('actions') or []:
        if x.get('action') == '@notifica':
            x['action'] = str(servizio).replace('/', '.')
    return cfg


def controlla_ha(cfg, env):
    """Rete di sicurezza sul risultato: solo servizi dell'elenco, niente template."""
    ok_srv = {'light.turn_on', 'light.turn_off', 'climate.set_temperature', 'climate.turn_off', 'cover.open_cover',
              'cover.close_cover', 'cover.set_cover_position', 'vacuum.start', str(env.notifica).replace('/', '.')}
    for x in cfg.get('actions') or []:
        if x.get('action') not in ok_srv:
            raise RegolaErrore('Servizio non ammesso: %s.' % str(x.get('action'))[:40])
    # unico template ammesso: la costante generata da noi per «inverno/estate» (mesi fissi)
    if _RE_TEMPLATE.search(_RE_MESI_OK.sub('', json.dumps(cfg, ensure_ascii=False))):
        raise RegolaErrore('Nel risultato ci sono template o codice: non lo scrivo.')
    return cfg


def prepara_ha(st, rid, env, descrizione='Creata da Lio'):
    """Struttura validata -> configurazione HA pronta da scrivere e controllata."""
    return controlla_ha(con_notifica(a_ha(st, rid, descrizione), env.notifica), env)


# ---------------------------------------------------------------- lettura di configurazioni HA qualsiasi (riassunto in italiano)

def _lista(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _ids(v):
    if isinstance(v, str):
        return [x.strip() for x in v.split(',') if x.strip()]
    return [str(x) for x in _lista(v)]


def _ent_di(x):
    e = x.get('entity_id')
    if e is None and isinstance(x.get('target'), dict):
        e = x['target'].get('entity_id')
    return _ids(e)


def _nomi(ids, nome):
    n = [nome(i) for i in ids]
    return ' e '.join(n) if len(n) <= 2 else ', '.join(n[:-1]) + ' e ' + n[-1]


def _durata(f):
    if isinstance(f, dict):
        m = int(f.get('hours') or 0) * 60 + int(f.get('minutes') or 0)
        return ' per %d minuti' % m if m else ''
    return ''


def _stato_it(s):
    return STATI_IT.get(str(s).lower(), str(s))


def _giorni_it(w):
    return ', '.join(GIORNI_IT.get(GIORNI_DA_HA.get(str(g)), str(g)) for g in _lista(w))


def riassumi_trigger(t, nome=lambda e: e):
    if not isinstance(t, dict):
        return 'una condizione non riconosciuta'
    k = str(t.get('trigger') or t.get('platform') or '')
    ids = _ent_di(t)
    if k == 'time':
        return 'ogni giorno alle %s' % str(t.get('at'))[:5]
    if k == 'time_pattern':
        return 'a intervalli regolari'
    if k == 'state':
        chi = _nomi(ids, nome) if ids else 'qualcosa'
        a, da = t.get('to'), t.get('from')
        if a == 'home' and not da:
            return '%s arriva a casa' % chi
        if da == 'home' and a == 'not_home':
            return '%s esce di casa' % chi
        if a is not None:
            return '%s diventa %s%s' % (chi, _stato_it(a), _durata(t.get('for')))
        return '%s cambia stato' % chi
    if k == 'numeric_state' and ids == ['zone.home']:
        return 'la casa si svuota%s' % _durata(t.get('for')) if t.get('below') is not None else 'qualcuno rientra in una casa vuota'
    if k == 'numeric_state':
        chi = _nomi(ids, nome) if ids else 'un valore'
        if t.get('above') is not None:
            return '%s sale sopra %s%s' % (chi, t['above'], _durata(t.get('for')))
        if t.get('below') is not None:
            return '%s scende sotto %s%s' % (chi, t['below'], _durata(t.get('for')))
        return '%s cambia valore' % chi
    if k == 'sun':
        off = str(t.get('offset') or '')
        extra = ''
        if off and off not in ('0', '00:00:00'):
            extra = ' (%s %s min)' % ('prima:' if off.startswith('-') else 'dopo:', int(off.lstrip('-').split(':')[0]) * 60 + int(off.lstrip('-').split(':')[1]))
        return 'al %s%s' % ('tramonto' if t.get('event') == 'sunset' else 'sorgere del sole', extra)
    if k == 'webhook':
        return 'arriva una chiamata esterna'
    if k == 'event':
        return 'succede un evento (%s)' % str(t.get('event_type'))[:40]
    if k == 'zone':
        return '%s %s una zona' % (_nomi(ids, nome) if ids else 'qualcuno', 'entra in' if t.get('event') == 'enter' else 'esce da')
    return 'si verifica «%s»' % (k or 'un evento')


def riassumi_condizione(c, nome=lambda e: e):
    if not isinstance(c, dict):
        return 'una condizione non riconosciuta'
    k = str(c.get('condition') or '')
    if k == 'time':
        p = []
        if c.get('after'):
            p.append('dopo le %s' % str(c['after'])[:5])
        if c.get('before'):
            p.append('prima delle %s' % str(c['before'])[:5])
        if c.get('weekday'):
            p.append('di %s' % _giorni_it(c['weekday']))
        return ' '.join(p) or 'in certi orari'
    if k == 'state':
        return '%s è %s' % (_nomi(_ent_di(c), nome), _stato_it(c.get('state')))
    if k == 'numeric_state' and _ent_di(c) == ['zone.home']:
        return 'in casa c\'è qualcuno' if c.get('above') is not None else 'la casa è vuota'
    if k == 'numeric_state':
        return '%s è %s' % (_nomi(_ent_di(c), nome), ('sopra %s' % c['above']) if c.get('above') is not None else ('sotto %s' % c.get('below')))
    if k in ('and', 'or', 'not'):
        return 'una combinazione di condizioni'
    if k == 'template':
        v = str(c.get('value_template') or '')
        for nome_s, t_s in MESI_TEMPLATE.items():
            if v == t_s:
                return 'è %s (%s)' % (nome_s, 'nov-mar' if nome_s == 'inverno' else 'mag-set')
        return 'una condizione personalizzata'
    return 'una condizione «%s»' % (k or '?')


def riassumi_azione(a, nome=lambda e: e):
    if not isinstance(a, dict):
        return 'un passo non riconosciuto'
    srv = str(a.get('action') or a.get('service') or '')
    ids = _ent_di(a)
    d = a.get('data') if isinstance(a.get('data'), dict) else {}
    chi = _nomi(ids, nome) if ids else ''
    if srv == 'light.turn_on':
        return 'accende %s%s' % (chi, (' al %s%%' % d['brightness_pct']) if d.get('brightness_pct') else '')
    if srv in ('light.turn_off', 'switch.turn_off', 'climate.turn_off', 'media_player.turn_off'):
        return 'spegne %s' % chi
    if srv == 'switch.turn_on':
        return 'accende %s' % chi
    if srv == 'climate.set_temperature':
        return 'imposta %s a %s gradi' % (chi, d.get('temperature'))
    if srv == 'cover.open_cover':
        return 'apre %s' % chi
    if srv == 'cover.close_cover':
        return 'chiude %s' % chi
    if srv == 'cover.set_cover_position':
        return 'porta %s al %s%%' % (chi, d.get('position'))
    if srv == 'vacuum.start':
        return 'avvia %s' % chi
    if srv.startswith('notify.'):
        m = str(d.get('message') or '')[:100]
        return 'invia una notifica' + (': «%s»' % m if m and '{{' not in m else '')
    if srv.startswith('script.'):
        return 'esegue lo script %s' % srv.split('.', 1)[1]
    if a.get('delay') is not None:
        return "aspetta un po'"
    if srv:
        return 'esegue «%s»%s' % (srv, (' su ' + chi) if chi else '')
    return 'fa altro (passo complesso)'


def riassumi(cfg, nome=lambda e: e):
    """Configurazione HA (sintassi vecchia o nuova) -> {quando, se, allora, testo}."""
    cfg = cfg if isinstance(cfg, dict) else {}
    tr = _lista(cfg.get('triggers', cfg.get('trigger')))
    co = _lista(cfg.get('conditions', cfg.get('condition')))
    az = _lista(cfg.get('actions', cfg.get('action')))
    q = [riassumi_trigger(x, nome) for x in tr]
    s = [riassumi_condizione(x, nome) for x in co]
    al = [riassumi_azione(x, nome) for x in az]
    testo = 'Quando ' + (' oppure '.join(q) or '(non indicato)')
    if s:
        testo += ', se ' + ' e '.join(s)
    testo += ', allora ' + (' e poi '.join(al) or '(nessuna azione)') + '.'
    return {'quando': q, 'se': s, 'allora': al, 'testo': testo}


# ---------------------------------------------------------------- da configurazione HA a struttura Lio (per modifiche e copie)

def da_ha(cfg, env):
    """Prova a riportare una configurazione HA alla struttura semplice. Ritorna la struttura validata oppure None
    (regola troppo complessa: allora solo riepilogo, niente copia)."""
    try:
        tr = _lista(cfg.get('triggers', cfg.get('trigger')))
        co = _lista(cfg.get('conditions', cfg.get('condition')))
        az = _lista(cfg.get('actions', cfg.get('action')))
        if len(tr) != 1 or not isinstance(tr[0], dict):
            return None
        t = tr[0]
        k = str(t.get('trigger') or t.get('platform') or '')
        trig, per = None, None
        if isinstance(t.get('for'), dict):
            per = int(t['for'].get('hours') or 0) * 60 + int(t['for'].get('minutes') or 0) or None
        ids = _ent_di(t)
        if k == 'time' and isinstance(t.get('at'), str):
            trig = {'tipo': 'orario', 'ora': t['at'][:5]}
        elif k == 'state' and len(ids) == 1:
            if t.get('from') == 'home' and t.get('to') == 'not_home':
                trig = {'tipo': 'presenza', 'entita': ids[0], 'evento': 'parte'}
            elif t.get('to') == 'home' and not t.get('from') and ids[0].startswith(('person.', 'device_tracker.')):
                trig = {'tipo': 'presenza', 'entita': ids[0], 'evento': 'arriva'}
            elif isinstance(t.get('to'), str) and not t.get('from'):
                trig = {'tipo': 'stato', 'entita': ids[0], 'a': t['to']}
        elif k == 'numeric_state' and len(ids) == 1 and (t.get('above') is None) != (t.get('below') is None):
            trig = {'tipo': 'soglia', 'entita': ids[0]}
            trig['sopra' if t.get('above') is not None else 'sotto'] = t.get('above', t.get('below'))
        if trig is None:
            return None
        if per and trig['tipo'] in ('stato', 'soglia'):
            trig['per_minuti'] = per
        cond = []
        for c in co:
            kc = str(c.get('condition') or '')
            if kc == 'time' and c.get('weekday') and not c.get('after') and not c.get('before'):
                gg = [GIORNI_DA_HA[g] for g in _lista(c['weekday'])]
                if trig['tipo'] == 'orario' and 'giorni' not in trig:
                    trig['giorni'] = gg
                else:
                    cond.append({'tipo': 'giorni', 'giorni': gg})
            elif kc == 'time' and not c.get('weekday'):
                x = {'tipo': 'orario'}
                if c.get('after'):
                    x['dopo'] = str(c['after'])[:5]
                if c.get('before'):
                    x['prima'] = str(c['before'])[:5]
                cond.append(x)
            elif kc == 'state' and len(_ent_di(c)) == 1 and isinstance(c.get('state'), str):
                e = _ent_di(c)[0]
                if e.startswith(('person.', 'device_tracker.')) and c['state'] in ('home', 'not_home'):
                    cond.append({'tipo': 'presenza', 'entita': e, 'chi': 'casa' if c['state'] == 'home' else 'fuori'})
                else:
                    cond.append({'tipo': 'stato', 'entita': e, 'valore': c['state']})
            else:
                return None
        azioni = []
        for a in az:
            srv = str(a.get('action') or a.get('service') or '')
            d = a.get('data') if isinstance(a.get('data'), dict) else {}
            e = _ent_di(a)
            if srv == 'light.turn_on' and len(e) == 1:
                x = {'tipo': 'luce', 'entita': e[0], 'comando': 'accendi'}
                if d.get('brightness_pct'):
                    x['luminosita'] = d['brightness_pct']
                azioni.append(x)
            elif srv == 'light.turn_off' and len(e) == 1:
                azioni.append({'tipo': 'luce', 'entita': e[0], 'comando': 'spegni'})
            elif srv == 'climate.set_temperature' and len(e) == 1:
                azioni.append({'tipo': 'clima', 'entita': e[0], 'comando': 'imposta', 'temperatura': d.get('temperature')})
            elif srv == 'climate.turn_off' and len(e) == 1:
                azioni.append({'tipo': 'clima', 'entita': e[0], 'comando': 'spegni'})
            elif srv in ('cover.open_cover', 'cover.close_cover') and len(e) == 1:
                azioni.append({'tipo': 'tapparella', 'entita': e[0], 'comando': 'apri' if srv.endswith('open_cover') else 'chiudi'})
            elif srv == 'cover.set_cover_position' and len(e) == 1:
                azioni.append({'tipo': 'tapparella', 'entita': e[0], 'comando': 'posizione', 'posizione': d.get('position')})
            elif srv == 'vacuum.start' and len(e) == 1:
                azioni.append({'tipo': 'robot', 'entita': e[0], 'comando': 'avvia'})
            elif srv.startswith('notify.') and d.get('message'):
                azioni.append({'tipo': 'notifica', 'messaggio': str(d['message'])})
            else:
                return None
        return valida({'alias': str(cfg.get('alias') or 'Regola'), 'trigger': trig, 'condizioni': cond, 'azioni': azioni}, env)
    except (RegolaErrore, KeyError, TypeError, ValueError, AttributeError):
        return None


# ---------------------------------------------------------------- testo: YAML semplice per l'anteprima (solo lettura)

def _scalare(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return str(v)
    if v is None:
        return 'null'
    return json.dumps(str(v), ensure_ascii=False)


def a_yaml(v, ind=0):
    pad = '  ' * ind
    if isinstance(v, dict):
        out = ''
        for k, x in v.items():
            if isinstance(x, (dict, list)) and x:
                out += '%s%s:\n%s' % (pad, k, a_yaml(x, ind + 1))
            else:
                out += '%s%s: %s\n' % (pad, k, '[]' if x == [] else '{}' if x == {} else _scalare(x))
        return out
    if isinstance(v, list):
        out = ''
        for x in v:
            if isinstance(x, dict) and x:
                righe = a_yaml(x, ind + 1).split('\n')
                out += '%s- %s\n' % (pad, righe[0].lstrip()) + '\n'.join(righe[1:])
            else:
                out += '%s- %s\n' % (pad, _scalare(x))
        return out
    return pad + _scalare(v) + '\n'


# ---------------------------------------------------------------- richiesta all'IA: prompt e contesto

SISTEMA_IA = (
    "Trasformi una richiesta in italiano in UNA regola per la casa. Rispondi SOLO con un oggetto JSON, nessun testo, nessun YAML.\n"
    "Forma: {\"alias\": \"nome breve\", \"trigger\": {...}, \"condizioni\": [...], \"azioni\": [...]}\n"
    "trigger: {\"tipo\":\"orario\",\"ora\":\"HH:MM\",\"giorni\":[\"lun\",...]} | {\"tipo\":\"stato\",\"entita\":ID,\"a\":\"on|off|open|closed|home|not_home\",\"per_minuti\":N} | "
    "{\"tipo\":\"soglia\",\"entita\":ID,\"sopra\":N oppure \"sotto\":N,\"per_minuti\":N} | {\"tipo\":\"presenza\",\"entita\":ID,\"evento\":\"arriva|parte\"} | {\"tipo\":\"sole\",\"evento\":\"alba|tramonto\",\"scarto_min\":-180..180} | {\"tipo\":\"casa\",\"evento\":\"si_svuota|primo_rientro\",\"per_minuti\":N}\n"
    "condizioni (max 3): {\"tipo\":\"orario\",\"dopo\":\"HH:MM\",\"prima\":\"HH:MM\"} | {\"tipo\":\"giorni\",\"giorni\":[..]} | {\"tipo\":\"stato\",\"entita\":ID,\"valore\":\"on|off|..\"} | {\"tipo\":\"presenza\",\"entita\":ID,\"chi\":\"casa|fuori\"} | {\"tipo\":\"stagione\",\"valore\":\"inverno|estate\"} | {\"tipo\":\"casa\",\"chi\":\"qualcuno|nessuno\"} | {\"tipo\":\"soglia\",\"entita\":ID,\"sopra\":N oppure \"sotto\":N}\n"
    "azioni (1-4): {\"tipo\":\"luce\",\"entita\":ID,\"comando\":\"accendi|spegni\",\"luminosita\":1-100} | {\"tipo\":\"clima\",\"entita\":ID,\"comando\":\"imposta|spegni\",\"temperatura\":10-30} | "
    "{\"tipo\":\"tapparella\",\"entita\":ID,\"comando\":\"apri|chiudi|posizione\",\"posizione\":0-100} | {\"tipo\":\"notifica\",\"messaggio\":\"testo breve\"} | {\"tipo\":\"robot\",\"entita\":ID,\"comando\":\"avvia\"}\n"
    "Usa SOLO gli ID dell'elenco. Giorni: lun mar mer gio ven sab dom. Niente template, niente serrature, allarmi, garage, cancelli. "
    "Se la richiesta non e' realizzabile con queste forme rispondi {\"errore\": \"motivo breve\"}.")


def elenco_per_ia(env, testo, massimo=80):
    """Righe 'ID = nome' delle sole entita' utili: comandabili consentite, robot, persone, e sensori piu' vicini alle parole."""
    parole = {w for w in norm(testo).split() if len(w) >= 4}
    righe, sens = [], []
    for e in sorted(env.stati):
        d = e.split('.')[0]
        riga = '%s = %s' % (e, env.nome(e)[:40])
        if d in DOM_CONSENTITI_DA_IMPOSTAZIONE:
            if e in env.consentite and not any(p in norm(e + ' ' + env.nome(e)) for p in VIETATE_PAROLE) \
                    and env.classe(e) not in CLASSI_COVER_VIETATE:
                righe.append(riga)
        elif d in ('vacuum', 'person'):
            righe.append(riga)
        elif d in ('sensor', 'binary_sensor', 'input_boolean'):
            n = norm(e + ' ' + env.nome(e))
            sens.append((-sum(1 for w in parole if w[:5] in n), e, riga))
    sens.sort()
    righe += [r for _p, _e, r in sens[:max(0, massimo - len(righe))]]
    return righe[:massimo]
