"""Comandi per la casa: logica PURA (nessuna rete, nessun Home Assistant).

L'assistente puo' comandare solo le entita' che l'utente ha consentito in Impostazioni > Casa
(impostazione `casa_entita`). Qui ci sono: classificazione delle entita', abbinamento del nome
detto in chat all'entita', scelta del servizio (solo un elenco chiuso), verifica dell'esito e
ripristino dello stato precedente. Chi chiama (api_casa.CasaMixin) legge gli stati e invoca i servizi.
"""
import json
import re
import unicodedata
import datetime as _dt_mod
from datetime import datetime, timedelta

DOMINI_COMANDABILI = ('light', 'switch', 'cover', 'climate', 'media_player', 'scene', 'fan', 'water_heater', 'vacuum')
DOMINI_SENSIBILI = ('lock', 'alarm_control_panel', 'camera', 'valve', 'siren')
DOMINI_LETTURA = ('sensor', 'binary_sensor', 'weather')          # solo da leggere, mai comandati
DOMINI_MAI = ('script', 'automation')                 # mai eseguiti dalla chat, nemmeno elencati
COVER_SENSIBILI = ('garage', 'gate', 'door')          # porte, garage e cancelli
SENSORI_UTILI = ('temperature', 'humidity')
BINARI_UTILI = ('door', 'window', 'opening', 'garage_door')
DOMINI_COMPAGNI = ('select', 'button')                # solo come compagni di un robot (stesso dispositivo): mai elencati da soli
DOMINI_TUTTI = DOMINI_COMANDABILI + DOMINI_SENSIBILI + DOMINI_LETTURA + DOMINI_COMPAGNI

COMANDI = ('accendi', 'spegni', 'apri', 'chiudi', 'imposta')
ETICHETTE_DOMINIO = {
    'light': 'Luci', 'switch': 'Prese e interruttori', 'cover': 'Tapparelle e tende', 'climate': 'Clima',
    'media_player': 'TV e musica', 'scene': 'Scene', 'fan': 'Ventilatori', 'lock': 'Serrature',
    'alarm_control_panel': 'Allarme', 'camera': 'Telecamere', 'valve': 'Valvole', 'siren': 'Sirene',
    'sensor': 'Sensori', 'binary_sensor': 'Sensori porte e finestre'}
SCADENZA_CONFERMA_MIN = 10
SCADENZA_ANNULLA_MIN = 60


class CasaErrore(Exception):
    """Richiesta non eseguibile: il messaggio e' gia' pronto per l'utente."""


# ------------------------------------------------------------------ testo

def norm(s):
    s = unicodedata.normalize('NFD', str(s or '').lower())
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def _radice(w):
    return w[:-1] if len(w) > 3 and w[-1] in 'aeio' else w


def _combacia(tok, w):
    a, b = _radice(tok), _radice(w)
    if a == b:
        return True
    return min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a))


# parola -> (dominio, plurale)
PAROLE_DOMINIO = {
    'luce': ('light', 0), 'luci': ('light', 1), 'lampada': ('light', 0), 'lampade': ('light', 1), 'lampadina': ('light', 0),
    'lampadine': ('light', 1), 'faretto': ('light', 0), 'faretti': ('light', 1), 'illuminazione': ('light', 1),
    'tapparella': ('cover', 0), 'tapparelle': ('cover', 1), 'serranda': ('cover', 0), 'serrande': ('cover', 1),
    'persiana': ('cover', 0), 'persiane': ('cover', 1), 'tenda': ('cover', 0), 'tende': ('cover', 1),
    'veneziana': ('cover', 0), 'veneziane': ('cover', 1), 'avvolgibile': ('cover', 0), 'avvolgibili': ('cover', 1),
    'clima': ('climate', 0), 'termostato': ('climate', 0), 'condizionatore': ('climate', 0), 'climatizzatore': ('climate', 0),
    'riscaldamento': ('climate', 0), 'condizionatori': ('climate', 1),
    'presa': ('switch', 0), 'prese': ('switch', 1), 'spina': ('switch', 0), 'interruttore': ('switch', 0), 'interruttori': ('switch', 1),
    'tv': ('media_player', 0), 'televisione': ('media_player', 0), 'televisore': ('media_player', 0), 'musica': ('media_player', 0),
    'radio': ('media_player', 0), 'speaker': ('media_player', 0), 'altoparlante': ('media_player', 0), 'stereo': ('media_player', 0),
    'casse': ('media_player', 1), 'volume': ('media_player', 0),
    'scena': ('scene', 0), 'scene': ('scene', 1),
    'ventilatore': ('fan', 0), 'ventilatori': ('fan', 1), 'ventola': ('fan', 0),
    'serratura': ('lock', 0), 'serrature': ('lock', 1), 'porta': ('lock', 0), 'portone': ('lock', 0),
    'garage': ('cover', 0), 'cancello': ('cover', 0), 'basculante': ('cover', 0),
    'allarme': ('alarm_control_panel', 0), 'telecamera': ('camera', 0), 'telecamere': ('camera', 1), 'videocamera': ('camera', 0),
    'valvola': ('valve', 0), 'valvole': ('valve', 1), 'sirena': ('siren', 0),
}
PAROLE_SENSIBILI_COVER = {'garage', 'cancello', 'basculante', 'portone'}
PAROLE_TEMPERATURA = ('temperatura', 'gradi', 'caldo', 'freddo', 'umidita')

_STOP = set("""il lo la l i gli le un uno una un di del dello della dei degli delle in nel nello nella nei negli nelle su sul sullo sulla
sui sugli sulle a al allo alla ai agli alle da dal dallo dalla per con e ed o che e' me mi ti ci si ne puoi potresti vorrei voglio favore
per favore ora adesso subito tutto tutta tutti tutte ogni sono era c ce ci stato stata dove quanto quanti quanta quante com come
accendi accendere accendimi accendila accendilo spegni spegnere spegnila spegnilo apri aprire aprila aprilo chiudi chiudere chiudila chiudilo
imposta imposto impostare metti mettere mettila mettilo alza alzare abbassa abbassare attiva attivare disattiva avvia ferma pausa play
riproduci porta regola fissa setta percento per cento gradi grado livello luminosita temperatura umidita modalita sul sulla
accesa acceso accese accesi spenta spento spente spenti aperta aperto aperte aperti chiusa chiuso chiuse chiusi riaccendi fai partire
qual quale quali stanza camera_ casa nella""".split())
# nota: 'camera' NON e' una stopword (e' anche una stanza)

_VERBI = {
    'accendi': r'\b(accendi\w*|riaccendi|attiva\w*|avvia\w*|riproduci|play|fai partire|metti su)\b',
    'spegni': r'\b(spegn\w+|disattiva\w*|stacca\w*|ferma\w*|pausa|metti in pausa)\b',
    'apri': r'\b(apri\w*|alza\w*|solleva\w*)\b',
    'chiudi': r'\b(chiud\w+|abbass\w+|serra\w*)\b',
    'imposta': r'\b(imposta\w*|metti\w*|regola\w*|porta\w*|setta\w*|fissa\w*|vorrei|voglio)\b',
}
_ESCLUSI = r'\b(ricord\w*|promemoria|appuntament\w*|mail|email|pratic\w*|calendario|evento|bolletta|fattur\w*|domani|dopodomani)\b'


def _numero(t):
    """Numero detto con il comando ('al 50%', 'a 21 gradi', 'volume 30'). None se non c'e'."""
    m = re.search(r'(?:\ba|\bal|\bsu|\bdi|\bvolume|\bluminosita|\bposizione|=)\s*(\d{1,3}(?:[.,]\d)?)\b', t)
    if not m:
        m = re.search(r'\b(\d{1,3}(?:[.,]\d)?)\s*(?:%|percento|per cento|gradi|grado)', t) or re.search(r'(\d{1,3}(?:[.,]\d)?)\s*%', t)
    if not m:
        return None
    try:
        return float(m.group(1).replace(',', '.'))
    except ValueError:
        return None


def _modalita(t):
    for k, v in (('raffreddamento', 'cool'), ('freddo', 'cool'), ('riscaldamento', 'heat'), ('caldo', 'heat'),
                 ('deumidific', 'dry'), ('automatic', 'auto'), ('auto', 'auto')):
        if re.search(r'\b(in |modalita )' + k, t):
            return v
    return None


def parole_dominio(t):
    """Domini citati nel testo normalizzato t: (set di domini, plurale?)."""
    doms, plur = set(), False
    for w in t.split():
        if w in PAROLE_DOMINIO:
            d, p = PAROLE_DOMINIO[w]
            doms.add(d)
            plur = plur or bool(p)
    return doms, plur


def riconosci(text):
    """Capisce a regole 'accendi la luce del soggiorno', 'e' accesa la luce?', ... Ritorna un intent o None.
    Intent comando: {'tipo':'casa','q','comando','valore','tutto'}; domanda: {'tipo':'casa_stato','q'}."""
    raw = (text or '').strip()
    t = norm(raw)
    if not t or re.search(_ESCLUSI, t):
        return None
    if re.match(r'^(ripristina|rimetti (tutto )?come (prima|era)|torna(re)? (come prima|indietro)|annulla (l ultima|tutto|l azione))\b', t):
        return {'tipo': 'casa_annulla'}
    if re.match(r'^(cosa|che cosa|quali cose|c e qualcosa|ci sono cose|dimmi cosa)\b.*\b(apert[oaie]|sblocca\w*)\b', t):
        return {'tipo': 'casa_stato', 'q': raw[:200]}
    doms, _ = parole_dominio(t)
    tutto = bool(re.search(r'\b(tutt[oaie]|ogni)\b', t))
    verbo = None
    for v in ('spegni', 'accendi', 'apri', 'chiudi', 'imposta'):
        if re.search(_VERBI[v], t):
            verbo = v
            break
    domanda = bool(re.match(r"^(e|e stata|sono|ci sono|c e|quali|quanti gradi|quanti|a che temperatura|che temperatura|com e|come sono|"
                            r"in che stato|stato)\b", t)) or raw.endswith('?')
    if verbo is None and 'volume' in t and _numero(t) is not None:
        verbo = 'imposta'
    if verbo is None or (domanda and re.match(r'^(e|sono|ci sono|c e)\b', t)):
        if (doms or any(k in t for k in PAROLE_TEMPERATURA)) and domanda and not re.search(r'\b(fuori|meteo|previsioni)\b', t):
            return {'tipo': 'casa_stato', 'q': raw[:200]}
        return None
    if not doms and not (tutto and len(_contenuto(t)) > 0):
        return None
    if verbo == 'imposta' and not doms:
        return None
    # "tutto" senza domini serve una stanza: ci pensa il resolver a chiedere
    valore = None
    n = _numero(t)
    if 'climate' in doms and n is not None:
        verbo, valore = 'imposta', n
    elif 'climate' in doms and _modalita(t):
        verbo, valore = 'imposta', _modalita(t)
    elif n is not None and doms & {'light', 'media_player', 'cover', 'fan'}:
        verbo, valore = 'imposta', n
    elif re.search(r'\b(play|riproduci|metti su|fai partire)\b', t):
        verbo, valore = 'accendi', None
    elif re.search(r'\b(pausa|metti in pausa|ferma\w*)\b', t) and 'media_player' in doms:
        verbo = 'spegni'
    if verbo == 'imposta' and valore is None:
        verbo = 'accendi'  # "metti la luce" = accendi
    if 'scene' in doms and verbo in ('imposta', 'accendi'):
        verbo = 'accendi'
    return {'tipo': 'casa', 'q': raw[:200], 'comando': verbo, 'valore': valore, 'tutto': tutto}


def _contenuto(t):
    """Parole che identificano l'entita' (nome o stanza): senza verbi, articoli, domini e numeri."""
    out = []
    for w in t.split():
        if w in _STOP or w in PAROLE_DOMINIO or w in PAROLE_TEMPERATURA or re.match(r'^\d+$', w):
            continue
        out.append(w)
    return out


# ------------------------------------------------------------------ entita'

def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


_RE_CICLO = re.compile(r'^(sensor\.\w*(lavatrice|asciugatrice|asciugabiancheria|lavastoviglie)\w*_(stato_attuale|operation_state|stato_macchina)|'
                       r'binary_sensor\.\w*(lavatrice|asciugatrice|asciugabiancheria|lavastoviglie)\w*_(attiva|attivo|in_funzione))$')


def e_ciclo(eid):
    """Sensore dello stato REALE di una macchina (ciclo in corso): sola lettura, sempre leggibile da Casa."""
    return bool(_RE_CICLO.match(str(eid))) or e_fine(eid)


# Sensori del TIMER di fine ciclo (Home Connect/LG: «tempo rimanente» = istante di fine; template della lavastoviglie in minuti;
# Ariston: minuti al termine del riscaldamento). Non sono dati da mostrare: alimentano «Finisce alle 21:40 · tra 35 min».
_RE_FINE = re.compile(r'^(sensor\.\w*(lavatrice|asciugatrice|asciugabiancheria|lavastoviglie)\w*_(tempo_rimanente|tempo_rimanente_completo|tempo_rimanente_hh_mm_ss|total_time|durata_totale_hh_mm_ss)|'
                      r'sensor\.\w*(scaldabagno|boiler)\w*_remaining_time|binary_sensor\.\w*(scaldabagno|boiler)\w*_is_heating)$')


def e_fine(eid):
    return bool(_RE_FINE.match(str(eid)))


def classifica(eid, attrs=None):
    """'normale' | 'sensibile' | 'lettura' | None (non gestita). script e automation: sempre None."""
    attrs = attrs or {}
    dom = str(eid).split('.', 1)[0]
    dc = str(attrs.get('device_class') or '')
    if dom in DOMINI_MAI:
        return None
    if dom == 'cover':
        return 'sensibile' if dc in COVER_SENSIBILI else 'normale'
    if dom in DOMINI_SENSIBILI:
        return 'sensibile'
    if dom in DOMINI_COMANDABILI:
        return 'normale'
    if e_ciclo(eid):
        return 'lettura'
    if dom == 'weather':
        return 'lettura'          # meteo: solo da leggere (chat: «che tempo fa»)
    if dom == 'sensor':
        return 'lettura' if dc in SENSORI_UTILI else None
    if dom == 'binary_sensor':
        return 'lettura' if dc in BINARI_UTILI else None
    return None


_ATTRS_UTILI = ('fan_speed', 'fan_speed_list', 'options', 'battery_level', 'operation_mode', 'operation_list', 'fan_mode', 'fan_modes', 'swing_mode', 'swing_modes', 'preset_mode', 'preset_modes',
                'swing_horizontal_mode', 'swing_horizontal_modes', 'target_temp_step', 'device_class', 'brightness', 'current_position', 'temperature', 'current_temperature', 'hvac_mode', 'hvac_modes',
                'volume_level', 'percentage', 'unit_of_measurement', 'min_temp', 'max_temp', 'current_humidity', 'media_title', 'media_artist', 'group_members',
                'orario_fine', 'avanzamento', 'humidity', 'wind_speed', 'wind_speed_unit', 'temperature_unit')


def costruisci_elenco(stati, aree=None, disp=None):
    """Da get_state() (dict {eid: {...}} o lista di dict) all'elenco delle entita' gestibili."""
    aree = aree or {}
    disp = disp or {}
    if isinstance(stati, dict):
        it = [(k, v) for k, v in stati.items()]
    else:
        it = [((v or {}).get('entity_id'), v) for v in (stati or [])]
    out = []
    for eid, v in it:
        if not isinstance(v, dict) or not isinstance(eid, str) or '.' not in eid:
            continue
        attrs = v.get('attributes') or {}
        cl = classifica(eid, attrs)
        if not cl:
            continue
        nome = str(attrs.get('friendly_name') or eid.split('.', 1)[1].replace('_', ' ').capitalize())[:60]
        voce = {'id': eid, 'nome': nome, 'dominio': eid.split('.', 1)[0], 'area': str(aree.get(eid) or '')[:40],
                'classe': cl, 'stato': str(v.get('state', '')),
                'cambiato': str(v.get('last_changed') or '')[:32],
                'attrs': {k: attrs[k] for k in _ATTRS_UTILI if k in attrs}}
        d = disp.get(eid)
        if isinstance(d, dict) and d.get('id'):
            voce['dev'] = {k: str(d.get(k) or '')[:60] for k in ('id', 'nome', 'modello', 'produttore')}
        out.append(voce)
    # robot aspirapolvere: sensori, select e pulsanti dello STESSO dispositivo (batteria, area, modalita', routine) diventano suoi
    vac = {(x.get('dev') or {}).get('id') for x in out if x['dominio'] == 'vacuum' and (x.get('dev') or {}).get('id')}
    if vac:
        presenti = {x['id'] for x in out}
        for eid, v in it:
            if not isinstance(v, dict) or not isinstance(eid, str) or eid in presenti or '.' not in eid:
                continue
            dom = eid.split('.', 1)[0]
            dd = disp.get(eid)
            if dom not in ('sensor', 'binary_sensor', 'select', 'button') or not (isinstance(dd, dict) and dd.get('id') in vac):
                continue
            if dom == 'button' and re.search(r'ripristina|reset|restore', eid):
                continue                                   # azzerare i consumabili non e' un tocco da schermata Casa
            attrs = v.get('attributes') or {}
            out.append({'id': eid, 'nome': str(attrs.get('friendly_name') or eid.split('.', 1)[1].replace('_', ' ').capitalize())[:60], 'dominio': dom,
                        'area': str(aree.get(eid) or '')[:40], 'classe': 'lettura' if dom in ('sensor', 'binary_sensor') else 'normale',
                        'stato': ('unavailable' if str(v.get('state')) == 'unavailable' else 'pronto') if dom == 'button' else str(v.get('state', '')),   # un pulsante e' «unknown» finche' non lo premi
                        'cambiato': str(v.get('last_changed') or '')[:32], 'attrs': {k: attrs[k] for k in _ATTRS_UTILI if k in attrs}, 'compagna': True,
                        'dev': {k: str(dd.get(k) or '')[:60] for k in ('id', 'nome', 'modello', 'produttore')}})
    out.sort(key=lambda e: (e['area'] == '', norm(e['area']), e['dominio'], norm(e['nome'])))
    return out


def gruppi(elenco, cfg):
    """Struttura per la pagina Impostazioni > Casa: per stanza e per dominio."""
    ok, sens = set(cfg['entita']), set(cfg['sensibili'])
    per_area = {}
    for e in elenco:
        a = per_area.setdefault(e['area'] or '', {})
        a.setdefault(e['dominio'], []).append({
            'id': e['id'], 'nome': e['nome'], 'stato': e['stato'], 'sensibile': e['classe'] == 'sensibile',
            'lettura': e['classe'] == 'lettura', 'consentita': e['id'] in (sens if e['classe'] == 'sensibile' else ok)})
    out = []
    for area in sorted(per_area, key=lambda x: (x == '', norm(x))):
        out.append({'area': area or 'Senza stanza', 'domini': [
            {'dominio': d, 'etichetta': ETICHETTE_DOMINIO.get(d, d), 'entita': per_area[area][d]} for d in sorted(per_area[area])]})
    return out


def carica_config(raw):
    """Impostazione `casa_entita`: {'entita': [...], 'sensibili': [...]}. Vuota di default = non comanda niente."""
    try:
        d = json.loads(raw) if isinstance(raw, str) and raw else (raw if isinstance(raw, dict) else {})
    except ValueError:
        d = {}
    d = d if isinstance(d, dict) else {}

    def lista(k):
        v = d.get(k)
        return sorted({str(x) for x in v if isinstance(x, str) and re.match(r'^[a-z_]+\.[a-z0-9_]+$', x)
                       and x.split('.')[0] not in DOMINI_MAI}) if isinstance(v, list) else []
    return {'entita': lista('entita'), 'sensibili': lista('sensibili')}


# ------------------------------------------------------------------ vista di «Casa»: cosa serve davvero a gestire la casa
# Le entita' non mostrate restano consentite (notifiche, controlli, comandi a voce): qui si decide solo cosa vedere nella schermata.
TECNICI = ('rssi', 'linkquality', 'link quality', 'uptime', 'firmware', 'indirizzo ip', 'ultimo avvio', 'last boot', 'contatore', 'counter',
           'connettivita', 'connectivity', 'ping', 'segnale', 'signal', 'diagnos', 'aggiornament', 'update', 'riavvio', 'restart',
           'debug', 'identific', 'registrazione', 'tracciamento', 'rilevamento', 'allarme di movimento', 'privacy', 'frigate',
           'detect', 'snapshot', 'infrarossi')
DOMINI_PRINCIPALI = ('vacuum', 'light', 'cover', 'climate', 'fan', 'switch', 'lock', 'alarm_control_panel', 'valve', 'siren')
RILEVANZE = ('principale', 'secondaria', 'tecnica')
MAX_VISTA = 500


def rilevanza(e):
    """'principale' | 'secondaria' | 'tecnica' per un'entita' di costruisci_elenco. Funzione pura (l'utente puo' sempre cambiarla)."""
    dom, stato = e.get('dominio'), str(e.get('stato') or '')
    if stato in ('unavailable', 'unknown'):
        return 'tecnica'
    blob = norm('%s %s' % (e.get('nome', ''), e.get('id', '')))
    parole = set(blob.split())
    for p in TECNICI:
        q = norm(p)
        if q in parole or (len(q) > 4 and q in blob):
            return 'tecnica'
    if dom in DOMINI_PRINCIPALI:
        return 'principale'
    if dom == 'media_player':
        return 'secondaria' if (stato in ('off', 'standby', 'idle') and not e.get('area')) else 'principale'
    if dom in DOMINI_LETTURA:
        return 'principale' if e.get('area') else 'secondaria'
    return 'secondaria'          # scene, telecamere e il resto


def segna_rilevanza(elenco):
    """Aggiunge `rilevanza` a ogni entita' (copie); i doppioni (stessa stanza, dominio e nome) restano principali una volta sola."""
    out, visti = [], set()
    for e in elenco:
        r = rilevanza(e)
        if r == 'principale':
            k = (e.get('area'), e.get('dominio'), norm(e.get('nome')))
            if k in visti:
                r = 'secondaria'
            visti.add(k)
        out.append(dict(e, rilevanza=r))
    return out


def carica_vista(raw):
    """kv `casa_vista` -> {'mostra': set, 'nascondi': set} (le scelte dell'utente vincono sull'euristica)."""
    try:
        d = json.loads(raw) if isinstance(raw, str) else (raw if isinstance(raw, dict) else {})
    except (TypeError, ValueError):
        d = {}
    f = lambda k: {x for x in (d.get(k) or []) if isinstance(x, str)}
    return {'mostra': f('mostra'), 'nascondi': f('nascondi')}


def vista_visibile(e, vista):
    if e['id'] in vista['nascondi']:
        return False
    return e['id'] in vista['mostra'] or e['rilevanza'] == 'principale'


def imposta_vista(vista, eid, mostra, elenco):
    """Nuova vista dopo «mostra / nascondi»: il solo id noto, al massimo MAX_VISTA scelte. Ritorna il dict serializzabile."""
    per_id = {e['id']: e for e in elenco}
    if eid not in per_id:
        raise CasaErrore('Non trovo questo dispositivo.')
    m, n = set(vista['mostra']), set(vista['nascondi'])
    m.discard(eid); n.discard(eid)
    if mostra and per_id[eid]['rilevanza'] != 'principale':
        m.add(eid)
    elif not mostra and per_id[eid]['rilevanza'] == 'principale':
        n.add(eid)
    elif not mostra:
        n.add(eid)
    m &= set(per_id); n &= set(per_id)
    if len(m) + len(n) > MAX_VISTA:
        raise CasaErrore('Troppe scelte salvate: ripristina qualche dispositivo.')
    return {'mostra': sorted(m), 'nascondi': sorted(n)}


def config_vuota(cfg):
    return not (cfg['entita'] or cfg['sensibili'])


def valida_config(elenco, entita, sensibili):
    """Tiene solo cio' che esiste davvero e nella lista giusta (le sensibili solo in 'sensibili')."""
    per_id = {e['id']: e for e in elenco}
    a = sorted({i for i in entita if i in per_id and per_id[i]['classe'] != 'sensibile'})
    b = sorted({i for i in sensibili if i in per_id and per_id[i]['classe'] == 'sensibile'})
    return {'entita': a, 'sensibili': b}


def consentite(elenco, cfg):
    ok, sens = set(cfg['entita']), set(cfg['sensibili'])
    dev_ok = {(e.get('dev') or {}).get('id') for e in elenco if e['id'] in ok and (e.get('dev') or {}).get('id')}
    out = []
    for e in elenco:
        if e['id'] in (sens if e['classe'] == 'sensibile' else ok) or e_ciclo(e['id']):
            out.append(e)
        elif (e['dominio'] in ('water_heater', 'vacuum') or e.get('compagna')) and (e.get('dev') or {}).get('id') in dev_ok:
            out.append(dict(e, derivata=True))      # lo scaldabagno segue i permessi del suo dispositivo (presa/interruttori gia' consentiti)
    return out


# ------------------------------------------------------------------ abbinamento nome -> entita'

def _parole_entita(e):
    return norm(e['nome'] + ' ' + e['area']).split()


def _senza_dominio(e):
    return [w for w in norm(e['nome']).split() if w not in PAROLE_DOMINIO and w not in _STOP]


def _dominio_ok(e, doms, t):
    if not doms:
        return True
    if e['dominio'] in doms:
        # garage/cancello detti per nome => solo cover sensibili; "tapparelle" => solo normali
        if e['dominio'] == 'cover':
            garage = any(w in PAROLE_SENSIBILI_COVER for w in t.split())
            return (e['classe'] == 'sensibile') == garage or (garage and e['classe'] == 'sensibile')
        return True
    return False


def _domini_per_comando(comando):
    return {'accendi': ('light', 'switch', 'fan', 'media_player'), 'spegni': ('light', 'switch', 'fan', 'media_player'),
            'apri': ('cover',), 'chiudi': ('cover',), 'imposta': ()}.get(comando, ())


def trova(q, ents, comando=None, tutto=None):
    """Abbina il testo alle entita' (gia' filtrate: solo le consentite, oppure tutte per spiegare un rifiuto).
    Ritorna {'trovate': [...], 'ambiguo': [...]}: 'trovate' = da usare; 'ambiguo' = serve chiedere quale."""
    t = norm(q)
    doms, plur = parole_dominio(t)
    if tutto is None:
        tutto = bool(re.search(r'\b(tutt[oaie]|ogni)\b', t))
    tok = _contenuto(t)
    esatta = [e for e in ents if e['id'] == str(q).strip().lower()]
    if esatta:
        return {'trovate': esatta, 'ambiguo': []}
    cand = []
    for e in ents:
        if doms and not _dominio_ok(e, doms, t):
            continue
        parole = _parole_entita(e)
        nome_p = norm(e['nome']).split()
        punti, ok = 0, True
        for w in tok:
            if any(_combacia(w, p) for p in nome_p):
                punti += 2
            elif any(_combacia(w, p) for p in parole):
                punti += 1
            else:
                ok = False
                break
        if not ok:
            continue
        if tok and set(_radice(w) for w in tok) == set(_radice(w) for w in _senza_dominio(e)):
            punti += 10
        cand.append((punti, e))
    if not cand:
        return {'trovate': [], 'ambiguo': []}
    if tutto and not doms and comando:
        cons = _domini_per_comando(comando)
        cand = [(p, e) for p, e in cand if e['dominio'] in cons and e['classe'] != 'sensibile']
        if not cand:
            return {'trovate': [], 'ambiguo': []}
    if tutto or plur:
        norm_c = [e for _, e in cand if e['classe'] != 'sensibile']
        if norm_c:
            return {'trovate': norm_c, 'ambiguo': []}
    top = max(p for p, _ in cand)
    migliori = [e for p, e in cand if p == top]
    if len(migliori) == 1:
        return {'trovate': migliori, 'ambiguo': []}
    return {'trovate': [], 'ambiguo': migliori[:6]}


def scegli_tra(opzioni, text):
    """Risposta a 'Quale intendi?': ritorna le entita' scelte (tra le opzioni)."""
    t = norm(text)
    if re.match(r'^(tutt\w*|entramb\w*|ambedue|tutte e due)\b', t):
        return [e for e in opzioni if e['classe'] != 'sensibile']
    r = trova(text, opzioni)
    if r['trovate']:
        return r['trovate']
    m = re.match(r'^(?:la |il )?(\d)$', t) or re.match(r'^(?:la |il )?(prim|second|terz)\w*$', t)
    if m:
        g = m.group(1)
        i = {'prim': 1, 'second': 2, 'terz': 3}.get(g, int(g) if g.isdigit() else 0)
        if 1 <= i <= len(opzioni):
            return [opzioni[i - 1]]
    return []


# ------------------------------------------------------------------ servizi (elenco chiuso)

_MODI = {'heat': 'heat', 'cool': 'cool', 'auto': 'auto', 'off': 'off', 'dry': 'dry', 'fan_only': 'fan_only', 'heat_cool': 'heat_cool',
         'riscaldamento': 'heat', 'caldo': 'heat', 'raffreddamento': 'cool', 'freddo': 'cool', 'spento': 'off', 'automatico': 'auto'}


def comando_valido(c):
    c = norm(c)
    return c if c in COMANDI else None


def _valore_num(valore):
    if isinstance(valore, bool):
        return None
    if isinstance(valore, (int, float)):
        return float(valore)
    try:
        return float(str(valore).strip().replace(',', '.').rstrip('%'))
    except (TypeError, ValueError):
        return None


_AZIONI_ROBOT = {'start': 'start', 'pause': 'pause', 'stop': 'stop', 'base': 'return_to_base', 'trova': 'locate'}
_CLIMA_SCELTE = {'hvac': ('hvac_modes', 'set_hvac_mode', 'hvac_mode'), 'fan': ('fan_modes', 'set_fan_mode', 'fan_mode'),
                 'swing': ('swing_modes', 'set_swing_mode', 'swing_mode'), 'preset': ('preset_modes', 'set_preset_mode', 'preset_mode'),
                 'swingh': ('swing_horizontal_modes', 'set_swing_horizontal_mode', 'swing_horizontal_mode')}


def k_attr(k):
    return _CLIMA_SCELTE[k][2]


def _scelta(valore):
    """'fan:auto' -> ('fan', 'auto'); qualsiasi altro valore -> (None, valore)."""
    if isinstance(valore, str) and ':' in valore:
        k, v = valore.split(':', 1)
        if k in ('modo', 'hvac', 'fan', 'swing', 'preset', 'swingh', 'azione', 'opt') and 0 < len(v) <= 40:
            return k, v
    return None, valore


def _in_lista(e, chiave, v):
    """Il valore deve essere UNO di quelli che l'entita' dichiara davvero: niente altro passa."""
    lista = e['attrs'].get(chiave)
    if not isinstance(lista, list) or v not in [str(x) for x in lista]:
        raise CasaErrore("Questa opzione non e' disponibile per %s." % e['nome'])
    return v


def piano(e, comando, valore=None):
    """Servizio da chiamare per (entita', comando, valore). Solo l'elenco qui sotto, mai altro.
    Ritorna {'chiamate': [(dom, servizio, dati)], 'atteso': {...}}; CasaErrore se non si puo'."""
    dom, eid, n = e['dominio'], e['id'], _valore_num(valore)
    ch = lambda srv, **kw: [(dom, srv, dict(entity_id=eid, **kw))]  # noqa: E731
    if comando not in COMANDI:
        raise CasaErrore('Posso solo accendere, spegnere, aprire, chiudere o impostare.')
    if dom == 'light':
        if comando == 'spegni':
            return {'chiamate': ch('turn_off'), 'atteso': {'stati': ['off']}}
        if comando == 'accendi' or (comando == 'imposta' and n is not None):
            if comando == 'imposta' and n is None:
                raise CasaErrore('A che luminosità la imposto?')
            if n is not None:
                n = max(1, min(100, int(round(n))))
                return {'chiamate': ch('turn_on', brightness_pct=n), 'atteso': {'stati': ['on'], 'luminosita': n}}
            return {'chiamate': ch('turn_on'), 'atteso': {'stati': ['on']}}
    elif dom in ('switch', 'fan'):
        if comando in ('accendi',):
            return {'chiamate': ch('turn_on'), 'atteso': {'stati': ['on']}}
        if comando == 'spegni':
            return {'chiamate': ch('turn_off'), 'atteso': {'stati': ['off']}}
        if comando == 'imposta' and dom == 'fan' and n is not None:
            n = max(1, min(100, int(round(n))))
            return {'chiamate': ch('set_percentage', percentage=n), 'atteso': {'stati': ['on']}}
    elif dom == 'cover':
        if comando == 'apri':
            return {'chiamate': ch('open_cover'), 'atteso': {'stati': ['open', 'opening']}}
        if comando == 'chiudi':
            return {'chiamate': ch('close_cover'), 'atteso': {'stati': ['closed', 'closing']}}
        if comando == 'imposta' and n is not None:
            n = max(0, min(100, int(round(n))))
            return {'chiamate': ch('set_cover_position', position=n), 'atteso': {'stati': ['open', 'opening', 'closed', 'closing'], 'posizione': n}}
    elif dom == 'vacuum':
        k, v = _scelta(valore)
        if comando == 'imposta' and k == 'azione' and v in _AZIONI_ROBOT:
            return {'chiamate': ch(_AZIONI_ROBOT[v]), 'atteso': {}}
        if comando == 'imposta' and k == 'fan':
            v = _in_lista(e, 'fan_speed_list', v)
            return {'chiamate': ch('set_fan_speed', fan_speed=v), 'atteso': {'attr': {'fan_speed': v}}}
        raise CasaErrore("Del robot posso solo avviare, mettere in pausa, fermare, mandare alla base, trovarlo e cambiare la potenza.")
    elif dom == 'select':
        k, v = _scelta(valore)
        if comando == 'imposta' and k == 'opt':
            v = _in_lista(e, 'options', v)
            return {'chiamate': ch('select_option', option=v), 'atteso': {'stati': [v]}}
        raise CasaErrore("Posso solo scegliere una delle opzioni elencate.")
    elif dom == 'button':
        if comando == 'accendi' and not re.search(r'ripristina|reset|restore', eid):
            return {'chiamate': ch('press'), 'atteso': {}}
        raise CasaErrore("Questo pulsante non si usa da qui.")
    elif dom == 'water_heater':
        if comando == 'imposta':
            if n is not None:
                lo, hi = _num(e['attrs'].get('min_temp')) or 30.0, _num(e['attrs'].get('max_temp')) or 80.0
                if not lo <= n <= hi:
                    raise CasaErrore("Posso impostare l'acqua calda tra %g e %g gradi." % (lo, hi))
                return {'chiamate': ch('set_temperature', temperature=n), 'atteso': {'temperatura': n}}
            k, v = _scelta(valore)
            if k == 'modo':
                v = _in_lista(e, 'operation_list', v)
                return {'chiamate': ch('set_operation_mode', operation_mode=v), 'atteso': {'attr': {'operation_mode': v}}}
            raise CasaErrore('A quanti gradi lo imposto?')
        raise CasaErrore("Per lo scaldabagno uso l'interruttore: qui posso solo impostare temperatura e modalita'.")
    elif dom == 'climate':
        if comando == 'imposta':
            k, v = _scelta(valore)
            if k in _CLIMA_SCELTE:
                lista, srv, par = _CLIMA_SCELTE[k]
                v = _in_lista(e, lista, v)
                if k == 'hvac':
                    return {'chiamate': ch(srv, **{par: v}), 'atteso': {'stati': [v]}}
                return {'chiamate': ch(srv, **{par: v}), 'atteso': {'attr': {k_attr(k): v}}}
            if n is not None:
                lo, hi = _num(e['attrs'].get('min_temp')) or 5.0, _num(e['attrs'].get('max_temp')) or 30.0
                if not lo <= n <= hi:
                    raise CasaErrore('Posso impostare il clima tra %g e %g gradi.' % (lo, hi))
                return {'chiamate': ch('set_temperature', temperature=n), 'atteso': {'temperatura': n}}
            modo = _MODI.get(norm(valore).replace(' ', '_')) if valore is not None else None
            if modo:
                return {'chiamate': ch('set_hvac_mode', hvac_mode=modo), 'atteso': {'stati': [modo]}}
            raise CasaErrore('A quanti gradi lo imposto?')
        if comando == 'accendi':
            return {'chiamate': ch('turn_on'), 'atteso': {'stati_non': ['off']}}
        if comando == 'spegni':
            return {'chiamate': ch('turn_off'), 'atteso': {'stati': ['off']}}
    elif dom == 'media_player':
        if comando == 'accendi':
            return {'chiamate': ch('media_play'), 'atteso': {'stati': ['playing', 'buffering']}}
        if comando == 'spegni':
            return {'chiamate': ch('media_pause'), 'atteso': {'stati': ['paused', 'idle', 'off', 'standby']}}
        if comando == 'imposta':
            if n is not None:
                n = max(0, min(100, int(round(n))))
                return {'chiamate': ch('volume_set', volume_level=round(n / 100.0, 2)), 'atteso': {'volume': n}}
            v = norm(valore)
            if v in ('play', 'riproduci'):
                return {'chiamate': ch('media_play'), 'atteso': {'stati': ['playing', 'buffering']}}
            if v in ('pause', 'pausa'):
                return {'chiamate': ch('media_pause'), 'atteso': {'stati': ['paused', 'idle', 'off', 'standby']}}
            if v in ('next', 'successivo', 'avanti'):
                return {'chiamate': ch('media_next_track'), 'atteso': {}}
            if v in ('previous', 'precedente', 'indietro'):
                return {'chiamate': ch('media_previous_track'), 'atteso': {}}
            raise CasaErrore('Che volume metto?')
    elif dom == 'scene':
        if comando in ('accendi', 'imposta'):
            return {'chiamate': ch('turn_on'), 'atteso': {'cambia': True}}
    elif dom == 'lock':
        if comando == 'apri':
            return {'chiamate': ch('unlock'), 'atteso': {'stati': ['unlocked', 'unlocking', 'open', 'opening']}}
        if comando == 'chiudi':
            return {'chiamate': ch('lock'), 'atteso': {'stati': ['locked', 'locking']}}
    elif dom == 'alarm_control_panel':
        if comando == 'accendi':
            return {'chiamate': ch('alarm_arm_away'), 'atteso': {'stati': ['armed_away', 'arming', 'pending']}}
        if comando == 'spegni':
            return {'chiamate': ch('alarm_disarm'), 'atteso': {'stati': ['disarmed']}}
    elif dom == 'valve':
        if comando == 'apri':
            return {'chiamate': ch('open_valve'), 'atteso': {'stati': ['open', 'opening']}}
        if comando == 'chiudi':
            return {'chiamate': ch('close_valve'), 'atteso': {'stati': ['closed', 'closing']}}
    elif dom in ('siren', 'camera'):
        if comando == 'accendi':
            return {'chiamate': ch('turn_on'), 'atteso': {'stati': ['on', 'recording', 'streaming', 'idle']}}
        if comando == 'spegni':
            return {'chiamate': ch('turn_off'), 'atteso': {'stati': ['off']}}
    raise CasaErrore('%s: questo comando non lo posso dare.' % e['nome'])


# ------------------------------------------------------------------ esito riletto

_GENERE = {'light': 'f', 'switch': 'f', 'cover': 'f', 'climate': 'm', 'media_player': 'm', 'fan': 'm', 'scene': 'f', 'lock': 'f',
           'alarm_control_panel': 'm', 'camera': 'f', 'valve': 'f', 'siren': 'f'}


def genere(e):
    w = (norm(e['nome']).split() or [''])[0]
    if e['dominio'] == 'cover' and e['classe'] == 'sensibile':
        return 'm' if not w.endswith('a') else 'f'
    if w.endswith('a'):
        return 'f'
    if w.endswith('o'):
        return 'm'
    return _GENERE.get(e['dominio'], 'm')


def _p(e, m, f):
    return f if genere(e) == 'f' else m


def parola_stato(e, stato):
    """Stato di HA in parole, concordato con il nome dell'entita'."""
    s = str(stato)
    d = e['dominio']
    if s in ('unavailable', 'unknown', 'None', ''):
        return 'non raggiungibile'
    tab = {'on': _p(e, 'acceso', 'accesa'), 'off': _p(e, 'spento', 'spenta'), 'open': _p(e, 'aperto', 'aperta'),
           'closed': _p(e, 'chiuso', 'chiusa'), 'opening': 'in apertura', 'closing': 'in chiusura',
           'locked': _p(e, 'chiuso', 'chiusa') + ' a chiave', 'unlocked': _p(e, 'aperto', 'aperta'), 'locking': 'in chiusura',
           'unlocking': 'in apertura', 'playing': 'in riproduzione', 'paused': 'in pausa', 'idle': 'fermo', 'standby': 'in attesa',
           'heat': 'in riscaldamento', 'cool': 'in raffreddamento', 'auto': 'in automatico', 'dry': 'in deumidificazione',
           'heat_cool': 'in automatico', 'fan_only': 'solo ventola', 'disarmed': 'disattivato', 'armed_away': 'attivo',
           'armed_home': 'attivo (in casa)', 'armed_night': 'attivo (notte)', 'arming': 'in attivazione', 'pending': 'in attivazione',
           'triggered': 'scattato'}
    if d == 'climate' and s == 'off':
        return 'spento'
    return tab.get(s, s)


def descrivi(e):
    """Una riga di stato: 'Luce soggiorno: accesa al 40%'."""
    a = e['attrs']
    s = parola_stato(e, e['stato'])
    if e['dominio'] == 'light' and e['stato'] == 'on' and _num(a.get('brightness')) is not None:
        s += ' al %d%%' % round(_num(a['brightness']) * 100 / 255.0)
    elif e['dominio'] == 'cover' and _num(a.get('current_position')) is not None and e['stato'] in ('open', 'closed', 'opening', 'closing'):
        pos = int(_num(a['current_position']))
        if 0 < pos < 100:
            s = '%s al %d%%' % ('aperta' if genere(e) == 'f' else 'aperto', pos)
    elif e['dominio'] == 'climate':
        cur, imp = _num(a.get('current_temperature')), _num(a.get('temperature'))
        extra = []
        if cur is not None:
            extra.append('ora %s °C' % _fmt(cur))
        if imp is not None and e['stato'] != 'off':
            extra.append('impostato a %s °C' % _fmt(imp))
        s = s + (' (%s)' % ', '.join(extra) if extra else '')
    elif e['dominio'] == 'sensor':
        s = '%s %s' % (_fmt(_num(e['stato'])) if _num(e['stato']) is not None else e['stato'], a.get('unit_of_measurement') or '')
        s = s.strip()
    elif e['dominio'] == 'media_player' and _num(a.get('volume_level')) is not None and e['stato'] not in ('off', 'unavailable'):
        s += ', volume %d%%' % round(_num(a['volume_level']) * 100)
    elif e['dominio'] == 'binary_sensor':
        s = 'aperto' if e['stato'] == 'on' else 'chiuso' if e['stato'] == 'off' else s
    return '%s: %s' % (e['nome'], s)


def _fmt(x):
    return ('%g' % round(x, 1)).replace('.', ',')


def snapshot(e):
    return {'id': e['id'], 'nome': e['nome'], 'dominio': e['dominio'], 'classe': e['classe'], 'stato': e['stato'],
            'attrs': {k: v for k, v in e['attrs'].items() if k in ('brightness', 'current_position', 'temperature', 'hvac_mode',
                                                                   'volume_level', 'percentage', 'min_temp', 'max_temp')}}


def da_stato(eid, v, area=''):
    """Entita' (come in costruisci_elenco) da un singolo get_state(eid, attribute='all')."""
    if not isinstance(v, dict):
        return None
    r = costruisci_elenco({eid: v}, {eid: area})
    return r[0] if r else None


def verifica(e_dopo, pi, prima=None):
    """(esito, testo) dopo l'azione. esito: 'ok' | 'in_corso' | 'no'. Il testo dice SOLO cio' che risulta riletto."""
    if e_dopo is None or e_dopo['stato'] in ('unavailable', 'unknown'):
        return 'no', '%s non risponde.' % (prima['nome'] if prima else 'Il dispositivo')
    at, a, s = pi['atteso'], e_dopo['attrs'], e_dopo['stato']
    ok = True
    if 'stati' in at:
        ok = s in at['stati']
    if 'stati_non' in at:
        ok = s not in at['stati_non']
    if ok and 'luminosita' in at:
        b = _num(a.get('brightness'))
        ok = b is not None and abs(round(b * 100 / 255.0) - at['luminosita']) <= 3
    if ok and 'posizione' in at:
        p = _num(a.get('current_position'))
        ok = s in ('opening', 'closing') or (p is not None and abs(p - at['posizione']) <= 2)
    if ok and 'temperatura' in at:
        t = _num(a.get('temperature'))
        ok = t is not None and abs(t - at['temperatura']) <= 0.3
    if ok and 'attr' in at:
        ok = all(str(a.get(k)) == str(v) for k, v in at['attr'].items())
    if ok and 'volume' in at:
        v = _num(a.get('volume_level'))
        ok = v is not None and abs(v * 100 - at['volume']) <= 2
    if ok and at.get('cambia'):
        ok = prima is not None and s != prima['stato']
    if not ok:
        return 'no', 'Ho dato il comando ma %s risulta ancora %s.' % (e_dopo['nome'], parola_stato(e_dopo, s))
    if s in ('opening', 'closing', 'unlocking', 'locking', 'arming'):
        return 'in_corso', '%s: %s.' % (e_dopo['nome'], parola_stato(e_dopo, s))
    if e_dopo['dominio'] == 'scene':
        return 'ok', 'Scena %s attivata.' % e_dopo['nome']
    return 'ok', descrivi(e_dopo).replace(': ', ' ', 1) + '.' if e_dopo['dominio'] in ('light', 'switch', 'fan', 'lock', 'valve', 'siren', 'camera') \
        else descrivi(e_dopo) + '.'


# ------------------------------------------------------------------ annulla

def piano_annulla(snap):
    """Servizi per tornare allo stato memorizzato; None se non si sa come."""
    dom, eid, s, a = snap['dominio'], snap['id'], snap['stato'], snap.get('attrs') or {}
    e = {'id': eid, 'dominio': dom, 'nome': snap['nome'], 'classe': snap['classe'], 'attrs': {}}
    if s in ('unavailable', 'unknown', ''):
        return None
    if dom == 'light':
        if s == 'off':
            return piano(e, 'spegni')
        b = _num(a.get('brightness'))
        if b is not None:
            return {'chiamate': [('light', 'turn_on', {'entity_id': eid, 'brightness': int(b)})], 'atteso': {'stati': ['on']}}
        return piano(e, 'accendi')
    if dom in ('switch', 'fan'):
        return piano(e, 'accendi' if s == 'on' else 'spegni') if s in ('on', 'off') else None
    if dom == 'cover':
        p = _num(a.get('current_position'))
        if p is not None and s in ('open', 'closed'):
            return piano(e, 'imposta', p)
        return piano(e, 'apri' if s == 'open' else 'chiudi') if s in ('open', 'closed') else None
    if dom == 'climate':
        ch, at = [], {}
        if s in _MODI.values():
            ch.append(('climate', 'set_hvac_mode', {'entity_id': eid, 'hvac_mode': s}))
            at['stati'] = [s]
        t = _num(a.get('temperature'))
        if t is not None and s != 'off':
            ch.append(('climate', 'set_temperature', {'entity_id': eid, 'temperature': t}))
            at['temperatura'] = t
        return {'chiamate': ch, 'atteso': at} if ch else None
    if dom == 'media_player':
        ch, at = [], {}
        if s == 'playing':
            ch.append(('media_player', 'media_play', {'entity_id': eid}))
            at['stati'] = ['playing', 'buffering']
        elif s in ('paused', 'idle', 'off', 'standby'):
            ch.append(('media_player', 'media_pause', {'entity_id': eid}))
            at['stati'] = ['paused', 'idle', 'off', 'standby']
        v = _num(a.get('volume_level'))
        if v is not None:
            ch.append(('media_player', 'volume_set', {'entity_id': eid, 'volume_level': v}))
            at['volume'] = round(v * 100)
        return {'chiamate': ch, 'atteso': at} if ch else None
    if dom == 'lock':
        return piano(e, 'chiudi' if s == 'locked' else 'apri') if s in ('locked', 'unlocked') else None
    if dom == 'valve':
        return piano(e, 'apri' if s == 'open' else 'chiudi') if s in ('open', 'closed') else None
    if dom in ('siren', 'camera'):
        return piano(e, 'accendi' if s == 'on' else 'spegni') if s in ('on', 'off') else None
    return None  # scene, allarme: non si annullano


def memoria_annulla(voci, quando, descr=''):
    return json.dumps({'quando': quando.isoformat(timespec='seconds'), 'voci': voci, 'descr': descr[:200]})


def leggi_annulla(raw, adesso):
    """Ultimo stato memorizzato, se non e' passata piu' di un'ora."""
    try:
        d = json.loads(raw) if raw else {}
        q = datetime.fromisoformat(d['quando'])
    except (ValueError, KeyError, TypeError):
        return None
    if adesso - q > timedelta(minutes=SCADENZA_ANNULLA_MIN) or not d.get('voci'):
        return None
    return d


def coerente(testo_utente, comando, e):
    """Controllo anti-iniezione per i comandi scelti dall'IA: la frase DELL'UTENTE deve davvero chiedere
    quel tipo di azione e citare l'entita' (per nome, stanza o tipo)."""
    t = norm(testo_utente)
    verbo = {'accendi': r'\b(accend\w*|attiva\w*|metti\w*|avvia\w*|riproduci|play|fai partire|riaccendi)\b',
             'spegni': r'\b(spegn\w+|disattiva\w*|stacca\w*|ferma\w*|pausa|metti\w*)\b',
             'apri': r'\b(apri\w*|alza\w*|solleva\w*|sblocca\w*|apr\w+)\b',
             'chiudi': r'\b(chiud\w+|abbass\w+|serra\w*|blocca\w*)\b',
             'imposta': r'\b(imposta\w*|metti\w*|regola\w*|porta\w*|setta\w*|fissa\w*|alza\w*|abbass\w+|vorrei|voglio|scalda\w*|raffredda\w*|volume)\b'}[comando]
    if not re.search(verbo, t):
        return False
    doms, _ = parole_dominio(t)
    if e['dominio'] in doms:
        return True
    parole = t.split()
    return any(_combacia(w, p) for w in _contenuto(t) for p in _parole_entita(e)) or any(
        PAROLE_DOMINIO.get(w, ('',))[0] == e['dominio'] for w in parole)


def chat_vuole_annullare(text):
    """'annulla' / 'ripristina' detto senza niente in sospeso: vuol dire tornare allo stato precedente."""
    return bool(re.match(r'^(annulla|ripristina|rimetti|torna)', norm(text)))


# ------------------------------------------------------------------ suggerimenti e riepilogo (solo lettura)
TEMP_MIN, TEMP_MAX = 16.0, 27.0       # fuori da qui, in una stanza, vale la pena dirlo
# sensori di temperatura che NON misurano l'aria di una stanza (acqua calda, caldaia, elettrodomestici, processori): niente avviso «fa caldo»
TEMP_NON_AMBIENTE = ('scaldabagno', 'boiler', 'caldaia', 'acqua', 'water', 'heater', 'forno', 'oven', 'frigo', 'fridge', 'congelator', 'freezer',
                     'esterno', 'esterna', 'esterni', 'esterne', 'outdoor', 'outside', 'exterior', 'external', 'fuori', 'giardino', 'balcone', 'terrazzo', 'terrazza',
                     'namodule1', 'cpu', 'processor', 'soc', 'batteria', 'battery', 'piscina', 'pool', 'serbatoio', 'tank', 'mandata', 'ritorno', 'pannello', 'solare')
TEMP_ARIA_MAX = 45.0                  # sopra questo valore non e' l'aria di una stanza


def _temp_ambiente(e, v):
    """True se il sensore misura l'aria di una stanza (non uno scaldabagno, una caldaia o un elettrodomestico)."""
    dev = e.get('dev') or {}
    nome = ('%s %s %s %s' % (e.get('id') or '', e.get('nome') or '', dev.get('nome') or '', dev.get('modello') or '')).lower()
    return v <= TEMP_ARIA_MAX and not any(p in nome for p in TEMP_NON_AMBIENTE)

ORA_NOTTE = 23                         # luci accese da qui in poi (fino alle 6) sono "dimenticate"
ORA_TRAMONTO = 17.5                    # d'inverno e' buio: tapparelle ancora aperte da qui in poi
APERTURE = ('door', 'window', 'opening', 'garage_door')


def _azione(etichetta, testo, sensibile=False):
    """Un comando casa da mandare in chat. Le cose delicate (serrature, cancelli...) hanno SEMPRE conferma_richiesta:
    chi chiama deve chiedere il tocco e la chat chiede comunque «Confermi?» (casa_conferma)."""
    return {'etichetta': etichetta, 'cmd': 'chat', 'args': {'text': testo}, 'conferma_richiesta': bool(sensibile)}


def _nome_area(e):
    return e['nome'] + (' (%s)' % e['area'] if e['area'] else '')


def _ora_decimale(adesso):
    return adesso.hour + adesso.minute / 60.0


def schede_casa(ents, adesso):
    """Schede 'casa' dallo stato REALE delle sole entita' consentite. Nessuna azione parte da sola.
    ents: elenco come da consentite(); adesso: datetime. Ritorna [{id, tipo, titolo, testo, azioni, sensibile}],
    le delicate (serrature, garage/cancelli sbloccati o aperti) per prime. Non conosce la presenza di persone."""
    out = []
    ora = _ora_decimale(adesso)
    notte = adesso.hour >= ORA_NOTTE or adesso.hour < 6
    # 1) cose delicate lasciate aperte o sbloccate (serve la conferma a tocco per rimediare)
    for e in ents:
        if e['classe'] != 'sensibile':
            continue
        if e['dominio'] == 'lock' and e['stato'] == 'unlocked':
            out.append({'id': 'casa:lock.%s' % e['id'].split('.', 1)[1], 'tipo': 'casa', 'sensibile': True,
                        'titolo': 'Serratura aperta', 'testo': '%s e\' sbloccata.' % _nome_area(e),
                        'azioni': [_azione('Chiudi', 'chiudi %s' % e['nome'], True)]})
        elif e['dominio'] == 'cover' and e['stato'] == 'open' and (notte or ora >= ORA_TRAMONTO):
            out.append({'id': 'casa:cover.%s' % e['id'].split('.', 1)[1], 'tipo': 'casa', 'sensibile': True,
                        'titolo': 'Aperto', 'testo': '%s e\' aperto.' % _nome_area(e),
                        'azioni': [_azione('Chiudi', 'chiudi %s' % e['nome'], True)]})
    # 2) luci accese di notte
    luci = [e for e in ents if e['dominio'] == 'light' and e['stato'] == 'on']
    if luci and notte:
        n = len(luci)
        nomi = ', '.join(_nome_area(e) for e in luci[:3]) + (' e altre %d' % (n - 3) if n > 3 else '')
        out.append({'id': 'casa:luci', 'tipo': 'casa', 'sensibile': False,
                    'titolo': 'Luci accese' if n > 1 else 'Luce accesa',
                    'testo': 'A quest\'ora: %s.' % nomi,
                    'azioni': [_azione('Spegni tutte' if n > 1 else 'Spegni', 'spegni tutte le luci' if n > 1 else 'spegni %s' % luci[0]['nome'])]})
    # 3) tapparelle aperte quando fa buio
    tapp = [e for e in ents if e['dominio'] == 'cover' and e['classe'] == 'normale' and e['stato'] == 'open']
    if tapp and (notte or ora >= ORA_TRAMONTO):
        n = len(tapp)
        out.append({'id': 'casa:tapparelle', 'tipo': 'casa', 'sensibile': False,
                    'titolo': 'Tapparelle aperte',
                    'testo': '%d %s ancora %s, ormai e\' buio.' % (n, 'tapparella' if n == 1 else 'tapparelle', 'aperta' if n == 1 else 'aperte'),
                    'azioni': [_azione('Chiudi tutte' if n > 1 else 'Chiudi', 'chiudi tutte le tapparelle' if n > 1 else 'chiudi %s' % tapp[0]['nome'])]})
    # 4) finestre o porte aperte con il clima acceso
    clima = [e for e in ents if e['dominio'] == 'climate' and e['stato'] not in ('off', 'unavailable', 'unknown', '')]
    aperte = [e for e in ents if e['dominio'] == 'binary_sensor' and e['attrs'].get('device_class') in APERTURE and e['stato'] == 'on']
    if clima and aperte:
        out.append({'id': 'casa:clima_aperto', 'tipo': 'casa', 'sensibile': False,
                    'titolo': 'Clima acceso con la finestra aperta',
                    'testo': '%s e\' aperto e %s e\' acceso: spreco.' % (_nome_area(aperte[0]), clima[0]['nome']),
                    'azioni': [_azione('Spegni il clima', 'spegni %s' % clima[0]['nome']),
                               _azione('Che cosa e\' aperto', 'cosa e\' aperto in casa')]})
    # 5) temperatura fuori range in una stanza
    for e in ents:
        if e['dominio'] == 'sensor' and e['attrs'].get('device_class') == 'temperature' and e['area']:
            v = _num(e['stato'])
            if v is not None and (v < TEMP_MIN or v > TEMP_MAX) and _temp_ambiente(e, v):
                out.append({'id': 'casa:temp.%s' % e['id'].split('.', 1)[1], 'tipo': 'casa', 'sensibile': False,
                            'titolo': 'Fa freddo' if v < TEMP_MIN else 'Fa molto caldo',
                            'testo': '%s: %s %s.' % (e['area'], _fmt(v), e['attrs'].get('unit_of_measurement') or '°C'),
                            'azioni': [_azione('Dimmi lo stato', 'che temperatura c\'e\' in %s' % e['area'])]})
                break  # una sola scheda di temperatura alla volta
    out.sort(key=lambda s: not s['sensibile'])
    return out


def riepilogo_casa(ents, puo_annullare=False):
    """Riepilogo compatto per la UI + 4-6 azioni rapide SICURE (mai serrature, allarmi, garage, cancelli):
    {'riepilogo': {...}, 'azioni': [{'etichetta', 'testo'}]}; 'testo' e' la frase da mandare alla chat."""
    luci_on = [e for e in ents if e['dominio'] == 'light' and e['stato'] == 'on']
    luci = [e for e in ents if e['dominio'] == 'light']
    temps = []
    for e in ents:
        if e['dominio'] == 'sensor' and e['attrs'].get('device_class') == 'temperature':
            v = _num(e['stato'])
            if v is not None:
                temps.append({'area': e['area'], 'nome': e['nome'], 'valore': v, 'unita': e['attrs'].get('unit_of_measurement') or '°C'})
        elif e['dominio'] == 'climate':
            v = _num(e['attrs'].get('current_temperature'))
            if v is not None:
                temps.append({'area': e['area'], 'nome': e['nome'], 'valore': v, 'unita': '°C'})
    tapp = [e for e in ents if e['dominio'] == 'cover' and e['classe'] == 'normale']
    tapp_ap = [e for e in tapp if e['stato'] == 'open']
    aperture = [{'nome': e['nome'], 'area': e['area'], 'tipo': e['attrs'].get('device_class')}
                for e in ents if e['dominio'] == 'binary_sensor' and e['attrs'].get('device_class') in APERTURE and e['stato'] == 'on']
    sens = [{'nome': e['nome'], 'dominio': e['dominio'], 'stato': e['stato']} for e in ents if e['classe'] == 'sensibile']
    clima_on = [e for e in ents if e['dominio'] == 'climate' and e['stato'] not in ('off', 'unavailable', 'unknown', '')]
    rie = {'luci_accese': [{'nome': e['nome'], 'area': e['area']} for e in luci_on], 'n_luci_accese': len(luci_on), 'n_luci': len(luci),
           'temperature': temps[:8],
           'tapparelle': {'aperte': len(tapp_ap), 'chiuse': len(tapp) - len(tapp_ap), 'totale': len(tapp)},
           'aperture': aperture, 'sensibili': sens, 'clima_acceso': len(clima_on)}
    az = []
    if luci_on:
        az.append({'etichetta': 'Spegni tutte le luci', 'testo': 'spegni tutte le luci'})
    if tapp_ap:
        az.append({'etichetta': 'Chiudi le tapparelle', 'testo': 'chiudi tutte le tapparelle'})
    if clima_on and aperture:
        az.append({'etichetta': 'Spegni il clima', 'testo': 'spegni %s' % clima_on[0]['nome']})
    if temps:
        az.append({'etichetta': 'Che temperatura c\'e\'', 'testo': 'che temperatura c\'e\''})
    if aperture or any(e['dominio'] == 'binary_sensor' for e in ents):
        az.append({'etichetta': 'Cosa e\' aperto', 'testo': 'cosa e\' aperto in casa'})
    if luci and not luci_on:
        az.append({'etichetta': 'Quali luci sono accese', 'testo': 'quali luci sono accese'})
    if puo_annullare:
        az.append({'etichetta': 'Annulla l\'ultima azione', 'testo': 'annulla'})
    return {'riepilogo': rie, 'azioni': az[:6]}


# ------------------------------------------------------------------ Casa v3: dispositivi, stanze e gruppi di sistema
# Una tessera per dispositivo FISICO dentro la sua stanza; AdGuard, Frigate/telecamere, Sonos/multimedia e meteo sono GRUPPI
# fuori dalle stanze. Le entita' restano tutte consentite (notifiche, controlli): qui si decide solo come mostrarle.
import re as _re

GRUPPI = {   # id -> (nome, icona)
    'adguard': ('AdGuard Home', 'rete'), 'frigate': ('Telecamere e Frigate', 'camera'),
    'media': ('Sonos e multimedia', 'musica'), 'meteo': ('Meteo e temperature', 'meteo')}
ORDINE_TIPI = ('luce', 'tapparella', 'clima', 'media', 'elettrodomestico', 'aspirapolvere', 'presa', 'sicurezza', 'telecamera', 'rete', 'altro')
_PRIORITA = ('cover', 'light', 'climate', 'vacuum', 'media_player', 'lock', 'fan')
_RE_FRIGATE = _re.compile(r'^switch\.[a-z0-9_]+_(detect|motion|recordings|snapshots|review_alerts|review_detections)$')
_ELETTRO = ('frigorifero', 'freezer', 'lavatrice', 'asciugat', 'asciugabiancheria', 'lavastoviglie', 'scaldabagno', 'boiler', 'forno')
_ALIAS = {'asciugatrice': 'asciugabiancheria', 'freezer': 'frigorifero'}
_AREA_DEFAULT = {'frigorifero': 'Cucina', 'lavastoviglie': 'Cucina'}
_PRIVATE = ('iphone', 'ipad', 'body temperature', 'basal', 'pre release', 'macbook')


def _blob_e(e):
    d = e.get('dev') or {}
    return norm('%s %s %s %s %s' % (e.get('id', ''), e.get('nome', ''), d.get('nome', ''), d.get('modello', ''), d.get('produttore', '')))


def _gruppo_di(e):
    """Gruppo di sistema a cui appartiene l'entita' (o None)."""
    b = _blob_e(e)
    eid, dom = e['id'], e['dominio']
    if 'adguard' in b:
        return 'adguard'
    if _RE_FRIGATE.match(eid) or 'video 1' in b or 'video_1' in eid:
        return 'frigate'
    if 'netatmo' in b or 'arpa ' in b + ' ' or eid.startswith(('sensor.arpa_', 'sensor.niguarda_')):
        return 'meteo'
    if dom == 'media_player' and 'tv' not in b.split() and 'televisione' not in b:
        return 'media'
    if 'sonos' in b or 'airsonos' in b:
        return 'media'
    return None


def _privata(e):
    d = e.get('dev') or {}
    b = norm('%s %s %s' % (e.get('id', ''), e.get('nome', ''), d.get('nome', '')))       # senza produttore: Daikin e' il clima vero
    return any(p in b for p in _PRIVATE) or 'tapparelle aperte' in b or 'renderer' in b or 'rincon' in b


def _tipo_dispositivo(princ, ents):
    b = ' '.join(_blob_e(e) for e in ents)
    if any(w in b for w in ('s7 maxv', 'maxv', 'aspirapolvere', 'robot')):
        return 'aspirapolvere'
    if any(w in b for w in _ELETTRO):
        return 'elettrodomestico'
    if princ:
        d = princ['dominio']
        if princ['classe'] == 'sensibile' and d in ('lock', 'alarm_control_panel', 'camera', 'valve', 'siren'):
            return 'sicurezza'
        return {'cover': 'tapparella', 'light': 'luce', 'climate': 'clima', 'media_player': 'media', 'fan': 'presa', 'switch': 'presa'}.get(d, 'altro')
    return 'altro'


def _principale(ents, tipo):
    for dom in _PRIORITA:
        c = [e for e in ents if e['dominio'] == dom]
        if c:
            return c[0]
    sw = [e for e in ents if e['dominio'] == 'switch']
    pw = [e for e in sw if _re.search(r'(_power|_protezione|_alimentazione)$', e['id'])]
    if pw:
        return pw[0]
    if tipo in ('elettrodomestico', 'aspirapolvere'):
        return None
    if len(sw) == 1 and len(ents) == 1:
        return sw[0]
    return None


def _e_out(e):
    return {'id': e['id'], 'nome': e['nome'], 'dominio': e['dominio'], 'stato': e['stato'], 'sensibile': e['classe'] == 'sensibile',
            'lettura': e['classe'] == 'lettura', 'attrs': e['attrs'], 'cambiato': e.get('cambiato', '')}


def _fmt_temp(v):
    n = _num(v)
    if n is None:
        return None
    t = ('%d' % round(n)) if abs(n - round(n)) < 0.05 else ('%.1f' % n).replace('.', ',')
    return t + '°'


def _porte_di(ents):
    """Sensori porta/finestra del dispositivo: (aperta?, noto?, cambiato) usando il piu' RECENTE tra i doppioni."""
    ps = [e for e in ents if e['dominio'] == 'binary_sensor' and e['attrs'].get('device_class') in BINARI_UTILI
          and e['stato'] not in ('unavailable', 'unknown')]
    if not ps:
        return None
    ult = max(ps, key=lambda e: e.get('cambiato') or '')
    return {'aperta': ult['stato'] == 'on', 'cambiato': ult.get('cambiato', '')}


_CICLO_RUN = ('run', 'running', 'inprogress', 'in_progress', 'delayedstart', 'delayed_start', 'active', 'in funzione', 'in corso', 'washing', 'drying', 'rinsing', 'spinning')
_CICLO_PAUSA = ('pause', 'paused', 'in pausa')
_CICLO_FINE = ('finished', 'finito', 'end', 'ended', 'completed')


def _ciclo(ents):
    """Stato REALE della macchina (lavatrice, asciugatrice, lavastoviglie): 'in_corso' | 'pausa' | 'finito' | None.
    Lo switch/presa 'power' di Home Connect resta 'off' anche a ciclo avviato: contano il sensore di stato attuale,
    il binary_sensor '*_attiva' e la potenza assorbita."""
    visti = False
    for e in ents:
        if e['stato'] in ('unavailable', 'unknown', 'none', ''):
            continue
        k = norm(e['id'] + ' ' + e['nome'])
        st = norm(str(e['stato']))
        if e['dominio'] == 'sensor' and _re.search(r'(stato attuale|stato_attuale|operation_state|stato macchina|program_phase)', e['id'] + ' ' + k.replace(' ', '_') + ' ' + k):
            visti = True
            if st.replace(' ', '') in _CICLO_RUN or st in _CICLO_RUN:
                return 'in_corso'
            if st in _CICLO_PAUSA:
                return 'pausa'
            if st in _CICLO_FINE:
                return 'finito'
        if e['dominio'] == 'binary_sensor' and e['id'].endswith(('_attiva', '_attivo', '_in_funzione', '_running')) and e['stato'] == 'on':
            return 'in_corso'
        if e['dominio'] == 'sensor' and e['attrs'].get('device_class') == 'power':
            n = _num(e['stato'])
            if n is not None and n > 5:
                return 'in_corso'
    return None


MODI_IT = {'program': 'Programma', 'programma': 'Programma', 'green': 'Eco', 'eco': 'Eco', 'boost': 'Potenziato', 'fast': 'Rapido',
           'imemory': 'Memoria', 'i-memory': 'Memoria', 'manual': 'Manuale', 'auto': 'Auto', 'off': 'Spento', 'night': 'Notte',
           'on': 'Acceso', 'performance': 'Prestazioni', 'electric': 'Elettrico', 'heat_pump': 'Pompa di calore', 'high_demand': 'Alta richiesta'}


def modo_it(v):
    k = str(v).strip().lower()
    return MODI_IT.get(k) or (k.replace('_', ' ').capitalize() if k else '')


STATI_ROBOT = {'docked': 'Alla base', 'charging': 'In carica', 'charging_complete': 'Carico', 'cleaning': 'In pulizia', 'returning': 'Torna alla base', 'returning_home': 'Torna alla base',
               'paused': 'In pausa', 'idle': 'Inattivo', 'error': 'Errore', 'segment_cleaning': 'Pulizia stanza', 'zoned_cleaning': 'Pulizia zona', 'spot_cleaning': 'Pulizia punto',
               'emptying_the_bin': 'Svuotamento', 'washing_the_mop': 'Lavaggio mocio', 'drying_the_mop': 'Asciugatura mocio', 'going_to_wash_the_mop': 'Va a lavare il mocio',
               'charging_problem': 'Problema di ricarica', 'device_offline': 'Non raggiungibile', 'unknown': 'Sconosciuto', 'waiting_for_orders': 'In attesa'}


def stato_robot(v):
    k = str(v or '').strip().lower()
    return STATI_ROBOT.get(k) or (k.replace('_', ' ').capitalize() if k else '')


def _batteria(ents):
    for e in ents:
        if e['dominio'] == 'sensor' and (e['attrs'].get('device_class') == 'battery' or e['id'].endswith('_batteria') or e['id'].endswith('_battery')):
            n = _num(e['stato'])
            if n is not None:
                return int(round(n))
    return None


def _sintesi(tipo, nome, princ, ents):
    """Riga di stato breve per gli elettrodomestici (frigo, lavastoviglie, boiler...): {testo, avviso}. Mai «Accesa» per un frigo."""
    if tipo == 'aspirapolvere' and princ and princ['dominio'] == 'vacuum':
        st = next((e for e in ents if e['dominio'] == 'sensor' and e['id'].endswith('_stato') and e['stato'] not in ('unavailable', 'unknown')), None)
        parti = [stato_robot(st['stato'] if st else princ['stato'])]
        b = _batteria(ents)
        if b is not None:
            parti.append('%d%%' % b)
        err = next((e for e in ents if e['id'].endswith('_errore_aspirapolvere') or e['id'].endswith('_vacuum_error')), None)
        avviso = bool(err and str(err['stato']).lower() not in ('none', 'no_error', 'unknown', 'unavailable', ''))
        return {'testo': ' · '.join(x for x in parti if x), 'avviso': avviso}
    if tipo != 'elettrodomestico':
        return None
    n = norm(nome + ' ' + ' '.join(e['id'] for e in ents))
    porta = _porte_di(ents)
    pt = None
    if porta:
        pt = 'Porta APERTA' if porta['aperta'] else 'Porta chiusa'
    parti = []
    avviso = bool(porta and porta['aperta'])
    if 'frigor' in n or 'freezer' in n:
        temps = {'frigo': None, 'freezer': None}
        for e in ents:
            if e['dominio'] == 'sensor' and e['attrs'].get('device_class') == 'temperature' and e['stato'] not in ('unavailable', 'unknown'):
                temps['freezer' if 'freezer' in norm(e['id'] + ' ' + e['nome']) else 'frigo'] = _fmt_temp(e['stato'])
        tt = ' / '.join(x for x in (temps['frigo'], temps['freezer']) if x)
        parti = [x for x in (pt, tt) if x]
    elif 'lavastoviglie' in n:
        parti = [pt] if pt else []
    elif 'scaldabagno' in n or 'boiler' in n:
        wh = next((e for e in ents if e['dominio'] == 'water_heater' and e['stato'] not in ('unavailable', 'unknown')), None)
        acceso = (princ['stato'] == 'on') if princ else (wh is not None and str(wh['stato']).lower() != 'off')
        parti.append('Acceso' if acceso else 'Spento')
        if wh is not None:
            if acceso and wh['attrs'].get('operation_mode'):
                parti.append(modo_it(wh['attrs']['operation_mode']))
            t = _fmt_temp(wh['attrs'].get('current_temperature'))
            if t:
                parti.append('acqua ' + t)
    else:
        ciclo = _ciclo(ents)
        if ciclo == 'in_corso':
            parti.append('In funzione')
        elif ciclo == 'pausa':
            parti.append('In pausa')
        elif princ:
            parti.append('Accesa' if princ['stato'] == 'on' else 'Spenta')
        elif ciclo == 'finito':
            parti.append('Ciclo finito')
        if pt:
            parti.append(pt)
    return {'testo': ' · '.join(parti), 'avviso': avviso} if parti else None


def _apertura(ents):
    """'aperta' | 'chiusa' | None dai sensori porta/finestra del dispositivo (es. la finestra della tapparella)."""
    p = _porte_di(ents)
    if not p:
        return None
    return {'stato': 'aperta' if p['aperta'] else 'chiusa', 'cambiato': p['cambiato']}


def _dt(v):
    """ISO 8601 (con o senza fuso) -> datetime UTC, oppure None."""
    try:
        x = str(v or '').strip()
        if not x or x.lower() in ('unknown', 'unavailable', 'none', '—'):
            return None
        d = _dt_mod.datetime.fromisoformat(x.replace('Z', '+00:00'))
        if d.tzinfo is None:
            d = d.replace(tzinfo=_dt_mod.timezone.utc)
        return d.astimezone(_dt_mod.timezone.utc)
    except Exception:
        return None


_ORA_TEST = [None]   # i test fissano «adesso»


def _adesso():
    return _ORA_TEST[0] or _dt_mod.datetime.now(_dt_mod.timezone.utc)


def _fine_ciclo(ents, ciclo, nome=''):
    """Timer di fine ciclo di una macchina o del boiler: {fine_ciclo ISO UTC, rimanente_s, avanzamento?, fine_tipo, terminato_da_s?} oppure None.
    Fonti, in ordine: sensore «tempo rimanente» a istante (timestamp), attributo orario_fine del template, minuti rimanenti (template/Ariston).
    Il boiler conta solo mentre sta davvero scaldando. Dati vecchi (> 1 h dopo la fine) e macchine ferme senza timer: nessun timer."""
    ora = _adesso()
    k = norm(nome + ' ' + ' '.join(e['id'] for e in ents))
    boiler = 'scaldabagno' in k or 'boiler' in k
    fine = None
    totale_min = None
    for e in ents:
        i = e['id']
        if not e_fine(i) or e['dominio'] != 'sensor':
            continue
        st = str(e['stato'])
        if i.endswith('_total_time'):
            n = _num(st)
            if n and n > 0:
                totale_min = n
            continue
        if i.endswith(('_tempo_rimanente', '_tempo_rimanente_completo', '_tempo_rimanente_hh_mm_ss')) or i.endswith('_remaining_time'):
            d = _dt(st)
            if d is None:
                d = _dt(e['attrs'].get('orario_fine')) or _dt(e['attrs'].get('tempo_rimanente_raw'))
            if d is None:
                n = _num(st)
                if n is not None and n > 0 and (e['attrs'].get('unit_of_measurement') in ('min', None, '') or i.endswith('_remaining_time')):
                    d = ora + _dt_mod.timedelta(minutes=n)
            if d is not None and (fine is None or d > fine):
                fine = d
    if boiler:
        scalda = any(e['id'].endswith('_is_heating') and e['stato'] == 'on' for e in ents)
        if not scalda:
            return None
    if fine is None:
        return None
    resta = int((fine - ora).total_seconds())
    out = {'fine_ciclo': fine.strftime('%Y-%m-%dT%H:%M:%SZ'), 'fine_tipo': 'riscaldamento' if boiler else 'ciclo'}
    if resta > 0:
        if ciclo not in ('in_corso', 'pausa') and not boiler:
            return None        # timestamp rimasto di un ciclo gia' fermo: non e' un conto alla rovescia
        out['rimanente_s'] = resta
        if totale_min:
            out['avanzamento'] = int(max(0, min(99, round(100 * (1 - resta / (totale_min * 60.0))))))
        else:
            for e in ents:
                a = _num(e['attrs'].get('avanzamento')) if e['id'].endswith(('_tempo_rimanente_hh_mm_ss',)) else None
                if a is not None:
                    out['avanzamento'] = int(max(0, min(99, round(a))))
    else:
        if -resta > 3600 or boiler:
            return None
        out['rimanente_s'] = 0
        if ciclo not in ('in_corso', 'pausa'):
            out['terminato_da_s'] = -resta     # ciclo appena finito
    return out


def _costruisci_d(did, nome, ents, area=''):
    tipo = _tipo_dispositivo(_principale(ents, 'altro'), ents)
    princ = _principale(ents, tipo)
    ctrl = [e for e in ents if e['classe'] != 'lettura' and e is not princ]
    mis = [e for e in ents if e['classe'] == 'lettura' and not e_fine(e['id'])]
    if tipo == 'tapparella' and 'tapparell' not in norm(nome):
        nome = 'Tapparella ' + nome.lower()
    d = {'id': did, 'nome': nome, 'tipo': tipo, 'principale': _e_out(princ) if princ else None,
         'controlli': [_e_out(e) for e in ctrl], 'misure': [_e_out(e) for e in mis], '_area': area, '_tutte': [e['id'] for e in ents]}
    sint = _sintesi(tipo, nome, princ, ents)
    if sint:
        d['sintesi'] = sint
    if tipo == 'elettrodomestico' and not any(w in norm(nome) for w in ('frigor', 'freezer')):
        c = _ciclo(ents)
        if c:
            d['attivo'] = c in ('in_corso', 'pausa')
        fc = _fine_ciclo(ents, c, nome)
        if fc:
            d.update(fc)
    ap = _apertura(ents)
    if ap:
        d['apertura'] = ap
    return d


def _nome_disp(ents, area=''):
    d = next((e['dev'] for e in ents if e.get('dev') and e['dev'].get('nome')), None)
    if d:
        return d['nome']
    return ents[0]['nome']


def _chiave_alias(e):
    b = norm(e['id'].split('.', 1)[1].replace('_', ' '))
    for w in _ELETTRO:
        if w in b:
            return 'asciugabiancheria' if w == 'asciugat' else _ALIAS.get(w, w)
    return None


def aperture(elenco):
    """Tutte le porte e finestre della casa con il loro stato, SEMPRE (anche se il sensore e' agganciato a una tapparella o a un
    elettrodomestico): [{id, nome, stanza, tipo, stato:'aperta'|'chiusa'|'non disponibile', cambiato}] — aperte per prime.
    I doppioni (stesso infisso visto da due sensori) valgono una voce sola, con lo stato piu' recente."""
    aree = sorted({e['area'] for e in elenco if e.get('area')}, key=len, reverse=True)
    gruppi = {}
    for e in elenco:
        if e['dominio'] != 'binary_sensor' or e['classe'] != 'lettura' or e['attrs'].get('device_class') not in BINARI_UTILI or _privata(e):
            continue
        if e['attrs'].get('device_class') == 'garage_door':
            continue
        d = e.get('dev') or {}
        testo = norm('%s %s %s' % (e['id'].split('.', 1)[1].replace('_', ' '), e['nome'], d.get('nome', '')))
        stanza = e.get('area') or next((a for a in aree if norm(a) in testo), '')
        if 'frigor' in testo or 'freezer' in testo:
            chiave, tipo, nome = ('frigorifero',), 'frigorifero', 'Porta frigorifero'
        elif 'lavastoviglie' in testo:
            chiave, tipo, nome = ('lavastoviglie',), 'lavastoviglie', 'Porta lavastoviglie'
        elif 'asciugat' in testo or 'lavatrice' in testo:
            chiave, tipo, nome = (e['id'],), 'elettrodomestico', e['nome']
        elif 'portafinestra' in testo or 'finestra' in testo or e['attrs'].get('device_class') == 'window':
            chiave, tipo, nome = (stanza, 'infisso'), 'infisso', ''
        else:
            chiave, tipo, nome = (stanza, e['id']), 'porta', ''
        g = gruppi.setdefault(chiave, {'es': [], 'tipo': tipo, 'nome': nome, 'stanza': stanza, 'pf': False})
        g['es'].append(e)
        if 'portafinestra' in testo:
            g['pf'] = True
    out = []
    for g in gruppi.values():
        valide = [e for e in g['es'] if e['stato'] not in ('unavailable', 'unknown')]
        ref = max(valide or g['es'], key=lambda e: (e.get('cambiato') or '', bool(e.get('area'))))
        stato = 'non disponibile' if not valide else ('aperta' if ref['stato'] == 'on' else 'chiusa')
        nome = g['nome']
        if g['tipo'] == 'infisso':
            nome = ('Portafinestra' if g['pf'] else 'Finestra') + ((' ' + g['stanza']) if g['stanza'] else '')
        elif g['tipo'] == 'porta':
            nome = ref['nome'] if g['stanza'] and norm(g['stanza']) in norm(ref['nome']) else ((ref['nome'] + ' ' + g['stanza']).strip())
        elif g['stanza'] and g['tipo'] in ('elettrodomestico',):
            nome = (nome + ' ' + g['stanza']).strip()
        if not g['stanza'] and g['tipo'] in ('frigorifero', 'lavastoviglie'):
            g['stanza'] = _AREA_DEFAULT.get(g['tipo'], '')
        out.append({'id': ref['id'], 'nome': nome[:60], 'stanza': g['stanza'], 'tipo': g['tipo'], 'stato': stato, 'cambiato': ref.get('cambiato', '')})
    out.sort(key=lambda a: (a['stato'] != 'aperta', a['stato'] == 'non disponibile', norm(a['stanza']), norm(a['nome'])))
    return out


# mai nascoste solo perche' senza stanza/dispositivo: vanno in «Altro»
_SEMPRE_VISIBILI = ('cover', 'climate', 'media_player', 'vacuum', 'lock')


def _chiave_nome(n):
    """Nome senza maiuscole, spazi e numeri finali: «CAMERA»/«Camera», «Living Room 2 2» -> stessa chiave."""
    return _re.sub(r'(\s*\d+)+$', '', norm(n)).strip()


def _dedup_nomi(lista, scarti):
    """Un solo dispositivo per nome (ignorando maiuscole e numeri finali): tiene quello con piu' dati."""
    vis = {}
    for d in lista:
        k = _chiave_nome(d['nome'])
        peso = len(d['controlli']) + len(d['misure']) + (1 if d['principale'] else 0)
        if k not in vis or peso > vis[k][0]:
            vis[k] = (peso, d)
    ids = {id(v[1]) for v in vis.values()}
    for d in lista:
        if id(d) not in ids:
            scarti.append(d)
    return [d for d in lista if id(d) in ids]


def raggruppa(elenco, vista=None):
    """Elenco di costruisci_elenco (consentite, con `dev` se noto) -> (stanze, gruppi, nascosti).
    stanze: [{nome, dispositivi:[D]}], gruppi: [{id,nome,tipo,icona,dispositivi:[D]}], nascosti: [{id,nome,stanza,motivo}]."""
    vista = vista or {'mostra': set(), 'nascondi': set()}
    nascosti, per_gruppo, resto = [], {g: [] for g in GRUPPI}, []
    nd, nd_gruppo, doppioni = [], {}, []
    for e in elenco:
        if e['stato'] in ('unavailable', 'unknown') and e['id'] not in vista['mostra'] and not _privata(e):
            nd.append(e)                                   # non disponibile: mai in lista, solo nel conteggio
            g0 = _gruppo_di(e)
            if g0:
                nd_gruppo[g0] = nd_gruppo.get(g0, 0) + 1
            continue
        if (e['stato'] in ('unavailable', 'unknown') and e['classe'] == 'lettura') or _privata(e):
            if e['id'] in vista['mostra']:
                e = dict(e, dev={'id': 'e:' + e['id'], 'nome': e['nome'], 'modello': '', 'produttore': ''})
                resto.append(e)
            else:
                nascosti.append(e)
            continue
        g = _gruppo_di(e)
        (per_gruppo[g] if g else resto).append(e)
    # --- dispositivi per device_id; le entita' senza dispositivo si agganciano per nome o restano nascoste
    per_dev, orfane = {}, []
    for e in resto:
        k = (e.get('dev') or {}).get('id')
        if k:
            per_dev.setdefault(k, []).append(e)
        else:
            orfane.append(e)
    area_dev = {}
    for k, es in per_dev.items():
        aa = [e['area'] for e in es if e['area']]
        area_dev[k] = aa[0] if aa else ''
    nome_dev = {k: _nome_disp(es) for k, es in per_dev.items()}
    # unione di «X» con «X Dock» nella stessa stanza (aspirapolvere e base)
    for k in sorted(per_dev, key=lambda x: len(nome_dev.get(x, ''))):
        for j in list(per_dev):
            if j != k and k in per_dev and area_dev[j] == area_dev[k] and area_dev[k] and len(norm(nome_dev[k])) > 3 \
                    and norm(nome_dev[j]).startswith(norm(nome_dev[k]) + ' ') and norm(nome_dev[j]).endswith('dock'):
                per_dev[k] += per_dev.pop(j)
    # finestre/porte «solo sensore» in una stanza con tapparella -> misura della tapparella
    cover_area = {}
    for k, es in per_dev.items():
        if any(e['dominio'] == 'cover' for e in es):
            cover_area.setdefault(area_dev[k], k)
    for k in list(per_dev):
        es = per_dev[k]
        if k in per_dev and all(e['dominio'] == 'binary_sensor' for e in es) and area_dev[k] in cover_area and cover_area[area_dev[k]] != k:
            per_dev[cover_area[area_dev[k]]] += per_dev.pop(k)
    # orfane: per stanza (finestra_<stanza>) o per nome (frigorifero, lavatrice...)
    sintetici = {}
    for e in orfane:
        nm = norm(e['id'].split('.', 1)[1].replace('_', ' '))
        dest = None
        m = _re.match(r'^finestra (.+)$', nm)
        if m:
            ar = [k for k in per_dev if norm(area_dev[k]) == m.group(1)]
            cov = [k for k in ar if any(x['dominio'] == 'cover' for x in per_dev[k])]
            dest = (cov or ar or [None])[0]
        else:
            chiave = _chiave_alias(e)
            if chiave:
                dest = next((k for k, n in nome_dev.items() if chiave in norm(n)), None)
                if dest is None:
                    dest = sintetici.setdefault(chiave, 'sint:' + chiave)
                    per_dev.setdefault(dest, [])
                    nome_dev[dest] = chiave.capitalize()
                    area_dev[dest] = _AREA_DEFAULT.get(chiave, '')
        if dest:
            per_dev.setdefault(dest, []).append(e)
        elif e['id'] in vista['mostra'] or e['dominio'] in _SEMPRE_VISIBILI:
            per_dev['e:' + e['id']] = [e]
            nome_dev['e:' + e['id']] = e['nome']; area_dev['e:' + e['id']] = e['area']
        else:
            nascosti.append(e)
    # --- dispositivi
    disp = []
    for k, es in per_dev.items():
        if not es:
            continue
        d = _costruisci_d(k, nome_dev.get(k) or _nome_disp(es), es, area_dev.get(k, ''))
        disp.append(d)
    out_nasc, stanze = [], {}
    for d in disp:
        princ_id = (d['principale'] or {}).get('id')
        if d['id'] in vista['nascondi'] or (princ_id and princ_id in vista['nascondi']):
            out_nasc.append((d, 'Nascosto da te')); continue
        if (d['id'] not in vista['mostra'] and not d['principale'] and not d['controlli'] and d['tipo'] == 'altro' and not d['_area']) or \
                all(m['stato'] in ('unavailable', 'unknown') for m in d['misure'] + d['controlli'] + ([d['principale']] if d['principale'] else [])):
            out_nasc.append((d, 'Tecnico o non disponibile')); continue
        stanze.setdefault(d['_area'] or 'Altro', []).append(d)
    # --- gruppi di sistema
    gruppi = []
    for gid, es in per_gruppo.items():
        if not es:
            continue
        ds = {}
        for e in es:
            k = (e.get('dev') or {}).get('id') or ('e:' + e['id'])
            if gid == 'meteo' and not (e.get('dev') or {}).get('id'):
                k = 'e:' + _re.sub(r'_(temperatura|umidita)(_\w+)?$', '', e['id'].split('.', 1)[1])
            if gid == 'frigate':
                k = 'frigate:%s:%s' % ('cam' if ('video 1' in _blob_e(e)) else 'fg', e.get('area') or (e.get('dev') or {}).get('id') or e['id'])
            ds.setdefault(k, []).append(e)
        lista = []
        for k, ee in ds.items():
            d = _costruisci_d(k, _nome_disp(ee), ee, '')
            if gid == 'frigate':
                ar = next((e['area'] for e in ee if e['area']), '')
                d['nome'] = ('Telecamera ' + ar) if any('video 1' in _blob_e(e) for e in ee) and ar else ('Frigate ' + (ar or d['nome']))
                d['tipo'], d['principale'] = 'telecamera', None
                d['controlli'] = [_e_out(e) for e in ee if e['classe'] != 'lettura']
            elif gid == 'adguard':
                d['tipo'] = 'rete'
            elif gid == 'media':
                d['tipo'] = 'media'
            if gid == 'meteo' and k.startswith('e:'):
                d['nome'] = k[2:].replace('_', ' ').capitalize()
            lista.append(d)
        lista.sort(key=lambda d: norm(d['nome']))
        lista = _dedup_nomi(lista, doppioni)
        g = {'id': gid, 'nome': GRUPPI[gid][0], 'tipo': gid, 'icona': GRUPPI[gid][1], 'dispositivi': lista,
             'non_disponibili': nd_gruppo.get(gid, 0)}
        gruppi.append(g)
    for g in gruppi:
        for d in g['dispositivi']:
            d.pop('_area', None); d.pop('_tutte', None)
    ordine_g = list(GRUPPI)
    gruppi.sort(key=lambda g: ordine_g.index(g['id']))
    # --- stanze: ordinamento, temperatura/umidita' di stanza, elenco piatto per il vecchio client
    out = []
    for nome in sorted(stanze, key=lambda x: (x == 'Altro', norm(x))):
        ds = sorted(stanze[nome], key=lambda d: (ORDINE_TIPI.index(d['tipo']) if d['tipo'] in ORDINE_TIPI else 99, norm(d['nome'])))
        t = u = None
        for d in ds:
            if d['tipo'] not in ('clima', 'altro'):
                continue                       # frigo, boiler... non sono la temperatura della stanza
            for m in d['misure']:
                b = norm(m['nome'] + ' ' + m['id'])
                if any(w in b for w in ('esterna', 'esterno', 'outdoor')):
                    continue
                v = _num(m['stato'])
                if v is None:
                    continue
                if m['attrs'].get('device_class') == 'temperature' and t is None:
                    t = v
                elif m['attrs'].get('device_class') == 'humidity' and u is None:
                    u = v
        piatto = []
        for d in ds:
            if d['principale']:
                piatto.append(d['principale'])
            piatto += d['controlli'] + d['misure']
        r = {'nome': nome, 'dispositivi': [{k: v for k, v in d.items() if not k.startswith('_')} for d in ds], 'entita': piatto}
        if t is not None:
            r['temp'] = t
        if u is not None:
            r['umidita'] = u
        out.append(r)
    nasc = [{'id': d['id'], 'nome': d['nome'], 'stanza': d['_area'] or 'Senza stanza', 'motivo': m, 'tipo': d['tipo']} for d, m in out_nasc]
    nasc += [{'id': e['id'], 'nome': e['nome'], 'stanza': e['area'] or 'Senza stanza', 'motivo': 'Tecnico o non collegato a un dispositivo', 'tipo': 'altro'}
             for e in nascosti]
    nasc += [{'id': e['id'], 'nome': d['nome'], 'stanza': d['_area'] or 'Senza stanza', 'motivo': 'Doppione', 'tipo': d['tipo']}
             for d in doppioni for e in ([d['principale']] if d['principale'] else []) + d['controlli'] + d['misure']]
    nasc += [{'id': e['id'], 'nome': e['nome'], 'stanza': e['area'] or 'Senza stanza', 'motivo': 'Non disponibile', 'tipo': 'altro',
              'dominio': e['dominio'], 'cambiato': e.get('cambiato', '')} for e in nd]
    return out, gruppi, nasc


def imposta_vista_dispositivo(vista, did, mostra, elenco):
    """Come imposta_vista, ma l'id puo' essere anche quello di un dispositivo (o di una sua entita'). Nasconde dalla VISTA, mai dai controlli."""
    ids = {e['id'] for e in elenco} | {(e.get('dev') or {}).get('id') for e in elenco}
    ids.discard(None)
    if did not in ids:
        raise CasaErrore('Non trovo questo dispositivo.')
    m, n = set(vista['mostra']), set(vista['nascondi'])
    m.discard(did); n.discard(did)
    (m if mostra else n).add(did)
    n &= ids; m &= ids
    if len(m) + len(n) > MAX_VISTA:
        raise CasaErrore('Troppe scelte salvate: ripristina qualche dispositivo.')
    return {'mostra': sorted(m), 'nascondi': sorted(n)}
