"""Il «battito»: un solo posto che decide se un evento merita una notifica adesso o va nel riepilogo.
Motore puro (kv). Sta SOPRA push.py: puo' solo notificare di meno (mai scavalca categorie, silenzio o tetto di push).
Gli avvisi urgenti (timer, promemoria di luogo, urgenze della casa) e quelli di Home Assistant non passano di qui."""
import hashlib
import json
from datetime import timedelta

KV = 'iniziativa'                  # {'attiva': bool, 'tetto': int}
KV_VISTI = 'battito_visti'         # {chiave: quando}
KV_GIORNO = 'battito_giorno'       # {'g': data, 'n': int, 'digest': [...]}
KV_LISTA = 'battito_riepilogo'     # [{chiave, titolo, testo, quando}]

LIVELLI = (2, 3, 5, 8)             # «meno spesso» / «piu' spesso»: notifiche al giorno
TETTO_DEFAULT = 5
_SOGLIA = {2: 3, 3: 2, 5: 1, 8: 1}  # peso minimo per notificare a ciascun livello
DIGEST = ('brief', 'sera')         # sono gia' i riepiloghi: passano, ma contano nel tetto
GIORNI_DEDUP = 14
GIORNI_LISTA = 3
MAX_LISTA = 30


def peso(tag, categoria, titolo=''):
    """3 = non puo' aspettare o l'hai chiesto tu, 2 = utile oggi, 1 = puo' aspettare il riepilogo."""
    t, c, tit = str(tag or ''), str(categoria or ''), str(titolo or '').lower()
    if t.startswith(('uscita-', 'agente-', 'ric-', 'osv-', 'rtn-')) or t == 'osserva' or c == 'mail':
        return 3
    if t.startswith(('ob-', 'vita')):
        return 1
    if c == 'scadenze':
        return 2 if 'domani' in tit or 'in scadenza' in tit else 3
    return 2


def impronta(*parti):
    return hashlib.sha256('|'.join(' '.join(str(p or '').split()).lower() for p in parti).encode()).hexdigest()[:24]


class Battito:
    def __init__(self, kv_get, kv_set):
        self._get, self._set = kv_get, kv_set

    def _json(self, k, default):
        try:
            v = json.loads(self._get(k) or '')
            return v if isinstance(v, type(default)) else default
        except (ValueError, TypeError):
            return default

    def _scrivi(self, k, v):
        self._set(k, json.dumps(v, ensure_ascii=False))

    # ----- interruttore (spento di default) e frequenza
    def prefs(self):
        v = self._json(KV, {})
        return {'attiva': v.get('attiva') is True, 'tetto': v.get('tetto') if v.get('tetto') in LIVELLI else TETTO_DEFAULT}

    def attiva(self):
        return self.prefs()['attiva']

    def imposta(self, attiva=None, frequenza=None):
        p = self.prefs()
        if attiva is not None:
            p['attiva'] = attiva is True
        if frequenza in ('meno', 'piu'):
            i = LIVELLI.index(p['tetto']) + (1 if frequenza == 'piu' else -1)
            p['tetto'] = LIVELLI[max(0, min(len(LIVELLI) - 1, i))]
        self._scrivi(KV, p)
        return p

    def soglia(self):
        return _SOGLIA[self.prefs()['tetto']]

    # ----- doppioni
    def visto(self, chiave):
        return chiave in self._json(KV_VISTI, {})

    def segna(self, chiavi, adesso):
        taglio = (adesso - timedelta(days=GIORNI_DEDUP)).isoformat(timespec='seconds')
        d = {k: v for k, v in self._json(KV_VISTI, {}).items() if v >= taglio}
        for k in chiavi:
            d[k] = adesso.isoformat(timespec='seconds')
        self._scrivi(KV_VISTI, d)

    # ----- conteggio del giorno
    def _giorno(self, adesso):
        g = self._json(KV_GIORNO, {})
        if g.get('g') != adesso.date().isoformat():
            g = {'g': adesso.date().isoformat(), 'n': 0, 'digest': []}
        return g

    def inviati(self, adesso):
        return int(self._giorno(adesso).get('n') or 0)

    def conta(self, adesso, inviata=True, digest=None):
        g = self._giorno(adesso)
        if inviata:
            g['n'] = int(g.get('n') or 0) + 1
        if digest and digest not in g['digest']:
            g['digest'].append(digest)
        self._scrivi(KV_GIORNO, g)

    def liberi(self, adesso, attesi=()):
        """Posti rimasti per le notifiche normali: si tiene il posto ai riepiloghi di oggi non ancora partiti."""
        g = self._giorno(adesso)
        tetto = self.prefs()['tetto']      # almeno un posto resta sempre alle cose importanti
        riserva = min(tetto - 1, len([d for d in attesi if d not in g['digest']]))
        return max(0, tetto - int(g.get('n') or 0) - riserva)

    # ----- riepilogo (cio' che non ha meritato una notifica)
    def rinvia(self, chiave, titolo, testo, adesso):
        lst = self.lista(adesso)
        if any(x['chiave'] == chiave for x in lst):
            return
        lst.append({'chiave': chiave, 'titolo': str(titolo)[:80], 'testo': str(testo or '')[:160],
                    'quando': adesso.isoformat(timespec='seconds')})
        self._scrivi(KV_LISTA, lst[-MAX_LISTA:])

    def lista(self, adesso):
        taglio = (adesso - timedelta(days=GIORNI_LISTA)).isoformat(timespec='seconds')
        return [x for x in self._json(KV_LISTA, []) if isinstance(x, dict) and str(x.get('quando') or '') >= taglio]

    def svuota(self):
        self._scrivi(KV_LISTA, [])
