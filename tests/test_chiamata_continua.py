"""Chiamata continua: interruttore e motore vocale (solo scelti dall'utente), sintesi solo se attiva."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
sys.path.insert(0, os.path.dirname(__file__))
import api_chiamata as AC  # noqa: E402
import test_uscita as TU  # noqa: E402


class Db:
    def __init__(self):
        self.kv = TU.KV()

    def kv_get(self, k, d=None):
        return self.kv.get(k, d)

    def kv_set(self, k, v):
        self.kv.set(k, v)


class App(AC.ChiamataMixin):
    def __init__(self):
        self.db = Db()

    def get_state(self, dominio):
        return {'tts.piper': {}, 'tts.google_translate_en_com': {}, 'tts.strano nome': {}}

    def log(self, *a):
        pass


class Chiamata(unittest.TestCase):
    def test_default_spenta_e_senza_motore(self):
        d = App().voce_continua_stato()['data']
        self.assertFalse(d['attiva'])
        self.assertFalse(d['pronta'])
        self.assertEqual(d['motori'], ['tts.google_translate_en_com', 'tts.piper'])   # il nome con lo spazio e' scartato

    def test_imposta_attiva_e_motore(self):
        a = App()
        a.voce_continua_imposta({'attiva': True})
        self.assertFalse(a.voce_continua_stato()['data']['pronta'])      # manca il motore
        r = a.voce_continua_imposta({'tts': 'tts.piper'})
        self.assertTrue(r['data']['pronta'])

    def test_motore_sconosciuto_o_malformato_rifiutato(self):
        a = App()
        for t in ('tts.non_esiste', 'light.cucina', 'tts.piper; rm -rf', '../x'):
            self.assertFalse(a.voce_continua_imposta({'tts': t})['ok'], t)
        self.assertFalse(a.voce_continua_imposta({'attiva': 'si'})['ok'])

    def test_parla_rifiutata_se_spenta_o_senza_motore(self):
        a = App()
        self.assertFalse(a.voce_parla({'testo': 'ciao'})['ok'])
        a.voce_continua_imposta({'attiva': True})
        self.assertFalse(a.voce_parla({'testo': 'ciao'})['ok'])
        a.voce_continua_imposta({'tts': 'tts.piper'})
        os.environ.pop('SUPERVISOR_TOKEN', None)
        r = a.voce_parla({'testo': 'ciao'})
        self.assertFalse(r['ok'])
        self.assertIn('non raggiungibile', r['error'])

    def test_testo_vuoto(self):
        a = App()
        a.voce_continua_imposta({'attiva': True, 'tts': 'tts.piper'})
        self.assertFalse(a.voce_parla({'testo': '   '})['ok'])


if __name__ == '__main__':
    unittest.main()
