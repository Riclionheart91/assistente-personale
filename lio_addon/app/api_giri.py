"""Interruttori dei giri automatici (posta, spesa, podcast): spenti = il giro salta, niente codice tolto, niente dati cancellati.
Le azioni a mano (sincronizza, crea podcast, controlla prezzi) restano disponibili."""
import json

from moduli import Comando, Modulo, LETTURA, SCRITTURA

KV = 'giri_attivi'
GIRI = (
    ('posta', 'Posta', 'Controllo automatico di Gmail e Outlook'),
    ('spesa', 'Spesa e acquisti', 'Monitor dei prezzi e delle offerte'),
    ('podcast', 'Podcast', 'Podcast programmato del giorno e della settimana'),
)


class GiriMixin:
    def giri_stato(self, args=None):
        try:
            v = json.loads(self.db.kv_get(KV) or '{}')
        except (ValueError, TypeError):
            v = {}
        v = v if isinstance(v, dict) else {}
        voci = [{'id': i, 'nome': n, 'info': d, 'attivo': v.get(i, True) is not False} for i, n, d in GIRI]
        return {'ok': True, 'data': {'giri': voci}, 'error': None}

    def giro_attivo(self, nome):
        try:
            return next(g['attivo'] for g in self.giri_stato()['data']['giri'] if g['id'] == nome)
        except Exception:      # noqa: BLE001  - nel dubbio il giro resta acceso come prima
            return True

    def giri_imposta(self, args):
        a = args or {}
        ids = [i for i, _, _ in GIRI]
        if a.get('id') not in ids or not isinstance(a.get('attivo'), bool):
            return {'ok': False, 'data': None, 'error': 'Giro o valore non validi'}
        try:
            v = json.loads(self.db.kv_get(KV) or '{}')
        except (ValueError, TypeError):
            v = {}
        v = v if isinstance(v, dict) else {}
        v[a['id']] = a['attivo']
        self.db.kv_set(KV, json.dumps({k: bool(x) for k, x in v.items() if k in ids}))
        return self.giri_stato()

    def sync_mail_giro(self, kwargs=None):
        if self.giro_attivo('posta'):
            self.sync_mail(kwargs)


def modulo_giri(app):
    c = Comando
    return Modulo('giri', [
        c('giri_stato', app.giri_stato, LETTURA, descrizione='Giri automatici accesi o spenti'),
        c('giri_imposta', app.giri_imposta, SCRITTURA, descrizione='Accende o spegne un giro automatico (posta, spesa, podcast)'),
    ], 'Giri automatici')
