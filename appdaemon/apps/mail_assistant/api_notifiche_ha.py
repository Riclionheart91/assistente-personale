"""Notifiche che arrivano da Home Assistant e dagli app AppDaemon: passano TUTTE da Lio.

Home Assistant non scrive piu' al telefono: emette l'evento `assistente_cmd` con cmd `notifica_ingresso`; Lio decide canale
(web push, app HA di riserva, voce), rispetta preferenze, silenzio e tetto giornaliero, evita i doppioni e tiene un registro.
Eccezione voluta: la categoria `sicurezza` con `urgente` NON viene mai fermata da silenzio, preferenze o tetto."""
import json
import re
from datetime import datetime, timedelta

import push
import voce_casa
from moduli import Comando, Modulo, LETTURA, SCRITTURA

CATEGORIE = ('casa', 'clima', 'sicurezza', 'sistema', 'promemoria', 'elettrodomestici', 'gatto')
# categoria push di Lio (push.CATEGORIE) a cui si appoggia ognuna: tutto cio' che viene dalla casa sta sotto «Casa e sistema»
CAT_PUSH = {c: 'casa' for c in CATEGORIE}
KV_LOG = 'notifiche_ha_log'
KV_TAG = 'notifiche_ha_tag'
MAX_LOG = 100
FINESTRA_TAG = timedelta(minutes=10)         # stessa notifica (stesso tag) entro 10 minuti: una sola
FINESTRA_TAG_URGENTE = timedelta(minutes=3)
MAX_TITOLO, MAX_TESTO = 80, 240
_RE_TAG = re.compile(r'[^a-z0-9_.:-]+')


def _pulisci(v, n):
    return ' '.join(str(v or '').split())[:n].strip()


def _json(db, k, default):
    try:
        v = json.loads(db.kv_get(k) or '')
        return v if isinstance(v, type(default)) else default
    except ValueError:
        return default


class ServizioNotificheHa:
    def __init__(self, app, ora=datetime.now):
        self.app = app
        self._ora = ora

    def _db(self):
        return self.app.assistant.db

    def _registra(self, categoria, titolo, testo, esito, urgente, tag):
        log = _json(self._db(), KV_LOG, [])
        log.append({'quando': self._ora().isoformat(timespec='seconds'), 'categoria': categoria, 'titolo': titolo,
                    'testo': testo, 'esito': esito, 'urgente': bool(urgente), 'tag': tag})
        self._db().kv_set(KV_LOG, json.dumps(log[-MAX_LOG:], ensure_ascii=False))

    def _doppione(self, tag, urgente, adesso):
        """True se lo stesso tag e' gia' passato da poco. Segna il passaggio."""
        if not tag:
            return False
        visti = _json(self._db(), KV_TAG, {})
        finestra = FINESTRA_TAG_URGENTE if urgente else FINESTRA_TAG
        try:
            ultimo = datetime.fromisoformat(visti.get(tag, ''))
        except ValueError:
            ultimo = None
        if ultimo is not None and adesso - ultimo < finestra:
            return True
        visti[tag] = adesso.isoformat(timespec='seconds')
        taglio = (adesso - timedelta(hours=2)).isoformat(timespec='seconds')
        visti = {k: v for k, v in visti.items() if v >= taglio}
        self._db().kv_set(KV_TAG, json.dumps(visti))
        return False

    def notifica_ingresso(self, args):
        args = args if isinstance(args, dict) else {}
        categoria = str(args.get('categoria') or '').strip().lower()
        if categoria not in CATEGORIE:
            return {'ok': False, 'data': None, 'error': 'Categoria non valida.'}
        titolo = _pulisci(args.get('titolo'), MAX_TITOLO) or 'Casa'
        testo = _pulisci(args.get('messaggio') or args.get('testo'), MAX_TESTO)
        if not testo:
            return {'ok': False, 'data': None, 'error': 'Manca il messaggio.'}
        urgente = args.get('urgente') in (True, 'true', 'True', 1, '1') and categoria == 'sicurezza'
        sveglia = args.get('sveglia') in (True, 'true', 'True', 1, '1')      # la sveglia non viene MAI trattenuta
        data = args.get('data') if isinstance(args.get('data'), dict) else None
        tag = _RE_TAG.sub('_', str(args.get('tag') or '').lower())[:60] or None
        adesso = self._ora()
        if self._doppione(tag, urgente, adesso):
            self._registra(categoria, titolo, testo, 'duplicato', urgente, tag)
            return {'ok': True, 'data': {'esito': 'duplicato'}, 'error': None}
        try:    # copia alle persone con codice (partner) che hanno scelto questa categoria: mai un errore qui ferma la notifica
            self.app.persone.notifica(categoria, titolo, testo, tag or 'ha-' + categoria, urgente, adesso)
        except Exception:  # noqa: BLE001
            pass
        esito = self._invia(categoria, titolo, testo, urgente, tag, adesso, data, sveglia)
        self._registra(categoria, titolo, testo, esito, urgente, tag)
        return {'ok': True, 'data': {'esito': esito}, 'error': None}

    def _invia(self, categoria, titolo, testo, urgente, tag, adesso, data=None, sveglia=False):
        cat_push = CAT_PUSH[categoria]
        tag = tag or 'ha-' + categoria
        if sveglia:
            # la sveglia: subito, sull'app HA (anche con silenzio/tetto/categoria spenta), niente voce, niente conteggio
            self.app.notify(titolo, testo, tag=tag, now=adesso, urgente=True, data=data)
            return 'inviata'
        if urgente and data:
            # sicurezza urgente con immagine/pulsanti: l'app HA li porta, il web push no
            self.app.notify(titolo, testo, tag=tag, now=adesso, urgente=True, data=data)
            try:
                voce_casa.annuncia(self.app, 'casa', titolo, testo, adesso)
            except Exception:  # noqa: BLE001
                pass
            return 'ha'
        if urgente:
            # sicurezza urgente: niente silenzio, niente tetto, niente preferenze spente. Push + (se scelto) voce.
            av = {'chiave': '%s:%s:%s' % (categoria, tag, adesso.isoformat(timespec='seconds')), 'categoria': cat_push, 'titolo': titolo,
                  'testo': testo, 'tag': tag, 'vai': 'casa'}
            r = push.invia(self._db(), av, lambda t, x: self.app._notifica_ha(t, x, tag), adesso)
            try:
                voce_casa.annuncia(self.app, 'casa', titolo, testo, adesso)
            except Exception:  # noqa: BLE001  la voce e' un di piu'
                pass
            return r
        # conteggio SEPARATO (push.MAX_GIORNO_HA): le notifiche della casa non consumano il tetto delle notifiche di Lio
        ok = self.app.notify(titolo, testo, tag=tag, now=adesso, categoria=cat_push, vai='casa', separato=True, data=data,
                             chiave='ha:%s:%s' % (tag, adesso.strftime('%Y%m%d%H%M')))
        return 'inviata' if ok else 'trattenuta'

    def notifiche_ha_elenco(self, args=None):
        log = _json(self._db(), KV_LOG, [])
        righe = list(reversed(log[-50:]))
        cont = {}
        for r in log:
            cont[r['esito']] = cont.get(r['esito'], 0) + 1
        return {'ok': True, 'error': None, 'data': {'notifiche': righe, 'conteggi': cont, 'categorie': list(CATEGORIE)}}


def modulo_notifiche_ha(app, servizio=None):
    s = servizio or ServizioNotificheHa(app)
    return Modulo('notifiche_ha', descrizione='Notifiche di Home Assistant e degli app AppDaemon, filtrate da Lio', comandi=[
        Comando('notifica_ingresso', s.notifica_ingresso, SCRITTURA,
                descrizione='Riceve una notifica da Home Assistant e la manda dove e quando serve (solo da eventi di HA)'),
        Comando('notifiche_ha_elenco', s.notifiche_ha_elenco, LETTURA, descrizione='Ultime notifiche ricevute da Home Assistant'),
    ])
