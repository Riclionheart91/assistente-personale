import os
import re
import unittest

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def leggi(*p):
    with open(os.path.join(R, *p), encoding='utf-8') as f:
        return f.read()


class TestVoce(unittest.TestCase):
    def test_voce_non_va_agli_altoparlanti_di_casa(self):
        js = leggi('homeassistant', 'www', 'assistente', 'lio_extra_voce.js')
        self.assertNotRegex(js, r'voce_casa|notifica_vocale')

    def test_audio_non_salvato(self):
        py = leggi('appdaemon', 'apps', 'mail_assistant', 'voce.py')
        self.assertNotRegex(py, r"open\([^)]*['\"]w")
        self.assertNotIn('tempfile', py)

    def test_conferme_a_tocco_restano_lato_server(self):
        py = leggi('appdaemon', 'apps', 'mail_assistant', 'api_chat.py')
        self.assertIn('_conferma_a_tocco', py)

    def test_hook_presenti(self):
        pm = leggi('homeassistant', 'www', 'assistente', 'panel_main.js')
        self.assertIn('_apriVoce', pm)
        self.assertIn('caricaVoce', leggi('homeassistant', 'www', 'assistente', 'lio_extra_integra.js'))
        self.assertIn('apriVoce', leggi('homeassistant', 'www', 'assistente', 'lio_extra_chat.js'))


if __name__ == '__main__':
    unittest.main()
