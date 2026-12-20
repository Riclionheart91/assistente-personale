"""Avvisi a voce sugli altoparlanti di casa (Google Cast / Sonos): logica PURA, nessun Home Assistant.

Lio non parla da solo: emette l'evento HA `notifica_vocale_casa` con `messaggio`; l'app AppDaemon notifiche_vocali.py
decide volume (notte/giorno/finestre), TV accesa e altoparlanti. Qui si decide SOLO se e cosa annunciare.
Regole: la voce e' spenta di default; solo se sei in casa; mai in silenzio; tetto giornaliero; testo breve e SENZA dati
sensibili (importi, IBAN, mail, nomi): in dubbio si usa una frase generica per categoria."""
import json
import re
from datetime import datetime

EVENTO = 'notifica_vocale_casa'
K_PREFS = 'voce_casa_prefs'
K_GIORNO = 'voce_casa_giorno'
K_ULTIMO = 'voce_casa_ultimo'
DOPPIONE_SECONDI = 90          # stesso testo entro 90 s: non lo ripeto (niente voce doppia)
VOLUME_MIN, VOLUME_MAX = 5, 80
MAX_ALTOPARLANTI = 8
MAX_VOCE_GIORNO = 5
MAX_CARATTERI = 120
CATEGORIE = (('scadenze', 'Scadenze e bollette'), ('proposte', 'Proposte di Lio'), ('mail', 'Mail urgenti'),
             ('casa', 'Casa e sistema'), ('clima', 'Clima'), ('promemoria', 'Promemoria'))
CANALI = ('push', 'voce', 'entrambi', 'nessuno')
SILENZIO_DEFAULT = {'attivo': True, 'da': '21:30', 'a': '08:00'}
GENERICHE = {'scadenze': 'Hai una scadenza da guardare.', 'proposte': 'Lio ha una proposta per te.',
             'mail': 'Hai una mail importante da guardare.', 'casa': 'Una cosa in casa richiede attenzione.',
             'clima': 'Aggiornamento dal clima di casa.', 'promemoria': 'Hai un promemoria.'}
# se nel testo compare una di queste cose NON lo leggo ad alta voce: uso la frase generica
_SENSIBILE = re.compile(r'(€|\beuro\b|\beur\b|\bIT\d{2}[A-Z0-9 ]{10,}|\b\d{1,3}(?:[.,]\d{2})\b|@|https?://|\bIBAN\b|\bcodice\b|'
                        r'\bpassword\b|\bpin\b|\botp\b|\d{5,})', re.I)
_RE_ORA = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)$')
_RE_PLAYER = re.compile(r'^media_player\.[a-z0-9_]{1,80}$')
# piattaforme HA che sono altoparlanti veri; Music Assistant, gruppi e TV non entrano: sono doppioni o non sono altoparlanti
PIATTAFORME_VOCE = {'cast': 'cast', 'sonos': 'sonos'}
_NOMI_BARRA = ('beam', 'living_room_living_room')


def _kv_json(db, k, default):
    try:
        v = json.loads(db.kv_get(k) or '')
        return v if isinstance(v, type(default)) else default
    except (ValueError, TypeError):
        return default


def _ora(v, default):
    return str(v) if _RE_ORA.match(str(v or '')) else default


def _alt(v):
    """Altoparlanti: {auto: bool, usa: [media_player...], volume: None|5..80}. Default: automatico (decide Home Assistant)."""
    v = v if isinstance(v, dict) else {}
    usa = [str(x) for x in (v.get('usa') if isinstance(v.get('usa'), list) else []) if _RE_PLAYER.match(str(x))][:MAX_ALTOPARLANTI]
    vol = v.get('volume')
    vol = int(vol) if isinstance(vol, (int, float)) and not isinstance(vol, bool) and VOLUME_MIN <= vol <= VOLUME_MAX else None
    return {'auto': bool(v.get('auto', True)) or not usa, 'usa': list(dict.fromkeys(usa)), 'volume': vol}


def prefs(db):
    """Normalizzate: {categorie:{c: canale}, solo_in_casa, silenzio:{attivo,da,a}, altoparlanti:{auto,usa,volume}}. Default: tutto 'push'."""
    v = _kv_json(db, K_PREFS, {})
    cat = v.get('categorie') if isinstance(v.get('categorie'), dict) else {}
    sil = v.get('silenzio') if isinstance(v.get('silenzio'), dict) else {}
    return {'categorie': {c: (cat.get(c) if cat.get(c) in CANALI else 'push') for c, _ in CATEGORIE},
            'solo_in_casa': bool(v.get('solo_in_casa', True)),
            'silenzio': {'attivo': bool(sil.get('attivo', SILENZIO_DEFAULT['attivo'])),
                         'da': _ora(sil.get('da'), SILENZIO_DEFAULT['da']), 'a': _ora(sil.get('a'), SILENZIO_DEFAULT['a'])},
            'altoparlanti': _alt(v.get('altoparlanti'))}


def imposta_prefs(db, args):
    """Aggiorna solo cio' che e' passato. Ritorna le preferenze nuove, o None se un valore non e' valido."""
    p = prefs(db)
    if 'categorie' in args:
        if not isinstance(args['categorie'], dict):
            return None
        for c, val in args['categorie'].items():
            if c not in p['categorie'] or val not in CANALI:
                return None
            p['categorie'][c] = val
    if 'solo_in_casa' in args:
        if not isinstance(args['solo_in_casa'], bool):
            return None
        p['solo_in_casa'] = args['solo_in_casa']
    if 'silenzio' in args:
        s = args['silenzio']
        if not isinstance(s, dict):
            return None
        for k, val in s.items():
            if k == 'attivo' and isinstance(val, bool):
                p['silenzio']['attivo'] = val
            elif k in ('da', 'a') and _RE_ORA.match(str(val or '')):
                p['silenzio'][k] = str(val)
            else:
                return None
    if 'altoparlanti' in args:
        a = args['altoparlanti']
        if not isinstance(a, dict):
            return None
        nuovo = dict(p['altoparlanti'])
        if 'auto' in a:
            if not isinstance(a['auto'], bool):
                return None
            nuovo['auto'] = a['auto']
        if 'usa' in a:
            if not isinstance(a['usa'], list) or len(a['usa']) > MAX_ALTOPARLANTI or not all(_RE_PLAYER.match(str(x)) for x in a['usa']):
                return None
            nuovo['usa'] = list(dict.fromkeys(str(x) for x in a['usa']))
        if 'volume' in a:
            vol = a['volume']
            if vol is not None and (isinstance(vol, bool) or not isinstance(vol, (int, float)) or not VOLUME_MIN <= vol <= VOLUME_MAX):
                return None
            nuovo['volume'] = None if vol is None else int(vol)
        p['altoparlanti'] = _alt(nuovo)
    db.kv_set(K_PREFS, json.dumps(p))
    return p


def in_silenzio(p, adesso):
    s = p['silenzio']
    if not s['attivo'] or s['da'] == s['a']:
        return False
    t = '%02d:%02d' % (adesso.hour, adesso.minute)
    return (s['da'] <= t or t < s['a']) if s['da'] > s['a'] else (s['da'] <= t < s['a'])


def candidati(stati, piattaforme):
    """Altoparlanti nativi (Google Cast / Sonos) trovati in HA: [{id, nome, famiglia, disponibile, nota}].
    `stati` = {entity_id: {'state':..., 'attributes':{...}}}, `piattaforme` = {entity_id: 'cast'|'sonos'|'music_assistant'|...}.
    Music Assistant, gruppi e TV sono esclusi (doppioni dello stesso hardware). Ordine: Cast, poi Sonos, per nome."""
    out = []
    for eid, pf in (piattaforme or {}).items():
        fam = PIATTAFORME_VOCE.get(pf)
        if not fam or not _RE_PLAYER.match(str(eid)):
            continue
        st = (stati or {}).get(eid)
        stato = str((st or {}).get('state') or 'unavailable') if isinstance(st, dict) else 'unavailable'
        attr = (st or {}).get('attributes') if isinstance(st, dict) and isinstance((st or {}).get('attributes'), dict) else {}
        nome = ' '.join(str(attr.get('friendly_name') or eid.split('.', 1)[1].replace('_', ' ').title()).split())
        nota = ''
        if fam == 'sonos' and any(k in eid for k in _NOMI_BARRA):
            nota = 'Barra del salotto: di default non la uso perché può far ripartire la musica.'
        out.append({'id': eid, 'nome': nome, 'famiglia': fam, 'disponibile': stato not in ('unavailable', 'unknown'), 'nota': nota})
    out.sort(key=lambda x: (x['famiglia'] != 'cast', x['nome'].lower()))
    return out


def dati_evento(p, testo, solo=None):
    """Dati dell'evento vocale: sempre `messaggio`; `altoparlanti`/`volume` solo se scelti da Lio (altrimenti decide Home Assistant)."""
    d = {'messaggio': testo}
    a = p.get('altoparlanti') or {}
    if solo:
        d['altoparlanti'] = [solo]
    elif not a.get('auto') and a.get('usa'):
        d['altoparlanti'] = list(a['usa'])
    if a.get('volume'):
        d['volume'] = a['volume']
    return d


def e_doppione(db, testo, adesso):
    """True se lo stesso testo e' stato annunciato da meno di DOPPIONE_SECONDI."""
    u = _kv_json(db, K_ULTIMO, {})
    try:
        return u.get('t') == testo and 0 <= (adesso - datetime.fromisoformat(u.get('a'))).total_seconds() < DOPPIONE_SECONDI
    except (TypeError, ValueError):
        return False


def annunci_oggi(db, adesso):
    g = _kv_json(db, K_GIORNO, {})
    return int(g.get('n') or 0) if g.get('g') == adesso.date().isoformat() else 0


def conta_oggi(db, adesso):
    db.kv_set(K_GIORNO, json.dumps({'g': adesso.date().isoformat(), 'n': annunci_oggi(db, adesso) + 1}))


def testo_vocale(categoria, titolo, testo=''):
    """Frase breve da leggere. Usa SOLO il titolo, e solo se non contiene dati sensibili; le mail sono sempre generiche."""
    gen = GENERICHE.get(categoria, 'Lio ha un avviso per te.')
    if categoria == 'mail':
        return gen
    t = ' '.join(str(titolo or '').split())
    if not t or _SENSIBILE.search(t):
        return gen
    t = t if len(t) <= MAX_CARATTERI else t[:MAX_CARATTERI - 1].rstrip() + '…'
    return t if t.endswith(('.', '!', '?', '…')) else t + '.'


def decidi(p, categoria, in_casa, adesso):
    """Cosa fare per un avviso di `categoria`: {'push': bool, 'voce': bool}.
    nessuno: niente. push: solo push. entrambi: push, e voce se sei in casa e non e' silenzio.
    voce: solo voce se possibile; altrimenti (fuori casa, silenzio) ripiega sulla push, che ha le sue regole."""
    canale = p['categorie'].get(categoria, 'push')
    if canale == 'nessuno':
        return {'push': False, 'voce': False}
    if canale == 'push':
        return {'push': True, 'voce': False}
    puo = (in_casa or not p['solo_in_casa']) and not in_silenzio(p, adesso)
    if canale == 'entrambi':
        return {'push': True, 'voce': puo}
    return {'push': not puo, 'voce': puo}


def annuncia(app, categoria, titolo, testo, adesso=None):
    """Decide e, se serve, emette l'evento vocale. Ritorna {'push': bool, 'voce': bool}: la push resta a chi chiama.
    Mai eccezioni: la voce e' un di piu', non deve rompere le notifiche."""
    adesso = adesso or datetime.now()
    try:
        db = app.assistant.db
        p = prefs(db)
        d = decidi(p, categoria, in_casa(app), adesso)
        if d['voce'] and annunci_oggi(db, adesso) >= MAX_VOCE_GIORNO:
            d = {'push': p['categorie'].get(categoria) != 'nessuno', 'voce': False}
        if d['voce']:
            frase = testo_vocale(categoria, titolo, testo)
            if e_doppione(db, frase, adesso):
                return {'push': d['push'], 'voce': False}
            app.fire_event(EVENTO, **dati_evento(p, frase))
            db.kv_set(K_ULTIMO, json.dumps({'t': frase, 'a': adesso.isoformat()}))
            conta_oggi(db, adesso)
        return d
    except Exception as e:  # noqa: BLE001
        try:
            app.log('voce_casa: %s' % type(e).__name__)
        except Exception:  # noqa: BLE001
            pass
        return {'push': True, 'voce': False}


def in_casa(app):
    """True se Riccardo risulta a casa (stessa idea di notifiche_vocali.py). Se non si sa, False."""
    try:
        args = getattr(app, 'args', None) or {}
        e = str(args.get('person_entity') or 'person.rl_home')
        return app.get_state(e) == 'home' or app.get_state('device_tracker.rics_iphone') == 'home'
    except Exception:  # noqa: BLE001
        return False
