import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'appdaemon', 'apps', 'mail_assistant'))
import provider_ai as PA  # noqa: E402


class Indirizzo(unittest.TestCase):
    def test_solo_indirizzi_semplici(self):
        self.assertEqual(PA.indirizzo_searxng(' http://7e9c44b6-searxng:8080/ '), 'http://7e9c44b6-searxng:8080')
        self.assertEqual(PA.indirizzo_searxng('https://cerca.example.org/searx'), 'https://cerca.example.org/searx')
        for no in ('', None, 'ftp://x', 'searxng:8080', 'http://a:b@x', 'http://x/?q=1', 'http://x#a', 'http://x:porta', 'http://x y'):
            self.assertEqual(PA.indirizzo_searxng(no), '', no)

    def test_quello_dell_app_vince_sui_file(self):
        kv = {}
        imp = PA.Impostazioni(kv.get, kv.__setitem__)
        web = PA.Web(imp, None, {'searxng_url': 'http://dai-file:8888'})
        self.assertEqual(web.base_searxng(), 'http://dai-file:8888')
        c = imp.leggi()
        c['searxng_url'] = 'http://dall-app:8080'
        imp.salva(c)
        self.assertEqual(web.base_searxng(), 'http://dall-app:8080')
        self.assertEqual([w['indirizzo'] for w in web.stato() if w['id'] == 'searxng'], ['http://dall-app:8080'])


if __name__ == '__main__':
    unittest.main()
