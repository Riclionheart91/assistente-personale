"""Chat a thread di Lio: la chat principale piu' le chat laterali, ognuna con i suoi messaggi e la sua conferma in sospeso.
Motore puro (kv): contesto e storia della conversazione restano condivisi tra tutte le chat; cio' che e' separato e'
l'elenco dei messaggi mostrati e la domanda di conferma in sospeso, cosi' una conferma in una chat non scatta in un'altra.
Ogni profilo (istanza) ha il suo kv: le chat del compagno non si mescolano mai con le tue."""
import json
import uuid
from datetime import datetime

PRINCIPALE = 'main'
KV_ELENCO = 'thread_elenco'
MAX_THREAD = 30
MAX_MSG = 200
MAX_TITOLO = 60


def chiave_msg(tid):
    return 'thread_msg_' + tid


def chiave_pending(tid):
    return 'chat_pending' if tid == PRINCIPALE else 'chat_pending@' + tid


class Thread:
    def __init__(self, kv_get, kv_set, adesso=None):
        self._get, self._set = kv_get, kv_set
        self._adesso = adesso or datetime.now

    def _lista(self):
        try:
            d = json.loads(self._get(KV_ELENCO) or '[]')
        except (ValueError, TypeError):
            d = []
        return [t for t in d if isinstance(t, dict) and t.get('id')]

    def _salva(self, lst):
        self._set(KV_ELENCO, json.dumps(lst, ensure_ascii=False))

    def elenco(self):
        out = [{'id': PRINCIPALE, 'titolo': 'Chat principale', 'principale': True, 'aggiornata': self._ult(PRINCIPALE)}]
        for t in self._lista():
            out.append({'id': t['id'], 'titolo': t['titolo'], 'principale': False, 'aggiornata': self._ult(t['id']) or t.get('creata'),
                        'archiviata': bool(t.get('archiviata'))})
        return out

    def _ult(self, tid):
        m = self.messaggi(tid)
        return m[-1]['quando'] if m else None

    def esiste(self, tid):
        return tid == PRINCIPALE or any(t['id'] == tid for t in self._lista())

    def crea(self, titolo=''):
        lst = self._lista()
        if len(lst) >= MAX_THREAD:
            raise ValueError('Hai gia\' molte chat laterali: eliminane qualcuna.')
        t = {'id': 't' + uuid.uuid4().hex[:8], 'titolo': (str(titolo or '').strip() or 'Nuova chat')[:MAX_TITOLO],
             'creata': self._adesso().isoformat(timespec='seconds')}
        lst.append(t)
        self._salva(lst)
        return t

    def rinomina(self, tid, titolo):
        titolo = str(titolo or '').strip()[:MAX_TITOLO]
        if tid == PRINCIPALE or not titolo:
            raise ValueError('Non posso rinominare cosi\'.')
        lst = self._lista()
        for t in lst:
            if t['id'] == tid:
                t['titolo'] = titolo
                self._salva(lst)
                return t
        raise ValueError('Chat non trovata.')

    def archivia(self, tid, si=True):
        """Toglie la chat dall'elenco senza cancellare niente; si riporta con si=False."""
        lst = self._lista()
        for t in lst:
            if t['id'] == tid:
                t['archiviata'] = bool(si)
                self._salva(lst)
                return t
        raise ValueError('La chat principale non si archivia.' if tid == PRINCIPALE else 'Chat non trovata.')

    def elimina(self, tid):
        if tid == PRINCIPALE:
            raise ValueError('La chat principale non si elimina.')
        lst = self._lista()
        if not any(t['id'] == tid for t in lst):
            raise ValueError('Chat non trovata.')
        self._salva([t for t in lst if t['id'] != tid])
        self._set(chiave_msg(tid), '')
        self._set(chiave_pending(tid), '')

    def messaggi(self, tid):
        try:
            d = json.loads(self._get(chiave_msg(tid)) or '[]')
        except (ValueError, TypeError):
            d = []
        return [m for m in d if isinstance(m, dict)]

    def aggiungi(self, tid, ruolo, testo, **extra):
        if not self.esiste(tid):
            return
        d = self.messaggi(tid)
        m = {'ruolo': ruolo, 'testo': str(testo)[:2000], 'quando': self._adesso().isoformat(timespec='seconds')}
        m.update({k: v for k, v in extra.items() if v is not None})
        d.append(m)
        self._set(chiave_msg(tid), json.dumps(d[-MAX_MSG:], ensure_ascii=False))


# stato di un lavoro dell'Assistente, come lo mostra la lista delle chat
STATO_LAVORO = {'in_coda': 'in_corso', 'in_corso': 'in_corso', 'serve_te': 'serve_te', 'finito': 'finito',
                'errore': 'errore', 'in_pausa': 'in_pausa', 'annullato': 'annullato'}


def come_thread(lavoro):
    return {'id': lavoro['id'], 'titolo': lavoro.get('titolo') or 'Lavoro', 'tipo': lavoro.get('tipo'),
            'stato': STATO_LAVORO.get(lavoro.get('stato'), 'in_corso'), 'progresso': int(lavoro.get('progresso') or 0),
            'passo': lavoro.get('passo_corrente') or '', 'aggiornato': lavoro.get('aggiornato')}
