"""Interruttori dei giri automatici: spenti il giro salta, a mano resta tutto disponibile."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
sys.path.insert(0, os.path.dirname(__file__))

import api_giri as AG  # noqa: E402
import api_esporta as AE  # noqa: E402
import test_uscita as TU  # noqa: E402


class Db:
    def __init__(self):
        self.kv = TU.KV()

    def kv_get(self, k):
        return self.kv.get(k)

    def kv_set(self, k, v):
        self.kv.set(k, v)


class App(AG.GiriMixin, AE.EsportaMixin):
    def __init__(self):
        self.db = Db()
        self.chiamate = []

    def sync_mail(self, kwargs=None):
        self.chiamate.append('sync')

    def podcast_crea(self, a):
        self.chiamate.append('podcast')

    def log(self, *a):
        pass


class Giri(unittest.TestCase):
    def test_default_tutto_acceso(self):
        a = App()
        g = a.giri_stato()['data']['giri']
        self.assertEqual([x['id'] for x in g], ['posta', 'spesa', 'podcast'])
        self.assertTrue(all(x['attivo'] for x in g))

    def test_spegni_e_riaccendi(self):
        a = App()
        r = a.giri_imposta({'id': 'posta', 'attivo': False})
        self.assertFalse(next(x for x in r['data']['giri'] if x['id'] == 'posta')['attivo'])
        self.assertTrue(a.giro_attivo('spesa'))
        a.sync_mail_giro()
        self.assertEqual(a.chiamate, [])
        a.giri_imposta({'id': 'posta', 'attivo': True})
        a.sync_mail_giro()
        self.assertEqual(a.chiamate, ['sync'])

    def test_valori_non_validi(self):
        a = App()
        self.assertFalse(a.giri_imposta({'id': 'casa', 'attivo': False})['ok'])
        self.assertFalse(a.giri_imposta({'id': 'posta', 'attivo': 'no'})['ok'])

    def test_podcast_spento_non_parte_ma_a_mano_si(self):
        a = App()
        a.giri_imposta({'id': 'podcast', 'attivo': False})
        a.podcast_tick()
        self.assertEqual(a.chiamate, [])

    def test_kv_rotto_lascia_acceso(self):
        a = App()
        a.db.kv_set(AG.KV, '{rotto')
        self.assertTrue(a.giro_attivo('posta'))


if __name__ == '__main__':
    unittest.main()
