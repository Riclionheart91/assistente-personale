"""Web Push per Lio: chiavi VAPID, iscrizioni, preferenze e invio, tutto nel kv del database `db` (core_base.DB).

Cifratura (RFC 8291, aes128gcm) e firma VAPID (RFC 8292, ES256) sono scritte qui con la sola libreria `cryptography`;
l'invio e' un POST con urllib. Niente pywebpush, niente rete in import. Se `cryptography` non c'e' il motore lo dice
(push_stato.pronto = False) e le notifiche ripiegano sul servizio notify di Home Assistant (app companion).

Anti-spam: ogni avviso ha una chiave e parte una volta sola; piu' avvisi della stessa categoria nello stesso giro diventano
UNA notifica; al massimo MAX_GIRO per giro e MAX_GIORNO al giorno; silenzio notturno configurabile; categorie spegnibili.
Nel corpo solo un titolo breve e una riga (mai importi, IBAN, mittenti): con 'dettagli' spento nemmeno il titolo della pratica."""
import base64
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from pratiche import Pratiche

K_VAPID = 'push_vapid'
K_SUBS = 'push_subs'
K_INVIATI = 'push_inviati'
K_PREFS = 'push_prefs'
K_ULTIMO = 'push_ultimo'
K_GIORNO = 'push_giorno'
DEDUP_GIORNI = 14
MAX_GIRO = 3        # notifiche per giro (ogni 10 minuti)
MAX_GIORNO = 8      # notifiche automatiche di Lio al giorno (scadenze, mail, proposte...)
MAX_GIORNO_HA = 60  # notifiche della casa che arrivano da Home Assistant: conteggio SEPARATO e alto, solo anti-spam
TTL = 86400
# Apple accetta come `sub` un mailto: o un https: reale; "localhost" viene rifiutato (BadJwtToken)
SUB_VAPID = 'https://riclionheart91.github.io/Lio_Assistant/'

CATEGORIE = (('scadenze', 'Scadenze e bollette'), ('proposte', 'Proposte di Lio'),
             ('mail', 'Mail urgenti'), ('casa', 'Casa e sistema'))
SCHERMATE = ('oggi', 'posta', 'agenda', 'wallet', 'casa', 'centro', 'impostazioni')
SILENZIO_DEFAULT = {'attivo': True, 'da': '22:00', 'a': '07:30'}
_SERVIZI_PUSH = ('.push.apple.com', '.googleapis.com', '.push.services.mozilla.com', '.notify.windows.com')


# ------------------------------------------------------------------ utilita'
def _b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


def _b64u_dec(s):
    s = str(s)
    return base64.urlsafe_b64decode(s + '=' * ((4 - len(s) % 4) % 4))


def _kv_json(db, k, default):
    try:
        v = json.loads(db.kv_get(k) or '')
        return v if isinstance(v, type(default)) else default
    except (ValueError, TypeError):
        return default


def cripto_disponibile():
    """True se la libreria `cryptography` e' importabile (serve per chiavi, cifratura e firma)."""
    try:
        from cryptography.hazmat.primitives.asymmetric import ec  # noqa: F401
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def endpoint_valido(ep):
    """Solo https verso i servizi push noti (Apple, Google, Mozilla, Microsoft): il motore non posta mai altrove."""
    try:
        u = urlsplit(str(ep))
    except ValueError:
        return False
    h = (u.hostname or '').lower()
    return u.scheme == 'https' and len(str(ep)) <= 1000 and any(h.endswith(s) for s in _SERVIZI_PUSH)


# ------------------------------------------------------------------ chiavi VAPID
def chiavi_vapid(db):
    """(privata, pubblica) in base64url; create al primo uso e conservate nel kv. La privata e' i 32 byte grezzi."""
    v = _kv_json(db, K_VAPID, {})
    if v.get('privata') and v.get('pubblica'):
        return v['privata'], v['pubblica']
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    k = ec.generate_private_key(ec.SECP256R1())
    priv = _b64u(k.private_numbers().private_value.to_bytes(32, 'big'))
    pub = _b64u(k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    db.kv_set(K_VAPID, json.dumps({'privata': priv, 'pubblica': pub}))
    return priv, pub


def chiave_pubblica(db):
    return chiavi_vapid(db)[1]


# ------------------------------------------------------------------ cifratura e firma
def cifra(payload, p256dh, auth, _chiave_effimera=None, _sale=None):
    """Corpo `aes128gcm` (RFC 8291) per un'iscrizione. `_chiave_effimera` e `_sale` servono solo ai test (vettore dell'RFC)."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    ua_pub = _b64u_dec(p256dh)
    segreto_auth = _b64u_dec(auth)
    if len(ua_pub) != 65 or len(segreto_auth) != 16:
        raise ValueError('chiavi di iscrizione non valide')
    dati = payload if isinstance(payload, bytes) else str(payload).encode('utf-8')
    if len(dati) > 3900:
        raise ValueError('payload troppo grande')
    eff = _chiave_effimera or ec.generate_private_key(ec.SECP256R1())
    as_pub = eff.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    condiviso = eff.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    sale = _sale or os.urandom(16)
    ikm = HKDF(algorithm=hashes.SHA256(), length=32, salt=segreto_auth,
               info=b'WebPush: info\x00' + ua_pub + as_pub).derive(condiviso)
    cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=sale, info=b'Content-Encoding: aes128gcm\x00').derive(ikm)
    nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=sale, info=b'Content-Encoding: nonce\x00').derive(ikm)
    cifrato = AESGCM(cek).encrypt(nonce, dati + b'\x02', None)   # \x02 = ultimo record, nessun riempimento
    return sale + (4096).to_bytes(4, 'big') + bytes([len(as_pub)]) + as_pub + cifrato


def intestazione_vapid(db, endpoint, ora=None):
    """Valore dell'header Authorization: `vapid t=<JWT ES256>, k=<chiave pubblica>`. aud = origine dell'endpoint."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    priv, pub = chiavi_vapid(db)
    u = urlsplit(endpoint)
    scadenza = int(ora if ora is not None else time.time()) + 12 * 3600
    corpo = _b64u(json.dumps({'typ': 'JWT', 'alg': 'ES256'}, separators=(',', ':')).encode()) + '.' + \
        _b64u(json.dumps({'aud': '%s://%s' % (u.scheme, u.netloc), 'exp': scadenza, 'sub': SUB_VAPID},
                         separators=(',', ':')).encode())
    chiave = ec.derive_private_key(int.from_bytes(_b64u_dec(priv), 'big'), ec.SECP256R1())
    r, s = decode_dss_signature(chiave.sign(corpo.encode(), ec.ECDSA(hashes.SHA256())))
    return 'vapid t=%s.%s, k=%s' % (corpo, _b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big')), pub)


def _post(url, corpo, intestazioni, timeout=15):
    """POST senza dipendenze. Ritorna (codice_http, testo_breve). Rete assente -> (0, tipo errore)."""
    rq = urllib.request.Request(url, data=corpo, headers=intestazioni, method='POST')
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            return r.status, ''
    except urllib.error.HTTPError as e:
        try:
            t = e.read(300).decode('utf-8', 'replace')
        except Exception:  # noqa: BLE001
            t = ''
        try:
            t = str(json.loads(t).get('reason') or t)
        except (ValueError, AttributeError):
            pass
        return e.code, t[:80]
    except Exception as e:  # noqa: BLE001
        return 0, type(e).__name__


# ------------------------------------------------------------------ iscrizioni
def elenco_iscrizioni(db):
    return _kv_json(db, K_SUBS, {})


def salva_iscrizione(db, sub, ua='', adesso=None, app=''):
    """sub = PushSubscription.toJSON(). Ritorna True se valida e salvata (chiave: endpoint).
    `app` e' l'indirizzo della pagina di Lio da cui ci si e' iscritti (serve ad aprire l'app giusta al tocco)."""
    if not isinstance(sub, dict):
        return False
    ep = str(sub.get('endpoint') or '')
    k = sub.get('keys') or {}
    if not endpoint_valido(ep) or not k.get('p256dh') or not k.get('auth'):
        return False
    try:
        if len(_b64u_dec(k['p256dh'])) != 65 or len(_b64u_dec(k['auth'])) != 16:
            return False
    except Exception:  # noqa: BLE001
        return False
    app = str(app or '')
    if urlsplit(app).scheme not in ('http', 'https') or len(app) > 300:
        app = ''
    subs = elenco_iscrizioni(db)
    subs[ep] = {'endpoint': ep, 'keys': {'p256dh': str(k['p256dh']), 'auth': str(k['auth'])},
                'ua': str(ua)[:120], 'app': app.split('?')[0].split('#')[0],
                'quando': (adesso or datetime.now()).isoformat(timespec='seconds')}
    db.kv_set(K_SUBS, json.dumps(subs))
    return True


def rimuovi_iscrizione(db, endpoint=None):
    """Senza endpoint toglie tutte le iscrizioni. Ritorna quante ne restano."""
    subs = {} if not endpoint else {k: v for k, v in elenco_iscrizioni(db).items() if k != endpoint}
    db.kv_set(K_SUBS, json.dumps(subs))
    return len(subs)


def rimuovi_iscrizione_singola(db, ep):
    subs = elenco_iscrizioni(db)
    subs.pop(ep, None)
    db.kv_set(K_SUBS, json.dumps(subs))


# ------------------------------------------------------------------ preferenze
def _ora_valida(v, default):
    try:
        h, m = str(v).split(':')
        if 0 <= int(h) <= 23 and 0 <= int(m) <= 59 and len(h) == 2 and len(m) == 2:
            return '%02d:%02d' % (int(h), int(m))
    except ValueError:
        pass
    return default


def prefs(db):
    """Preferenze normalizzate: {categorie:{...}, silenzio:{attivo,da,a}, dettagli}. Default: tutto acceso, silenzio 22:00-07:30."""
    v = _kv_json(db, K_PREFS, {})
    cat = v.get('categorie') if isinstance(v.get('categorie'), dict) else {}
    sil = v.get('silenzio') if isinstance(v.get('silenzio'), dict) else {}
    return {'categorie': {c: bool(cat.get(c, True)) for c, _ in CATEGORIE},
            'silenzio': {'attivo': bool(sil.get('attivo', True)),
                         'da': _ora_valida(sil.get('da'), SILENZIO_DEFAULT['da']),
                         'a': _ora_valida(sil.get('a'), SILENZIO_DEFAULT['a'])},
            'dettagli': bool(v.get('dettagli', True))}


def imposta_prefs(db, args):
    """Aggiorna solo cio' che e' passato. Ritorna le preferenze nuove, o None se un valore non e' valido."""
    p = prefs(db)
    if isinstance(args.get('categorie'), dict):
        for c, val in args['categorie'].items():
            if c not in p['categorie'] or not isinstance(val, bool):
                return None
            p['categorie'][c] = val
    if isinstance(args.get('silenzio'), dict):
        for k, val in args['silenzio'].items():
            if k == 'attivo' and isinstance(val, bool):
                p['silenzio']['attivo'] = val
            elif k in ('da', 'a') and _ora_valida(val, None):
                p['silenzio'][k] = _ora_valida(val, None)
            else:
                return None
    if 'dettagli' in args:
        if not isinstance(args['dettagli'], bool):
            return None
        p['dettagli'] = args['dettagli']
    db.kv_set(K_PREFS, json.dumps(p))
    return p


def in_silenzio(p, adesso):
    """True se `adesso` cade nella fascia di silenzio (anche a cavallo della mezzanotte)."""
    s = p['silenzio']
    if not s['attivo'] or s['da'] == s['a']:
        return False
    t = '%02d:%02d' % (adesso.hour, adesso.minute)
    return (s['da'] <= t or t < s['a']) if s['da'] > s['a'] else (s['da'] <= t < s['a'])


# ------------------------------------------------------------------ registro degli invii
def _segna_esito(db, esito, adesso, codice=None, dettaglio=''):
    u = _kv_json(db, K_ULTIMO, {})
    voce = {'quando': adesso.isoformat(timespec='seconds'), 'codice': codice, 'dettaglio': str(dettaglio)[:80]}
    u['ok' if esito else 'errore'] = voce
    db.kv_set(K_ULTIMO, json.dumps(u))


def ultimo_invio(db):
    return _kv_json(db, K_ULTIMO, {})


def _gia_inviato(db, chiave):
    return chiave in _kv_json(db, K_INVIATI, {})


def _segna_inviato(db, chiavi, adesso):
    d = _kv_json(db, K_INVIATI, {})
    taglio = (adesso - timedelta(days=DEDUP_GIORNI)).isoformat(timespec='seconds')
    d = {k: v for k, v in d.items() if v >= taglio}
    for chiave in chiavi:
        d[chiave] = adesso.isoformat(timespec='seconds')
    db.kv_set(K_INVIATI, json.dumps(d))


K_GIORNO_HA = 'push_giorno_ha'


def _inviati_oggi(db, adesso, chiave=None):
    g = _kv_json(db, chiave or K_GIORNO, {})
    return int(g.get('n') or 0) if g.get('g') == adesso.date().isoformat() else 0


def _conta_oggi(db, adesso, chiave=None):
    db.kv_set(chiave or K_GIORNO, json.dumps({'g': adesso.date().isoformat(), 'n': _inviati_oggi(db, adesso, chiave) + 1}))


# ------------------------------------------------------------------ invio
def _payload(avviso, sub):
    vai = avviso.get('vai') if avviso.get('vai') in SCHERMATE else 'oggi'
    app = sub.get('app') or ''
    return json.dumps({'titolo': str(avviso['titolo'])[:80], 'testo': str(avviso.get('testo') or '')[:140],
                       'tag': str(avviso.get('tag') or avviso.get('categoria') or 'lio')[:60], 'vai': vai,
                       'url': (app + '?vai=' + vai) if app else '', 'cat': avviso.get('categoria') or ''},
                      ensure_ascii=False)


def _invia_a(db, sub, avviso, adesso, urgenza='normal'):
    """Un'iscrizione. Ritorna (ok, codice, dettaglio). 404/410: iscrizione scaduta, la tolgo. Registra l'ultimo esito."""
    ep = sub['endpoint']
    try:
        corpo = cifra(_payload(avviso, sub), sub['keys']['p256dh'], sub['keys']['auth'])
        tag = str(avviso.get('tag') or avviso.get('categoria') or 'lio')
        h = {'Authorization': intestazione_vapid(db, ep), 'Content-Encoding': 'aes128gcm',
             'Content-Type': 'application/octet-stream', 'TTL': str(TTL), 'Urgency': urgenza,
             'Topic': hashlib.sha256(tag.encode()).hexdigest()[:32]}
    except Exception as e:  # noqa: BLE001  libreria mancante o chiavi non valide: niente rete
        _segna_esito(db, False, adesso, None, type(e).__name__)
        return False, None, type(e).__name__
    codice, testo = _post(ep, corpo, h)
    if codice in (200, 201, 202):
        _segna_esito(db, True, adesso, codice)
        return True, codice, ''
    if codice in (404, 410):
        rimuovi_iscrizione_singola(db, ep)
        testo = 'iscrizione scaduta: da rifare'
    _segna_esito(db, False, adesso, codice or None, testo or 'rete non raggiungibile')
    return False, codice, testo


def _invia_webpush(db, avviso, adesso=None, urgenza='normal'):
    """Ritorna il numero di dispositivi raggiunti."""
    adesso = adesso or datetime.now()
    return sum(1 for s in list(elenco_iscrizioni(db).values()) if _invia_a(db, s, avviso, adesso, urgenza)[0])


def invia(db, avviso, ha_notify=None, adesso=None):
    """Invia un avviso {chiave|chiavi,titolo,testo,tag,categoria,vai} una sola volta. ha_notify(titolo, testo) e' il
    ripiego (notify.mobile_app_*), usato se non c'e' nessun dispositivo web push raggiunto. Ritorna 'webpush', 'ha',
    'duplicato' o 'nessuno'. Qui non si guardano silenzio e preferenze: lo fa chi chiama (vedi invia_avvisi)."""
    adesso = adesso or datetime.now()
    chiavi = avviso.get('chiavi') or [avviso.get('chiave') or avviso.get('tag') or avviso['titolo']]
    if all(_gia_inviato(db, c) for c in chiavi):
        return 'duplicato'
    via = 'nessuno'
    if _invia_webpush(db, avviso, adesso) > 0:
        via = 'webpush'
    elif ha_notify is not None:
        try:
            ha_notify(avviso['titolo'], avviso.get('testo') or '')
            via = 'ha'
        except Exception:  # noqa: BLE001
            via = 'nessuno'
    if via != 'nessuno':
        _segna_inviato(db, chiavi, adesso)
    return via


def invia_ora(db, categoria, titolo, testo, tag, vai, chiave=None, ha_notify=None, adesso=None, separato=False, urgente=False):
    """Per gli eventi che il motore genera da se' (es. controlli della casa). Rispetta categoria, silenzio e tetto
    giornaliero. Ritorna come invia(), piu' 'spento' (categoria spenta), 'silenzio' o 'tetto'.
    `separato`: avvisi della casa da Home Assistant, contati a parte (MAX_GIORNO_HA) senza consumare il tetto di Lio.
    `urgente`: niente categoria, silenzio o tetto, e non viene contato."""
    adesso = adesso or datetime.now()
    p = prefs(db)
    kv, tetto = (K_GIORNO_HA, MAX_GIORNO_HA) if separato else (K_GIORNO, MAX_GIORNO)
    if not urgente:
        if not p['categorie'].get(categoria, False):
            return 'spento'
        if in_silenzio(p, adesso):
            return 'silenzio'
        if _inviati_oggi(db, adesso, kv) >= tetto:
            return 'tetto'
    av = {'chiave': chiave or '%s:%s:%s' % (categoria, tag, adesso.date().isoformat()), 'categoria': categoria,
          'titolo': titolo, 'testo': testo if p['dettagli'] else 'Apri Lio per i dettagli.', 'tag': tag, 'vai': vai}
    r = invia(db, av, ha_notify, adesso)
    if r in ('webpush', 'ha') and not urgente:
        _conta_oggi(db, adesso, kv)
    return r


def invia_prova(db, adesso=None):
    """Notifica di prova a tutti i dispositivi iscritti: ignora silenzio, categorie, tetto e deduplica.
    Ritorna {iscritti, inviati, errori:[{codice, dettaglio}]}."""
    adesso = adesso or datetime.now()
    av = {'titolo': 'Prova di Lio', 'testo': 'Le notifiche funzionano su questo dispositivo.', 'tag': 'prova',
          'categoria': 'prova', 'vai': 'impostazioni'}
    subs = list(elenco_iscrizioni(db).values())
    out = {'iscritti': len(subs), 'inviati': 0, 'errori': []}
    for s in subs:
        ok, codice, det = _invia_a(db, s, av, adesso, 'high')
        if ok:
            out['inviati'] += 1
        else:
            out['errori'].append({'codice': codice, 'dettaglio': det})
    return out


# ------------------------------------------------------------------ cosa merita una notifica
def _breve(t, n):
    t = ' '.join(str(t or '').split())
    return t if len(t) <= n else t[:n - 1].rstrip() + '\u2026'


def avvisi_da_inviare(db, adesso=None):
    """Avvisi nuovi dalle tabelle esistenti. Nessuna scrittura (salvo la scadenza delle proposte). Ogni avviso:
    {chiave, categoria, titolo, testo, tag, vai}. Categorie: scadenze (pratiche e bollette), mail (urgenti), proposte (di Lio).
    Le scadute si ripetono al massimo una volta a settimana, non ogni giorno."""
    adesso = adesso or datetime.now()
    oggi = adesso.date()
    oggi_s = oggi.isoformat()
    settimana = '%d-%d' % oggi.isocalendar()[:2]
    out = []
    domani = (oggi + timedelta(days=1)).isoformat()
    for p in Pratiche(db, lambda: adesso).in_scadenza(domani, 5):
        g = p['scadenza'][:10]
        titolo = 'Scadenza scaduta' if g < oggi_s else ('Scadenza oggi' if g == oggi_s else 'Scadenza domani')
        out.append({'chiave': 'scad:%s:%s:%s' % (p['id'], g, settimana if g < oggi_s else 'x'), 'categoria': 'scadenze',
                    'tag': 'scadenze', 'vai': 'agenda', 'titolo': titolo, 'testo': _breve(p['titolo'], 60)})
    tra3 = (oggi + timedelta(days=3)).isoformat()
    for b in db.all("SELECT id, fornitore, tipo, scadenza FROM bollette WHERE stato='da_pagare' AND archiviata IS NULL "
                    "AND scadenza IS NOT NULL AND scadenza<>'' AND substr(scadenza,1,10)<=? ORDER BY scadenza LIMIT 5", (tra3,)):
        g = b['scadenza'][:10]
        quando = ('scaduta il %s' if g < oggi_s else 'scade il %s') % (g[8:10] + '/' + g[5:7])
        out.append({'chiave': 'bol:%s:%s:%s' % (b['id'], g, settimana if g < oggi_s else 'x'), 'categoria': 'scadenze',
                    'tag': 'scadenze', 'vai': 'wallet', 'titolo': 'Bolletta scaduta' if g < oggi_s else 'Bolletta in scadenza',
                    'testo': _breve('%s \u00B7 %s' % (b.get('fornitore') or b.get('tipo') or 'Bolletta', quando), 60)})
    da = (adesso - timedelta(hours=36)).isoformat(timespec='seconds')
    for p in Pratiche(db, lambda: adesso).urgenti_dal(da, 3):
        out.append({'chiave': 'urg:%s' % p['id'], 'categoria': 'mail', 'tag': 'mail', 'vai': 'posta',
                    'titolo': 'Mail urgente', 'testo': _breve(p['titolo'], 60)})
    try:
        from proposte import Proposte
        for v in Proposte(db.kv_get, db.kv_set, lambda: adesso).aperte():
            if v.get('dominio') == 'casa' or v.get('certezza') == 'incerto':
                continue   # la casa avvisa da sola (solo le urgenze); le incerte si vedono nel Centro di Lio
            out.append({'chiave': 'prop:%s' % v['id'], 'categoria': 'proposte', 'tag': 'proposte', 'vai': 'centro',
                        'titolo': 'Lio ha una proposta', 'testo': _breve(v.get('titolo'), 60)})
    except Exception:  # noqa: BLE001  le proposte non devono mai bloccare le scadenze
        pass
    return [a for a in out if not _gia_inviato(db, a['chiave'])]


_PLURALI = {'scadenze': ('scadenza da guardare', 'scadenze da guardare'), 'mail': ('mail urgente', 'mail urgenti'),
            'proposte': ('proposta di Lio', 'proposte di Lio')}


def raggruppa(avvisi, dettagli=True):
    """Un solo avviso per categoria: se ce ne sono piu' di uno diventano '3 scadenze da guardare' con le chiavi di tutti."""
    per = {}
    for a in avvisi:
        per.setdefault(a['categoria'], []).append(a)
    out = []
    for cat, lst in per.items():
        if len(lst) == 1:
            a = dict(lst[0], chiavi=[lst[0]['chiave']])
        else:
            s, pl = _PLURALI.get(cat, ('avviso', 'avvisi'))
            a = dict(lst[0], chiavi=[x['chiave'] for x in lst], titolo='%d %s' % (len(lst), pl),
                     testo=(_breve(lst[0]['testo'], 50) + ' e altre') if dettagli else 'Apri Lio per i dettagli.')
        if not dettagli:
            a['testo'] = 'Apri Lio per i dettagli.'
        out.append(a)
    return out


def invia_avvisi(db, adesso=None, ha_notify=None, massimo=MAX_GIRO):
    """Da chiamare ogni 10 minuti. Applica silenzio, categorie, raggruppamento e tetto giornaliero. Ritorna quante ne ha inviate."""
    adesso = adesso or datetime.now()
    p = prefs(db)
    if in_silenzio(p, adesso):
        return 0
    avvisi = [a for a in avvisi_da_inviare(db, adesso) if p['categorie'].get(a['categoria'], False)]
    n = 0
    for av in raggruppa(avvisi, p['dettagli'])[:massimo]:
        if _inviati_oggi(db, adesso) >= MAX_GIORNO:
            break
        if invia(db, av, ha_notify, adesso) in ('webpush', 'ha'):
            _conta_oggi(db, adesso)
            n += 1
    return n


# ------------------------------------------------------------------ comandi del pannello
class PushMixin:
    """Comandi del pannello: push_stato, push_iscrivi, push_disattiva, push_prefs_set, push_prova
    (richiede self.db, self._ok, self._err)."""

    def _api_push_stato(self, args):
        """Stato delle notifiche: chiave, dispositivi iscritti, ultimo esito, preferenze."""
        pronto = cripto_disponibile()
        subs = elenco_iscrizioni(self.db)
        ep = str((args or {}).get('endpoint') or '')
        return self._ok({
            'chiave': chiave_pubblica(self.db) if pronto else None, 'pronto': pronto,
            'motivo': None if pronto else "Sul Raspberry manca la libreria 'cryptography' (le notifiche usano l'app Home Assistant).",
            'iscritti': len(subs), 'questo': bool(ep) and ep in subs,
            'dispositivi': [{'ua': s.get('ua', ''), 'quando': s.get('quando', '')} for s in subs.values()],
            'ultimo': ultimo_invio(self.db), 'prefs': prefs(self.db),
            'oggi': _inviati_oggi(self.db, datetime.now()), 'tetto': MAX_GIORNO})

    def _api_push_iscrivi(self, args):
        """Salva l'iscrizione di questo dispositivo."""
        if not salva_iscrizione(self.db, args.get('sub'), args.get('ua') or '', app=args.get('app') or ''):
            return self._err('Iscrizione non valida.')
        return self._ok({'iscritti': len(elenco_iscrizioni(self.db))})

    def _api_push_disattiva(self, args):
        """Toglie questo dispositivo (o tutti) dalle notifiche."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita per disattivare le notifiche.')
        return self._ok({'iscritti': rimuovi_iscrizione(self.db, args.get('endpoint') or None)})

    def _api_push_prefs_set(self, args):
        """Categorie, orari di silenzio e dettagli delle notifiche."""
        if args.get('conferma') is not True:
            return self._err('Serve la tua conferma esplicita per cambiare le notifiche.')
        p = imposta_prefs(self.db, args)
        if p is None:
            return self._err('Valore non valido.')
        return self._ok({'prefs': p})

    def _api_push_prova(self, args):
        """Manda subito una notifica di prova ai dispositivi iscritti."""
        if not cripto_disponibile():
            return self._err("Manca la libreria 'cryptography' sul Raspberry: non posso cifrare le notifiche.")
        r = invia_prova(self.db)
        if not r['iscritti']:
            return self._err('Nessun dispositivo iscritto: attiva prima le notifiche da questo telefono.')
        if not r['inviati']:
            e = r['errori'][0]
            return self._err('Il servizio push ha risposto %s%s.' % (e['codice'] or 'nessuna risposta',
                                                                      (': ' + e['dettaglio']) if e['dettaglio'] else ''))
        return self._ok(r)


def assicura_cryptography(log=print):
    """Se `cryptography` manca prova a installarla con pip (una volta, all'avvio del motore). Ritorna True se c'e'.
    Meglio metterla tra i python_packages dell'add-on AppDaemon: qui e' solo un tentativo."""
    if cripto_disponibile():
        return True
    try:
        import subprocess
        import sys
        r = subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', 'cryptography'],
                           capture_output=True, timeout=600)
        ok = r.returncode == 0 and cripto_disponibile()
        log('cryptography installata' if ok else 'cryptography: installazione non riuscita (notifiche via app Home Assistant)')
        return ok
    except Exception as e:  # noqa: BLE001
        log('cryptography: %s' % type(e).__name__)
        return False
